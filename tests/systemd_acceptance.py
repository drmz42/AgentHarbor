"""Opt-in full guard acceptance on a disposable Linux host with a user manager."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))
import resource_guard as guard
import agentharbor as ah
import host_inventory as inventory
import inventory_schedule as schedule
from types import SimpleNamespace
from kernel_acceptance import CPU, PIDS


def command(root, state, body, *options):
    return [sys.executable, str(SOURCE / 'agentharbor.py'), '--project', str(root),
            'guard', '--state-dir', str(state), 'run', '--cpu-percent', '25',
            '--memory-mib', '64', '--pids', '16', '--runtime-seconds', '15',
            *options, '--', sys.executable, '-c', body]


def receipt(result, expect_success=True):
    parsed = json.loads(result.stdout)
    if expect_success:
        assert result.returncode == 0 and parsed['state'] == 'finished', parsed
    return parsed


def run(root, state, body, *options, expect_success=True):
    result = subprocess.run(command(root, state, body, *options), text=True,
                            capture_output=True, timeout=40)
    return receipt(result, expect_success), result


def status(state):
    from contextlib import closing
    db, _ = guard.connect(state)
    with closing(db):
        return [dict(row) for row in db.execute('SELECT * FROM jobs ORDER BY seq')]


def await_file(path, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.is_file():
            return json.loads(path.read_text())
        time.sleep(0.1)
    raise AssertionError('Fixture payload did not create its marker')


def marker_body(start, end, delay=2):
    return ('import json,time;from pathlib import Path;'
            f'Path({str(start)!r}).write_text(json.dumps({{"start":time.monotonic()}}));'
            f'time.sleep({delay});'
            f'Path({str(end)!r}).write_text(json.dumps({{"end":time.monotonic()}}))')


def cleanup_units(rows):
    # Only identities obtained from this test's private queue; never a wildcard stop.
    for row in rows:
        unit = row['unit']
        if not re.fullmatch(r'agentharbor-[a-f0-9]{32}\.service', unit):
            raise AssertionError('Unexpected fixture unit identity')
        result = subprocess.run(['systemctl', '--user', 'show', unit, '--property=LoadState',
                                 '--property=ActiveState'], text=True, capture_output=True, timeout=5)
        fields = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
        if fields.get('LoadState') == 'not-found':
            continue
        if result.returncode != 0:
            raise AssertionError('Cannot inspect fixture unit; preservation required')
        if fields.get('ActiveState') not in ('inactive', 'failed'):
            subprocess.run(['systemctl', '--user', 'stop', unit], check=True, timeout=10,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def acceptance(root, state, report):
    report['current_case'] = 'backend-preflight'
    guard.backend_check()
    guard.initialize(state)
    policy = dict(guard.DEFAULT_POLICY, max_jobs=1, reserve_memory_mib=128, max_load_per_cpu=1000)
    (state / 'policy.json').write_text(json.dumps(policy) + '\n')
    report['policy'] = policy
    report['capacity'] = guard.sample()
    if report['capacity']['memory_available_mib'] < 256:
        raise AssertionError('Disposable host needs at least 256 MiB available')
    cases = report['cases']

    # The actual CLI and inner gate execute in a real transient user unit.
    payload = ('import json,sys;from pathlib import Path;'
               f'Path({str(root / "literal.json")!r}).write_text(json.dumps(sys.argv[1:]))')
    report['current_case'] = 'guard-run-and-literal-arguments'
    args = command(root, state, payload) + ['$LITERAL', 'two words']
    result = subprocess.run(args, text=True, capture_output=True, timeout=40)
    normal = receipt(result)
    assert json.loads((root / 'literal.json').read_text()) == ['$LITERAL', 'two words']
    cases.append({'case': 'guard-run-and-literal-arguments', 'passed': True, 'unit': normal['unit']})

    for name, body in [('cpu', CPU), ('pids', PIDS)]:
        report['current_case'] = name
        body = body.replace("sys.path.insert(0,'/source')", f'sys.path.insert(0,{str(SOURCE)!r})')
        _, result = run(root, state, body)
        # stdout from enrolled jobs intentionally streams to CLI stderr.
        metrics = next(json.loads(line) for line in result.stderr.splitlines() if line.startswith('{'))
        cases.append({'case': name, 'passed': True, 'metrics': metrics})

    report['current_case'] = 'memory-oom'
    marker = root / 'oom-start.json'
    body = ('from pathlib import Path;'
            f'Path({str(marker)!r}).write_text("{{}}");'
            'blocks=[]\nwhile True: blocks.append(bytearray(1024*1024))')
    oom, result = run(root, state, body, expect_success=False)
    assert marker.exists() and result.returncode != 0 and oom['state'] == 'finished'
    journal = subprocess.run(['journalctl', '--user-unit=' + oom['unit'], '--no-pager', '-n', '50',
                              '--output=json'], text=True, capture_output=True, timeout=10)
    messages = [json.loads(line).get('MESSAGE', '') for line in journal.stdout.splitlines() if line.startswith('{')]
    assert journal.returncode == 0 and any('oom' in message.lower() for message in messages), 'Missing exact-unit OOM evidence'
    cases.append({'case': 'memory-oom', 'passed': True, 'unit': oom['unit'], 'oom_journal_confirmed': True})

    report['current_case'] = 'runtime-limit'
    marker = root / 'timeout-start.json'
    body = ('import time;from pathlib import Path;'
            f'Path({str(marker)!r}).write_text("{{}}");time.sleep(30)')
    started = time.monotonic()
    timed, result = run(root, state, body, '--runtime-seconds', '2', expect_success=False)
    elapsed = time.monotonic() - started
    assert marker.exists() and result.returncode != 0 and timed['state'] == 'finished' and 1.5 <= elapsed < 12
    cases.append({'case': 'runtime-limit', 'passed': True, 'elapsed_seconds': round(elapsed, 3)})

    report['current_case'] = 'serialized-admission-and-defer'
    first_start, first_end = root / 'first-start.json', root / 'first-end.json'
    second_start, second_end = root / 'second-start.json', root / 'second-end.json'
    first = subprocess.Popen(command(root, state, marker_body(first_start, first_end)),
                             text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        await_file(first_start)
        deferred, result = run(root, state, 'print("must not run")', expect_success=False)
        assert result.returncode == 75 and deferred['state'] == 'cancelled' and deferred['reason'] == 'parallel-limit'
        second = subprocess.Popen(command(root, state, marker_body(second_start, second_end), '--wait-seconds', '15'),
                                  text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            out1, err1 = first.communicate(timeout=30)
            out2, err2 = second.communicate(timeout=30)
            receipt(subprocess.CompletedProcess([], first.returncode, out1, err1))
            receipt(subprocess.CompletedProcess([], second.returncode, out2, err2))
            assert await_file(second_start)['start'] >= await_file(first_end)['end']
            cases.append({'case': 'serialized-admission-and-defer', 'passed': True})
        finally:
            if second.poll() is None:
                second.kill(); second.communicate(timeout=5)
    finally:
        if first.poll() is None:
            first.kill(); first.communicate(timeout=5)

    # Kill only the exact CLI fixture we created. The enrolled unit remains bounded.
    report['current_case'] = 'interrupted-runner-preserves-reservation'
    start, end = root / 'interrupted-start.json', root / 'interrupted-end.json'
    interrupted = subprocess.Popen(command(root, state, marker_body(start, end), '--runtime-seconds', '5'),
                                   text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        await_file(start)
        interrupted.kill(); interrupted.wait(timeout=5)
        held, result = run(root, state, 'print("must not run")', expect_success=False)
        assert result.returncode == 75 and held['reason'] == 'parallel-limit'
        await_file(end)
        interrupted.communicate(timeout=10)
        cases.append({'case': 'interrupted-runner-preserves-reservation', 'passed': True})
    finally:
        if interrupted.poll() is None:
            interrupted.kill(); interrupted.communicate(timeout=5)

    report['current_case'] = 'journaled-pre-dispatch-recovery'
    pre_dispatch_acceptance(root, policy, cases)

    report['current_case'] = 'host-watch-hold-defers-admission'
    watch_hold_acceptance(root, state, cases)
    scheduled_acceptance(root, report)


def pre_dispatch_acceptance(root, policy, cases):
    state = root / 'recovery-guard'
    guard.initialize(state)
    (state / 'policy.json').write_text(json.dumps(policy) + '\n')
    marker = root / 'never-dispatched-payload'
    arguments = command(root, state, f"from pathlib import Path;Path({str(marker)!r}).write_text('unexpected')")[2:]
    # A real child exits after durable admission, before the dispatch marker.
    body = ('import os,sys;from pathlib import Path;'
            f'sys.path.insert(0,{str(SOURCE)!r});import agentharbor as ah,resource_guard as guard;'
            'guard.mark_dispatch=lambda db,job:os._exit(86);'
            f'args=ah.parser().parse_args({arguments!r});'
            f'guard.run(Path({str(root)!r}),Path({str(state)!r}),args)')
    child = subprocess.run([sys.executable, '-B', '-c', body], capture_output=True, timeout=40)
    assert child.returncode == 86 and not marker.exists(), 'Pre-dispatch fixture did not stop at the journal boundary'
    rows = status(state)
    assert len(rows) == 1 and rows[0]['state'] == 'launching' and rows[0]['dispatch_state'] == 'reserved-v1'
    identity = rows[0]['id']
    def recovery(action, *options):
        result = subprocess.run([sys.executable, '-B', str(SOURCE / 'agentharbor.py'),
            '--project', str(root), 'guard', '--state-dir', str(state), action, identity, *options],
            capture_output=True, text=True, timeout=15)
        assert result.returncode == 0, 'Recovery CLI refused the isolated pre-dispatch proof'
        return json.loads(result.stdout)
    plan = recovery('preview-recover')
    assert plan['eligible'] and plan['signals_sent'] is False
    done = recovery('recover', '--review', plan['review'])
    assert done['state'] == 'cancelled' and done['signals_sent'] is False and done['unit_changed'] is False
    assert status(state)[0]['reason'] == 'reviewed-never-dispatched' and not marker.exists()
    cases.append({'case': 'journaled-pre-dispatch-recovery', 'passed': True,
                  'never_dispatched': True, 'payload_ran': False,
                  'reservation_cancelled': True, 'signals_sent': False})


def watch_cli(state, *args):
    result = subprocess.run([sys.executable, str(SOURCE / 'agentharbor.py'), 'watch', '--state-dir', str(state), *args],
                            text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stdout[-500:]
    return json.loads(result.stdout)


def watch_hold_acceptance(root, _shared_state, cases):
    # Own queue: the interrupted-runner case deliberately keeps a reservation in the shared one.
    state = root / 'watch-guard'
    guard.initialize(state)
    policy = dict(guard.DEFAULT_POLICY, reserve_memory_mib=128, max_load_per_cpu=1000)
    (state / 'policy.json').write_text(json.dumps(policy) + '\n')
    # Force sustained pressure with an unreachable disk threshold, then release it.
    (state / 'watch.json').write_text(json.dumps({'trigger_samples': 1, 'clear_samples': 1,
                                                  'min_disk_free_mib': 10 ** 12}) + '\n')
    held = watch_cli(state, 'sample')
    assert held['hold'] and 'disk-low' in held['reasons'], held
    deferred, result = run(root, state, 'print("must not run")', expect_success=False)
    assert result.returncode == 75 and deferred['reason'] == 'host-pressure-hold', deferred
    preview = watch_cli(state, 'schedule-preview', '--minutes', '5')
    written = watch_cli(state, 'schedule-apply', '--minutes', '5', '--review', preview['review'])
    units = sorted(Path(written['directory']).iterdir())
    subprocess.run(['systemd-analyze', '--user', 'verify', *map(str, units)], check=True, capture_output=True, timeout=15)
    (state / 'watch.json').write_text(json.dumps({'trigger_samples': 1, 'clear_samples': 1,
                                                  'min_disk_free_mib': 0}) + '\n')
    cleared = watch_cli(state, 'sample')
    assert not cleared['hold'] and cleared['transition'] == 'clear', cleared
    try:
        normal, _ = run(root, state, 'print("admitted")')
    finally:
        cleanup_units(status(state))
    (state / 'watch.json').unlink()
    cases.append({'case': 'host-watch-hold-defers-admission', 'passed': True, 'unit': normal['unit'],
                  'units_verified': len(units), 'activated': False})


def scheduled_acceptance(root, report):
    report['current_case'] = 'timer-guarded-private-observation'
    report['scheduled_cleanup_complete'] = False
    project = root / 'scheduled-project'
    project.mkdir()
    ah.initialize(project)
    state = root / 'scheduled-guard'
    guard.initialize(state)
    policy = dict(guard.DEFAULT_POLICY, reserve_memory_mib=128, max_load_per_cpu=1000)
    (state / 'policy.json').write_text(json.dumps(policy) + '\n')
    planned = schedule.plan(project, 5, state)
    generated = schedule.execute(project, SimpleNamespace(action='apply', minutes=5,
                                 guard_state_dir=state, review=planned['review_token']))
    directory = Path(generated['directory'])
    units = list(generated['files'])
    timer = next(name for name in units if name.endswith('.timer'))
    service = next(name for name in units if name.endswith('.service'))
    assert all(re.fullmatch(r'agentharbor-inventory-[a-f0-9]{24}\.(timer|service)', name) for name in units)
    try:
        subprocess.run(['systemd-analyze', '--user', 'verify', *[str(directory / name) for name in units]],
                       check=True, capture_output=True, timeout=15)
        subprocess.run(['systemctl', '--user', 'link', *[str(directory / name) for name in units]],
                       check=True, capture_output=True, timeout=15)
        subprocess.run(['systemctl', '--user', 'start', timer], check=True, capture_output=True, timeout=10)
        path = project / '.agentharbor/inventory/observation.json'
        # Up to 60s initial delay + 60s accuracy + 120s service budget.
        cached = await_file(path, timeout=250)
        observed = inventory.observation(cached)
        deadline = time.monotonic() + 15
        rows = status(state)
        while not rows or rows[-1]['state'] != 'finished':
            assert time.monotonic() < deadline, 'Scheduled Guard job did not finish'
            time.sleep(0.1); rows = status(state)
        assert len(rows) == 1 and rows[0]['exit_code'] == 0
        assert not (path.parent / 'registry.json').exists()
        report['cases'].append({'case': 'timer-guarded-private-observation', 'passed': True,
                                'timer': timer, 'unit': rows[0]['unit'],
                                'snapshot_id': observed['snapshot_id'], 'registry_unchanged': True})
    except (OSError, ValueError, AssertionError, StopIteration, subprocess.SubprocessError) as exc:
        report['scheduled_failure'] = {'error_type': type(exc).__name__}
        try:
            result = subprocess.run(['systemctl', '--user', 'show', service,
                                     '--property=ActiveState', '--property=Result', '--property=ExecMainStatus'],
                                    text=True, capture_output=True, timeout=5)
            report['scheduled_failure']['service'] = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
            report['scheduled_failure']['queue'] = [{key: row.get(key) for key in ('state', 'reason', 'exit_code')}
                                                     for row in status(state)[:10]]
            journal = subprocess.run(['journalctl', '--user-unit=' + service, '--no-pager', '-n', '15', '--output=json'],
                                     text=True, capture_output=True, timeout=5)
            errors = []
            for line in journal.stdout.splitlines():
                try:
                    message = json.loads(line).get('MESSAGE', '')
                    value = json.loads(message)
                    if isinstance(value, dict) and value.get('command') in ('guard', 'inventory') and re.fullmatch('[A-Za-z]{1,40}', str(value.get('error', ''))):
                        errors.append({'command': value['command'], 'error': value['error']})
                except (ValueError, TypeError):
                    continue
            report['scheduled_failure']['cli_errors'] = errors[:10]
        except (OSError, ValueError, subprocess.SubprocessError):
            report['scheduled_failure']['diagnostics'] = 'unavailable'
        raise
    finally:
        # Exact fixture identities only; failure preserves the fixture for review.
        subprocess.run(['systemctl', '--user', 'stop', timer, service], check=True,
                       capture_output=True, timeout=15)
        cleanup_units(status(state))
        subprocess.run(['systemctl', '--user', 'disable', timer, service], check=True,
                       capture_output=True, timeout=15)
        subprocess.run(['systemctl', '--user', 'daemon-reload'], check=True,
                       capture_output=True, timeout=15)
        report['scheduled_cleanup_complete'] = True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--disposable-host', action='store_true', required=True,
                        help='Explicit acknowledgement: this creates and may stop its own user units')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.error('Refusing to overwrite evidence')
    if not args.output.parent.is_dir():
        parser.error('Evidence parent directory must already exist')
    report = {'schema_version': 1, 'scope': 'real systemd user manager and guard CLI', 'cases': [],
              'python': sys.version.split()[0], 'guard_sha256': hashlib.sha256((SOURCE / 'resource_guard.py').read_bytes()).hexdigest(),
              'cli_sha256': hashlib.sha256((SOURCE / 'agentharbor.py').read_bytes()).hexdigest(),
              'runner_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'schedule_sha256': hashlib.sha256((SOURCE / 'inventory_schedule.py').read_bytes()).hexdigest(),
              'inventory_sha256': hashlib.sha256((SOURCE / 'host_inventory.py').read_bytes()).hexdigest(),
              'executable_sha256': schedule.executable_fingerprints(SOURCE),
              'candidate': os.environ.get('GITHUB_SHA', 'local-unpinned'), 'passed': False}
    try:
        root = Path(tempfile.mkdtemp(prefix='agentharbor-systemd-')); state = root / 'guard'
        try:
            acceptance(root, state, report)
            report['passed'] = True
        except (OSError, ValueError, AssertionError, StopIteration, subprocess.SubprocessError):
            report['failure_case'] = report.get('current_case', 'bootstrap')
            raise
        finally:
            safe = False
            try:
                if (state / 'queue.sqlite3').is_file():
                    cleanup_units(status(state))
                if report.get('scheduled_cleanup_complete') is False:
                    raise AssertionError('Scheduled fixture cleanup unproven; preserve its data')
                safe = True
            finally:
                report['fixture_retained'] = not safe
                if safe:
                    shutil.rmtree(root)
    except (OSError, ValueError, AssertionError, StopIteration, subprocess.SubprocessError) as exc:
        report['passed'] = False
        report['failure_type'] = type(exc).__name__
        report.setdefault('failure_case', report.get('current_case', 'bootstrap'))
        print('Systemd acceptance failed: ' + type(exc).__name__, file=sys.stderr)
    finally:
        with args.output.open('x') as handle:
            json.dump(report, handle, indent=2); handle.write('\n')
    print(json.dumps({'passed': report['passed'], 'cases': len(report['cases']), 'evidence': str(args.output)}))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
