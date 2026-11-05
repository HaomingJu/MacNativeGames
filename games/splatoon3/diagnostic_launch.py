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
import time
from datetime import datetime, timezone
import replay_support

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


def child_env(cfg, state, hostseg_diag=False, cmdstat=False, record_path=None, replay_path=None, control_path=None,
              conservative_attachments=False, mac_focus_loss=None):
    """Allowlist rather than inheriting cloud sync, input scripts or profiles."""
    if mac_focus_loss not in (None, 'keep', 'notify'):
        raise ValueError('mac focus loss policy must be keep or notify')
    env = {'PATH': '/usr/bin:/bin', 'HOME': str(state), 'TMPDIR': str(state / 'temp'),
            'DM_ROOT': str(state), 'DM_SAVE': str(state / 'save'),
            'DM_TEMP': str(state / 'temp'), 'DM_ROMFS': cfg['romfs'],
            'DM_NVN_SHMAP': cfg['shader_map'], 'DM_MSL_DIR': cfg['metal'],
            'DM_WINDOW': '1', 'DM_AUDIO': '1', 'DM_LANG': 'zh-Hans'}
    if mac_focus_loss is not None:
        env['DM_MAC_FOCUS_LOSS'] = mac_focus_loss
    if hostseg_diag:
        env['DM_NVN_HOSTSEG_DIAG'] = '1'
    if cmdstat:
        env['DM_NVN_CMDSTAT'] = '1'
    if conservative_attachments:
        env['DM_NVN_UNWRITTEN_DC'] = '0'
    if record_path is not None:
        env['DM_REC'] = str(record_path)
    if replay_path is not None:
        env['DM_KEYS'] = '@' + str(replay_path)
    if control_path is not None:
        env['DM_CTL'] = str(control_path)
    return env


