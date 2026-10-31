import hashlib
import os
from pathlib import Path
import subprocess
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_exefs
import rewrite_exefs


def mock_nso(seed):
    data = bytearray(160)
    data[:4] = b'NSO0'
    data[0x40:0x60] = bytes([seed]) * 32
    data[-1] = seed
    return bytes(data)


def real_rewriter_nso(seed):
    """Minimal synthetic executable with a tiny empty MOD0/EH-frame table."""
    text = bytearray(0x80)
    text[:4] = b'\xc0\x03\x5f\xd6'  # ret
    struct.pack_into('<I', text, 4, 0x20)
    text[0x20:0x24] = b'MOD0'
    struct.pack_into('<I', text, 0x30, 0x20)
    text[0x40:0x44] = bytes((1, 3, 3, 3))
    segments = (bytes(text), b'fake', b'data')
    header = bytearray(0x100)
    header[:4] = b'NSO0'
    struct.pack_into('<I', header, 0xc, 0x38)
    header[0x40:0x60] = bytes([seed]) * 32
    body = bytearray()
    for i, segment in enumerate(segments):
        struct.pack_into('<III', header, 0x10 + i * 0x10,
                         len(header) + len(body), i * 0x1000, len(segment))
        header[0xa0 + i * 0x20:0xc0 + i * 0x20] = hashlib.sha256(segment).digest()
        body.extend(segment)
    return bytes(header + body)


class RewriteWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.pins = {'base': {}, 'update': {}}
        for i, role in enumerate(check_exefs.ROLES):
            (self.root / role).mkdir()
            for j, name in enumerate(check_exefs.MODULES):
                data = mock_nso(1 + i * 3 + j)
                (self.root / role / name).write_bytes(data)
                self.pins[role][name] = {'size': len(data),
                                         'sha256': hashlib.sha256(data).hexdigest(),
                                         'build_id': data[0x40:0x60].hex()}
        self.calls = []

    def run_rewriter(self, args, **kwargs):
        self.calls.append((args, kwargs))
        result, name = Path(args[-2]), args[-1]
        for suffix in rewrite_exefs.REQUIRED_SUFFIXES:
            (result / f'{name}.{suffix}').write_text('synthetic\n')
        (result / 'build_src.sha256').write_text('synthetic\n')
        kwargs['stdout'].write(b'synthetic rewrite\n')
        return subprocess.CompletedProcess(args, 0)

    def run_workflow(self, runner=None, out=None):
        return rewrite_exefs.rewrite(self.root / 'base', self.root / 'update',
                                     out or self.root / 'out', self.pins,
                                     runner or self.run_rewriter)

    def test_success_checks_snapshots_and_only_publishes_complete_results(self):
        result = self.run_workflow()
        self.assertEqual(result, (self.root / 'out/result').resolve())
        self.assertEqual([c[0][-1] for c in self.calls], ['main', 'sdk'])
        for args, kwargs in self.calls:
            self.assertIn('/snapshot/update/', args[-3])
            self.assertEqual(kwargs['env']['DM_GAME'], '0100C2500FC20000')
        self.assertTrue((result / 'main.patched.bin').is_file())
        self.assertTrue((result / 'sdk.patched.bin').is_file())
        self.assertTrue((result / 'input.sha256').is_file())
        self.assertTrue((result / 'output.sha256').is_file())
        self.assertTrue((result / 'build_src.sha256').is_file())
        sources = (result / 'source-extra.sha256').read_text()
        for name in ('runtime/games/game.py', 'check_exefs.py',
                     'rewrite_exefs.py', 'assets/expected-exefs-v2686976.json'):
            self.assertIn('  ' + name + '\n', sources)
        self.assertFalse(any(p.name.startswith('.working-') for p in result.parent.iterdir()))

    def test_real_rewriter_process_on_synthetic_modules(self):
        for i, role in enumerate(check_exefs.ROLES):
            for j, name in enumerate(check_exefs.MODULES):
                data = real_rewriter_nso(1 + i * 3 + j)
                (self.root / role / name).write_bytes(data)
                self.pins[role][name] = {'size': len(data),
                                         'sha256': hashlib.sha256(data).hexdigest(),
                                         'build_id': data[0x40:0x60].hex()}
        result = self.run_workflow(runner=subprocess.run)
        for name in ('main', 'sdk'):
            self.assertTrue((result / (name + '.patched.bin')).is_file())
            self.assertIn('# BUILD_ID', (result / (name + '.fixups.tsv')).read_text())

    def test_existing_output_never_overwritten(self):
        output = self.root / 'exists'
        output.mkdir()
        marker = output / 'keep'
        marker.write_text('unchanged')
        with self.assertRaises(FileExistsError):
            self.run_workflow(out=output)
        self.assertEqual(marker.read_text(), 'unchanged')
        self.assertEqual(self.calls, [])

    def test_atomic_publish_does_not_replace_empty_directory(self):
        source = self.root / 'source'
        target = self.root / 'target'
        source.mkdir()
        target.mkdir()
        with self.assertRaises(FileExistsError):
            rewrite_exefs.rename_exclusive(source, target)
        self.assertTrue(source.is_dir())
        self.assertTrue(target.is_dir())

    def test_unexpected_result_is_never_overwritten(self):
        output = self.root / 'out'
        def runner(args, **kwargs):
            result = self.run_rewriter(args, **kwargs)
            if args[-1] == 'sdk':
                (output / 'result').mkdir()
                (output / 'result/keep').write_text('untouched')
            return result
        with self.assertRaisesRegex(ValueError, 'unexpectedly exists'):
            self.run_workflow(runner=runner, out=output)
        self.assertEqual((output / 'result/keep').read_text(), 'untouched')

    def test_bad_input_never_runs_rewriter_and_removes_private_work(self):
        (self.root / 'base/sdk').write_bytes(mock_nso(77))
        with self.assertRaises(ValueError):
            self.run_workflow()
        self.assertEqual(self.calls, [])
        self.assertFalse((self.root / 'out').exists())

    def test_wrong_size_is_rejected_before_copy(self):
        (self.root / 'base/main').write_bytes(mock_nso(1) + b'extra')
        with self.assertRaisesRegex(ValueError, 'size does not match'):
            self.run_workflow()
        self.assertFalse((self.root / 'out').exists())
        self.assertEqual(self.calls, [])

    def test_child_failure_and_unresolved_red_never_publish_partial_results(self):
        for mode in ('failed', 'red', 'missing'):
            with self.subTest(mode=mode):
                output = self.root / ('out-' + mode)
                def runner(args, **kwargs):
                    result = self.run_rewriter(args, **kwargs)
                    if args[-1] == 'sdk':
                        if mode == 'failed': result.returncode = 1
                        elif mode == 'red': kwargs['stdout'].write(b'[RED] unresolved\n')
                        else: (Path(args[-2]) / 'sdk.gates.tsv').unlink()
                    return result
                with self.assertRaises(ValueError):
                    self.run_workflow(runner=runner, out=output)
                self.assertFalse(output.exists())

    def test_snapshot_change_during_rewrite_is_detected(self):
        def runner(args, **kwargs):
            result = self.run_rewriter(args, **kwargs)
            if args[-1] == 'main':
                path = Path(args[-3])
                path.chmod(0o600)
                path.write_bytes(mock_nso(77))
            return result
        with self.assertRaisesRegex(ValueError, 'mismatch'):
            self.run_workflow(runner=runner)
        self.assertFalse((self.root / 'out').exists())

    def test_rule_change_during_rewrite_is_detected(self):
        with patch.object(rewrite_exefs, 'source_fingerprints',
                          side_effect=[{'tool.py': 'before'}, {'tool.py': 'after'}]):
            with self.assertRaisesRegex(ValueError, 'sources or profile changed'):
                self.run_workflow()
        self.assertFalse((self.root / 'out').exists())

    def test_game_py_change_during_rewrite_is_detected(self):
        real_sha256 = rewrite_exefs.sha256
        game_reads = 0
        def changing_hash(path):
            nonlocal game_reads
            result = real_sha256(path)
            if path == rewrite_exefs.HERE / 'runtime/games/game.py':
                game_reads += 1
                if game_reads == 2:
                    return '0' * 64
            return result
        with patch.object(rewrite_exefs, 'sha256', side_effect=changing_hash):
            with self.assertRaisesRegex(ValueError, 'sources or profile changed'):
                self.run_workflow()
        self.assertEqual(game_reads, 2)
        self.assertFalse((self.root / 'out').exists())

    def test_original_changes_do_not_change_snapshot(self):
        def runner(args, **kwargs):
            if args[-1] == 'main':
                (self.root / 'update/main').write_bytes(mock_nso(77))
                self.assertEqual(Path(args[-3]).read_bytes(), mock_nso(4))
            return self.run_rewriter(args, **kwargs)
        self.assertTrue(self.run_workflow(runner=runner).is_dir())

    def test_rejects_output_in_git_worktree(self):
        repo = self.root / 'other-worktree'
        repo.mkdir()
        (repo / '.git').write_text('gitdir: /tmp/synthetic\n')
        with self.assertRaisesRegex(ValueError, 'outside Git worktrees'):
            self.run_workflow(out=repo / 'out')
        self.assertFalse((repo / 'out').exists())

    def test_external_profile_and_python_overrides_are_not_inherited(self):
        with patch.dict(os.environ, {'DM_GAMES_DIR': '/outside', 'DM_PATCH_FRONT': '1',
                                     'PYTHONPATH': '/outside', 'PYTHONOPTIMIZE': '1'}):
            self.run_workflow()
        for _, kwargs in self.calls:
            env = kwargs['env']
            self.assertNotIn('DM_GAMES_DIR', env)
            self.assertNotIn('DM_PATCH_FRONT', env)
            self.assertNotIn('PYTHONPATH', env)
            self.assertNotIn('PYTHONOPTIMIZE', env)


if __name__ == '__main__':
    unittest.main()
