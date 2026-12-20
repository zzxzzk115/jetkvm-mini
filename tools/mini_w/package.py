"""Package an ESP-IDF Mini W build for USB and the native OTA client."""

import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
ABI = "d507f48ebd41a807e4cab9316d937f1aee07569e4d3d09fb99b6639d"
FEED = "https://raw.githubusercontent.com/zzxzzk115/jetkvm-mini/ota-feed/"
FLASH = {
    0x2000: "bootloader/bootloader.bin",
    0x8000: "partition_table/partition-table.bin",
    0x10000: "jetkvm-mini.bin",
    0xC10000: "ota_data_initial.bin",
    0xD00000: "eduroam.bin",
}


def validate(image, version):
    if not re.fullmatch(r"0\.5\.0-eduroam\.[1-9][0-9]{0,15}", version) or len(version) >= 32:
        raise ValueError("Invalid release version")
    if not 352 <= len(image) <= 0x600000 or image[0] != 0xE9 or image[12:14] != b"\x12\x00":
        raise ValueError("Expected an ESP32-P4 image fitting an OTA slot")
    if image[48:80].split(b"\0")[0] != version.encode():
        raise ValueError("App version differs from release version")
    if image[288:324] != b"JKSK" + b"jetkvm-mini-wireless".ljust(32, b"\0"):
        raise ValueError("Expected Mini W SKU")
    if image[324:352].hex() != ABI or FEED.encode() not in image:
        raise ValueError("Incompatible partition layout, factory data, key or feed")
    return hashlib.sha256(image).hexdigest()


def package(build, out, version):
    out.mkdir(exist_ok=True)
    args = json.loads((build / "flasher_args.json").read_bytes())
    if {int(k, 0): v for k, v in args["flash_files"].items()} != FLASH:
        raise ValueError("Unexpected flash layout")
    lines = (build / "flash_args").read_text().splitlines()
    if lines[0].split() != "--flash-mode dio --flash-freq 80m --flash-size 16MB".split():
        raise ValueError("Unexpected flash settings")
    if sorted(line.split() for line in lines[1:] if line.strip()) != sorted(
            [hex(k), v] for k, v in FLASH.items()):
        raise ValueError("Unexpected flash arguments")
    if (build / "eduroam.bin").read_bytes() != (ROOT / "tools/eduroam/factory.gz").read_bytes():
        raise ValueError("Unexpected factory data")
    if not json.loads((build / "config/sdkconfig.json").read_bytes())["BOOTLOADER_APP_ROLLBACK_ENABLE"]:
        raise ValueError("Rollback disabled")
    name = FLASH[0x10000]
    image = (build / name).read_bytes()
    digest = validate(image, version)
    url = f"{FEED}{version}/{name}"
    metadata = dict(systemVersion=version, systemHash=digest, systemSize=len(image),
                    systemUrl=url, systemSigUrl=url + ".sig")
    (out / "manifest.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="ascii")
    (out / name).write_bytes(image)
    shutil.copyfile(ROOT / "components/jetkvm_ota/fork-release.asc", out / "fork-release.asc")
    with zipfile.ZipFile(out / f"JetKVM-Mini-W-{version}-USB.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for file in [*FLASH.values(), "flash_args", "flasher_args.json"]:
            z.write(build / file, "firmware/" + file)
        z.write(ROOT / "tools/eduroam/README.md", "README.md")
        z.write(ROOT / "LICENSE", "LICENSE")
        z.write(ROOT / "THIRD_PARTY_NOTICES.md", "THIRD_PARTY_NOTICES.md")
        z.writestr("VERSION", version + "\n")
    print(f"Mini W {version}: {len(image)} bytes, SHA256 {digest}")


if __name__ == "__main__":
    package(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
