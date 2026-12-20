import json
import unittest
from unittest.mock import patch

from pathlib import Path
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

import setup_eduroam as client
from profile_config import read_profile

PROFILES = Path(__file__).resolve().parent / "profiles"
CAT = PROFILES / "leeds.eap-config"
PROFILE = read_profile(CAT)


class Session:
    def __init__(self, code, verbose):
        self.step = 0

    def security_session(self, reply):
        self.step += 1
        return "handshake" if self.step < 3 else None

    def encrypt_data(self, data):
        return b"mock:" + data

    def decrypt_data(self, data):
        return data.removeprefix(b"mock:")


class TestSetup(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.info = {"eduroam_v2": True, "saved": [], "max": 8}
        self.sent = []

    async def exchange(self, endpoint, data):
        if endpoint == "prov-session":
            return b"handshake"
        self.assertEqual(endpoint, "jetkvm-saved")
        self.assertTrue(data.startswith(b"mock:"))
        raw = data[5:]
        self.sent.append(raw)
        if raw == b'{"op":"list"}':
            return b"mock:" + json.dumps(self.info).encode()
        if raw.startswith(b"EDU2"):
            tag, offset, total = client.FRAME.unpack_from(raw)
            end = offset + len(raw) - client.FRAME.size
            return b"mock:" + json.dumps({"received": end, "complete": end == total}).encode()
        return b'mock:{"ok":true}'

    async def test_account_only_after_device_check(self):
        for info in ({}, {"eduroam_v2": True, "saved": ["existing"], "max": 1}):
            self.info = info
            with patch("setup_eduroam.getpass") as ask, self.assertRaises(RuntimeError):
                await client.configure(self.exchange, Session, "000000", False, False, PROFILE)
            ask.assert_not_called()

    async def test_payload_and_storage_consent(self):
        for remember in (False, True):
            with patch("builtins.input", side_effect=["user@leeds.ac.uk", "SAVE"]), \
                    patch("setup_eduroam.getpass", return_value="example"):
                await client.configure(self.exchange, Session, "000000", False, remember, PROFILE)
            frames = self.sent[self.sent.index(b'{"op":"list"}')+1:]
            data = bytearray()
            for frame in frames:
                self.assertLessEqual(len(frame), 200)
                tag, offset, total = client.FRAME.unpack_from(frame)
                self.assertEqual((tag, offset), (b"EDU2", len(data)))
                data.extend(frame[8:])
            self.assertEqual(len(data), total)
            self.assertEqual(data[10:12], bytes((remember, 1)))
            self.assertEqual(data[12:30], b"radius.leeds.ac.uk")
            self.assertEqual(data[268:285], b"user@leeds.ac.uk\0")
            self.assertEqual(data[396:413], b"user@leeds.ac.uk\0")
            self.assertEqual(data[524:532], b"example\0")
            self.assertEqual(data[653:], PROFILE.ca + b"\0")
            self.sent.clear()
        count = len(self.sent)
        with patch("builtins.input", side_effect=["user@leeds.ac.uk", "no"]), \
                patch("setup_eduroam.getpass") as ask, self.assertRaises(RuntimeError):
            await client.configure(self.exchange, Session, "000000", False, True, PROFILE)
        ask.assert_not_called()
        self.assertEqual(len(self.sent), count + 1)

    async def test_forget(self):
        self.info["saved"] = ["eduroam", "other"]
        await client.configure(self.exchange, Session, "000000", True, False, None)
        self.assertEqual(json.loads(self.sent[-1]), {"op": "forget", "ssid": "eduroam"})

    def test_bad_input(self):
        for name in ("@leeds.ac.uk", "x@leeds.ac.uk.org", "x@y@leeds.ac.uk", "a b@leeds.ac.uk"):
            with self.assertRaises(ValueError):
                client.packet(PROFILE, name, "example", False)
        for pw in ("", "a\0b", "a" * 129):
            with self.assertRaises(ValueError):
                client.packet(PROFILE, "user@leeds.ac.uk", pw, False)


    async def test_bad_ack_stops_upload(self):
        async def reject(data):
            self.sent.append(data)
            return {"received": 0, "complete": True}
        with self.assertRaises(RuntimeError):
            await client.upload(reject, b"x" * 800)
        self.assertEqual(len(self.sent), 1)

    def test_same_profile_from_json(self):
        self.assertEqual(read_profile(PROFILES / "leeds.json"), PROFILE)

    def test_switch_institution_and_method(self):
        root = ET.parse(CAT)
        auth = root.find(".//AuthenticationMethod")
        auth.find("EAPMethod/Type").text = "21"
        auth.find(".//ServerID").text = "auth.campus.example"
        credentials = auth.find("ClientSideCredential")
        credentials.find("InnerIdentitySuffix").text = "campus.example"
        ET.SubElement(credentials, "OuterIdentity").text = "anon@campus.example"
        inner = auth.find("InnerAuthenticationMethod/EAPMethod")
        inner.tag = "NonEAPAuthMethod"
        with TemporaryDirectory() as d:
            file = Path(d) / "other.eap-config"
            for code, method in (("1", 2), ("3", 3)):
                inner.find("Type").text = code
                root.write(file, encoding="utf-8")
                profile = read_profile(file)
                data = client.packet(profile, "test@campus.example", "sample", False)
                self.assertEqual(data[11], method)
                self.assertEqual(data[12:31], b"auth.campus.example")
                self.assertEqual(data[268:287], b"anon@campus.example")
                self.assertNotIn(b"leeds.ac.uk", data)
                with self.assertRaises(ValueError):
                    profile.identities("user@leeds.ac.uk")
            inner.find("Type").text = "2"
            root.write(file, encoding="utf-8")
            with self.assertRaises(ValueError):
                read_profile(file)

    def test_server_and_ca_required(self):
        with TemporaryDirectory() as d:
            file = Path(d) / "test.eap-config"
            tree = ET.parse(CAT)
            trust = tree.find(".//ServerSideCredential")
            ET.SubElement(trust, "ServerID").text = "radius2.example"
            tree.write(file)
            with self.assertRaises(ValueError):
                read_profile(file)
            with self.assertRaises(ValueError):
                read_profile(file, server="other.example")
            self.assertEqual(read_profile(file, server="radius2.example").server, "radius2.example")
            for node in trust.findall("CA"):
                trust.remove(node)
            tree.write(file)
            with self.assertRaises(ValueError):
                read_profile(file, server="radius2.example")
            file.write_text("<!DOCTYPE test><x/>")
            with self.assertRaises(ValueError):
                read_profile(file)

    def test_json_rejects_insecure_options(self):
        with TemporaryDirectory() as d:
            file = Path(d) / "other.json"
            data = json.loads((PROFILES / "leeds.json").read_text())
            (file.parent / data["ca_file"]).write_bytes(PROFILE.ca)
            for override in ({"server": "*.example"}, {"server": ""}, {"password": "example"},
                             {"method": "TLS"}, {"ca_file": "../x.pem"}, {"verify": False}):
                file.write_text(json.dumps(dict(data, **override)))
                with self.assertRaises(ValueError):
                    read_profile(file)


if __name__ == "__main__":
    unittest.main()
