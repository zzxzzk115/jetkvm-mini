"""Replace only the adapter application and its P4 image metadata."""

import hashlib
from pathlib import Path
import re
import sys
import zlib

import zopfli.zlib

from prepare_c5 import WIFI


def package(build: Path) -> None:
    folder = WIFI / "firmware"
    partitions = (build / "partition_table/partition-table.bin").read_bytes()
    if partitions != zlib.decompress((folder / "c5_partition_table_zlib.bin").read_bytes()):
        raise ValueError("Unexpected C5 partition layout")
    raw = (build / "network_adapter.bin").read_bytes()
    # IDF 5.5.4 selects inner TTLS EAP from the registered non-tunnel
    # methods. TLS requires a client key, which this adapter never sets.
    symbols = (build / "network_adapter.map").read_text(encoding="utf8", errors="replace")
    registered = set(re.findall(r"0x[0-9a-f]+\s+eap_peer_(\w+)_register\b", symbols))
    if registered - {"method", "peap", "ttls", "tls"} != {"mschapv2"}:
        raise ValueError(f"Unexpected inner EAP method set: {registered}")
    if not (raw[48:55] == b"2.12.3\0" and len(raw) <= 0x1E0000 and
            all(item in raw for item in (b"PEAP", b"TTLS", b"MSCHAPV2", b"-----BEGIN CERTIFICATE-----"))):
        raise ValueError("Unexpected C5 application or missing EAP support")
    src = WIFI / "jetkvm_c5_wifi.c"
    code = src.read_text(encoding="utf8")
    digest = hashlib.md5(raw, usedforsecurity=False).hexdigest()
    code, count = re.subn(
        r'(?s)(\.name = "network adapter",\s*\.flash_offset = 0x20000,\s*\.raw_size = )\d+'
        r'(,\s*\.raw_md5 = \(const uint8_t \*\)")[0-9a-f]{32}"',
        lambda m: f'{m[1]}{len(raw)}{m[2]}{digest}"', code)
    if count != 1:
        raise ValueError("Unexpected C5 release metadata")
    packed = zopfli.zlib.compress(raw, numiterations=25)
    if zlib.decompress(packed) != raw:
        raise ValueError("C5 compression failed")
    (folder / "c5_network_adapter_zlib.bin").write_bytes(packed)
    src.write_text(code, encoding="utf8", newline="\n")
    print(f"C5 application {len(raw)} -> {len(packed)} bytes, MD5 {digest}")


if __name__ == "__main__":
    package(Path(sys.argv[1]))
