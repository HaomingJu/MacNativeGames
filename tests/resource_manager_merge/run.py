#!/usr/bin/env python3
"""Build and run the literal-only ResourceManager regression with an installed .NET 10 SDK.

No SDK/package download or production publish. All generated files go into a new
directory below --output, which must be outside the checkout.
"""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def stop_child(child):
    if child.poll() is not None:
        return
    if os.name == 'posix':
        os.killpg(child.pid, signal.SIGTERM)
    else:
        child.terminate()
    try:
        child.wait(timeout=5)
    except subprocess.TimeoutExpired:
        if os.name == 'posix':
            os.killpg(child.pid, signal.SIGKILL)
        else:
            child.kill()
        child.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='external parent for a unique result directory')
    parser.add_argument('--dotnet', default='dotnet', help='installed dotnet executable or command name')
    parser.add_argument('--sdk-version', help='optional installed stable 10.0.x SDK; default is newest installed .NET 10')
    parser.add_argument('--timeout', type=int, default=120, help='seconds per subprocess, 1..600')
    args = parser.parse_args()
    if not 1 <= args.timeout <= 600:
        parser.error('--timeout must be 1..600')
    if args.sdk_version is not None and not re.fullmatch(r'10\.0\.\d+', args.sdk_version):
        parser.error('--sdk-version must name a stable 10.0.x SDK')
    output = args.output.expanduser().resolve()
    if output == REPO or output.is_relative_to(REPO):
        parser.error('--output must be outside the checkout')
    executable = shutil.which(args.dotnet)
    if executable is None:
        parser.error('installed dotnet executable not found; supply --dotnet (nothing is downloaded)')
    dotnet = Path(executable).resolve()
    output.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix='resource-manager-', dir=output))
    for name in ('tmp', 'cli', 'packages', 'obj', 'bin'):
        (run / name).mkdir()
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('DOTNET_', 'MSBUILD', 'NUGET_'))}
    env.update(DOTNET_ROOT=str(dotnet.parent), DOTNET_CLI_HOME=str(run / 'cli'),
               DOTNET_CLI_TELEMETRY_OPTOUT='1', DOTNET_NOLOGO='true',
               DOTNET_GENERATE_ASPNET_CERTIFICATE='false',
               DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE='1', MSBUILDDISABLENODEREUSE='1',
               NUGET_PACKAGES=str(run / 'packages'), TMPDIR=str(run / 'tmp'),
               TMP=str(run / 'tmp'), TEMP=str(run / 'tmp'))
    result = {
        'status': 'running', 'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'dotnet': str(dotnet), 'commands': [], 'gpu_used': False,
        'generate_aspnet_certificate': env['DOTNET_GENERATE_ASPNET_CERTIFICATE'],
        'input': 'self-authored resource registrations; no shader code or asset files',
    }

    def interrupted(signum, frame):
        raise KeyboardInterrupt('received signal ' + str(signum))

    previous_handlers = {sig: signal.signal(sig, interrupted) for sig in (signal.SIGINT, signal.SIGTERM)}

    def execute(label, argv):
        started = time.monotonic()
        row = {'label': label, 'argv': [str(x) for x in argv]}
        result['commands'].append(row)
        with (run / (label + '.stdout')).open('x', encoding='utf-8') as out, \
             (run / (label + '.stderr')).open('x', encoding='utf-8') as err:
            child = subprocess.Popen(row['argv'], cwd=run, env=env, stdout=out, stderr=err,
                                     start_new_session=(os.name == 'posix'))
            try:
                row['exit_code'] = child.wait(timeout=args.timeout)
                row['timed_out'] = False
            except subprocess.TimeoutExpired:
                stop_child(child)
                row.update(exit_code=child.returncode, timed_out=True)
            except BaseException:
                stop_child(child)
                raise
            finally:
                row['seconds'] = round(time.monotonic() - started, 3)
        if row['exit_code'] != 0 or row['timed_out']:
            raise RuntimeError(label + ' failed; inspect its stdout/stderr in the result directory')
        return (run / (label + '.stdout')).read_text(encoding='utf-8')

    try:
        sdks = execute('list_sdks', [dotnet, '--list-sdks'])
        installed = {m.group(1) for line in sdks.splitlines()
                     if (m := re.fullmatch(r'(10\.0\.\d+) \[.+\]', line.strip()))}
        if not installed:
            raise RuntimeError('no installed stable .NET 10 SDK; nothing is downloaded')
        selected = args.sdk_version or max(installed, key=lambda v: tuple(map(int, v.split('.'))))
        if selected not in installed:
            raise RuntimeError('requested .NET 10 SDK is not installed')
        # Scope SDK selection to this external run, leaving checkout/global configuration unchanged.
        (run / 'global.json').write_text(json.dumps({'sdk': {
            'version': selected, 'rollForward': 'disable', 'allowPrerelease': False,
        }}, indent=2) + '\n', encoding='utf-8')
        actual = execute('sdk_version', [dotnet, '--version']).strip()
        if actual != selected:
            raise RuntimeError('dotnet did not select the requested installed SDK')
        result['sdk_version'] = actual
        properties = [
            '-p:RegressionOutputRoot=' + str(run),
            '-p:BaseIntermediateOutputPath=' + str(run / 'obj') + os.sep,
            '-p:MSBuildProjectExtensionsPath=' + str(run / 'obj') + os.sep,
            '-p:OutputPath=' + str(run / 'bin') + os.sep,
            '-p:UseSharedCompilation=false', '-p:NuGetAudit=false',
        ]
        project = HERE / 'ResourceManagerMerge.csproj'
        execute('restore', [dotnet, 'restore', project, '--configfile', HERE / 'NuGet.Config',
                            '--disable-parallel', *properties])
        execute('build', [dotnet, 'build', project, '--no-restore', '--configuration', 'Release',
                          '-m:1', *properties])
        test_output = execute('test', [dotnet, run / 'bin/ResourceManagerMerge.dll'])
        summary = json.loads(test_output)
        if summary['failures'] != 0 or not summary['cases']:
            raise RuntimeError('regression assertions did not pass')
        result.update(status='passed', checks=summary['checks'], cases=len(summary['cases']), failures=0)
    except (Exception, KeyboardInterrupt) as exc:
        result.update(status='failed', error=type(exc).__name__ + ': ' + str(exc))
    finally:
        result['finished_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        (run / 'result.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({'status': result['status'], 'result': str(run / 'result.json'),
                          'sdk_version': result.get('sdk_version'), 'error': result.get('error')}))
        for sig, handler in previous_handlers.items():
            signal.signal(sig, handler)
    return 0 if result['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
