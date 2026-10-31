#!/usr/bin/env python3
"""Experimental, offline extraction of a verified merged RomFS image.

This is not an application builder or a claim of game compatibility.
"""
import ctypes
import hashlib
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

import check_exefs
import preflight
import rewrite_exefs
from runtime.tools.romfs import HEAD, MAGIC, Image

HERE = Path(__file__).resolve().parent
SOURCE = HERE / 'runtime/tools/nx_extract'
DISK_RESERVE = 15 * 1024 ** 3
LIBHAC_SHA256 = '1431267861db5ff68216315b164f10c0edab4df162cedf5429bf8a143b76de19'
SOURCE_SHA256 = {
    'Program.cs': 'fb67616a446dde328e99984e5f212cddbbda792271c86aa698b0049e7789ee56',
    'nx_extract.csproj': '884e3f2d5867198ce82c371d05eba61e5c32f321e837799ce2d1f522bdde6ec9',
}
RELEVANT = ('extract_romfs.py', 'preflight.py', 'check_exefs.py',
            'rewrite_exefs.py', 'tools/identity.py', 'tools/extract_exefs.py',
            'runtime/tools/romfs.py', 'assets/expected-exefs-v2686976.json')


def fingerprint():
    files = [HERE / name for name in RELEVANT] + [SOURCE / name for name in SOURCE_SHA256]
    for path in files:
        if path.is_symlink() or not path.is_file():
            raise ValueError('local extraction source or validation input is missing')
    result = {str(path.relative_to(HERE)): rewrite_exefs.sha256(path) for path in files}
    for name, expected in SOURCE_SHA256.items():
        if result['runtime/tools/nx_extract/' + name] != expected:
            raise ValueError('extractor source differs from the pinned upstream copy')
    return result


