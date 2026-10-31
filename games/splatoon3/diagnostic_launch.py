#!/usr/bin/env python3
"""Launch an existing experimental host with isolated saves and private logs.

This is a local diagnostic tool, not an installer or a supported game build.
The private configuration is never committed and does not contain keys.
"""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

MARKER = 'Splatoon 3 isolated manual test v1\n'


def prepare_state(path):
    """Create a new private namespace or reopen one explicitly owned by us."""
    path = Path(path)
    if not path.is_absolute() or path.is_symlink():
        raise ValueError('state path must be an absolute, non-symlink path')
    try:
        path.mkdir(mode=0o700)
        created = True
    except FileExistsError:
        created = False
    if not path.is_dir() or path.stat().st_uid != os.getuid():
        raise ValueError('invalid state directory')
    marker = path / '.identity'
    if created:
        with marker.open('x', encoding='utf-8') as stream:
            stream.write(MARKER)
        marker.chmod(0o600)
    elif marker.is_symlink() or not marker.is_file() or marker.read_text(encoding='utf-8') != MARKER:
        raise ValueError('existing state directory is not a recognised test namespace')
    for name in ('save', 'temp', 'reports'):
        folder = path / name
        if folder.is_symlink():
            raise ValueError('state directory contains a symlink')
        folder.mkdir(mode=0o700, exist_ok=True)
        if not folder.is_dir() or folder.stat().st_uid != os.getuid():
            raise ValueError('invalid state subdirectory')
    return path


def child_env(cfg, state, hostseg_diag=False, cmdstat=False):
    """Allowlist rather than inheriting cloud sync, input scripts or profiles."""
    env = {'PATH': '/usr/bin:/bin', 'HOME': str(state), 'TMPDIR': str(state / 'temp'),
            'DM_ROOT': str(state), 'DM_SAVE': str(state / 'save'),
            'DM_TEMP': str(state / 'temp'), 'DM_ROMFS': cfg['romfs'],
            'DM_NVN_SHMAP': cfg['shader_map'], 'DM_MSL_DIR': cfg['metal'],
            'DM_WINDOW': '1', 'DM_AUDIO': '1', 'DM_LANG': 'zh-Hans'}
    if hostseg_diag:
        env['DM_NVN_HOSTSEG_DIAG'] = '1'
    if cmdstat:
        env['DM_NVN_CMDSTAT'] = '1'
    return env


def summary(log_path, returncode, requested_exit):
    # No log lines, paths, guest content, register values, shader keys or save
    # contents are copied. The full private host log can include any of these.
    counts = {'save_commits': 0, 'red_diagnostics': 0, 'host_crash_markers': 0}
    command_memory_limit = False
    with open(log_path, encoding='utf-8', errors='replace') as log:
        for line in log:
            counts['save_commits'] += bool(re.search(r'\bsave commit #\d+:', line))
            counts['red_diagnostics'] += '[RED]' in line
            counts['host_crash_markers'] += '[dm] CRASH sig=' in line
            if 'NVN command memory: the game\'s pool is empty and host-lent segments reached' in line:
                command_memory_limit = True
    return {'tool': 'experimental manual test', 'exit_code': returncode,
            'requested_termination': requested_exit, 'counts': counts,
            'command_memory_limit_reported': command_memory_limit,
            'limitations': 'A clean exit or a commit does not prove saved progress or gameplay correctness.'}


def save_crash_section(log_path, report):
    """Preserve host-produced crash diagnostics separately, in the private folder."""
    output = None
    try:
        with open(log_path, encoding='utf-8', errors='replace') as log:
            for line in log:
                if output is None and '[dm] CRASH sig=' in line:
                    output = (report / 'host-crash.log').open('x', encoding='utf-8')
                    (report / 'host-crash.log').chmod(0o600)
                if output is not None:
                    output.write(line)
    finally:
        if output is not None:
            output.close()


