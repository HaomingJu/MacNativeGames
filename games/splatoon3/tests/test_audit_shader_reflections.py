import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import audit_shader_reflections as audit

KEY = '0123456789abcdef'


class ReflectionAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.write('_b_build.json', [{'key': KEY, 'st': 'ok', 'err': ''}])
        self.write(KEY + '_b.json', {'dm_ctl': KEY, 'notes': []})

    def write(self, name, value):
        (self.root / name).write_text(json.dumps(value))

    def test_counts_all_fixed_categories_without_private_note_text(self):
        self.write(KEY + '_b.json', {'dm_ctl': KEY, 'notes': [
            'not in the answer table, queries use defaults',
            'texture handle SECRET (constant buffer 2, slot 3) has no type in the answer table, using 2D',
            'image handle SECRET slot 3 has no format in the answer table, using R8G8B8A8Unorm',
            'c1 read out of bounds +SECRET', 'translator: SECRET', 'other SECRET']})
        result = audit.audit(self.root)
        self.assertEqual(result['counts']['no_facts_shader_records'], 1)
        for name in ('texture_type_default_notes', 'image_format_default_notes',
                     'c1_out_of_bounds_notes', 'translator_notes', 'other_notes'):
            self.assertEqual(result['counts'][name], 1)
        self.assertEqual(result['status'], 'unverified')
        self.assertNotIn('SECRET', json.dumps(result))
        self.assertNotIn(KEY, json.dumps(result))

    def test_missing_extra_malformed_and_duplicate_inputs_fail_closed(self):
        cases = [
            lambda: (self.root / (KEY + '_b.json')).unlink(),
            lambda: self.write('1111111111111111_b.json', {'dm_ctl': '1111111111111111', 'notes': []}),
            lambda: self.write(KEY + '_b.json', {'dm_ctl': 'bad', 'notes': []}),
            lambda: self.write(KEY + '_b.json', {'dm_ctl': KEY, 'notes': ['not in the answer table, queries use defaults'] * 2}),
            lambda: self.write('_b_build.json', [{'key': KEY, 'st': 'ok', 'err': ''}] * 2),
            lambda: self.write('_b_build.json', [{'key': KEY, 'st': 'failed', 'err': 'PRIVATE'}]),
        ]
        for mutate in cases:
            with self.subTest(mutate=mutate):
                self.setUp()
                mutate()
                with self.assertRaises(ValueError):
                    audit.audit(self.root)

    def test_cli_error_does_not_disclose_path_or_file_contents(self):
        self.write('_b_build.json', [{'key': 'SECRET', 'st': 'bad'}])
        capture = io.StringIO()
        with contextlib.redirect_stderr(capture):
            code = audit.main([str(self.root)])
        self.assertEqual(code, 1)
        self.assertNotIn(str(self.root), capture.getvalue())
        self.assertNotIn('SECRET', capture.getvalue())


if __name__ == '__main__':
    unittest.main()
