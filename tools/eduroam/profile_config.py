"""Read an eduroam CAT or a local JSON profile without loading user secrets."""

import base64
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding

METHODS = {"PEAP-MSCHAPV2": 1, "TTLS-PAP": 2, "TTLS-MSCHAPV2": 3, "TTLS-EAP-MSCHAPV2": 4}
CAT_METHODS = {("25", "26", None): "PEAP-MSCHAPV2",
               ("21", "26", None): "TTLS-EAP-MSCHAPV2",
               ("21", None, "1"): "TTLS-PAP",
               ("21", None, "3"): "TTLS-MSCHAPV2"}


def hostname(value):
    if not isinstance(value, str) or len(value) > 253 or "." not in value or not all(
        re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
        for label in value.split(".")
    ):
        raise ValueError("Expected an exact DNS name without wildcards.")
    return value.lower()


def identity(text, *, outer=False):
    if (not isinstance(text, str) or not text or len(text.encode()) > 127 or
            not text.isprintable() or any(c.isspace() for c in text) or text.count("@") > 1):
        raise ValueError("Invalid identity or identity longer than 127 UTF-8 bytes.")
    local, at, domain = text.partition("@")
    if at:
        hostname(domain)
    if (outer and not at) or (not outer and not local):
        raise ValueError("The outer identity must include an eduroam realm.")
    return text


@dataclass(frozen=True)
class Profile:
    method: str
    server: str
    ca: bytes
    realm: str = ""
    outer: str = ""

    def identities(self, user):
        identity(user)
        if self.realm and user.partition("@")[2].lower() != self.realm:
            raise ValueError("Expected a username ending in @" + self.realm)
        return user.encode(), identity(self.outer or user, outer=True).encode()


def certificates(certs):
    now = datetime.now(timezone.utc)
    chain = bytearray()
    for cert in certs:
        try:
            is_ca = cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
        except x509.ExtensionNotFound:
            is_ca = False
        if not is_ca or not cert.not_valid_before_utc <= now <= cert.not_valid_after_utc:
            raise ValueError("Expected currently valid X.509 CA certificates.")
        chain.extend(cert.public_bytes(Encoding.PEM))
    if not 0 < len(chain) <= 8192:
        raise ValueError("CA chain must contain 1 to 8192 PEM bytes.")
    return bytes(chain)


def cat_profile(raw, method, server):
    if "<!DOCTYPE" in raw or "<!ENTITY" in raw or "\x00" in raw:
        raise ValueError("Unsupported XML declaration.")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError("Invalid CAT XML.") from exc
    for el in root.iter():
        el.tag = el.tag.split("}")[-1]
    providers = root.findall("EAPIdentityProvider")
    if len(providers) != 1:
        raise ValueError("Expected one CAT identity provider.")
    provider = providers[0]
    if not any(n.text == "eduroam" for n in provider.findall("CredentialApplicability/IEEE80211/SSID")):
        raise ValueError("Profile does not list SSID eduroam.")
    for auth in provider.findall("AuthenticationMethods/AuthenticationMethod"):
        inner = auth.findall("InnerAuthenticationMethod")
        if len(inner) != 1:
            continue
        key = (auth.findtext("EAPMethod/Type"), inner[0].findtext("EAPMethod/Type"),
               inner[0].findtext("NonEAPAuthMethod/Type"))
        name = CAT_METHODS.get(key)
        if not name or (method and name != method):
            continue
        trust = auth.find("ServerSideCredential")
        if trust is None:
            raise ValueError("Missing CAT server credentials.")
        hosts = list(dict.fromkeys(hostname(n.text) for n in trust.findall("ServerID")))
        if not hosts:
            raise ValueError("This profile has no exact RADIUS server name.")
        if server and server not in hosts:
            continue
        if not server and len(hosts) > 1:
            raise ValueError("Choose one listed --server for this firmware: " + ", ".join(hosts))
        certs = []
        for node in trust.findall("CA"):
            if node.get("format", "X.509") != "X.509" or node.get("encoding", "base64") != "base64":
                raise ValueError("Unsupported CA encoding.")
            der = base64.b64decode("".join((node.text or "").split()), validate=True)
            certs.append(x509.load_der_x509_certificate(der))
        realm = auth.findtext("ClientSideCredential/InnerIdentitySuffix") or ""
        outer = auth.findtext("ClientSideCredential/OuterIdentity") or ""
        return Profile(name, server or hosts[0], certificates(certs),
                       hostname(realm.removeprefix("@")) if realm else "",
                       identity(outer, outer=True) if outer else "")
    raise ValueError("No matching supported CAT method and server. Supported: " + ", ".join(METHODS))


def read_profile(path: Path, method=None, server=None):
    if path.stat().st_size > 2_000_000:
        raise ValueError("Profile is too large.")
    raw = path.read_text(encoding="utf-8-sig")
    if server:
        server = hostname(server)
    if path.suffix.lower() != ".json":
        return cat_profile(raw, method, server)
    data = json.loads(raw)
    required = {"method", "server", "ca_file"}
    if (not isinstance(data, dict) or not required <= data.keys() or
            data.keys() - required - {"realm", "outer_identity"} or
            not all(isinstance(x, str) and x for x in data.values())):
        raise ValueError("Use method, server, ca_file and optionally realm and outer_identity.")
    name, host = data["method"], hostname(data["server"])
    if name not in METHODS or (method and name != method) or (server and host != server):
        raise ValueError("Unsupported or mismatched method or server.")
    if not re.fullmatch(r"[\w .-]+\.pem", data["ca_file"], re.IGNORECASE):
        raise ValueError("Use a PEM file name without a directory.")
    ca_path = (path.parent / data["ca_file"]).resolve()
    if ca_path.parent != path.parent.resolve() or not ca_path.is_file() or ca_path.stat().st_size > 16384:
        raise ValueError("Put the CA PEM file next to the JSON profile.")
    ca = certificates(x509.load_pem_x509_certificates(ca_path.read_bytes()))
    return Profile(name, host, ca, hostname(data["realm"]) if "realm" in data else "",
                   identity(data["outer_identity"], outer=True) if "outer_identity" in data else "")
