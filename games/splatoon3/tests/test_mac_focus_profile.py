"""Profile defaults and validation for the Mac focus policy; no game inputs."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('splatoon_game_profile', ROOT / 'runtime/games/game.py')
game = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(game)


class MacFocusProfileTests(unittest.TestCase):
    def fixture_header(self, policy):
        base = (ROOT / 'runtime/games/0100C2500FC20000/game.tsv').read_text()
        rows = [row for row in base.splitlines() if not row.startswith('mac_focus_loss\t')]
        if policy is not None:
            rows.append('mac_focus_loss\t' + policy)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / '0100000000000001'
            folder.mkdir()
            (folder / 'game.tsv').write_text('\n'.join(rows) + '\n')
            return game.header(game.Game(folder))

    def test_splatoon_opts_into_keep(self):
        result = game.header(game.load('0100C2500FC20000'))
        self.assertIn('#define DM_GAME_MAC_KEEP_FOCUS 1\n', result)

    def test_other_profiles_keep_notify_default(self):
        self.assertIn('#define DM_GAME_MAC_KEEP_FOCUS 0\n', self.fixture_header(None))

    def test_explicit_notify_and_keep(self):
        for value, expected in [('notify', 0), ('keep', 1)]:
            with self.subTest(value=value):
                self.assertIn(f'#define DM_GAME_MAC_KEEP_FOCUS {expected}\n', self.fixture_header(value))

    def test_invalid_policy_is_rejected(self):
        with self.assertRaisesRegex(SystemExit, 'mac_focus_loss must be notify or keep'):
            self.fixture_header('invalid')