def summary(log_path, returncode, requested_exit):
    # No log lines, paths, guest content, register values, shader keys or save
    # contents are copied. The full private host log can include any of these.
    counts = {'save_commits': 0, 'red_diagnostics': 0, 'host_crash_markers': 0}
    command_memory_limit = False
    segment = None
    categories = None
    segment_samples = 0
    save_failures = 0
    segment_pattern = re.compile(
        r'host segment diagnostics: frame (\d+), lends this frame (\d+), peak lends/frame (\d+); '
        r'busy known (\d+) \((\d+) KB\), busy unknown (\d+) \((\d+) KB\), '
        r'free (\d+) \((\d+) KB\), reclaimed (\d+)')
    category_pattern = re.compile(
        r'host segment origin categories: outside recording (\d+), first-record (\d+), established recording (\d+)')
    segment_names = ('frame', 'lends_this_frame', 'peak_lends_per_frame', 'busy_known_segments',
                     'busy_known_kib', 'busy_unknown_segments', 'busy_unknown_kib',
                     'free_segments', 'free_kib', 'reclaimed_segments')
    with open(log_path, encoding='utf-8', errors='replace') as log:
        for line in log:
            counts['save_commits'] += bool(re.search(r'\bsave commit #\d+:', line))
            counts['red_diagnostics'] += '[RED]' in line
            counts['host_crash_markers'] += '[dm] CRASH sig=' in line
            save_failures += bool('[RED] save commit' in line or '[RED] save transaction:' in line)
            match = segment_pattern.search(line)
            if match:
                segment = dict(zip(segment_names, map(int, match.groups())))
                segment_samples += 1
                categories = None  # Only attach categories printed after this sample.
            match = category_pattern.search(line)
            if match and segment is not None:
                categories = dict(zip(('outside_recording', 'first_record', 'established_recording'),
                                      map(int, match.groups())))
            if 'NVN command memory: the game\'s pool is empty and host-lent segments reached' in line:
                command_memory_limit = True
    return {'tool': 'experimental manual test', 'exit_code': returncode,
            'requested_termination': requested_exit, 'counts': counts,
            'save_failure_diagnostics': save_failures,
            'host_segment_samples': segment_samples,
            'last_host_segment_sample': segment,
            'last_host_segment_origin_categories': categories,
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


def run(cfg, hostseg_diag=False, cmdstat=False, record=False, replay_name=None, timeout_seconds=None, save_test=False,
        conservative_attachments=False, mac_focus_loss=None):
    if sum((bool(record), replay_name is not None, bool(save_test))) > 1:
        raise ValueError('recording, replay and save test are mutually exclusive')
    if timeout_seconds is not None and (not (replay_name is not None or save_test) or not 1 <= timeout_seconds <= 3600):
        raise ValueError('a timeout from 1 to 3600 seconds is only valid for replay or save test')
    validate_config(cfg)
    state = prepare_state(cfg['state'])
    lock_path = state / '.launch-lock'
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        raise ValueError('another manual test is running')
    try:
        if already_running(cfg['host']):
            raise ValueError('the diagnostic host is already running')
        # Inheriting the lock prevents a dead launcher from permitting another
        # instance while its child is still using this save's work tree.
        recording = None
        recording_result = None
        replay_path = None
        control_path = None
        if record:
            recording = replay_support.create_recording(state, cfg)
        elif replay_name is not None:
            scratch, replay_path, snapshot, recording_result = replay_support.prepare_replay(state, cfg, replay_name)
            marker = scratch / '.identity'
            with marker.open('x', encoding='utf-8') as out:
                out.write(MARKER)
            marker.chmod(0o600)
            state = prepare_state(scratch)
            replay_support.copy_snapshot(snapshot, state / 'save')
        elif save_test:
            original_save = state / 'save'
            scratch = replay_support.prepare_save_test(state)
            marker = scratch / '.identity'
            with marker.open('x', encoding='utf-8') as out:
                out.write(MARKER)
            marker.chmod(0o600)
            state = prepare_state(scratch)
            replay_support.copy_snapshot(original_save, state / 'save')
            control_path = state / 'control.txt'
            with control_path.open('x', encoding='utf-8'):
                pass
            control_path.chmod(0o600)
        report = Path(tempfile.mkdtemp(prefix=datetime.now().strftime('%Y%m%d-%H%M%S-'), dir=state / 'reports'))
    except BaseException:
        os.close(fd)
        raise
    raw = report / 'host.log'
    started_at = datetime.now(timezone.utc)
    started_monotonic = time.monotonic()
    requested_exit = False
    timed_out = False
    forced_shutdown = False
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
            if recording is not None:
                print('操作正在录制；重放会从测试前的独立存档副本开始。', flush=True)
            if replay_path is not None:
                print('正在自动重放操作，使用单独的临时存档。', flush=True)
            if save_test:
                print('正在从现有测试存档的独立副本启动。', flush=True)
            try:
                child = subprocess.Popen(cmd, cwd=state, env=child_env(cfg, state, hostseg_diag, cmdstat,
                                                                     recording / 'input.txt' if recording else None,
                                                                     replay_path, control_path,
                                                                     conservative_attachments=conservative_attachments,
                                                                     mac_focus_loss=mac_focus_loss), stdout=log,
                                         stderr=subprocess.STDOUT, pass_fds=(fd,), start_new_session=True)
                try:
                    rc = child.wait(timeout=timeout_seconds)
                except subprocess.TimeoutExpired:
                    timed_out = True
                    try:
                        child.terminate()
                    except ProcessLookupError:
                        pass  # The host can exit between the timeout and signal.
                    try:
                        rc = child.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        forced_shutdown = True
                        try:
                            child.kill()
                        except ProcessLookupError:
                            pass
                        rc = child.wait()
            except OSError as exc:
                # Preserve startup failure in the private report too.
                log.write('Host startup failed: ' + str(exc) + '\n')
                rc = 127
            log.flush()
            os.fsync(log.fileno())
        result = summary(raw, rc, requested_exit)
        result['started_at_utc'] = started_at.isoformat()
        result['duration_seconds'] = round(time.monotonic() - started_monotonic, 1)
        result['host_segment_diagnostics_requested'] = bool(hostseg_diag)
        result['command_statistics_requested'] = bool(cmdstat)
        result['conservative_attachments_requested'] = bool(conservative_attachments)
        result['mac_focus_loss_requested'] = mac_focus_loss
        result['mode'] = 'record' if record else 'replay' if replay_name is not None else 'save_test' if save_test else 'manual'
        result['timed_out'] = timed_out
        result['forced_shutdown'] = forced_shutdown
        if replay_path is not None:
            result['source_route_may_be_incomplete'] = bool(recording_result.get('route_may_be_incomplete'))
            with raw.open(encoding='utf-8', errors='replace') as stream:
                result['replay_inputs_completed'] = any(
                    'DM_KEYS:' in line and 'frame steps were played' in line for line in stream)
        save_crash_section(raw, report)
        with (report / 'summary.json').open('x', encoding='utf-8') as out:
            json.dump(result, out, ensure_ascii=False, indent=2)
            out.write('\n')
        (report / 'summary.json').chmod(0o600)
        if recording is not None:
            input_file = recording / 'input.txt'
            input_recorded = input_file.is_file() and input_file.stat().st_size > 0
            metadata = {'exit_code': rc, 'host_crash_markers': result['counts']['host_crash_markers'],
                        'input_recorded': input_recorded,
                        'route_may_be_incomplete': rc != 0 or bool(result['counts']['host_crash_markers'])}
            with (recording / 'result.json').open('x', encoding='utf-8') as out:
                json.dump(metadata, out, indent=2)
                out.write('\n')
            (recording / 'result.json').chmod(0o600)
            print('录制编号：' + recording.name, flush=True)
            if not input_recorded:
                print('没有记录到可重放的操作。', flush=True)
            elif metadata['route_may_be_incomplete']:
                print('本次异常退出，操作记录的末尾可能不完整。', flush=True)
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
    parser.add_argument('--conservative-attachments', action='store_true',
                        help='disable unwritten-attachment discard optimization for a graphics comparison')
    parser.add_argument('--mac-focus-loss', choices=('keep', 'notify'),
                        help='override Mac application focus on key loss for a diagnostic comparison')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--record', action='store_true', help='capture inputs and a private pre-run save snapshot')
    mode.add_argument('--replay', metavar='RECORDING', help='replay a recording using a separate scratch save')
    mode.add_argument('--replay-latest', action='store_true', help='replay the most recent completed recording')
    mode.add_argument('--save-test', action='store_true', help='test a private copy of the current isolated save')
    parser.add_argument('--timeout', type=int, help='replay or save-test time limit in seconds (1 to 3600)')
    args = parser.parse_args()
    try:
        with args.config.open(encoding='utf-8') as stream:
            cfg = json.load(stream)
        replay = replay_support.latest_recording(Path(cfg['state'])) if args.replay_latest else args.replay
        return run(cfg, hostseg_diag=args.hostseg_diag, cmdstat=args.cmdstat,
                   record=args.record, replay_name=replay,
                   timeout_seconds=args.timeout if args.timeout is not None else (1200 if replay else 180 if args.save_test else None),
                   save_test=args.save_test, conservative_attachments=args.conservative_attachments,
                   mac_focus_loss=args.mac_focus_loss)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print('无法启动测试：' + str(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
