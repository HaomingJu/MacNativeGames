import contextlib
import hashlib
import io
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import preflight
from tools.extract_exefs import partition_entries, program_nca, write_manifest
from tools.identity import select_program, verified_cnmt


def result(role):
    base = role == "base"
    return {"container": "nsp", "title_id": preflight.TITLE_ID,
            "package_kind": role,
            "metadata_title_ids": [preflight.TITLE_ID if base else preflight.PATCH_ID],
            "cnmt_version_raw": 0 if base else preflight.UPDATE_CNMT_VERSION,
            "cnmt_content_type": "application" if base else "patch"}


PROGRAM_DATA = b"synthetic program NCA bytes"
PROGRAM_ID = bytes.fromhex("00112233445566778899aabbccddeeff")


def synthetic_metadata(*, declared_count=1, program_count=1, truncate=False):
    """One hashed Meta PFS0 using test bytes; decryption is mocked by the tests."""
    name = b"update.cnmt\x00"
    cnmt = bytearray(32)
    struct.pack_into("<QI", cnmt, 0, int(preflight.PATCH_ID, 16), preflight.UPDATE_CNMT_VERSION)
    cnmt[12] = 0x81
    struct.pack_into("<HH", cnmt, 0x0e, 0, declared_count)
    for _ in range(program_count):
        entry = bytearray(0x38)
        entry[:32] = hashlib.sha256(PROGRAM_DATA).digest()
        entry[0x20:0x30] = PROGRAM_ID
        entry[0x30:0x36] = len(PROGRAM_DATA).to_bytes(6, "little")
        entry[0x36] = 1
        cnmt.extend(entry)
    if truncate:
        del cnmt[-1:]
    pfs = (struct.pack("<4sIII", b"PFS0", 1, len(name), 0) +
           struct.pack("<QQII", 0, len(cnmt), 0, 0) + name + cnmt)
    hashes = hashlib.sha256(pfs).digest()
    fs = bytearray(512)
    fs[2:5] = b"\x01\x02\x03"
    fs[8:40] = hashlib.sha256(hashes).digest()
    struct.pack_into("<IIQQQQ", fs, 0x28, 4096, 2, 0x200, len(hashes), 0x400, len(pfs))
    header = bytearray(0xc00)
    struct.pack_into("<II", header, 0x240, 6, 9)
    header[0x280:0x2a0] = hashlib.sha256(fs).digest()
    header[0x400:0x600] = fs
    image = bytearray(9 * 512)
    image[6 * 512 + 0x200:6 * 512 + 0x220] = hashes
    image[6 * 512 + 0x400:6 * 512 + 0x400 + len(pfs)] = pfs
    return header, image


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.base, self.update, self.keys = map(Path, ("base.nsp", "update.nsp", "prod.keys"))

    def check(self, base, update):
        with patch.object(preflight, "select_program", side_effect=[base, update]):
            return preflight.check_inputs(self.base, self.update, self.keys)

    def test_matching_metadata_succeeds(self):
        output = self.check(result("base"), result("update"))
        self.assertEqual(output["status"], "pass")
        self.assertIn("full content not verified", output["scope"])

    def test_wrong_titles_roles_and_versions_are_rejected(self):
        for role, field, wrong in (
            ("base", "title_id", "0100000000000000"),
            ("base", "package_kind", "update"),
            ("base", "metadata_title_ids", []),
            ("base", "cnmt_version_raw", 1),
            ("update", "title_id", "0100000000000000"),
            ("update", "metadata_title_ids", [preflight.TITLE_ID]),
            ("update", "cnmt_version_raw", None),
            ("update", "cnmt_version_raw", preflight.UPDATE_CNMT_VERSION + 1),
            ("update", "cnmt_content_type", "application"),
        ):
            with self.subTest(role=role, field=field, wrong=wrong):
                a, b = result("base"), result("update")
                (a if role == "base" else b)[field] = wrong
                with self.assertRaisesRegex(ValueError, f"{role}: unsupported or unverified {field}"):
                    self.check(a, b)

    def test_cli_failure_does_not_emit_success_json(self):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(preflight, "select_program", side_effect=ValueError("bad container")), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = preflight.main(["--base", "a", "--update", "b", "--keys", "c"])
        self.assertEqual(code, 1)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("bad container", err.getvalue())

    def test_real_reader_rejects_truncated_container(self):
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "invalid.nsp"
            fake.write_bytes(b"PFS0" + b"\x00" * 3)
            with self.assertRaises(ValueError):
                # The local helper validates container bounds; no real keys needed.
                with fake.open("rb") as stream:
                    partition_entries(stream, 0, fake.stat().st_size)

    def test_real_reader_rejects_escaping_filename(self):
        name = b"../bad\x00"
        header = struct.pack("<4sIII", b"PFS0", 1, len(name), 0)
        record = struct.pack("<QQII", 0, 0, 0, 0)
        raw = header + record + name
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            partition_entries(io.BytesIO(raw), 0, len(raw))

    def test_program_selector_rejects_wrong_title_and_wrong_role(self):
        header = bytearray(0xc00)
        base = {"content_type": 0, "title_id": preflight.TITLE_ID}
        meta = {"content_type": 1, "title_id": preflight.TITLE_ID}
        self.assertEqual(program_nca([(base, header), (meta, header)], title_id=preflight.TITLE_ID)[0], base)
        with self.assertRaisesRegex(ValueError, "Expected base game"):
            program_nca([({**base, "title_id": "0100000000000000"}, header)], title_id=preflight.TITLE_ID)
        patch_meta = {"content_type": 1, "title_id": preflight.PATCH_ID}
        with self.assertRaisesRegex(ValueError, "Expected a BKTR update"):
            program_nca([(base, header), (patch_meta, header)], update=True, title_id=preflight.TITLE_ID)
        header[0x404] = 4
        self.assertEqual(program_nca([(base, header), (patch_meta, header)], update=True, title_id=preflight.TITLE_ID)[0], base)

    def test_metadata_hashes_checked_and_corruption_rejected(self):
        header, image = synthetic_metadata()
        record = {"nca_offset": 0, "title_id": preflight.PATCH_ID}
        with patch("tools.identity.nca_ctr_key", return_value=bytes(16)), \
             patch("tools.identity.decrypt", side_effect=lambda _key, _mode, data: data):
            parsed = verified_cnmt(io.BytesIO(image), record, header, {}, {}, 0x81)
            self.assertEqual(parsed["cnmt_version_raw"], preflight.UPDATE_CNMT_VERSION)
            image[6 * 512 + 0x400 + 16] ^= 1
            with self.assertRaisesRegex(ValueError, "CNMT block hash mismatch"):
                verified_cnmt(io.BytesIO(image), record, header, {}, {}, 0x81)

    def test_cnmt_program_table_bounds_and_uniqueness(self):
        record = {"nca_offset": 0, "title_id": preflight.PATCH_ID}
        for params, message in (
            ({"declared_count": 1, "program_count": 0}, "content table out of bounds"),
            ({"declared_count": 1, "program_count": 1, "truncate": True}, "content table out of bounds"),
            ({"declared_count": 0, "program_count": 0}, "exactly one CNMT Program"),
            ({"declared_count": 2, "program_count": 2}, "exactly one CNMT Program"),
        ):
            with self.subTest(params=params):
                header, image = synthetic_metadata(**params)
                with patch("tools.identity.nca_ctr_key", return_value=bytes(16)), \
                     patch("tools.identity.decrypt", side_effect=lambda _key, _mode, data: data), \
                     self.assertRaisesRegex(ValueError, message):
                    verified_cnmt(io.BytesIO(image), record, header, {}, {}, 0x81)

    def test_selected_program_is_bound_to_verified_cnmt(self):
        header, meta_image = synthetic_metadata()
        meta_offset = len(PROGRAM_DATA)
        metadata = {"name": "meta.cnmt.nca", "nca_offset": meta_offset,
                    "size": len(meta_image), "content_type": 1, "title_id": preflight.PATCH_ID}
        program = {"name": PROGRAM_ID.hex() + ".nca", "nca_offset": 0,
                   "size": len(PROGRAM_DATA), "content_type": 0, "title_id": preflight.TITLE_ID}
        program_header = bytearray(0xc00)
        program_header[0x404] = 4
        with tempfile.TemporaryDirectory() as d:
            source = Path(d) / "synthetic.nsp"
            source.write_bytes(PROGRAM_DATA + meta_image)
            def check(record):
                records = [(record, program_header), (metadata, header)]
                with patch("tools.identity.load_keys", return_value={}), \
                     patch("tools.identity.container_entries", return_value=("nsp", [])), \
                     patch("tools.identity.common_tickets", return_value={}), \
                     patch("tools.identity.nca_inventory", return_value=records), \
                     patch("tools.identity.nca_ctr_key", return_value=bytes(16)), \
                     patch("tools.identity.decrypt", side_effect=lambda _key, _mode, data: data):
                    return select_program(source, Path(d) / "keys", preflight.TITLE_ID)
            self.assertEqual(check(program)["cnmt_version_raw"], preflight.UPDATE_CNMT_VERSION)
            with self.assertRaisesRegex(ValueError, "content ID does not match"):
                check({**program, "name": "f" * 32 + ".nca"})
            with self.assertRaisesRegex(ValueError, "size does not match"):
                check({**program, "size": len(PROGRAM_DATA) - 1})
            source.write_bytes(b"x" + PROGRAM_DATA[1:] + meta_image)
            with self.assertRaisesRegex(ValueError, "hash does not match"):
                check(program)

    def test_extraction_manifest_never_overwrites(self):
        with tempfile.TemporaryDirectory() as d:
            parent = Path(d)
            old = parent / "extraction-manifest.json"
            old.write_text("keep old manifest")
            output = parent / "fresh"
            output.mkdir()
            write_manifest(output, {"status": "ok"})
            self.assertEqual(old.read_text(), "keep old manifest")
            first = (output / "extraction-manifest.json").read_text()
            with self.assertRaises(FileExistsError):
                write_manifest(output, {"status": "replace"})
            self.assertEqual((output / "extraction-manifest.json").read_text(), first)


if __name__ == "__main__":
    unittest.main()
