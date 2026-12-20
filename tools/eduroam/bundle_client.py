"""Copy the upstream ESP Security 1 implementation and its protobuf files."""

import os
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent


def bundle(target: Path) -> None:
    upstream = HERE.parents[1] / "managed_components/espressif__network_provisioning"
    idf = Path(os.environ["IDF_PATH"])
    dest = target / "espressif"
    prov = dest / "network_provisioning"
    for part in ("tool/esp_prov/proto", "tool/esp_prov/utils", "tool/esp_prov/security", "python"):
        folder = prov / part
        folder.mkdir(parents=True, exist_ok=True)
        for file in (upstream / part).glob("*.py"):
            shutil.copyfile(file, folder / file.name)
    generated = dest / "components/protocomm/python"
    generated.mkdir(parents=True, exist_ok=True)
    for file in (idf / "components/protocomm/python").glob("*.py"):
        shutil.copyfile(file, generated / file.name)
    shutil.copyfile(idf / "LICENSE", dest / "LICENSE")
    shutil.copyfile(upstream / "LICENSE", prov / "LICENSE")
    for file in ("setup_eduroam.py", "profile_config.py", "requirements.txt"):
        shutil.copyfile(HERE / file, target / file)


if __name__ == "__main__":
    bundle(Path(sys.argv[1]))
