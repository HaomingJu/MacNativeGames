"""Private, isolated input recordings for experimental offline replay."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile

RECORDING_NAME = re.compile(r'recording-[a-zA-Z0-9_-]{6,64}\Z')


def _outside_git(path):
    resolved = path.resolve(strict=True)
    if any((p / '.git').exists() or (p / '.git').is_symlink()
           for p in (resolved, *resolved.parents)):
        raise ValueError('recordings and replay saves must stay outside Git worktrees')


def _safe_dir(parent, name):
    p = parent / name
    if p.is_symlink():
        raise ValueError('private recording directory is a symlink')
    p.mkdir(mode=0o700, exist_ok=True)
    st = p.stat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
        raise ValueError('invalid private recording directory')
    return p


def _copy_regular_tree(source, destination):
    """Copy a private snapshot without following symbolic links or devices."""
    if source.is_symlink() or not source.is_dir():
        raise ValueError('invalid source save directory')
    for root, dirs, files in os.walk(source, followlinks=False):
        for name in dirs + files:
            p = Path(root) / name
            mode = p.lstat().st_mode
            if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                raise ValueError('save contains a symlink or unsupported file')
    shutil.copytree(source, destination, dirs_exist_ok=True)


def _digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _input_identity(cfg):
    """Identify shared assets without exposing their bytes or hashing the image."""
    image = Path(cfg['romfs']).stat()
    modules = Path(cfg['modules'])
    return {'romfs': [image.st_dev, image.st_ino, image.st_size, image.st_mtime_ns],
            'shader_map_sha256': _digest(Path(cfg['shader_map'])),
            'modules': {name: _digest(modules / name)
                        for name in ('main.patched.bin', 'sdk.patched.bin')},
            'metal_directory': str(Path(cfg['metal']).resolve(strict=True))}


def create_recording(state, cfg):
    """Snapshot the pre-run save under the locked private test namespace."""
    _outside_git(state)
    root = _safe_dir(state, 'recordings')
    session = Path(tempfile.mkdtemp(prefix='recording-', dir=root))
    session.chmod(0o700)
    _copy_regular_tree(state / 'save', session / 'start-save')
    metadata = {'version': 1, 'inputs': _input_identity(cfg),
                'recorded_host_sha256': _digest(Path(cfg['host']))}
    with (session / 'manifest.json').open('x', encoding='utf-8') as out:
        json.dump(metadata, out, indent=2)
        out.write('\n')
    (session / 'manifest.json').chmod(0o600)
    return session


def prepare_replay(state, cfg, recording_name):
    """Create a distinct scratch namespace; never modify the recording or live save."""
    _outside_git(state)
    if not RECORDING_NAME.fullmatch(recording_name):
        raise ValueError('invalid recording identifier')
    recordings = state / 'recordings'
    session = recordings / recording_name
    if recordings.is_symlink() or session.is_symlink() or not session.is_dir():
        raise ValueError('recording does not exist or is not a private directory')
    manifest, route, result, snapshot = (session / 'manifest.json', session / 'input.txt',
                                         session / 'result.json', session / 'start-save')
    if any(p.is_symlink() or not p.is_file() for p in (manifest, route, result)):
        raise ValueError('recording is incomplete')
    if not 0 < route.stat().st_size <= 16 * 1024 * 1024:
        raise ValueError('recorded input is empty or too large')
    metadata = json.loads(manifest.read_text(encoding='utf-8'))
    result_metadata = json.loads(result.read_text(encoding='utf-8'))
    if not isinstance(result_metadata, dict) or result_metadata.get('input_recorded') is not True:
        raise ValueError('recording did not produce input')
    if not isinstance(metadata, dict) or metadata.get('version') != 1 or metadata.get('inputs') != _input_identity(cfg):
        raise ValueError('game inputs changed since the recording')
    replays = _safe_dir(state, 'replays')
    scratch = Path(tempfile.mkdtemp(prefix='replay-', dir=replays))
    scratch.chmod(0o700)
    return scratch, route, snapshot, result_metadata


def latest_recording(state):
    """Select a completed recording without trusting a user-supplied path."""
    _outside_git(state)
    root = state / 'recordings'
    if root.is_symlink() or not root.is_dir():
        raise ValueError('no completed input recording is available')
    candidates = []
    for session in root.iterdir():
        if not RECORDING_NAME.fullmatch(session.name) or session.is_symlink() or not session.is_dir():
            continue
        result, route, manifest = session / 'result.json', session / 'input.txt', session / 'manifest.json'
        if any(p.is_symlink() or not p.is_file() for p in (result, route, manifest)):
            continue
        try:
            data = json.loads(result.read_text(encoding='utf-8'))
            if isinstance(data, dict) and data.get('input_recorded') is True and route.stat().st_size:
                candidates.append((result.stat().st_mtime_ns, session.name))
        except (OSError, ValueError):
            continue
    if not candidates:
        raise ValueError('no completed input recording is available')
    return max(candidates)[1]


def copy_snapshot(snapshot, target):
    if any(target.iterdir()):
        raise ValueError('replay save must start empty')
    _copy_regular_tree(snapshot, target)


def prepare_save_test(state):
    """Create an empty private scratch namespace for a copy of the current save."""
    _outside_git(state)
    root = _safe_dir(state, 'replays')
    scratch = Path(tempfile.mkdtemp(prefix='save-test-', dir=root))
    scratch.chmod(0o700)
    return scratch
