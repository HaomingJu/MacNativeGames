import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout


MODULE = Path(__file__).resolve().parents[1] / 'tools' / 'pass_compare.py'
spec = importlib.util.spec_from_file_location('splatoon_pass_compare', MODULE)
pc = importlib.util.module_from_spec(spec)
# dataclasses expects the module to be registered while decorating classes.
import sys
sys.modules[spec.name] = pc
spec.loader.exec_module(pc)


def color(frame, pid, slot, fmt, size, load, address='0xDEADCAFE'):
    return (f'[pass] F{frame} P {pid} c{slot} ser=123 fmt={fmt} {size} '
            f'ms1 lv0 sl0 {load} mtl={address}\n')


def draw(frame, pid, shader):
    return (f'[pass] F{frame} j {pid} draw-entry vs=VERTEX_PRIVATE fs={shader} '
            'gs=- prim=4 count=3 instances=1 indexed=1 indirect=0 discard=0 feedback=0\n')


class PassCompareTest(unittest.TestCase):
    def test_aggregates_frames_without_identifiers(self):
        with tempfile.TemporaryDirectory() as directory:
            a, b = Path(directory) / 'a', Path(directory) / 'b'
            a.write_text(
                draw(1, 10, 'FS_SHARED_SECRET') + color(1, 10, 0, 92, '1920x1080', 'load') +
                draw(1, 10, 'FS_LEFT_SECRET') + color(1, 11, 0, 115, '960x540', 'clear') +
                draw(2, 20, 'FS_SHARED_SECRET') + color(2, 20, 0, 92, '1920x1080', 'load') +
                draw(3, 30, 'EXCLUDED_SECRET'), encoding='utf-8')
            b.write_text(
                color(8, 1, 0, 92, '1920x1080', 'load') + draw(8, 1, 'FS_SHARED_SECRET') +
                color(8, 2, 1, 115, '960x540', 'clear') + draw(8, 2, 'FS_RIGHT_SECRET'), encoding='utf-8')
            output = io.StringIO()
            with redirect_stdout(output):
                status = pc.main([str(a), str(b), '--left-frames', '1:2', '--right-frames', '8'])
            self.assertEqual(status, 0)
            result = json.loads(output.getvalue())
            self.assertEqual(result['left']['observed_frames'], 2)
            self.assertEqual(result['left']['requested_frames'], 2)
            self.assertEqual(result['left']['missing_frames'], 0)
            self.assertTrue(result['left']['all_frames_observed'])
            self.assertEqual(result['left']['recorded_passes'], 3)
            self.assertEqual(result['left']['draw_entries'], 3)
            self.assertEqual(result['fragment_shader_counts'], {'shared': 1, 'left_only': 1, 'right_only': 1})
            self.assertTrue(any(p['left_occurrences'] == 1 and p['right_occurrences'] == 0
                                and p['draw_entries'] == 0 for p in result['pass_signature_differences']))
            self.assertTrue(any(p['draw_entries'] == 0 and p['color_attachments'][0]['load'] == 'clear'
                                for p in result['left']['pass_signatures']))
            for private in ('SECRET', 'VERTEX_PRIVATE', '0xDEADCAFE', 'ser=123', directory):
                self.assertNotIn(private, output.getvalue())

    def test_missing_selection_and_conflict_do_not_echo_logs(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'private-path'
            path.write_text(color(1, 1, 0, 92, '1920x1080', 'load') +
                            color(1, 1, 0, 115, '960x540', 'clear'), encoding='utf-8')
            for interval in ('1', '2'):
                output, errors = io.StringIO(), io.StringIO()
                with redirect_stdout(output), redirect_stderr(errors):
                    status = pc.main([str(path), str(path), '--left-frames', interval, '--right-frames', interval])
                self.assertEqual(status, 2)
                self.assertEqual(output.getvalue(), '')
                self.assertNotIn('0xDEADCAFE', errors.getvalue())
                self.assertNotIn(str(path), errors.getvalue())

    def test_unattached_draws_and_same_signature_occurrences(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'log'
            path.write_text(draw(1, 1, '-') + draw(2, 2, '-'), encoding='utf-8')
            frames, shaders = pc.read_frames(path, (1, 2))
            summary = pc.summarize(frames)
            self.assertEqual(shaders, set())
            self.assertEqual(summary['pass_signatures'], [
                {'color_attachments': [], 'draw_entries': 1, 'pass_occurrences': 2}])

    def test_partial_frame_selection_is_explicit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'log'
            path.write_text(draw(1, 1, 'FS_SECRET') + draw(3, 3, 'FS_SECRET'), encoding='utf-8')
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(pc.main([str(path), str(path), '--left-frames', '1:4',
                                          '--right-frames', '1:3']), 0)
            result = json.loads(output.getvalue())
            self.assertEqual((result['left']['requested_frames'], result['left']['observed_frames'],
                              result['left']['missing_frames']), (4, 2, 2))
            self.assertFalse(result['left']['all_frames_observed'])
            self.assertEqual(result['right']['missing_frames'], 1)
            self.assertIn('does not prove the frame log is complete', result['limitations'])

    def test_invalid_arguments_do_not_echo_private_values(self):
        output, errors = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            with self.assertRaises(SystemExit) as raised:
                pc.main(['private-path', 'other', '--left-frames', '1', '--right-frames', '1',
                         '--unknown=FS_PRIVATE_0xDEADCAFE'])
        self.assertEqual(raised.exception.code, 2)
        self.assertEqual(output.getvalue(), '')
        self.assertEqual(errors.getvalue(), 'pass comparison failed: invalid arguments\n')

    def test_excessively_long_numeric_argument_is_sanitized(self):
        output, errors = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            with self.assertRaises(SystemExit) as raised:
                pc.main(['private-path', 'other', '--left-frames', '9' * 5000,
                         '--right-frames', '1'])
        self.assertEqual(raised.exception.code, 2)
        self.assertEqual(output.getvalue(), '')
        self.assertEqual(errors.getvalue(), 'pass comparison failed: invalid arguments\n')

    def test_depth_only_and_attachment_less_passes_are_counted(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'log'
            path.write_text('[pass] F1 P 10 d ser=123 fmt=252 1920x1080 load\n'
                            '[pass] F1 P 11 attachment-less 10x10\n', encoding='utf-8')
            summary = pc.summarize(pc.read_frames(path, (1, 1))[0])
            self.assertEqual(summary['recorded_passes'], 2)
            self.assertEqual(summary['pass_signatures'], [
                {'color_attachments': [], 'draw_entries': 0, 'pass_occurrences': 2}])


if __name__ == '__main__':
    unittest.main()
