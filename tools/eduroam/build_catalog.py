"""Compile every geteduroam discovery entry and audit the public CAT settings."""

import argparse
import base64
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import gzip
import html
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding

from fetch_catalog import CAT, KEY, sync
from profile_config import CAT_METHODS, METHODS, hostname, identity

HERE = Path(__file__).resolve().parent
OUTPUT = HERE.parents[1] / "frontend/jetkvm-ui/src/eduroam/catalog.json"
REVIEW = re.compile(r"\b(test|testing|demo|legacy|deprecated|obsolete|experimental|wired|pilot|beta)\b", re.I)


def label(item):
    names = item.get("name", [])
    first = next((n for n in names if n["lang"] == "en"), names[0] if names else {})
    return html.unescape(first.get("display", "")).strip()


def dns(value):
    try:
        return hostname((value or "").strip())
    except ValueError:
        return ""


def tree(raw):
    if len(raw) > 2_000_000 or b"<!DOCTYPE" in raw or b"<!ENTITY" in raw or b"\x00" in raw:
        raise ValueError("Unsupported XML")
    if b"\f" in raw:
        raw = re.sub(rb"<TermsOfUse\b[^>]*>(?:<!\[CDATA\[(?:(?!\]\]>)[\s\S])*\]\]>|[^<]*)</TermsOfUse>",
                     lambda m: m[0].replace(b"\f", b"\n"), raw)
    root = ET.fromstring(raw)
    for node in root.iter():
        node.tag = node.tag.split("}")[-1]
    providers = root.findall("EAPIdentityProvider")
    if len(providers) != 1:
        raise ValueError("Unexpected provider count")
    return providers[0]


class CertificateStore:
    def __init__(self, now):
        self.now = now
        self.table = {}
        self.certs = []

    def add(self, node):
        if node.get("format", "X.509") != "X.509" or node.get("encoding", "base64") != "base64":
            raise ValueError("Unsupported CA format")
        der = base64.b64decode("".join((node.text or "").split()), validate=True)
        if der not in self.table:
            cert = x509.load_der_x509_certificate(der)
            try:
                ca = cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
            except x509.ExtensionNotFound:
                ca = False
            try:
                ca = ca and cert.extensions.get_extension_for_class(x509.KeyUsage).value.key_cert_sign
            except x509.ExtensionNotFound:
                pass
            valid = cert.not_valid_before_utc <= self.now <= cert.not_valid_after_utc
            common = cert.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)
            title = common[0].value if common else cert.subject.rfc4514_string()
            self.table[der] = (len(self.certs), ca and valid, cert.issuer == cert.subject,
                               len(cert.public_bytes(Encoding.PEM)), title)
            self.certs.append([base64.b64encode(der).decode(), int(cert.not_valid_before_utc.timestamp()),
                               int(cert.not_valid_after_utc.timestamp())])
        return self.table[der]


def variants(provider, store, notes, public):
    provider_id = dns(provider.get("ID"))
    applicable = "eduroam" in [s.text for s in provider.findall("CredentialApplicability/IEEE80211/SSID")]
    errors = []
    for auth in provider.findall("AuthenticationMethods/AuthenticationMethod"):
        key = (auth.findtext("EAPMethod/Type"), auth.findtext("InnerAuthenticationMethod/EAPMethod/Type"),
               auth.findtext("InnerAuthenticationMethod/NonEAPAuthMethod/Type"))
        method = CAT_METHODS.get(key)
        names = [n.text or "" for n in auth.findall("ServerSideCredential/ServerID")]
        hosts = list(dict.fromkeys(filter(None, map(dns, names))))
        suffix = (auth.findtext("ClientSideCredential/InnerIdentitySuffix") or "").strip().removeprefix("@")
        realm = dns(suffix) if suffix else provider_id
        outer = auth.findtext("ClientSideCredential/OuterIdentity") or ""
        certs = []
        for node in auth.findall("ServerSideCredential/CA"):
            try:
                entry = store.add(node)
                if entry not in certs:
                    certs.append(entry)
            except (ValueError, x509.DuplicateExtension):
                notes.add("unreadable-ca")
        public.append(dict(eap=key, servers=names, certificates=[c[0] for c in certs],
                           suffix=suffix, outer=outer))
        if not applicable:
            errors.append("ssid")
            continue
        if not method or len(auth.findall("InnerAuthenticationMethod")) != 1:
            errors.append("client-cert" if key[0] == "13" else "eap")
            continue
        if not hosts:
            hosts = sorted({"*." + dns(n[2:]) for n in names if n.startswith("*.") and dns(n[2:])})
            if hosts:
                notes.add("exact-host-required")
        if not hosts:
            errors.append("server")
            continue
        if len(hosts) != len(set(names)):
            notes.add("exact-hosts-only")
        if suffix and not realm:
            errors.append("identity")
            continue
        if outer:
            try:
                identity(outer, outer=True)
            except ValueError:
                errors.append("identity")
                continue
        valid = [c for c in certs if c[1]]
        if len(valid) < len(certs):
            notes.add("excluded-nonca-or-out-of-date")
        if not valid:
            errors.append("ca")
            continue
        manual = not realm or bool(suffix and provider_id != realm)
        if manual:
            notes.add("confirm-institution")
        if sum(c[3] for c in valid) > 8192:
            roots = [c for c in valid if c[2]]
            if not roots or sum(c[3] for c in roots) > 8192:
                choices = [c for c in (roots or valid) if c[3] <= 8192]
                if choices:
                    notes.add("select-ca")
                    for ref, _, _, _, title in choices:
                        yield [realm, METHODS[method], hosts, [ref], outer, True, title]
                else:
                    errors.append("capacity")
                continue
            valid = roots
            notes.add("roots-only")
        yield [realm, METHODS[method], hosts, [c[0] for c in valid], outer, manual, ""]
    if errors:
        notes.update(errors)


