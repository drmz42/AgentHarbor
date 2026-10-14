"""Read-only validation of CI report scope and source compatibility, not provenance."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import inventory_schedule as schedule

SOURCE = Path(__file__).resolve().parents[1]
CASES = {'guard-run-and-literal-arguments', 'cpu', 'pids', 'memory-oom', 'runtime-limit',
         'serialized-admission-and-defer', 'interrupted-runner-preserves-reservation',
         'timer-guarded-private-observation', 'host-watch-hold-defers-admission',
         'journaled-pre-dispatch-recovery'}


def validate(report, candidate):
    if report.get('candidate') != candidate or report.get('schema_version') != 1:
        raise ValueError('Candidate or schema mismatch')
    if report.get('passed') is not True or report.get('fixture_retained') is not False:
        raise ValueError('Acceptance or fixture cleanup was not confirmed')
    if report.get('scope') != 'real systemd user manager and guard CLI':
        raise ValueError('Incorrect acceptance scope')
    for file, field in [('resource_guard.py', 'guard_sha256'), ('agentharbor.py', 'cli_sha256'),
                        ('tests/systemd_acceptance.py', 'runner_sha256'),
                        ('inventory_schedule.py', 'schedule_sha256'), ('host_inventory.py', 'inventory_sha256')]:
        if hashlib.sha256((SOURCE / file).read_bytes()).hexdigest() != report.get(field):
            raise ValueError('Source mismatch: ' + file)
    if report.get('executable_sha256') != schedule.executable_fingerprints(SOURCE):
        raise ValueError('Executable dependency source mismatch')
    rows = report.get('cases', [])
    if not isinstance(rows, list) or len(rows) != len(CASES):
        raise ValueError('Incomplete case coverage')
    cases = {row['case']: row for row in rows}
    if set(cases) != CASES or any(row.get('passed') is not True for row in rows):
        raise ValueError('Missing, duplicate or failing case')
    cpu = cases['cpu']['metrics']
    for field in ('cpu_seconds', 'wall_seconds', 'throttled_periods'):
        value = cpu[field]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise ValueError('Invalid CPU metrics')
    if cpu['wall_seconds'] <= 0 or cpu['cpu_seconds'] / cpu['wall_seconds'] >= 0.5 or cpu['throttled_periods'] <= 0:
        raise ValueError('CPU throttling not confirmed')
    pids = cases['pids']['metrics']
    if not 0 <= pids['started_threads'] <= 15 or pids['kernel_pid_limit_hits'] <= 0:
        raise ValueError('PID limit not confirmed')
    if cases['memory-oom'].get('oom_journal_confirmed') is not True:
        raise ValueError('OOM evidence not confirmed')
    if not 1.5 <= cases['runtime-limit']['elapsed_seconds'] < 12:
        raise ValueError('Runtime limit not confirmed')
    recovery = cases['journaled-pre-dispatch-recovery']
    if (recovery.get('never_dispatched') is not True or recovery.get('payload_ran') is not False
            or recovery.get('reservation_cancelled') is not True or recovery.get('signals_sent') is not False):
        raise ValueError('Pre-dispatch recovery preservation proof incomplete')
    scheduled = cases['timer-guarded-private-observation']
    if report.get('scheduled_cleanup_complete') is not True or scheduled.get('registry_unchanged') is not True:
        raise ValueError('Scheduled observation preservation/cleanup not confirmed')
    if not re.fullmatch(r'agentharbor-inventory-[a-f0-9]{24}\.timer', scheduled.get('timer', '')) or not re.fullmatch(r'agentharbor-[a-f0-9]{32}\.service', scheduled.get('unit', '')) or not re.fullmatch('[a-f0-9]{64}', scheduled.get('snapshot_id', '')):
        raise ValueError('Scheduled observation identities are invalid')
    return {'compatible': True, 'candidate': candidate, 'cases': len(cases),
            'provenance': 'Must separately verify the private Actions run and original artifact.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--candidate', required=True)
    args = parser.parse_args()
    if not re.fullmatch(r'[a-f0-9]{40}', args.candidate):
        parser.error('Full candidate SHA required')
    try:
        if args.report.stat().st_size > 2 * 1024 * 1024:
            raise ValueError('Report exceeds size limit')
        print(json.dumps(validate(json.loads(args.report.read_text()), args.candidate)))
        return 0
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'compatible': False, 'error_type': type(exc).__name__}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