def snapshot(source, destination):
    """Make a private copy without replacing an existing path or editing input."""
    with source.open('rb') as src:
        before = os.fstat(src.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise ValueError('input is not a regular file')
        # Clone the opened descriptor, not the source pathname: a pathname can
        # be replaced after open() and otherwise produce a mixed snapshot.
        clone = ctypes.CDLL(None, use_errno=True).fclonefileat
        clone.argtypes = (ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
        clone.restype = ctypes.c_int
        directory_fd = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            cloned = clone(src.fileno(), directory_fd, os.fsencode(destination.name), 0) == 0
        finally:
            os.close(directory_fd)
        if not cloned:
            # Large inputs can be copied on a non-APFS volume only when the
            # complete copy and a 15 GiB reserve fit. Destination is exclusive.
            if shutil.disk_usage(destination.parent).free < before.st_size + DISK_RESERVE:
                raise ValueError('not enough free space for a private input copy')
            with destination.open('xb') as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
        after = os.fstat(src.fileno())
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
                after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
            raise ValueError('input changed during snapshot')
    destination.chmod(0o400)


def offline_env(work, dotnet):
    home, packages, tmp = (work / name for name in ('home', 'packages', 'tmp'))
    for path in (home, packages, tmp):
        path.mkdir(mode=0o700)
    return {'PATH': '/usr/bin:/bin:/usr/sbin:/sbin', 'HOME': str(home),
            'TMPDIR': str(tmp), 'DOTNET_ROOT': str(dotnet.parent),
            'DOTNET_CLI_HOME': str(home), 'NUGET_PACKAGES': str(packages),
            'DOTNET_CLI_TELEMETRY_OPTOUT': '1',
            'DOTNET_SKIP_FIRST_TIME_EXPERIENCE': '1',
            'DOTNET_GENERATE_ASPNET_CERTIFICATE': 'false',
            'DOTNET_MULTILEVEL_LOOKUP': '0'}


def validate_image(path):
    """Bound parser memory before validating the image index and tree."""
    with path.open('rb') as image:
        header = image.read(HEAD.size)
    if len(header) != HEAD.size:
        raise ValueError('invalid RomFS image header')
    magic, _offset, index_size, count = HEAD.unpack(header)
    if magic != MAGIC or index_size > 128 * 1024 ** 2 or count > 1_000_000:
        raise ValueError('RomFS image index exceeds supported bounds')
    parsed = Image(path)  # validates index/tree/ranges, not file hashes
    if not any(parsed.entry(i)[4] for i in range(1, parsed.count)):
        raise ValueError('the merged RomFS image has no files')


def has_red(path, chunk_size=64 * 1024):
    """Scan a private log in bounded memory, including cross-chunk markers."""
    marker, tail = b'[RED]', b''
    with path.open('rb') as stream:
        while chunk := stream.read(chunk_size):
            data = tail + chunk
            if marker in data:
                return True
            tail = data[-(len(marker) - 1):]
    return False


def image_state(path):
    """Detect changes or replacement of the private image between checks."""
    s = path.stat(follow_symlinks=False)
    if not stat.S_ISREG(s.st_mode):
        raise ValueError('the RomFS image is not a regular file')
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def invoke(cmd, work, env, log, runner, write_root=None):
    # Even if a malformed embedded path reaches the upstream extractor, its
    # writes must remain inside this newly created private working directory.
    # Reject characters requiring sandbox-profile escaping, rather than risk
    # turning a caller-controlled output path into profile instructions.
    boundary = (write_root or work).resolve()
    if work.resolve() != boundary and work.resolve() not in boundary.parents:
        raise ValueError('sandbox write directory must be inside private work')
    resolved = str(boundary)
    if any(ord(c) < 32 or c in ('"', '\\') for c in resolved):
        raise ValueError('unsupported character in private working directory')
    profile = ('(version 1) (allow default) (deny network*) '
               f'(deny file-write* (require-not (subpath "{resolved}")))')
    command = ['/usr/bin/sandbox-exec', '-p', profile, *map(str, cmd)]
    if shutil.disk_usage(work).free < DISK_RESERVE:
        raise ValueError('disk reserve is unavailable')
    with log.open('xb') as out:
        if runner is subprocess.run:
            child = subprocess.Popen(command, cwd=str(work), env=env, stdout=out,
                                     stderr=subprocess.STDOUT, start_new_session=True)
            try:
                while True:
                    try:
                        code = child.wait(timeout=5)
                        break
                    except subprocess.TimeoutExpired:
                        if shutil.disk_usage(work).free < DISK_RESERVE:
                            raise ValueError('disk reserve reached during private extraction')
            except BaseException:
                if child.poll() is None:
                    os.killpg(child.pid, signal.SIGTERM)
                    try: child.wait(timeout=20)
                    except subprocess.TimeoutExpired:
                        os.killpg(child.pid, signal.SIGKILL)
                        child.wait()
                raise
        else:
            code = runner(command, cwd=str(work), env=env, stdout=out,
                          stderr=subprocess.STDOUT, check=False).returncode
    if code:
        raise ValueError(f'private extraction step failed with exit code {code}')
    if has_red(log):
        raise ValueError('private extraction step reported an unresolved error')
    if shutil.disk_usage(work).free < DISK_RESERVE:
        raise ValueError('disk reserve reached during private extraction')


def extract(base, update, keys, package, dotnet, output, runner=subprocess.run):
    """Publish a complete image only after verified snapshots and checks."""
    if sys.platform != 'darwin':
        raise ValueError('this experimental extractor requires macOS')
    out = rewrite_exefs.require_external_output(output)
    out.mkdir(mode=0o700)  # exclusive; never replace an existing directory
    published = False
    try:
        before = fingerprint()
        pins = check_exefs.load_manifest()
        if rewrite_exefs.sha256(package) != LIBHAC_SHA256:
            raise ValueError('LibHac package hash mismatch')
        dotnet = dotnet.expanduser().resolve(strict=True)
        if not dotnet.is_file() or not os.access(dotnet, os.X_OK):
            raise ValueError('a usable .NET SDK executable is required')
        dotnet_hash = rewrite_exefs.sha256(dotnet)
        with tempfile.TemporaryDirectory(prefix='.extract-', dir=out) as t:
            work = Path(t)
            inputs, feed, source, staged, result = (work / name for name in
                ('inputs', 'feed', 'source', 'staged', 'result'))
            for path in (inputs, feed, source, staged, result):
                path.mkdir(mode=0o700)
            snapshot(base, inputs / 'base.nsp')
            snapshot(update, inputs / 'update.nsp')
            snapshot(keys, inputs / 'prod.keys')
            snapshot(package, feed / 'libhac.0.19.0.nupkg')
            if rewrite_exefs.sha256(feed / 'libhac.0.19.0.nupkg') != LIBHAC_SHA256:
                raise ValueError('private LibHac snapshot hash mismatch')
            # Bind each Program NCA to a verified title/version CNMT before use.
            preflight.check_inputs(inputs / 'base.nsp', inputs / 'update.nsp', inputs / 'prod.keys')
            if before != fingerprint():
                raise ValueError('local extraction sources changed')
            for name, digest in SOURCE_SHA256.items():
                shutil.copyfile(SOURCE / name, source / name)
                if rewrite_exefs.sha256(source / name) != digest:
                    raise ValueError('extractor source snapshot hash mismatch')
            # The only package feed is the pinned, private file; no fallback.
            config = ET.Element('configuration')
            sources = ET.SubElement(config, 'packageSources')
            ET.SubElement(sources, 'clear')
            ET.SubElement(sources, 'add', key='offline', value=str(feed))
            ET.SubElement(ET.SubElement(config, 'fallbackPackageFolders'), 'clear')
            ET.ElementTree(config).write(work / 'NuGet.Config', encoding='utf-8', xml_declaration=True)
            env = offline_env(work, dotnet)
            invoke([dotnet, 'build', source / 'nx_extract.csproj', '-c', 'Release',
                    '--configfile', work / 'NuGet.Config', '--verbosity', 'quiet'],
                   work, env, work / 'build.log', runner)
            dll = source / 'bin/Release/net10.0/nx_extract.dll'
            if not dll.is_file():
                raise ValueError('the extractor did not build')
            # Fixed arguments deliberately do not expose --allow-damaged or a
            # compare directory. Source uses ErrorOnInvalid for code and data.
            invoke([dotnet, dll, inputs / 'prod.keys', inputs / 'base.nsp',
                    inputs / 'update.nsp', staged, '--romfs-image'],
                   work, env, work / 'extract.log', runner, write_root=staged)
            image = staged / 'RomFS.img'
            if not image.is_file() or image.is_symlink():
                raise ValueError('integrity-checked RomFS image is missing')
            image.chmod(0o400)
            image_before = image_state(image)
            validate_image(image)
            if image_state(image) != image_before:
                raise ValueError('RomFS image changed during validation')
            for name in check_exefs.MODULES:
                check_exefs.check_module(staged / 'ExeFS' / name,
                                         pins['update'][name], 'update/' + name)
            if before != fingerprint() or rewrite_exefs.sha256(dotnet) != dotnet_hash:
                raise ValueError('extraction sources or .NET executable changed')
            # Revalidate private inputs so mutations cannot silently yield a
            # result from a mixed base/update snapshot.
            preflight.check_inputs(inputs / 'base.nsp', inputs / 'update.nsp', inputs / 'prod.keys')
            image_hash = rewrite_exefs.sha256(image)
            if image_state(image) != image_before:
                raise ValueError('RomFS image changed during hashing')
            os.rename(image, result / 'RomFS.img')
            moved_state = image_state(result / 'RomFS.img')
            if moved_state[:4] != image_before[:4]:
                raise ValueError('RomFS image was replaced before publication')
            with (result / 'provenance.txt').open('x', encoding='utf-8') as record:
                record.write(f'LibHac SHA-256 {LIBHAC_SHA256}\n.NET executable SHA-256 {dotnet_hash}\n')
                record.write(f'RomFS image SHA-256 {image_hash}\n')
                for name, digest in sorted(before.items()):
                    record.write(f'{digest}  {name}\n')
            if shutil.disk_usage(work).free < DISK_RESERVE:
                raise ValueError('disk reserve reached before publication')
            if image_state(result / 'RomFS.img') != moved_state:
                raise ValueError('RomFS image changed before publication')
            target = out / 'result'
            if target.exists() or target.is_symlink():
                raise ValueError('output result unexpectedly exists')
            rewrite_exefs.rename_exclusive(result, target)
            published = True
    finally:
        if not published:
            try: out.rmdir()
            except OSError: pass
    return out / 'result'


def main(argv=None):
    # Default CLI remains disabled until an intact synthetic NCA and a
    # corruption of its authenticated data are both tested end to end.
    print('Experimental RomFS extraction CLI is disabled pending NCA integrity validation.',
          file=sys.stderr)
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
