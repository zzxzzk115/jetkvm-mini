"""Produce the flash data and the corresponding digest embedded in the application."""

import gzip
import hashlib
import json
from pathlib import Path
import sys


def write_if_changed(path, data):
    if not path.exists() or path.read_bytes() != data:
        path.write_bytes(data)


def pack(source, build, limit, factory=None):
    catalog = json.loads(source.read_bytes())
    if not catalog["profiles"] or not catalog["schools"] or not catalog["certs"]:
        raise ValueError("Empty CAT data")
    payload = json.dumps(catalog, ensure_ascii=False, separators=(",", ":")).encode()
    if factory:
        compressed = factory.read_bytes()
        if gzip.decompress(compressed) != payload:
            raise ValueError("Factory catalog changed. Existing OTA devices keep the original flash data.")
    else:
        compressed = gzip.compress(payload, compresslevel=9, mtime=0)
    if len(compressed) > limit:
        raise ValueError(f"Catalog requires {len(compressed)} bytes, partition holds {limit}")
    digest = ", ".join(f"0x{x:02x}" for x in hashlib.sha256(compressed).digest())
    base = ", ".join(f"0x{x:02x}" for x in hashlib.sha256(payload).digest())
    point = bytes.fromhex(Path(__file__).with_name("publisher.pub").read_text())
    if len(point) != 65 or point[0] != 4:
        raise ValueError("Invalid update public key")
    public = ", ".join(f"0x{x:02x}" for x in point)
    header = (f"#define EDUROAM_CATALOG_SIZE {len(compressed)}U\n"
              f"#define EDUROAM_BASE_SEQ {int(catalog['seq'])}U\n"
              f"static const uint8_t eduroam_base_digest[] = {{ {base} }};\n"
              f"static const uint8_t eduroam_publisher[] = {{ {public} }};\n"
              f"static const uint8_t eduroam_catalog_digest[] = {{ {digest} }};\n")
    write_if_changed(build / "eduroam.bin", compressed)
    write_if_changed(build / "eduroam_catalog.h", header.encode("ascii"))
    if factory:
        layout = (factory.parents[2] / "partitions.eduroam.csv").read_text(encoding="utf8")
        abi = hashlib.sha224(compressed + point + layout.encode()).digest()
        marker = ", ".join(f"0x{x:02x}" for x in abi)
        write_if_changed(build / "fork_abi.h", f"#define MINI_W_ABI {{ {marker} }}\n".encode())


if __name__ == "__main__":
    pack(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3], 0),
         Path(__file__).resolve().with_name("factory.gz"))