def validate_config(cfg):
    if set(cfg) != {'state', 'host', 'modules', 'romfs', 'shader_map', 'metal'}:
        raise ValueError('invalid configuration')
    for name in cfg:
        if not isinstance(cfg[name], str) or not Path(cfg[name]).is_absolute():
            raise ValueError('configuration paths must be absolute')
    if not Path(cfg['host']).is_file() or not os.access(cfg['host'], os.X_OK):
        raise ValueError('host executable is missing')
    for name in ('romfs', 'shader_map'):
        if not Path(cfg[name]).is_file():
            raise ValueError(f'{name} is missing')
    if not Path(cfg['metal']).is_dir() or not Path(cfg['modules']).is_dir():
        raise ValueError('shader or module directory is missing')
    for name in ('main.patched.bin', 'sdk.patched.bin'):
        if not (Path(cfg['modules']) / name).is_file():
            raise ValueError('required module is missing')


def already_running(host):
    # Avoid a second instance of this particular diagnostic host even when
    # another launcher used a different state directory.
    listing = subprocess.check_output(['/bin/ps', '-axo', 'command'], text=True)
    return any(line.strip().startswith(host + ' ') for line in listing.splitlines())


def run(cfg, hostseg_diag=False, cmdstat=False):
    validate_config(cfg)
    state = prepare_state(cfg['state'])
    lock_path = state / '.launch-lock'
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        raise ValueError('another manual test is running')
    if already_running(cfg['host']):
        os.close(fd)
        raise ValueError('the diagnostic host is already running')
    # Inheriting the lock prevents a dead launcher from permitting another
    # instance while its child is still using this save's work tree.
    report = Path(tempfile.mkdtemp(prefix=datetime.now().strftime('%Y%m%d-%H%M%S-'), dir=state / 'reports'))
    raw = report / 'host.log'
    requested_exit = False
    child = None
    old_handlers = {}
    def terminate(_signum, _frame):
        nonlocal requested_exit
        requested_exit = True
        if child is not None and child.poll() is None:
            child.terminate()
    try:
        for sig in (signal.SIGINT, signal.SIGTERM):
            old_handlers[sig] = signal.signal(sig, terminate)
        with raw.open('x', encoding='utf-8') as log:
            raw.chmod(0o600)
            # sandbox-exec denies network to the executable and its children.
            cmd = ['/usr/bin/sandbox-exec', '-p', '(version 1) (allow default) (deny network*)',
                   cfg['host'], cfg['modules'], 'main', 'sdk']
            print('测试正在启动。要结束测试，请回到此窗口按 Control-C。', flush=True)
            print('报告目录：' + str(report), flush=True)
            print('日志保存在本机，可能包含游戏或个人信息；请勿直接公开分享。', flush=True)
            try:
                child = subprocess.Popen(cmd, cwd=state, env=child_env(cfg, state, hostseg_diag, cmdstat), stdout=log,
                                         stderr=subprocess.STDOUT, pass_fds=(fd,), start_new_session=True)
                rc = child.wait()
            except OSError as exc:
                # Preserve startup failure in the private report too.
                log.write('Host startup failed: ' + str(exc) + '\n')
                rc = 127
            log.flush()
            os.fsync(log.fileno())
        result = summary(raw, rc, requested_exit)
        save_crash_section(raw, report)
        with (report / 'summary.json').open('x', encoding='utf-8') as out:
            json.dump(result, out, ensure_ascii=False, indent=2)
            out.write('\n')
        (report / 'summary.json').chmod(0o600)
        if result['command_memory_limit_reported']:
            print('检测到图形命令内存达到上限。请将本次测试时间告诉 Codex。', flush=True)
        elif rc != 0 or result['counts']['host_crash_markers']:
            print('检测到异常退出，日志已保存在本机。', flush=True)
        print('测试已结束。请把上面的报告目录告诉 Codex。', flush=True)
        return rc
    finally:
        for sig, handler in old_handlers.items():
            signal.signal(sig, handler)
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    parser.add_argument('--hostseg-diag', action='store_true',
                        help='enable aggregate command-segment diagnostics in an instrumented host')
    parser.add_argument('--cmdstat', action='store_true',
                        help='record command usage statistics; may affect performance')
    args = parser.parse_args()
    try:
        with args.config.open(encoding='utf-8') as stream:
            return run(json.load(stream), hostseg_diag=args.hostseg_diag, cmdstat=args.cmdstat)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print('无法启动测试：' + str(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
