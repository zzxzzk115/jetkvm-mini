"""Refresh the signed snapshot from the public geteduroam v3 directory."""

import argparse
from collections import defaultdict
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET

from build_catalog import CertificateStore, REVIEW, label, tree, variants
from catalog_update import BASE, KEY as PUB, encode, verify
from fetch_catalog import CAT, DISCOVERY, KEY

PERIOD = 14
CURL = ["curl", "--proto", "=https", "--max-time", "25", "-fsS", "--compressed"]


def download(ids, cache):
    failed = set()
    while ids:
        batch = ids[:40]
        config = "".join(f'url = "{CAT}{i}"\noutput = "{i}.part"\n' for i in batch)
        result = subprocess.run([*CURL, "--rate", "1/s", "--max-filesize", "2000000",
                                 "--fail-early", "--write-out", "%{http_code}\n", "--config", "-"],
                                input=config, cwd=cache, text=True, stdout=subprocess.PIPE)
        codes = result.stdout.splitlines()
        if not codes or len(codes) > len(batch):
            raise ValueError("Unexpected CAT response")
        for pid, code in zip(batch, codes):
            if code in ("403", "429"):
                raise RuntimeError("CAT access refused or rate-limited")
            if code != "200" or (result.returncode and pid == batch[len(codes)-1]):
                failed.add(pid)
                if len(failed) >= 8:
                    raise RuntimeError("Repeated download failures")
                if code.startswith("5") or code == "000":
                    time.sleep(10)
            ids.pop(0)
        time.sleep(1)
    return {int(p.stem): p.read_bytes() for p in cache.glob("*.part") if int(p.stem) not in failed}


def active_ids(directory):
    active = {}
    for school in directory["providers"]:
        sid = int(school["id"].removeprefix("cat_idp_"))
        for item in school["profiles"]:
            if item["type"] == "eap-config":
                pid = int(item["id"].removeprefix("cat_profile_"))
                if pid in active or item["eapconfig_endpoint"] != CAT + str(pid):
                    raise ValueError("Unexpected public CAT endpoint")
                active[pid] = sid
    return active


def due(old, directory, now, priority, rotate=True):
    public = active_ids(directory)
    previous = {r[1]: r[0] for r in old["profiles"]}
    previous.update({int(pid): sid for pid, sid, _ in old["unavailable"]})
    expiry = (now + timedelta(days=30)).timestamp()
    expiring = {r[1] for r in old["profiles"] if any(old["certs"][i][2] <= expiry for i in r[6])}
    day = now.date().toordinal() % PERIOD
    return sorted(pid for pid, sid in public.items()
                  if previous.get(pid) != sid or (rotate and pid % PERIOD == day)
                  or pid in priority or pid in expiring)


def merge(old, directory, files, now):
    stale = defaultdict(list)
    for row in old["profiles"]:
        stale[(row[0], row[1])].append(row)
    errors = {(sid, pid): reason for pid, sid, reason in old["unavailable"]}
    store = CertificateStore(now)
    schools, profiles, certs, unavailable = [], [], [], []
    refs = {}

    def reference(cert):
        if cert[0] not in refs:
            refs[cert[0]] = len(certs)
            certs.append(cert)
        return refs[cert[0]]

    for school in directory["providers"]:
        sid = int(school["id"].removeprefix("cat_idp_"))
        issues = set()
        for item in school["profiles"]:
            if item["type"] != "eap-config":
                issues.add(item["type"])
                continue
            pid = int(item["id"].removeprefix("cat_profile_"))
            desc = label(item)
            rows = []
            reason = errors.get((sid, pid), "missing")
            provider = None
            if pid in files:
                try:
                    provider = tree(files[pid])
                except (ET.ParseError, ValueError):
                    print(f"Ignoring unreadable CAT response for {pid}")
            if provider is not None:
                notes = set()
                for v in variants(provider, store, notes, []):
                    v[3] = [reference(store.certs[i]) for i in v[3]]
                    if REVIEW.search(desc):
                        v[5] = True
                    row = [sid, pid, desc, *v]
                    if row not in rows:
                        rows.append(row)
                reason = next((r for r in ("ssid", "ca", "capacity", "server", "identity", "client-cert", "eap")
                               if r in notes), "eap")
            else:
                for original in stale[(sid, pid)]:
                    row = original.copy()
                    row[2] = desc
                    if REVIEW.search(desc):
                        row[8] = True
                    row[6] = [reference(old["certs"][i]) for i in row[6]]
                    rows.append(row)
            if rows:
                profiles.extend(rows)
            else:
                issues.add(reason)
                unavailable.append([pid, sid, reason])
        schools.append([sid, school["country"], label(school), sorted(issues)])
    if len(schools) < len(old["schools"]) * 0.95 or len(profiles) < len(old["profiles"]) * 0.95:
        raise ValueError("Unexpected loss of coverage")
    result = dict(seq=int(directory["seq"]), schools=schools, certs=certs,
                  profiles=profiles, unavailable=unavailable, revision=1)
    if result["seq"] < int(old["seq"]):
        raise ValueError("Old discovery document")
    if all(result[k] == old[k] for k in ("schools", "profiles", "certs", "unavailable")):
        return None
    if result["seq"] == int(old["seq"]):
        result["revision"] = old["revision"] + 1
    return result


def main(previous, output):
    base = json.loads(BASE.read_bytes())
    old = verify(base, previous.read_bytes(), bytes.fromhex(PUB.read_text()))
    directory = json.loads(subprocess.check_output([*CURL, "--max-filesize", "16000000", DISCOVERY]))[KEY]
    priority = {int(s) for s in os.getenv("PRIORITY", "").replace(",", " ").split()}
    now = datetime.now(timezone.utc)
    ids = due(old, directory, now, priority, rotate=os.getenv("PRIORITY_ONLY") != "true")
    if len(ids) > 1200 or int(directory["seq"]) < int(old["seq"]):
        raise ValueError("Unexpected directory change")
    print(f"Checking {len(ids)} profiles", flush=True)
    with tempfile.TemporaryDirectory() as temp:
        files = download(ids.copy(), Path(temp))
        print(f"Read {len(files)} profiles. Unavailable IDs {sorted(set(ids)-set(files))}")
        updated = merge(old, directory, files, now)
    if updated:
        output.write_bytes(encode(updated))
        print(f"Updated {updated['seq']}.{updated['revision']} with {len(updated['profiles'])} choices")
    else:
        print("No preset changes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    main(args.previous, args.output)
