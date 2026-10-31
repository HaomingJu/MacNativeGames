import hashlib
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_exefs
import extract_romfs


def nso(seed):
    data = bytearray(160)
    data[:4] = b'NSO0'
    data[0x40:0x60] = bytes([seed]) * 32
    data[-1] = seed
    return bytes(data)


def image():
    payload, name = b'abc', b'x'
    header = struct.pack('<8sQQQ', b'DMROMFS1', 35, 49, 2)
    root = struct.pack('<QQIHBB', 1, 1, 0, 0, 0, 0)
    entry = struct.pack('<QQIHBB', 32, len(payload), 0, len(name), 1, 0)
    return header + payload + root + entry + name


class ExtractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.base, self.update, self.keys = (self.root / n for n in ('base.nsp', 'update.nsp', 'prod.keys'))
        for p, value in ((self.base, b'synthetic base'), (self.update, b'synthetic update'),
                         (self.keys, b'synthetic key file')):
            p.write_bytes(value)
        self.pkg = self.root / 'libhac.0.19.0.nupkg'
        self.pkg.write_bytes(b'synthetic package')
        self.dotnet = self.root / 'dotnet'
        self.dotnet.write_bytes(b'synthetic tool')
        self.dotnet.chmod(0o700)
        self.pins = {'update': {}}
        for i, name in enumerate(check_exefs.MODULES):
            data = nso(i + 1)
            self.pins['update'][name] = {'size': len(data),
                'sha256': hashlib.sha256(data).hexdigest(), 'build_id': data[0x40:0x60].hex()}
        self.calls = []
        self.patches = [patch.object(extract_romfs, 'LIBHAC_SHA256', hashlib.sha256(self.pkg.read_bytes()).hexdigest()),
                        patch.object(extract_romfs, 'DISK_RESERVE', 0),
                        patch.object(check_exefs, 'load_manifest', return_value=self.pins),
                        patch.object(extract_romfs.preflight, 'check_inputs', return_value={'status': 'pass'})]
        for p in self.patches: p.start(); self.addCleanup(p.stop)

    def fake_runner(self, args, **kwargs):
        self.calls.append((args, kwargs))
        self.assertIn('(version 1) (allow default) (deny network*)', args[2])
        self.assertIn('(deny file-write* (require-not (subpath ', args[2])
        self.assertNotIn('--allow-damaged', args)
        self.assertEqual(kwargs['env']['DOTNET_GENERATE_ASPNET_CERTIFICATE'], 'false')
        if 'build' in args:
            project = Path(args[args.index('build') + 1])
            dll = project.parent / 'bin/Release/net10.0/nx_extract.dll'
            dll.parent.mkdir(parents=True)
            dll.write_bytes(b'synthetic tool')
        else:
            staged = Path(args[-2])
            self.assertIn(f'(subpath "{staged.resolve()}")', args[2])
            (staged / 'ExeFS').mkdir()
            for i, name in enumerate(check_exefs.MODULES):
                (staged / 'ExeFS' / name).write_bytes(nso(i + 1))
            (staged / 'RomFS.img').write_bytes(image())
        kwargs['stdout'].write(b'synthetic output\n')
        return subprocess.CompletedProcess(args, 0)

    def run_extract(self, runner=None, out=None):
        return extract_romfs.extract(self.base, self.update, self.keys, self.pkg,
                                     self.dotnet, out or self.root / 'out',
                                     runner or self.fake_runner)

    def test_complete_result_and_fixed_offline_arguments(self):
        result = self.run_extract()
        self.assertEqual((result / 'RomFS.img').read_bytes(), image())
        self.assertTrue((result / 'provenance.txt').is_file())
        self.assertEqual(len(self.calls), 2)
        self.assertNotIn('synthetic key file', (result / 'provenance.txt').read_text())
        self.assertEqual({p.name for p in result.iterdir()}, {'RomFS.img', 'provenance.txt'})
        self.assertFalse(any(p.name.startswith('.extract-') for p in result.parent.iterdir()))

    def test_raw_extractor_output_is_not_published(self):
        def runner(args, **kwargs):
            result = self.fake_runner(args, **kwargs)
            if 'build' not in args:
                kwargs['stdout'].write(b'synthetic-secret-marker\n')
            return result
        result = self.run_extract(runner)
        self.assertEqual({p.name for p in result.iterdir()}, {'RomFS.img', 'provenance.txt'})
        self.assertNotIn(b'synthetic-secret-marker', (result / 'provenance.txt').read_bytes())

    def test_cli_is_disabled_without_invoking_extraction(self):
        with patch.object(extract_romfs, 'extract') as extract, \
             patch('sys.stderr') as err:
            self.assertEqual(extract_romfs.main([]), 2)
            extract.assert_not_called()
            self.assertTrue(err.write.called)

    def test_existing_output_never_overwritten(self):
        out = self.root / 'existing'
        out.mkdir(); (out / 'keep').write_text('unchanged')
        with self.assertRaises(FileExistsError): self.run_extract(out=out)
        self.assertEqual((out / 'keep').read_text(), 'unchanged')
        self.assertEqual(self.calls, [])

    def test_key_and_packages_stay_unchanged(self):
        before = [p.read_bytes() for p in (self.base, self.update, self.keys, self.pkg)]
        self.run_extract()
        self.assertEqual(before, [p.read_bytes() for p in (self.base, self.update, self.keys, self.pkg)])

    def test_clone_uses_open_descriptor_if_source_path_is_replaced(self):
        source = self.root / 'racing-source'
        source.write_bytes(b'opened original')
        destination = self.root / 'snapshot'
        class Clone:
            def __call__(self, srcfd, dirfd, name, flags):
                source.rename(self.root / 'old-name')
                source.write_bytes(b'replacement')
                fd = os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=dirfd)
                try: os.write(fd, os.pread(srcfd, 1024, 0))
                finally: os.close(fd)
                return 0
        clone = Clone(); clone.root = self.root
        with patch.object(extract_romfs.ctypes, 'CDLL', return_value=SimpleNamespace(fclonefileat=clone)):
            extract_romfs.snapshot(source, destination)
        self.assertEqual(destination.read_bytes(), b'opened original')
        self.assertEqual(source.read_bytes(), b'replacement')

    def test_fast_success_cannot_bypass_disk_reserve(self):
        log = self.root / 'short.log'
        def runner(args, **kwargs):
            kwargs['stdout'].write(b'success\n')
            return subprocess.CompletedProcess(args, 0)
        with patch.object(extract_romfs, 'DISK_RESERVE', 10), \
             patch.object(extract_romfs.shutil, 'disk_usage',
                          side_effect=[SimpleNamespace(free=100), SimpleNamespace(free=0)]):
            with self.assertRaisesRegex(ValueError, 'disk reserve reached'):
                extract_romfs.invoke(['synthetic'], self.root, {}, log, runner)

    def test_red_log_scan_is_bounded_and_handles_chunk_boundaries(self):
        log = self.root / 'large.log'
        log.write_bytes(b'x' * (64 * 1024 - 2) + b'[RED]' + b'y' * (128 * 1024))
        with patch.object(Path, 'read_bytes', side_effect=AssertionError('unbounded read')):
            self.assertTrue(extract_romfs.has_red(log))
            for size in (1, 2, 3, 4, 5, 7):
                self.assertTrue(extract_romfs.has_red(log, size))
        log.write_bytes(b'x' * (64 * 1024 - 2) + b'[RE' + b'y' * 100)
        self.assertFalse(extract_romfs.has_red(log))
        log.write_bytes(b'')
        self.assertFalse(extract_romfs.has_red(log))

    def test_real_sandbox_rejects_outside_and_symlink_writes(self):
        work = self.root / 'work'; work.mkdir()
        outside = self.root / 'outside'; outside.mkdir()
        (outside / 'sentinel').write_text('unchanged')
        (work / 'escape').symlink_to(outside, target_is_directory=True)
        program = ('from pathlib import Path; import sys\n'
                   'for p in sys.argv[1:]:\n'
                   ' try: Path(p).write_text("x")\n'
                   ' except OSError: pass\n')
        env = {'PATH': '/usr/bin:/bin', 'HOME': str(work), 'TMPDIR': str(work),
               'PYTHONDONTWRITEBYTECODE': '1'}
        extract_romfs.invoke([sys.executable, '-c', program, work / 'inside',
                              outside / 'direct', outside / 'sentinel', work / 'escape/via-link'],
                             work, env, work / 'sandbox.log', subprocess.run)
        self.assertEqual((work / 'inside').read_text(), 'x')
        self.assertFalse((outside / 'direct').exists())
        self.assertFalse((outside / 'via-link').exists())
        self.assertEqual((outside / 'sentinel').read_text(), 'unchanged')

    def test_unsafe_sandbox_path_rejected(self):
        work = self.root / 'un"safe'; work.mkdir()
        with self.assertRaisesRegex(ValueError, 'unsupported character'):
            extract_romfs.invoke(['synthetic'], work, {}, work / 'log', self.fake_runner)
        self.assertFalse((work / 'log').exists())

    def test_wrong_package_fails_before_running_any_tool(self):
        self.pkg.write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError, 'package hash mismatch'): self.run_extract()
        self.assertEqual(self.calls, [])
        self.assertFalse((self.root / 'out').exists())

    def test_child_failure_and_red_never_publish(self):
        for mode in ('failed', 'red'):
            with self.subTest(mode=mode):
                output = self.root / ('out-' + mode)
                def runner(args, **kwargs):
                    result = self.fake_runner(args, **kwargs)
                    if 'build' not in args:
                        if mode == 'failed': result.returncode = 3
                        else: kwargs['stdout'].write(b'[RED] integrity failure\n')
                    return result
                with self.assertRaises(ValueError): self.run_extract(runner, output)
                self.assertFalse(output.exists())

    def test_corrupt_image_and_wrong_exefs_are_rejected(self):
        for mode in ('image', 'exefs'):
            with self.subTest(mode=mode):
                output = self.root / ('out-' + mode)
                def runner(args, **kwargs):
                    result = self.fake_runner(args, **kwargs)
                    if 'build' not in args:
                        target = Path(args[-2])
                        if mode == 'image': (target / 'RomFS.img').write_bytes(b'DMROMFS1')
                        else: (target / 'ExeFS/main').write_bytes(nso(77))
                    return result
                with self.assertRaises(ValueError): self.run_extract(runner, output)
                self.assertFalse(output.exists())

    def test_oversized_image_index_rejected_before_reading_it(self):
        path = self.root / 'oversized.img'
        path.write_bytes(struct.pack('<8sQQQ', b'DMROMFS1', 32, 129 * 1024 ** 2, 1))
        with self.assertRaisesRegex(ValueError, 'index exceeds supported bounds'):
            extract_romfs.validate_image(path)

    def test_metadata_rejection_never_invokes_tool(self):
        with patch.object(extract_romfs.preflight, 'check_inputs', side_effect=ValueError('wrong metadata')):
            with self.assertRaisesRegex(ValueError, 'wrong metadata'): self.run_extract()
        self.assertEqual(self.calls, [])
        self.assertFalse((self.root / 'out').exists())

    def test_git_output_rejected(self):
        repo = self.root / 'repository'; repo.mkdir(); (repo / '.git').write_text('synthetic')
        with self.assertRaisesRegex(ValueError, 'outside Git worktrees'):
            self.run_extract(out=repo / 'out')
        self.assertFalse((repo / 'out').exists())

    def test_source_change_fails_before_publication(self):
        fingerprint = extract_romfs.fingerprint()
        with patch.object(extract_romfs, 'fingerprint', side_effect=[fingerprint, fingerprint, {'changed': 'yes'}]):
            with self.assertRaisesRegex(ValueError, 'sources or .NET executable changed'): self.run_extract()
        self.assertFalse((self.root / 'out').exists())

    def test_image_change_during_validation_is_rejected(self):
        real_validate = extract_romfs.validate_image
        def mutate(path):
            real_validate(path)
            path.chmod(0o600)
            path.write_bytes(image().replace(b'abc', b'def'))
            path.chmod(0o400)
        with patch.object(extract_romfs, 'validate_image', side_effect=mutate):
            with self.assertRaisesRegex(ValueError, 'changed during validation'):
                self.run_extract()
        self.assertFalse((self.root / 'out').exists())

    def test_image_change_during_hashing_is_rejected(self):
        real_hash = extract_romfs.rewrite_exefs.sha256
        def mutate(path):
            digest = real_hash(path)
            if path.name == 'RomFS.img':
                path.chmod(0o600)
                path.write_bytes(image().replace(b'abc', b'def'))
                path.chmod(0o400)
            return digest
        with patch.object(extract_romfs.rewrite_exefs, 'sha256', side_effect=mutate):
            with self.assertRaisesRegex(ValueError, 'changed during hashing'):
                self.run_extract()
        self.assertFalse((self.root / 'out').exists())

    def test_existing_result_is_not_replaced(self):
        output = self.root / 'out'
        def runner(args, **kwargs):
            result = self.fake_runner(args, **kwargs)
            if 'build' not in args:
                (output / 'result').mkdir()
                (output / 'result/keep').write_text('unchanged')
            return result
        with self.assertRaisesRegex(ValueError, 'unexpectedly exists'): self.run_extract(runner, output)
        self.assertEqual((output / 'result/keep').read_text(), 'unchanged')

    def test_pinned_extractor_has_integrity_error_paths(self):
        # The exact upstream source is pinned by fingerprint(); these checks
        # guard the assumptions behind rejecting damaged input in the wrapper.
        extract_romfs.fingerprint()
        text = (extract_romfs.SOURCE / 'Program.cs').read_text()
        self.assertIn('OpenFileSystemWithPatch(updProg, NcaSectionType.Code, IntegrityCheckLevel.ErrorOnInvalid)', text)
        self.assertIn('OpenStorageWithPatch(updProg, NcaSectionType.Data, IntegrityCheckLevel.ErrorOnInvalid)', text)
        self.assertIn('if (g_damaged.Count != damaged && !g_allow) { File.Delete(part); return; }', text)
        self.assertIn('return 3;', text)

    @unittest.skipUnless(os.environ.get('SPLATOON3_TEST_DOTNET') and
                         os.environ.get('SPLATOON3_TEST_LIBHAC'),
                         'real SDK/LibHac test requires explicit local dependencies')
    def test_real_extractor_rejects_truncated_synthetic_container(self):
        # This exercises the real pinned source and offline restore, while the
        # deliberately malformed inputs contain no game data or key material.
        self.base.write_bytes(b'PFS0')
        self.update.write_bytes(b'PFS0')
        self.keys.write_text('# synthetic empty keys\n')
        package = Path(os.environ['SPLATOON3_TEST_LIBHAC'])
        dotnet = Path(os.environ['SPLATOON3_TEST_DOTNET'])
        real_invoke, calls, extractor_log = extract_romfs.invoke, [], []
        def tracked(cmd, *args, **kwargs):
            calls.append('build' if 'build' in cmd else 'extract')
            try:
                return real_invoke(cmd, *args, **kwargs)
            finally:
                if 'build' not in cmd and args[2].exists():
                    extractor_log.append(args[2].read_bytes())
        expected = '1431267861db5ff68216315b164f10c0edab4df162cedf5429bf8a143b76de19'
        with patch.object(extract_romfs, 'LIBHAC_SHA256', expected), \
             patch.object(extract_romfs, 'invoke', side_effect=tracked):
            with self.assertRaisesRegex(ValueError, 'private extraction step failed'):
                extract_romfs.extract(self.base, self.update, self.keys, package,
                                      dotnet, self.root / 'real-out')
        self.assertEqual(calls, ['build', 'extract'])
        # This is the library's truncated-storage error, not an earlier
        # sandbox or missing-runtime failure masquerading as rejection.
        self.assertTrue(any(b'ResultFsOutOfRange' in data for data in extractor_log))
        self.assertFalse((self.root / 'real-out').exists())


