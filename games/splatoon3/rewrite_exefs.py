#!/usr/bin/env python3
"""Validate private original NSOs and experimentally rewrite update modules.

This is not an application builder or a claim that the game runs correctly.
"""
import argparse
import ctypes
import errno
import hashlib
import importlib.metadata
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

import check_exefs

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
REWRITER = HERE / 'runtime/tools/patch_nso.py'
PROFILE = '0100C2500FC20000'
REWRITE_MODULES = ('main', 'sdk')
REQUIRED_SUFFIXES = ('patched.bin', 'fixups.tsv', 'gates.tsv', 'sites.tsv',
                     'cuts.tsv', 'obs.tsv', 'changed.tsv')


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as source:
        while block := source.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def require_external_output(path):
    """Do not put game-derived files in this checkout or another Git worktree."""
    out = path.expanduser().absolute()
    parent = out.parent.resolve(strict=True)
    if not parent.is_dir():
        raise ValueError('output parent must be an existing directory')
    out = parent / out.name
    if out == REPO or REPO in out.parents:
        raise ValueError('output must be outside the repository')
    if any((part / '.git').exists() or (part / '.git').is_symlink()
           for part in (parent, *parent.parents)):
        raise ValueError('output must be outside Git worktrees')
    return out


def snapshot_module(source, destination, expected):
    """Copy a regular input to an exclusively created, read-only private file."""
    with source.open('rb') as src:
        before = os.fstat(src.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise ValueError('an input module is not a regular file')
        if before.st_size != expected['size']:
            raise ValueError('an input module size does not match the pinned version')
        with destination.open('xb') as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)
        after = os.fstat(src.fileno())
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
                after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
            raise ValueError('an input module changed during snapshot')
    destination.chmod(0o400)


def source_fingerprints():
    """Record local rewriter sources and profile, including matcher and rules."""
    tools = HERE / 'runtime/tools'
    games = HERE / 'runtime/games'
    profile = games / PROFILE
    if any(path.parent.name != PROFILE for path in games.glob('*/patches.py')):
        raise ValueError('unexpected extra game patch rules in the local runtime')
    files = (sorted(tools.glob('*.py')) + sorted(games.glob('*.py')) +
             sorted(profile.glob('*')) + [HERE / 'check_exefs.py',
                                         HERE / 'rewrite_exefs.py',
                                         check_exefs.MANIFEST])
    for path in files:
        if path.is_symlink() or not path.is_file():
            raise ValueError('rewriter source or profile is not a regular local file')
    return {str(path.relative_to(HERE)): sha256(path) for path in files}


