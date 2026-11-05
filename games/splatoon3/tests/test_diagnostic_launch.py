"""Manual test supervisor checks with synthetic data and no game assets."""
import importlib.util
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location('diagnostic_launch', ROOT / 'diagnostic_launch.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class DiagnosticTests(unittest.TestCase):
    def test_unrecognised_state_and_symlink_are_rejected(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / 'occupied').mkdir()
            with self.assertRaises(ValueError):
                mod.prepare_state(root / 'occupied')
            (root / 'link').symlink_to(root / 'occupied', target_is_directory=True)
            with self.assertRaises(ValueError):
                mod.prepare_state(root / 'link')

    def test_mac_focus_override_is_explicit_and_validated(self):
        from unittest.mock import patch
        cfg = {'romfs': '/a', 'shader_map': '/b', 'metal': '/c'}
        with patch.dict(os.environ, {'DM_MAC_FOCUS_LOSS': 'notify'}):
            self.assertNotIn('DM_MAC_FOCUS_LOSS', mod.child_env(cfg, Path('/private')))
            for policy in ('keep', 'notify'):
                self.assertEqual(mod.child_env(cfg, Path('/private'), mac_focus_loss=policy)['DM_MAC_FOCUS_LOSS'], policy)
        with self.assertRaisesRegex(ValueError, 'mac focus loss policy'):
            mod.child_env(cfg, Path('/private'), mac_focus_loss='invalid')

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS sandbox test')
    def test_mac_focus_cli_reaches_host_and_summary(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            host, modules, romfs, shmap, metal = (root / x for x in ('fakehost', 'modules', 'rom', 'map', 'metal'))
            modules.mkdir(); metal.mkdir(); romfs.touch(); shmap.touch()
            for f in ('main.patched.bin', 'sdk.patched.bin'): (modules / f).touch()
            host.write_text('#!/bin/sh\n[ "$DM_MAC_FOCUS_LOSS" = keep ] || exit 3\nexit 0\n')
            host.chmod(0o700)
            cfg = {'state': str(root / 'state'), 'host': str(host), 'modules': str(modules),
                   'romfs': str(romfs), 'shader_map': str(shmap), 'metal': str(metal)}
            config = root / 'config.json'; config.write_text(json.dumps(cfg))
            proc = subprocess.run([sys.executable, str(ROOT / 'diagnostic_launch.py'), '--config', str(config),
                                   '--mac-focus-loss', 'keep'], capture_output=True, text=True, timeout=20)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            reports = list((root / 'state' / 'reports').iterdir())
            self.assertEqual(len(reports), 1)
            result = json.loads((reports[0] / 'summary.json').read_text())
            self.assertEqual(result['mac_focus_loss_requested'], 'keep')
            self.assertEqual(result['exit_code'], 0)

    def test_summary_copies_no_raw_text(self):
        with tempfile.TemporaryDirectory() as name:
            log = Path(name) / 'host.log'
            log.write_text('[dm] save commit #1: SECRET\n[RED] SECRET\n[dm] CRASH sig=11 SECRET\n')
            result = mod.summary(log, 139, False)
            self.assertEqual(result['counts'], {'save_commits': 1, 'red_diagnostics': 1,
                                               'host_crash_markers': 1})
            self.assertNotIn('SECRET', json.dumps(result))

    def test_summary_identifies_command_memory_limit_without_copying_log(self):
        with tempfile.TemporaryDirectory() as name:
            log = Path(name) / 'host.log'
            log.write_text("NVN command memory: the game's pool is empty and host-lent segments reached 1024 MB SECRET\n")
            result = mod.summary(log, 134, False)
            self.assertTrue(result['command_memory_limit_reported'])
            self.assertNotIn('SECRET', json.dumps(result))

    def test_summary_extracts_last_aggregate_sample_and_save_failure(self):
        with tempfile.TemporaryDirectory() as name:
            log = Path(name) / 'host.log'
            log.write_text(
                '[nvn] host segment diagnostics: frame 1, lends this frame 1, peak lends/frame 1; '
                'busy known 1 (4 KB), busy unknown 0 (0 KB), free 0 (0 KB), reclaimed 0\n'
                '[nvn] host segment origin categories: outside recording 1, first-record 0, established recording 0\n'
                '[nvn] host segment diagnostics: frame 22, lends this frame 4, peak lends/frame 9; '
                'busy known 3 (768 KB), busy unknown 2 (512 KB), free 1 (256 KB), reclaimed 8\n'
                '[nvn] host segment origin categories: outside recording 2, first-record 1, established recording 2\n'
                '[RED] save commit refused: SECRET\n')
            result = mod.summary(log, 134, False)
            self.assertEqual(result['host_segment_samples'], 2)
            self.assertEqual(result['last_host_segment_sample']['frame'], 22)
            self.assertEqual(result['last_host_segment_sample']['busy_unknown_kib'], 512)
            self.assertEqual(result['last_host_segment_sample']['reclaimed_segments'], 8)
            self.assertEqual(result['last_host_segment_origin_categories']['first_record'], 1)
            self.assertEqual(result['save_failure_diagnostics'], 1)
            self.assertNotIn('SECRET', json.dumps(result))

    def test_missing_and_incomplete_samples_are_not_inferred(self):
        with tempfile.TemporaryDirectory() as name:
            log = Path(name) / 'host.log'
            log.write_text('[nvn] host segment origin categories: outside recording 1, first-record 0, established recording 0\n')
            result = mod.summary(log, 0, False)
            self.assertEqual(result['host_segment_samples'], 0)
            self.assertIsNone(result['last_host_segment_sample'])
            self.assertIsNone(result['last_host_segment_origin_categories'])

    def test_environment_allowlist_excludes_inherited_overrides(self):
        env = mod.child_env({'romfs': '/a', 'shader_map': '/b', 'metal': '/c'}, Path('/private/test'))
        self.assertEqual(env['DM_SAVE'], '/private/test/save')
        self.assertEqual(env['DM_LANG'], 'zh-Hans')
        self.assertNotIn('DM_NVN_HOSTSEG_DIAG', env)
        self.assertNotIn('DM_NVN_CMDSTAT', env)
        self.assertNotIn('DM_NVN_UNWRITTEN_DC', env)
        diagnostic = mod.child_env({'romfs': '/a', 'shader_map': '/b', 'metal': '/c'},
                                   Path('/private/test'), hostseg_diag=True, cmdstat=True)
        self.assertEqual(diagnostic['DM_NVN_HOSTSEG_DIAG'], '1')
        self.assertEqual(diagnostic['DM_NVN_CMDSTAT'], '1')
        self.assertEqual(diagnostic['DM_SAVE'], env['DM_SAVE'])
        conservative = mod.child_env({'romfs': '/a', 'shader_map': '/b', 'metal': '/c'},
                                     Path('/private/test'), conservative_attachments=True)
        self.assertEqual(conservative['DM_NVN_UNWRITTEN_DC'], '0')
        self.assertEqual(conservative['DM_SAVE'], env['DM_SAVE'])
        for name in ('DM_SAVE_SYNC', 'DM_KEYS', 'DM_CTL', 'PYTHONPATH', 'DYLD_INSERT_LIBRARIES'):
            self.assertNotIn(name, env)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS sandbox test')
    def test_network_sandbox_denies_a_reachable_listener(self):
        # A real local listener distinguishes sandbox denial from a closed
        # port or a machine that simply has no network route.
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0)); listener.listen(2)
            port = listener.getsockname()[1]
            with socket.create_connection(('127.0.0.1', port), timeout=3):
                accepted, _ = listener.accept()
                accepted.close()
            program = ('import errno,socket,sys\n'
                       's=socket.socket(); s.settimeout(2)\n'
                       'try: s.connect(("127.0.0.1",int(sys.argv[1])))\n'
                       'except PermissionError: sys.exit(0)\n'
                       'except OSError as e: sys.exit(0 if e.errno in (errno.EPERM,errno.EACCES) else 3)\n'
                       'sys.exit(4)\n')
            proc = subprocess.run(['/usr/bin/sandbox-exec', '-p',
                                   '(version 1) (allow default) (deny network*)',
                                   sys.executable, '-c', program, str(port)],
                                  capture_output=True, text=True, timeout=10)
            self.assertEqual(proc.returncode, 0, proc.stderr)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS sandbox test')
    def test_full_synthetic_launch_and_failure_log(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            host, modules, romfs, shmap, metal = (root / x for x in ('fakehost', 'modules', 'rom', 'map', 'metal'))
            modules.mkdir(); metal.mkdir(); romfs.touch(); shmap.touch()
            for f in ('main.patched.bin', 'sdk.patched.bin'): (modules / f).touch()
            host.write_text('#!/bin/sh\n[ "$DM_LANG" = zh-Hans ] || exit 2\n'
                            'echo "[dm] save commit #1: secret-private-data"\n'
                            'echo "[dm] CRASH sig=11 private-stack"\nexit 139\n')
            host.chmod(0o700)
            cfg = {'state': str(root / 'state'), 'host': str(host), 'modules': str(modules),
                   'romfs': str(romfs), 'shader_map': str(shmap), 'metal': str(metal)}
            self.assertEqual(mod.run(cfg), 139)
            reports = list((root / 'state' / 'reports').iterdir())
            self.assertEqual(len(reports), 1)
            result = json.loads((reports[0] / 'summary.json').read_text())
            self.assertEqual(result['exit_code'], 139)
            self.assertEqual(result['counts']['host_crash_markers'], 1)
            self.assertIn('started_at_utc', result)
            self.assertGreaterEqual(result['duration_seconds'], 0)
            self.assertFalse(result['host_segment_diagnostics_requested'])
            self.assertFalse(result['command_statistics_requested'])
            self.assertFalse(result['conservative_attachments_requested'])
            self.assertNotIn('secret-private-data', json.dumps(result))
            self.assertIn('private-stack', (reports[0] / 'host.log').read_text())
            self.assertIn('private-stack', (reports[0] / 'host-crash.log').read_text())

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS sandbox test')
    def test_conservative_attachments_cli_reaches_host_and_summary(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            host, modules, romfs, shmap, metal = (root / x for x in ('fakehost', 'modules', 'rom', 'map', 'metal'))
            modules.mkdir(); metal.mkdir(); romfs.touch(); shmap.touch()
            for f in ('main.patched.bin', 'sdk.patched.bin'): (modules / f).touch()
            host.write_text('#!/bin/sh\n[ "$DM_NVN_UNWRITTEN_DC" = 0 ] || exit 3\nexit 0\n')
            host.chmod(0o700)
            cfg = {'state': str(root / 'state'), 'host': str(host), 'modules': str(modules),
                   'romfs': str(romfs), 'shader_map': str(shmap), 'metal': str(metal)}
            config = root / 'config.json'; config.write_text(json.dumps(cfg))
            proc = subprocess.run([sys.executable, str(ROOT / 'diagnostic_launch.py'), '--config', str(config),
                                   '--conservative-attachments'], capture_output=True, text=True, timeout=20)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            reports = list((root / 'state' / 'reports').iterdir())
            self.assertEqual(len(reports), 1)
            result = json.loads((reports[0] / 'summary.json').read_text())
            self.assertTrue(result['conservative_attachments_requested'])
            self.assertEqual(result['exit_code'], 0)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS sandbox test')
    def test_interrupt_requests_host_termination_and_writes_report(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            host, modules, romfs, shmap, metal = (root / x for x in ('fakehost', 'modules', 'rom', 'map', 'metal'))
            modules.mkdir(); metal.mkdir(); romfs.touch(); shmap.touch()
            for f in ('main.patched.bin', 'sdk.patched.bin'): (modules / f).touch()
            host.write_text('#!/bin/sh\ntrap "echo handled-term; exit 0" TERM\n'
                            'echo READY\nwhile :; do sleep 1; done\n')
            host.chmod(0o700)
            cfg = {'state': str(root / 'state'), 'host': str(host), 'modules': str(modules),
                   'romfs': str(romfs), 'shader_map': str(shmap), 'metal': str(metal)}
            path = root / 'config.json'; path.write_text(json.dumps(cfg))
            proc = subprocess.Popen([sys.executable, str(ROOT / 'diagnostic_launch.py'), '--config', str(path)],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            try:
                deadline = time.monotonic() + 15
                log = None
                while time.monotonic() < deadline:
                    matches = list((root / 'state' / 'reports').glob('*/host.log')) if (root / 'state' / 'reports').exists() else []
                    if matches and 'READY' in matches[0].read_text():
                        log = matches[0]; break
                    if proc.poll() is not None: self.fail('launcher exited before synthetic host was ready')
                    time.sleep(.05)
                self.assertIsNotNone(log, 'synthetic host did not start')
                proc.send_signal(signal.SIGINT)
                self.assertEqual(proc.wait(timeout=10), 0)
                result = json.loads((log.parent / 'summary.json').read_text())
                self.assertTrue(result['requested_termination'])
                self.assertIn('handled-term', log.read_text())
            finally:
                if proc.poll() is None:
                    proc.kill(); proc.wait()
                proc.stderr.close()


if __name__ == '__main__':
    unittest.main()
