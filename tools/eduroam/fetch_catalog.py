"""Cache the official geteduroam directory and its public, generic CAT installers."""

import argparse
import json
from pathlib import Path
import subprocess
import time

DISCOVERY = "https://discovery.eduroam.app/v3/discovery.json"
CAT = "https://cat.eduroam.org/user/API.php?action=downloadInstaller&device=eap-generic&profile="
KEY = "http://letswifi.app/discovery#v3"


def entries(cache):
    data = json.loads((cache / "discovery-v3.json").read_text(encoding="utf-8"))[KEY]
    for school in data["providers"]:
        for p in school["profiles"]:
            if p["type"] == "eap-config":
                pid = int(p["id"].removeprefix("cat_profile_"))
                if p["eapconfig_endpoint"] != CAT + str(pid):
                    raise ValueError(f"Unexpected endpoint for profile {pid}")
                yield pid


def sync(cache, refresh=False):
    cache.mkdir(exist_ok=True, parents=True)
    index = cache / "discovery-v3.json"
    curl = ["curl", "--proto", "=https", "-fsS", "--compressed", "--max-time", "25"]
    if refresh or not index.exists():
        tmp = index.with_suffix(".part")
        subprocess.run([*curl, "--max-filesize", "16000000", "-o", str(tmp), DISCOVERY], check=True)
        json.loads(tmp.read_text(encoding="utf8"))[KEY]["providers"]
        tmp.replace(index)
    ids = list(dict.fromkeys(entries(cache)))
    todo = [i for i in ids if refresh or not (cache / f"{i}.xml").is_file()]
    print(f"Public profiles {len(ids)}, pending {len(todo)}", flush=True)
    failures = []
    while todo:
        batch = todo[:60]
        config = "".join(f'url = "{CAT}{i}"\noutput = "{i}.part"\n' for i in batch)
        process = subprocess.run([*curl, "--rate", "3/s", "--max-filesize", "2000000",
                                  "--fail-early", "--write-out", "%{http_code}\n", "--config", "-"],
                                 input=config, cwd=cache, text=True, stdout=subprocess.PIPE)
        codes = process.stdout.splitlines()
        if not codes:
            raise RuntimeError("No response statuses from curl")
        for i, code in zip(batch, codes):
            tmp = cache / f"{i}.part"
            if code in ("403", "429"):
                raise RuntimeError(f"Server returned {code}. Stop and retry later.")
            if code == "200" and tmp.is_file() and b"</EAPIdentityProviderList>" in tmp.read_bytes():
                tmp.replace(cache / f"{i}.xml")
            else:
                failures.append(i)
                print(f"Skipped {i} (HTTP {code})", flush=True)
                if code.startswith("5") or code == "000":
                    time.sleep(30)
                if len(failures) >= 15:
                    raise RuntimeError("Too many failed requests")
            todo.pop(0)
        print(f"{len(ids)-len(todo)}/{len(ids)}, failed {len(failures)}", flush=True)
        time.sleep(0.5)
    if failures:
        raise RuntimeError(f"Retry missing profiles {failures}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--refresh", action="store_true", help="Replace the directory and cached profiles")
    args = parser.parse_args()
    sync(args.cache, args.refresh)
