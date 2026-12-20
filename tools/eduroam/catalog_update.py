"""Create and verify portable, signed catalog snapshots for Mini W."""

import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import struct

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / "frontend/jetkvm-ui/src/eduroam/catalog.json"
KEY = HERE / "publisher.pub"
LIMIT = 0x98000
PREFIX = struct.Struct("<4sIII32s32s")
HEADER = PREFIX.size + 64
SIGN = ec.ECDSA(hashes.SHA256())


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()


def digest(data):
    return hashlib.sha256(data).digest()


def keygen(path):
    if KEY.exists():
        raise ValueError("Publisher already configured")
    private = ec.generate_private_key(ec.SECP256R1())
    with path.open("xb") as f:
        f.write(private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                      serialization.NoEncryption()))
    os.chmod(path, 0o600)
    point = private.public_key().public_bytes(serialization.Encoding.X962,
                                              serialization.PublicFormat.UncompressedPoint)
    KEY.write_text(point.hex() + "\n", encoding="ascii", newline="\n")


def compact(base, current):
    # Every version references the immutable factory dictionary, never the preceding update.
    known = {c[0]: i for i, c in enumerate(base["certs"])}
    return {**current, "certs": [known.get(cert[0], cert) for cert in current["certs"]]}


def sign(base, current, pem):
    key = serialization.load_pem_private_key(pem, password=None)
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
        raise ValueError("Expected a P-256 key")
    seq = int(current["seq"])
    rev = int(current["revision"])
    if seq < int(base["seq"]) or rev < 1 or not current["profiles"] or not current["schools"]:
        raise ValueError("Invalid catalog version or contents")
    body = gzip.compress(encode(compact(base, current)), compresslevel=9, mtime=0)
    if HEADER + len(body) > LIMIT:
        raise ValueError("Snapshot exceeds device slot. Keep previous publication.")
    prefix = PREFIX.pack(b"JKC5", seq, rev, len(body), digest(encode(base)), digest(body))
    r, s = utils.decode_dss_signature(key.sign(prefix, SIGN))
    return prefix + r.to_bytes(32, "big") + s.to_bytes(32, "big") + body


def verify(base, blob, public):
    prefix, signature, body = blob[:PREFIX.size], blob[PREFIX.size:HEADER], blob[HEADER:]
    tag, seq, rev, size, parent, checksum = PREFIX.unpack(prefix)
    if (tag != b"JKC5" or not rev or seq < int(base["seq"]) or len(blob) > LIMIT or
            size != len(body) or parent != digest(encode(base)) or checksum != digest(body)):
        raise ValueError("Incompatible or damaged update")
    key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public)
    der = utils.encode_dss_signature(int.from_bytes(signature[:32], "big"),
                                     int.from_bytes(signature[32:], "big"))
    key.verify(der, prefix, SIGN)
    data = json.loads(gzip.decompress(body))
    if int(data["seq"]) != seq or data["revision"] != rev:
        raise ValueError("Catalog metadata mismatch")
    data["certs"] = [base["certs"][c] if type(c) is int else c for c in data["certs"]]
    return data


def publish(current, target, pem):
    base = json.loads(BASE.read_bytes())
    blob = sign(base, current, pem)
    if verify(base, blob, bytes.fromhex(KEY.read_text())) != current:
        raise ValueError("Catalog did not round trip")
    target.write_bytes(blob)
    print(f"Verified {current['seq']}.{current['revision']}, {len(blob)}/{LIMIT} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generate-key", type=Path)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--private-key", type=Path)
    args = parser.parse_args()
    if args.generate_key:
        keygen(args.generate_key)
    elif args.input and args.output:
        secret = args.private_key.read_bytes() if args.private_key else os.environ["CATALOG_SIGNING_KEY"].encode()
        publish(json.loads(args.input.read_bytes()), args.output, secret)
    else:
        parser.error("Specify --generate-key or both --input and --output")
