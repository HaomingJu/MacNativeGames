"""End-to-end replay supervision using synthetic files and a fake host."""

import json
import fcntl
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import diagnostic_launch as launcher
import replay_support


@unittest.skipUnless(sys.platform == 'darwin', 'macOS sandbox test')
class RecordReplayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.host = root / 'fakehost'
        modules, metal = root / 'modules', root / 'metal'
        modules.mkdir(); metal.mkdir()
        for name in ('main.patched.bin', 'sdk.patched.bin'):
            (modules / name).write_bytes(b'synthetic module')
        for name in ('rom', 'map'):
            (root / name).write_bytes(b'synthetic input')
        self.cfg = {'state': str(root / 'state'), 'host': str(self.host),
                    'modules': str(modules), 'romfs': str(root / 'rom'),
                    'shader_map': str(root / 'map'), 'metal': str(metal)}
        self.state = launcher.prepare_state(self.cfg['state'])
        (self.state / 'save' / 'progress').write_text('before')

    def host_script(self, script):
        self.host.write_text('#!/bin/sh\n' + script)
        self.host.chmod(0o700)

    def test_record_then_replay_twice_keeps_real_save_and_baseline(self):
        self.host_script('''
if [ -n "$DM_REC" ]; then
    printf 'f1:A~f1,\\n' > "$DM_REC"
    printf 'after' > "$DM_SAVE/progress"
    exit 0
fi
[ "$(cat "$DM_SAVE/progress")" = before ] || exit 11
[ -f "${DM_KEYS#@}" ] || exit 12
printf changed > "$DM_SAVE/progress"
echo '[dm] DM_KEYS: the 1 frame steps were played, the last let go at frame 2'
''')
        self.assertEqual(launcher.run(self.cfg, record=True), 0)
        self.assertEqual((self.state / 'save' / 'progress').read_text(), 'after')
        recordings = list((self.state / 'recordings').iterdir())
        self.assertEqual(len(recordings), 1)
        recording = recordings[0]
        self.assertEqual((recording / 'start-save' / 'progress').read_text(), 'before')
        for _ in range(2):
            self.assertEqual(launcher.run(self.cfg, replay_name=recording.name, timeout_seconds=10), 0)
        self.assertEqual((self.state / 'save' / 'progress').read_text(), 'after')
        self.assertEqual((recording / 'start-save' / 'progress').read_text(), 'before')
        replays = list((self.state / 'replays').iterdir())
        self.assertEqual(len(replays), 2)
        for replay in replays:
            self.assertEqual((replay / 'save' / 'progress').read_text(), 'changed')
            report = next((replay / 'reports').iterdir())
            result = json.loads((report / 'summary.json').read_text())
            self.assertTrue(result['replay_inputs_completed'])
            self.assertEqual(result['mode'], 'replay')
            self.assertFalse(result['timed_out'])

    def test_reject_changed_input_and_save_symlink(self):
        self.host_script('printf "f1:A~f1,\\n" > "$DM_REC"\n')
        self.assertEqual(launcher.run(self.cfg, record=True), 0)
        recording = next((self.state / 'recordings').iterdir())
        Path(self.cfg['shader_map']).write_text('changed')
        with self.assertRaisesRegex(ValueError, 'inputs changed'):
            launcher.run(self.cfg, replay_name=recording.name, timeout_seconds=10)
        (self.state / 'save' / 'link').symlink_to(self.state / 'save' / 'progress')
        with self.assertRaisesRegex(ValueError, 'symlink'):
            launcher.run(self.cfg, record=True)
        self.assertEqual((self.state / 'save' / 'progress').read_text(), 'before')

    def test_crashed_recording_is_marked_partial_and_still_selectable(self):
        self.host_script('printf "f1:A~f1,\\n" > "$DM_REC"\n'
                         'echo "[dm] CRASH sig=6"\nexit 134\n')
        self.assertEqual(launcher.run(self.cfg, record=True), 134)
        recording = next((self.state / 'recordings').iterdir())
        result = json.loads((recording / 'result.json').read_text())
        self.assertTrue(result['route_may_be_incomplete'])
        self.assertEqual(replay_support.latest_recording(self.state), recording.name)
        self.assertEqual((self.state / 'save' / 'progress').read_text(), 'before')

    def test_replay_timeout_stops_host_and_preserves_user_save(self):
        self.host_script('printf "f1:A~f1,\\n" > "$DM_REC"\n')
        self.assertEqual(launcher.run(self.cfg, record=True), 0)
        recording = next((self.state / 'recordings').iterdir())
        self.host_script('trap "exit 0" TERM\nwhile :; do sleep 1; done\n')
        self.assertEqual(launcher.run(self.cfg, replay_name=recording.name, timeout_seconds=1), 0)
        replay = next((self.state / 'replays').iterdir())
        report = next((replay / 'reports').iterdir())
        result = json.loads((report / 'summary.json').read_text())
        self.assertTrue(result['timed_out'])
        self.assertFalse(result['forced_shutdown'])
        self.assertEqual((self.state / 'save' / 'progress').read_text(), 'before')

    def test_active_save_lock_prevents_recording_or_replay(self):
        self.host_script('exit 0\n')
        fd = os.open(self.state / '.launch-lock', os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(ValueError, 'another manual test'):
                launcher.run(self.cfg, record=True)
            self.assertFalse((self.state / 'recordings').exists())
            self.assertEqual((self.state / 'save' / 'progress').read_text(), 'before')
        finally:
            os.close(fd)

    def test_current_save_test_uses_separate_copy_and_control_file(self):
        self.host_script('''
[ "$(cat "$DM_SAVE/progress")" = before ] || exit 11
[ -f "$DM_CTL" ] || exit 12
printf changed > "$DM_SAVE/progress"
''')
        self.assertEqual(launcher.run(self.cfg, save_test=True, timeout_seconds=10), 0)
        self.assertEqual((self.state / 'save' / 'progress').read_text(), 'before')
        scratch = next((self.state / 'replays').iterdir())
        self.assertTrue(scratch.name.startswith('save-test-'))
        self.assertEqual((scratch / 'save' / 'progress').read_text(), 'changed')
        report = next((scratch / 'reports').iterdir())
        result = json.loads((report / 'summary.json').read_text())
        self.assertEqual(result['mode'], 'save_test')
        self.assertFalse(result['timed_out'])


if __name__ == '__main__':
    unittest.main()