def clean_env():
    """Do not inherit external profiles, custom patch options or Python paths."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith('DM_') and not k.startswith('PYTHON')}
    env['DM_GAME'] = PROFILE
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    return env


def rename_exclusive(source, target):
    """Publish atomically without replacing a path created concurrently."""
    if sys.platform != 'darwin':
        raise OSError(errno.ENOTSUP, 'exclusive directory publish requires macOS')
    libc = ctypes.CDLL(None, use_errno=True)
    rename = libc.renamex_np
    rename.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    if rename(os.fsencode(source), os.fsencode(target), 0x00000004) != 0:
        number = ctypes.get_errno()
        raise OSError(number, os.strerror(number), str(target))


def rewrite(base, update, output, pins=None, runner=subprocess.run):
    """Build privately and publish only a complete, validated result directory."""
    out = require_external_output(output)
    # mkdir is exclusive: existing directories, files and symlinks are untouched.
    out.mkdir(mode=0o700)
    published = False
    try:
        sources_before = source_fingerprints()
        if not sources_before or not REWRITER.is_file():
            raise ValueError('local rewriter sources are missing')
        pins = check_exefs.load_manifest() if pins is None else pins
        with tempfile.TemporaryDirectory(prefix='.working-', dir=out) as temp:
            work = Path(temp)
            snap = work / 'snapshot'
            result = work / 'result'
            snap.mkdir(mode=0o700)
            result.mkdir(mode=0o700)
            for role, source_dir in (('base', base), ('update', update)):
                (snap / role).mkdir(mode=0o700)
                for name in check_exefs.MODULES:
                    snapshot_module(source_dir / name, snap / role / name,
                                    pins[role][name])
            # Validate snapshots, not merely the mutable paths supplied by caller.
            check_exefs.check_exefs(snap / 'base', snap / 'update', pins)
            if sources_before != source_fingerprints():
                raise ValueError('rewriter sources or profile changed during build')
            for name in REWRITE_MODULES:
                check_exefs.check_module(snap / 'update' / name,
                                         pins['update'][name], 'update/' + name)
                with (result / (name + '.rewrite.log')).open('xb') as log:
                    child = runner([sys.executable, '-u', str(REWRITER),
                                    str(snap / 'update' / name), str(result), name],
                                   cwd=str(HERE), env=clean_env(), stdout=log,
                                   stderr=subprocess.STDOUT, check=False)
                if child.returncode:
                    raise ValueError(f'{name}: rewriter failed with exit code {child.returncode}')
                if b'[RED]' in (result / (name + '.rewrite.log')).read_bytes():
                    raise ValueError(f'{name}: rewriter reported an unresolved error')
                check_exefs.check_module(snap / 'update' / name,
                                         pins['update'][name], 'update/' + name)
                for suffix in REQUIRED_SUFFIXES:
                    if not (result / (name + '.' + suffix)).is_file():
                        raise ValueError(f'{name}: missing rewriter output {suffix}')
            check_exefs.check_exefs(snap / 'base', snap / 'update', pins)
            if sources_before != source_fingerprints():
                raise ValueError('rewriter sources or profile changed during build')
            # Keep the rewriter's own build_src.sha256 plus hashes of its output
            # and the profile. These are private build records, not version pins.
            if not (result / 'build_src.sha256').is_file():
                raise ValueError('rewriter source fingerprint is missing')
            with (result / 'source-extra.sha256').open('x') as record:
                for path, digest in sources_before.items():
                    record.write(f'{digest}  {path}\n')
            with (result / 'input.sha256').open('x') as record:
                for role in check_exefs.ROLES:
                    for name in check_exefs.MODULES:
                        record.write(f"{pins[role][name]['sha256']}  {role}/{name}\n")
            with (result / 'toolchain.txt').open('x') as record:
                record.write(f'Python: {sys.version.split()[0]}\n')
                for name in ('capstone', 'lz4'):
                    try: version = importlib.metadata.version(name)
                    except importlib.metadata.PackageNotFoundError: version = 'not installed'
                    record.write(f'{name}: {version}\n')
                record.write(f'profile: {PROFILE}\nmodules: {" ".join(REWRITE_MODULES)}\n')
            files = sorted(p for p in result.iterdir() if p.is_file())
            with (result / 'output.sha256').open('x') as record:
                for path in files:
                    record.write(f'{sha256(path)}  {path.name}\n')
            # Parent is a newly reserved private directory. Refuse an unexpected
            # pre-existing final path rather than overwrite or merge its contents.
            target = out / 'result'
            if target.exists() or target.is_symlink():
                raise ValueError('output result unexpectedly exists')
            rename_exclusive(result, target)
            published = True
    finally:
        if not published:
            # Never recursively remove the caller's directory: only remove the
            # empty directory we created, leaving any unexpected contents alone.
            try: out.rmdir()
            except OSError: pass
    return out / 'result'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-exefs', required=True, type=Path)
    parser.add_argument('--update-exefs', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path,
                        help='new directory outside all Git worktrees')
    args = parser.parse_args(argv)
    try:
        result = rewrite(args.base_exefs, args.update_exefs, args.output)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f'rewrite failed: {error}', file=sys.stderr)
        return 1
    print(f'Experimental rewritten modules: {result}')
    print('This does not build an app or establish game compatibility.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
