import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_exefs


def module_bytes(seed):
    data = bytearray(0x60 + 1048600)
    data[:4] = b'NSO0'
    data[0x40:0x60] = bytes([seed]) * 32
    data[-1] = seed
    return bytes(data)


def pin(data):
    return {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
            'build_id': data[0x40:0x60].hex()}


class ExefsChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.pins = {'update_cnmt_version_raw': 2686976, 'base': {}, 'update': {}}
        for ri, role in enumerate(check_exefs.ROLES):
            folder = self.root / role
            folder.mkdir()
            for ni, name in enumerate(check_exefs.MODULES):
                data = module_bytes(ri * 3 + ni + 1)
                (folder / name).write_bytes(data)
                self.pins[role][name] = pin(data)
        self.manifest = self.root / 'manifest.json'
        self.write_manifest()

    def write_manifest(self):
        self.manifest.write_text(json.dumps(self.pins), encoding='utf-8')

    def verify(self):
        check_exefs.check_exefs(self.root / 'base', self.root / 'update',
                                check_exefs.load_manifest(self.manifest))

    def test_all_six_exact_modules_pass(self):
        self.verify()

    def test_missing_module_fails(self):
        (self.root / 'base/rtld').unlink()
        with self.assertRaises(FileNotFoundError):
            self.verify()

    def test_size_hash_and_build_id_mismatch_fail(self):
        path = self.root / 'update/main'
        original = path.read_bytes()
        for kind in ('size', 'hash', 'build_id', 'magic'):
            with self.subTest(kind=kind):
                data = bytearray(original)
                if kind == 'size':
                    data.append(1)
                elif kind == 'hash':
                    data[-1] ^= 1
                elif kind == 'build_id':
                    data[0x40] ^= 1
                else:
                    data[0] ^= 1
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    self.verify()
        path.write_bytes(original)
        self.verify()

    def test_role_mixing_is_rejected(self):
        path = self.root / 'update/sdk'
        path.write_bytes((self.root / 'base/sdk').read_bytes())
        with self.assertRaises(ValueError):
            self.verify()

    def test_incomplete_or_malformed_manifest_is_rejected(self):
        del self.pins['base']['main']
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, 'module list'):
            check_exefs.load_manifest(self.manifest)
        self.pins['base']['main'] = {'size': 96, 'sha256': 'x', 'build_id': 'y'}
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, 'entry'):
            check_exefs.load_manifest(self.manifest)

    def test_cli_does_not_report_success_when_module_missing(self):
        (self.root / 'update/main').unlink()
        output, error = io.StringIO(), io.StringIO()
        loader = check_exefs.load_manifest
        with patch.object(check_exefs, 'load_manifest', lambda: loader(self.manifest)), \
             contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
            code = check_exefs.main(['--base-exefs', str(self.root / 'base'),
                                     '--update-exefs', str(self.root / 'update')])
        self.assertEqual(code, 1)
        self.assertEqual(output.getvalue(), '')
        self.assertIn('ExeFS check failed:', error.getvalue())


if __name__ == '__main__':
    unittest.main()