@unittest.skipUnless(all(os.environ.get(name) for name in (
    'SPLATOON3_TEST_VALID_BASE', 'SPLATOON3_TEST_VALID_UPDATE',
    'SPLATOON3_TEST_CORRUPT_UPDATE', 'SPLATOON3_TEST_PRIVATE_KEYS',
    'SPLATOON3_TEST_DOTNET', 'SPLATOON3_TEST_LIBHAC')),
    'private input test requires explicit valid and already-corrupted inputs')
class PrivateCorruptionTests(unittest.TestCase):
    def test_corrupted_program_nca_is_rejected_before_extraction(self):
        # The caller supplies an already-corrupted private clone, never the
        # original. This test only reads its inputs and never constructs or
        # distributes game data. It exercises the real identity preflight and
        # wrapper publication path, not LibHac's independent IVFC checker.
        base = Path(os.environ['SPLATOON3_TEST_VALID_BASE'])
        good_update = Path(os.environ['SPLATOON3_TEST_VALID_UPDATE'])
        bad_update = Path(os.environ['SPLATOON3_TEST_CORRUPT_UPDATE'])
        keys = Path(os.environ['SPLATOON3_TEST_PRIVATE_KEYS'])
        dotnet = Path(os.environ['SPLATOON3_TEST_DOTNET'])
        package = Path(os.environ['SPLATOON3_TEST_LIBHAC'])
        paths = (base, good_update, bad_update, keys, dotnet, package)
        def identity(path):
            info = path.stat()
            return (info.st_dev, info.st_ino, info.st_size,
                    info.st_mtime_ns, info.st_ctime_ns)
        before = [identity(path) for path in paths]
        good_stat, bad_stat = good_update.stat(), bad_update.stat()
        self.assertNotEqual((good_stat.st_dev, good_stat.st_ino),
                            (bad_stat.st_dev, bad_stat.st_ino))
        self.assertEqual(extract_romfs.preflight.check_inputs(base, good_update, keys)['status'], 'pass')
        with tempfile.TemporaryDirectory(prefix='splatoon3-corrupt-test-') as tmp:
            out = Path(tmp) / 'out'
            with patch.object(extract_romfs, 'invoke') as invoke:
                with self.assertRaisesRegex(ValueError, 'Program NCA hash does not match CNMT'):
                    extract_romfs.extract(base, bad_update, keys, package, dotnet, out)
                invoke.assert_not_called()
            self.assertFalse(out.exists())
        self.assertEqual(before, [identity(path) for path in paths])


if __name__ == '__main__':
    unittest.main()