def json_bytes(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def csv_cell(value):
    text = str(value)
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


def build(cache, output, report, allow_missing=()):
    data = json.loads((cache / "discovery-v3.json").read_text(encoding="utf-8"))[KEY]
    schools, profiles, audit, public = [], [], [], []
    store = CertificateStore(datetime.now(timezone.utc))
    modes = Counter()
    causes = ("missing", "xml", "ssid", "ca", "capacity", "server", "identity", "client-cert", "eap")
    for school in data["providers"]:
        sid = int(school["id"].removeprefix("cat_idp_"))
        name = label(school)
        unavailable = set()
        schools.append([sid, school["country"], name, []])
        for p in school["profiles"]:
            pid = int(p["id"].removeprefix("cat_profile_"))
            desc = label(p)
            status = p["type"]
            notes = set()
            rows = []
            link = f"https://cat.eduroam.org/?idp={sid}"
            if status == "eap-config":
                link = CAT + str(pid)
                if p["eapconfig_endpoint"] != link:
                    raise ValueError(f"Unexpected CAT endpoint for profile {pid}")
                path = cache / f"{pid}.xml"
                record = dict(id=pid, school=sid, methods=[])
                if not path.is_file():
                    if pid not in allow_missing:
                        raise FileNotFoundError(path)
                    notes.add("missing")
                else:
                    public.append(record)
                    try:
                        provider = tree(path.read_bytes())
                    except (ET.ParseError, ValueError):
                        notes.add("xml")
                    else:
                        record["idp"] = provider.get("ID", "")
                        record["ssids"] = [n.text for n in provider.findall("CredentialApplicability/IEEE80211/SSID")]
                        for variant in variants(provider, store, notes, record["methods"]):
                            if REVIEW.search(desc):
                                variant[5] = True
                                notes.add("check-profile-label")
                            row = [sid, pid, desc, *variant]
                            if row not in rows:
                                rows.append(row)
                if rows:
                    profiles.extend(rows)
                    status = "preset"
                else:
                    status = next((reason for reason in causes if reason in notes), "eap")
            if status != "preset":
                unavailable.add(status)
            modes[status] += 1
            audit.append([sid, school["country"], name, pid, desc, p["type"], status,
                          ", ".join(sorted({r[3] for r in rows if r[3]})),
                          ", ".join(sorted(notes)), link])
        schools[-1][3] = sorted(unavailable)

    if not profiles:
        raise ValueError("No usable profiles")
    used = sorted({ref for row in profiles for ref in row[6]})
    remap = {old: new for new, old in enumerate(used)}
    for row in profiles:
        row[6] = [remap[ref] for ref in row[6]]
    result = dict(seq=data["seq"], schools=schools, certs=[store.certs[i] for i in used], profiles=profiles)
    blob = json_bytes(result)
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_bytes(blob + b"\n")
    report.mkdir(exist_ok=True, parents=True)
    with (report / "coverage.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["Institution ID", "Country", "Institution", "Profile ID", "Profile", "Discovery",
                         "Status", "Account realms", "Checks", "Source"])
        writer.writerows([csv_cell(cell) for cell in row] for row in audit)
    published = dict(seq=data["seq"], certs=store.certs, public=public)
    (report / "public-settings.json.gz").write_bytes(gzip.compress(json_bytes(published), mtime=0))
    realms = defaultdict(list)
    for row in profiles:
        if row[3]:
            realms[row[3]].append(row)
    direct = {realm for realm, rows in realms.items() if len({row[1] for row in rows}) == 1
              and not rows[0][8] and len(rows[0][5]) == 1 and not rows[0][5][0].startswith("*.")}
    by_id = {s[0]: s for s in schools}
    names = {num: method for method, num in METHODS.items()}
    with (report / "presets.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["Country", "Institution", "Login realm", "Profile", "Method", "Server names",
                         "CA choice", "Default for realm", "Profile ID", "Source"])
        for row in sorted(profiles, key=lambda r: (by_id[r[0]][1:3], r[3])):
            sid, pid, desc, realm, mode, hosts, _, _, _, ca = row
            fields = [*by_id[sid][1:3], realm, desc, names[mode], ", ".join(hosts), ca,
                      "Yes" if realm in direct and realms[realm][0] is row else "No", pid, CAT + str(pid)]
            writer.writerow([csv_cell(cell) for cell in fields])
    inst = {p[0] for p in profiles}
    print("Directory", len(schools), "entries", len(audit), "public", len(public), "profiles", modes["preset"],
          "variants", len(profiles), "institutions", len(inst), "countries", len({s[1] for s in schools if s[0] in inst}),
          "realms", len(realms), "direct", len(direct), "CAs", len(used), "gzip bytes", len(gzip.compress(blob)),
          "statuses", dict(modes))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--allow-missing", type=int, nargs="+", default=[],
                        help="Keep directory entries for confirmed unavailable public profile IDs")
    parser.add_argument("--refresh", action="store_true", help="Refresh all public files before compiling")
    args = parser.parse_args()
    if args.refresh:
        sync(args.cache, refresh=True)
    build(args.cache, args.output, args.report or args.cache / "report", args.allow_missing)
