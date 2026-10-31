"""Synthetic NSO input checks; no game data or keys are needed."""
import hashlib
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

RUNTIME = Path(__file__).resolve().parents[1]
TOOLS = RUNTIME / 'tools'
sys.path.insert(0, str(TOOLS))
import nso


def synthetic_nso():
    segments = (b'\xc0\x03\x5f\xd6', b'fake', b'data')
    header = bytearray(0x100)
    header[:4] = b'NSO0'
    struct.pack_into('<I', header, 0xc, 0x38)
    body = bytearray()
    for i, segment in enumerate(segments):
        struct.pack_into('<III', header, 0x10 + i * 0x10,
                         len(header) + len(body), i * 0x1000, len(segment))
        header[0xa0 + i * 0x20:0xc0 + i * 0x20] = hashlib.sha256(segment).digest()
        body.extend(segment)
    return header + body


class NsoInputTests(unittest.TestCase):
    def test_valid_synthetic_segments_load(self):
        module = nso.load(synthetic_nso())
        self.assertEqual(module.segments, ((0, 4), (0x1000, 4), (0x2000, 4)))
        self.assertEqual(module.image[0x2000:0x2004], b'data')

    def test_corrupt_segment_is_rejected(self):
        image = synthetic_nso()
        image[-1] ^= 1
        with self.assertRaisesRegex(nso.Error, 'SHA-256'):
            nso.load(image)

    def test_rewriter_rejects_truncated_module_before_output(self):
        with tempfile.TemporaryDirectory(dir=RUNTIME) as directory:
            directory = Path(directory)
            source = directory / 'fake.nso'
            source.write_bytes(b'NSO0')
            output = directory / 'output'
            proc = subprocess.run([sys.executable, str(TOOLS / 'patch_nso.py'),
                                   str(source), str(output), 'main'],
                                  capture_output=True, text=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn('header is cut short', proc.stdout + proc.stderr)
            self.assertFalse(output.exists())


if __name__ == '__main__':
    unittest.main()
