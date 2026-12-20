"""Offline tests for the Mini W catalog and its independent read-only partition."""

from contextlib import redirect_stdout
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from build_catalog import CAT, KEY, CertificateStore, build, tree, variants
from fetch_catalog import entries
from pack_catalog import pack
from catalog_update import sign, verify
from refresh_catalog import due, merge
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

HERE = Path(__file__).resolve().parent
FIXTURE = (HERE / "profiles/leeds.eap-config").read_bytes()


class CatalogTests(unittest.TestCase):
    def test_daily(self):
        from datetime import timedelta
        now = datetime(2026, 12, 20, tzinfo=timezone.utc)
        item = dict(id="cat_profile_10", type="eap-config", eapconfig_endpoint=CAT + "10")
        directory = dict(seq=10, providers=[dict(id="cat_idp_2", country="UK", profiles=[item])])
        empty = dict(seq=9, revision=1, profiles=[], certs=[], schools=[], unavailable=[])
        self.assertEqual(due(empty, directory, now, set()), [10])
        first = merge(empty, directory, {10: FIXTURE}, now)
        self.assertIsNone(merge(first, directory, {}, now))
        self.assertIsNone(merge(first, directory, {10: b"broken"}, now))
        self.assertEqual(due(first, directory, now, {10}, rotate=False), [10])
        self.assertTrue(any(due(first, directory, now + timedelta(days=i), set()) for i in range(14)))
        changed = FIXTURE.replace(b"radius.leeds.ac.uk", b"new.example.edu")
        second = merge(first, directory, {10: changed}, now)
        self.assertEqual(second["revision"], 2)
        self.assertEqual(second["profiles"][0][5], ["new.example.edu"])
        key = ec.generate_private_key(ec.SECP256R1())
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
        point = key.public_key().public_bytes(serialization.Encoding.X962,
                                               serialization.PublicFormat.UncompressedPoint)
        blob = sign(first, second, pem)
        self.assertEqual(verify(first, blob, point), second)
        for i in (0, 9, 79, 80, 143, 144, len(blob) - 1):
            damaged = bytearray(blob)
            damaged[i] ^= 1
            with self.assertRaises((ValueError, InvalidSignature)):
                verify(first, bytes(damaged), point)
        with self.assertRaises(ValueError):
            verify(empty, blob, point)
        with self.assertRaises(ValueError):
            verify(first, blob[:-1], point)

    def options(self, raw=FIXTURE, year=2026):
        store = CertificateStore(datetime(year, 12, 20, tzinfo=timezone.utc))
        notes = set()
        return list(variants(tree(raw), store, notes, [])), notes

    def test_issuer_and_validity(self):
        rows, _ = self.options()
        self.assertEqual(rows[0][:3], ["leeds.ac.uk", 1, ["radius.leeds.ac.uk"]])
        self.assertFalse(rows[0][5])
        self.assertEqual(len(rows[0][3]), 2)
        self.assertEqual(self.options(year=2100)[0], [])
        self.assertFalse(self.options(FIXTURE.replace(b"<CA ", b"<NotCA ").replace(b"</CA>", b"</NotCA>"))[0])
        self.assertFalse(self.options(FIXTURE.replace(b"<SSID>eduroam", b"<SSID>other"))[0])
        with self.assertRaises(ValueError):
            tree(b"<!DOCTYPE fake>" + FIXTURE)

    def test_ambiguity(self):
        paginated = FIXTURE.replace(b"</ProviderInfo>", b"<TermsOfUse><![CDATA[a\fb]]></TermsOfUse></ProviderInfo>")
        self.assertEqual(self.options(paginated), self.options())
        raw = FIXTURE.replace(b'ID="leeds.ac.uk"', b'ID="other.example"')
        self.assertTrue(self.options(raw)[0][0][5])
        raw = raw.replace(b"other.example", b"undefined").replace(
            b"<InnerIdentitySuffix>leeds.ac.uk</InnerIdentitySuffix>", b"")
        row = self.options(raw)[0][0]
        self.assertTrue(row[5])
        self.assertEqual(row[0], "")
        raw = FIXTURE.replace(b"radius.leeds.ac.uk", b"*.leeds.ac.uk")
        self.assertIn("exact-host-required", self.options(raw)[1])
        self.assertFalse(self.options(raw.replace(b"*.leeds.ac.uk", b"radius"))[0])

    def test_method_and_login(self):
        raw = FIXTURE.replace(b"<Type>25</Type>", b"<Type>21</Type>")
        self.assertEqual(self.options(raw)[0][0][1], 4)
        rows, notes = self.options(raw.replace(b"<Type>21</Type>", b"<Type>13</Type>"))
        self.assertFalse(rows)
        self.assertIn("client-cert", notes)

    def test_all_entries_and_flash_data(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            profiles = [dict(id=f"cat_profile_{i}", type="eap-config",
                             eapconfig_endpoint=CAT + str(i)) for i in (10, 11)]
            profiles += [dict(id="cat_profile_12", type="letswifi"), dict(id="cat_profile_13", type="webview")]
            school = dict(id="cat_idp_1", country="UK", profiles=profiles)
            index = path / "discovery-v3.json"
            index.write_text(json.dumps({KEY: dict(seq=1, providers=[school])}))
            self.assertEqual(list(entries(path)), [10, 11])
            out = path / "catalog.json"
            with self.assertRaises(FileNotFoundError):
                build(path, out, path)
            (path / "10.xml").write_bytes(FIXTURE)
            with redirect_stdout(io.StringIO()):
                partial = build(path, out, path, [11])
            self.assertEqual(len(partial["profiles"]), 1)
            self.assertIn("missing", partial["schools"][0][3])
            self.assertEqual(len(json.loads(gzip.decompress((path / "public-settings.json.gz").read_bytes()))["public"]), 1)
            for pid in (10, 11):
                (path / f"{pid}.xml").write_bytes(FIXTURE)
            with redirect_stdout(io.StringIO()):
                data = build(path, out, path)
            self.assertEqual(len(data["profiles"]), 2)
            self.assertEqual(len(data["certs"]), 2)
            self.assertEqual(data["schools"][0][3], ["letswifi", "webview"])
            with (path / "coverage.csv").open(encoding="utf-8-sig") as f:
                self.assertEqual(len(list(csv.DictReader(f))), 4)
            with self.assertRaises(ValueError):
                pack(out, path, 1)
            pack(out, path, 0x300000)
            image = (path / "eduroam.bin").read_bytes()
            digest = ", ".join(f"0x{x:02x}" for x in hashlib.sha256(image).digest())
            self.assertIn(digest, (path / "eduroam_catalog.h").read_text())
            self.assertEqual(json.loads(gzip.decompress(image)), data)
            index.write_text(index.read_text().replace("cat.eduroam.org", "outside.example"))
            with self.assertRaises(ValueError):
                list(entries(path))

    def test_partition(self):
        def partitions(name):
            with (HERE.parents[1] / name).open() as file:
                return {row[0]: [cell.strip() for cell in row] for row in csv.reader(file)
                        if row and not row[0].startswith("#")}

        old = partitions("partitions.csv")
        new = partitions("partitions.eduroam.csv")
        for label in set(old) - {"storage"}:
            self.assertEqual(old[label], new[label])
        start = int(new["eduroam"][3], 0)
        self.assertEqual(new["eduroam"][1:3], ["data", "0x40"])
        self.assertEqual(new["eduroam"][5], "readonly")
        self.assertEqual(old["storage"][3], new["storage"][3])
        self.assertEqual(start, int(new["storage"][3], 0) + int(new["storage"][4], 0))
        end = start + int(new["eduroam"][4], 0)
        for name in ("edu_a", "edu_b"):
            self.assertEqual(new[name][1:3], ["data", "0x41"])
            self.assertEqual(int(new[name][3], 0), end)
            self.assertEqual(int(new[name][4], 0), 0x98000)
            self.assertFalse(new[name][5])
            end += int(new[name][4], 0)
        self.assertEqual(end, 0x1000000)


if __name__ == "__main__":
    unittest.main()
