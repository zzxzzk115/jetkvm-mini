"""Provision an eduroam profile over the Mini W's secured BLE session."""

import argparse
import asyncio
from getpass import getpass
import json
import os
from pathlib import Path
import re
import struct
import sys
import time

from profile_config import METHODS, read_profile

SERVICE = "1775244d-6b43-439b-877c-060f2d9bed07"
HERE = Path(__file__).resolve().parent
HEADER = struct.Struct("<4sIHBB256s128s128s129s")
FRAME = struct.Struct("<4sHH")
CHUNK = 192


def load_security():
    bundle = HERE / "espressif"
    if bundle.is_dir():
        os.environ["IDF_PATH"] = str(bundle)
        prov = bundle / "network_provisioning/tool/esp_prov"
    else:
        prov = HERE.parents[1] / "managed_components/espressif__network_provisioning/tool/esp_prov"
    if not prov.is_dir() or "IDF_PATH" not in os.environ:
        raise RuntimeError("Use the packaged client or an ESP-IDF shell with managed components.")
    sys.path.insert(0, str(prov))
    from security.security1 import Security1
    return Security1


def packet(profile, user, password, remember):
    username, outer = profile.identities(user)
    raw = password.encode("utf8")
    if not 1 <= len(raw) <= 128 or b"\0" in raw:
        raise ValueError("Password must be 1–128 UTF-8 bytes without NUL.")
    now = int(time.time())
    if not 1735689600 <= now < 4102444800:
        raise ValueError("Check this computer's date and time.")
    ca = profile.ca + b"\0"
    return HEADER.pack(b"EDU2", now, len(ca), remember, METHODS[profile.method],
                       profile.server.encode("ascii"), outer, username, raw) + ca


async def upload(request, data):
    for offset in range(0, len(data), CHUNK):
        part = data[offset:offset+CHUNK]
        ack = await request(FRAME.pack(b"EDU2", offset, len(data)) + part)
        end = offset + len(part)
        if ack.get("received") != end or ack.get("complete") is not (end == len(data)):
            raise RuntimeError("Unexpected profile acknowledgement. Repeat setup.")


async def configure(exchange, security, code, forget, remember, profile):
    session = security(code, False)
    reply = None
    for _ in range(2):
        data = session.security_session(reply).encode("latin-1")
        reply = (await exchange("prov-session", data)).decode("latin-1")
    if session.security_session(reply) is not None:
        raise RuntimeError("Could not verify this Mini W.")

    async def request(raw):
        result = await exchange("jetkvm-saved", session.encrypt_data(raw))
        obj = json.loads(session.decrypt_data(result))
        if "error" in obj:
            raise RuntimeError("Request rejected. Check free network slots and setup mode.")
        return obj

    info = await request(b'{"op":"list"}')
    if info.get("eduroam_v2") is not True:
        raise RuntimeError("This device does not advertise configurable eduroam firmware (v2).")
    if forget:
        result = await request(b'{"op":"forget","ssid":"eduroam"}')
        if result.get("ok") is not True:
            raise RuntimeError("Could not forget eduroam.")
        print("eduroam removed from the network list.")
        return
    if "eduroam" not in info["saved"] and len(info["saved"]) >= info["max"]:
        raise RuntimeError("Forget an unused network first. All slots are occupied.")
    user = input("Institutional username: ").strip()
    profile.identities(user)
    if remember:
        print("Warning: Mini W flash is unencrypted. Physical access can expose your password.")
        if input("Type SAVE to store credentials across power cycles: ") != "SAVE":
            raise RuntimeError("Cancelled. No credentials sent.")
    data = packet(profile, user, getpass("Password (hidden): "), remember)
    await upload(request, data)
    print("Profile accepted. Check the device display for an IP address after BLE disconnects.")


async def run(args):
    from bleak import BleakClient, BleakScanner
    profile = None
    if args.profile:
        profile = read_profile(args.profile, args.method, args.server)
        print("eduroam", profile.method, "server", profile.server,
              "realm", profile.realm or "(from username)", "CA certificates",
              profile.ca.count(b"-----BEGIN CERTIFICATE-----"))
    security = load_security()
    if args.check:
        if not security("000000", False).security_session(None):
            raise RuntimeError("Could not initialize ESP Security 1.")
        print("BLE client and ESP Security 1 loaded. No connection attempted.")
        return
    if not sys.stdin.isatty():
        raise RuntimeError("Use an interactive terminal.")
    print("Looking for a Mini W in Set up Wi-Fi mode...")
    devices = await BleakScanner.discover(timeout=8, return_adv=True, service_uuids=[SERVICE])
    found = [(d, a.local_name or d.name) for d, a in devices.values()
             if re.fullmatch("JetKVM_[0-9A-F]{6}", a.local_name or d.name or "")]
    if args.name:
        found = [pair for pair in found if pair[1] == args.name]
    if len(found) != 1:
        print("Nearby devices:", ", ".join(n for _, n in found) or "none")
        raise RuntimeError("Enable Set up Wi-Fi on the Mini W. Use --name if several are nearby.")
    device, name = found[0]
    print("Connecting to", name)
    async with BleakClient(device, timeout=60 if args.pair else 25, pair=args.pair) as client:
        service = client.services.get_service(SERVICE)
        if not service:
            raise RuntimeError("No provisioning service.")
        endpoints = {}
        for char in service.characteristics:
            for descriptor in char.descriptors:
                if descriptor.uuid[4:8] == "2901":
                    label = await client.read_gatt_descriptor(descriptor.handle)
                    endpoints[label.rstrip(b"\0").decode("ascii")] = char
        if not {"prov-session", "jetkvm-saved"} <= endpoints.keys():
            raise RuntimeError("Missing BLE endpoints. Check the firmware and OS Bluetooth pairing.")

        async def exchange(endpoint, data):
            char = endpoints[endpoint]
            await client.write_gatt_char(char, data, response=True)
            return bytes(await client.read_gatt_char(char))

        code = getpass("Six-digit code shown on your Mini W: ")
        if not re.fullmatch("[0-9]{6}", code):
            raise ValueError("Expected the six digits on the device.")
        await configure(exchange, security, code, args.forget, args.remember, profile)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, help="Trusted .eap-config or .json file")
    parser.add_argument("--method", choices=METHODS, help="Select a method listed in the profile")
    parser.add_argument("--server", help="Select one exact server name listed in the profile")
    parser.add_argument("--name", help="JetKVM_XXXXXX")
    parser.add_argument("--pair", action="store_true", help="Request OS Bluetooth pairing if needed")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true", help="Check profile and dependencies offline")
    modes.add_argument("--forget", action="store_true", help="Remove the profile")
    modes.add_argument("--remember", action="store_true", help="Opt in to unencrypted flash storage")
    args = parser.parse_args()
    if args.forget and args.profile:
        parser.error("--forget takes no profile")
    if not args.profile and (args.method or args.server or not (args.check or args.forget)):
        parser.error("Specify --profile with a trusted .eap-config or .json file")
    try:
        asyncio.run(run(args))
    except (KeyboardInterrupt, EOFError):
        sys.exit("Cancelled.")
    except (RuntimeError, ValueError, FileNotFoundError) as exc:
        sys.exit(str(exc))
    except Exception as exc:
        sys.exit(f"{type(exc).__name__}: check Python dependencies, BLE access and the setup code.")
