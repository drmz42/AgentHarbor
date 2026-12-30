"""Opt-in per-user admission and cgroup-limited command execution. No daemon install."""
from contextlib import closing
import json
import hashlib
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid

DEFAULT_POLICY = {'max_jobs': 2, 'reserve_memory_mib': 512, 'cpu_budget_percent': 75,
                  'max_load_per_cpu': 1.0, 'default_memory_mib': 256,
                  'default_cpu_percent': 50, 'default_pids': 128, 'default_runtime_seconds': 600}


def validate_policy(policy):
    if set(policy) != set(DEFAULT_POLICY):
        raise ValueError('Guard policy keys must match the documented schema')
    for key, value in policy.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError('Guard policy values must be finite numbers')
        if key != 'reserve_memory_mib' and value <= 0 or value < 0:
            raise ValueError('Invalid guard policy value: ' + key)
        if key not in ('cpu_budget_percent', 'max_load_per_cpu') and not isinstance(value, int):
            raise ValueError('Integer required for ' + key)
    if policy['cpu_budget_percent'] > 100 or policy['max_jobs'] > 100:
        raise ValueError('CPU budget must be <=100 percent of effective capacity; max_jobs <=100')
    return policy


def cgroup_path(proc=Path('/proc'), mount=Path('/sys/fs/cgroup')):
    line = next((line for line in (proc / 'self/cgroup').read_text().splitlines()
                 if line.startswith('0::')), None)
    if line is None:
        raise ValueError('A unified cgroup v2 hierarchy is required')
    path = (mount / line[3:].lstrip('/')).resolve()
    if not path.is_relative_to(mount.resolve()):
        raise ValueError('Unsupported cgroup namespace path')
    return path


def controller_limit(group, name, controller, mount):
    """Skip an absent local interface only with readable proof of inactivity."""
    try:
        return (group / name).read_text().strip()
    except FileNotFoundError:
        if group == mount.resolve():
            # The true hierarchy root has no per-root max interface; namespace
            # roots exposing a bound are read above just like other groups.
            return None
        enabled = set((group.parent / 'cgroup.subtree_control').read_text().split())
        available = set((group / 'cgroup.controllers').read_text().split())
        if controller in enabled or controller in available:
            raise ValueError('Controller is enabled but its limit interface is missing')
        return None


def sample(proc=Path('/proc'), mount=Path('/sys/fs/cgroup')):
    """Conservative host/ancestor headroom. Missing data refuses admission."""
    values = {}
    for line in (proc / 'meminfo').read_text().splitlines():
        key, rest = line.split(':', 1)
        if key in ('MemTotal', 'MemAvailable'):
            values[key] = int(rest.strip().split()[0]) // 1024
    memory_total, available = values['MemTotal'], values['MemAvailable']
    cpus = float(len(os.sched_getaffinity(0)))
    leaf = cgroup_path(proc, mount)
    cursor = leaf
    while True:
        at_root = cursor == mount.resolve()
        cpu = controller_limit(cursor, 'cpu.max', 'cpu', mount)
        if cpu is not None:
            cpu_limit, period = cpu.split()
            if cpu_limit != 'max':
                cpus = min(cpus, int(cpu_limit) / int(period))
        memory_limit = controller_limit(cursor, 'memory.max', 'memory', mount)
        if memory_limit is not None and memory_limit != 'max':
            limit = int(memory_limit)
            used = int((cursor / 'memory.current').read_text())
            memory_total = min(memory_total, limit // 1048576)
            available = min(available, max(0, limit - used) // 1048576)
        if at_root:
            break
        cursor = cursor.parent
    return {'effective_cpus': cpus, 'memory_total_mib': memory_total,
            'memory_available_mib': available, 'load_1m': os.getloadavg()[0]}


def decision(policy, metrics, active, request):
    validate_policy(policy)
    if any(key not in metrics for key in ('effective_cpus', 'memory_total_mib', 'memory_available_mib', 'load_1m')):
        return 'metrics-unavailable'
    if any(not isinstance(v, (float, int)) or not math.isfinite(v) or v < 0 for v in metrics.values()):
        return 'metrics-invalid'
    cpus = metrics['effective_cpus']
    if cpus <= 0:
        return 'cpu-unavailable'
    if len(active) >= policy['max_jobs']:
        return 'parallel-limit'
    if metrics['load_1m'] / cpus > policy['max_load_per_cpu']:
        return 'load-pressure'
    if sum(job['cpu_percent'] for job in active) + request['cpu_percent'] > cpus * policy['cpu_budget_percent']:
        return 'cpu-budget'
    reserve = policy['reserve_memory_mib']
    if metrics['memory_available_mib'] < reserve + request['memory_mib']:
        return 'memory-headroom'
    if reserve + sum(job['memory_mib'] for job in active) + request['memory_mib'] > metrics['memory_total_mib']:
        return 'memory-budget'
    return None


def safe_directory(path, create=False):
    path = Path(path).absolute()
    for part in [path, *path.parents]:
        if part.is_symlink():
            raise ValueError('Guard state paths must not contain symlinks')
    if create:
        path.mkdir(parents=True, mode=0o700, exist_ok=False)
    stat = path.stat()
    if not path.is_dir() or stat.st_uid != os.getuid() or stat.st_mode & 0o777 != 0o700:
        raise ValueError('Guard state directory must be owned by this user with mode 0700')
    return path


def initialize(path):
    path = safe_directory(path, create=True)
    (path / 'policy.json').write_text(json.dumps(DEFAULT_POLICY, indent=2) + '\n')
    with closing(sqlite3.connect(path / 'queue.sqlite3')) as db, db:
        db.executescript('''PRAGMA user_version=1;
        CREATE TABLE jobs(seq INTEGER PRIMARY KEY,id TEXT UNIQUE NOT NULL,
                          unit TEXT NOT NULL,state TEXT NOT NULL,
                          cpu_percent INTEGER NOT NULL,memory_mib INTEGER NOT NULL,
                          pid INTEGER NOT NULL,identity TEXT NOT NULL,created INTEGER NOT NULL,
                          reason TEXT NOT NULL,exit_code INTEGER,
                          dispatch_state TEXT NOT NULL DEFAULT 'unknown');''')
    return {'initialized': str(path), 'policy': DEFAULT_POLICY, 'service_installed': False}


def connect(path):
    path = safe_directory(path)
    for name in ('policy.json', 'queue.sqlite3'):
        file = path / name
        if file.is_symlink() or not file.is_file() or file.stat().st_uid != os.getuid():
            raise ValueError('Missing or unsafe guard state')
    policy = validate_policy(json.loads((path / 'policy.json').read_text()))
    db = sqlite3.connect(path / 'queue.sqlite3', timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA synchronous=FULL')  # persist the launch boundary before invoking systemd
    if db.execute('PRAGMA user_version').fetchone()[0] != 1:
        db.close()
        raise ValueError('Unsupported guard queue schema')
    return db, policy


def ensure_dispatch_journal(db):
    # Mutation-only additive schema-v1 upgrade. Historical holds stay unknown.
    if 'dispatch_state' not in {row[1] for row in db.execute('PRAGMA table_info(jobs)')}:
        db.execute("ALTER TABLE jobs ADD COLUMN dispatch_state TEXT NOT NULL DEFAULT 'unknown'")


def mark_dispatch(db, job_id):
    # This commit is the irreversible boundary: the launcher may be called only afterwards.
    with db:
        db.execute('BEGIN IMMEDIATE')
        changed = db.execute("UPDATE jobs SET dispatch_state='dispatching' WHERE id=? AND state='launching'", (job_id,)).rowcount
        if changed != 1:
            raise ValueError('Launch reservation changed; payload preserved from launch')


def process_identity(pid, proc=Path('/proc')):
    if type(pid) is not int or pid <= 0:
        raise ValueError('Invalid process PID')
    # Read boot proof first: missing procfs/boot_id is unknown, never a dead PID.
    try:
        boot = (proc / 'sys/kernel/random/boot_id').read_text().strip()
    except OSError as exc:
        raise ValueError('Process boot identity unavailable') from exc
    if not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', boot):
        raise ValueError('Invalid process boot identity')
    try:
        text = (proc / str(pid) / 'stat').read_text()
    except FileNotFoundError as exc:
        # A hidden stat file is unknown. Reserve FileNotFoundError for a PID
        # directory proved absent while this procfs still exposes our own stat.
        try:
            (proc / 'self/stat').read_text()
        except OSError as proof_error:
            raise ValueError('Process visibility unavailable') from proof_error
        try:
            (proc / str(pid)).stat()
        except FileNotFoundError:
            raise exc
        raise ValueError('Process stat identity unavailable') from exc
    prefix, separator, rest = text.partition(' (')
    comm, closing, tail = rest.rpartition(') ')
    fields = tail.split()
    if (prefix != str(pid) or not separator or not closing or len(fields) < 20
            or fields[0] not in ('R', 'S', 'D', 'Z', 'T', 'W', 't', 'X', 'x', 'K', 'P', 'I')
            or any(not re.fullmatch(r'-?[0-9]+', field) for field in fields[1:19])
            or not re.fullmatch(r'[0-9]+', fields[19])):
        raise ValueError('Invalid process stat identity')
    start = fields[19]
    return boot + ':' + start


def valid_process_identity(identity):
    return (isinstance(identity, str)
            and re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}:[0-9]+', identity) is not None)


def runner_gone(pid, identity):
    """Only a valid identity mismatch or an absent PID proves runner death."""
    if type(pid) is not int or pid <= 0 or not valid_process_identity(identity):
        return False
    try:
        current = process_identity(pid)
        return valid_process_identity(current) and current != identity
    except FileNotFoundError:
        return True
    except (OSError, ValueError, IndexError):
        return False


def reap_waiters(db):
    # Only never-launched tickets may expire automatically. Running/launching holds remain.
    for row in db.execute("SELECT * FROM jobs WHERE state='queued'").fetchall():
        if runner_gone(row['pid'], row['identity']):
            db.execute("UPDATE jobs SET state='cancelled',reason='waiter-exited' WHERE id=?", (row['id'],))


def backend_check():
    if sys.platform != 'linux' or not all(shutil.which(tool) for tool in ('systemctl', 'systemd-run')):
        raise ValueError('Linux, cgroup v2 and a user systemd manager are required; no unbounded fallback')
    version = subprocess.check_output(['systemd-run', '--version'], text=True, stderr=subprocess.PIPE, timeout=5)
    match = re.match(r'systemd (\d+)', version)
    if not match or int(match[1]) < 254:
        raise ValueError('systemd 254+ is required for literal command argument handling')
    subprocess.run(['systemctl', '--user', 'show', '--property=Version', '--value'], check=True, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=5)
    cgroup_path()


def verified_limits(cpu_percent, memory_mib, pids, proc=Path('/proc'), mount=Path('/sys/fs/cgroup')):
    leaf = cgroup_path(proc, mount)
    quota, period = (leaf / 'cpu.max').read_text().split()
    memory = (leaf / 'memory.max').read_text().strip()
    swap = (leaf / 'memory.swap.max').read_text().strip()
    processes = (leaf / 'pids.max').read_text().strip()
    if (quota == 'max' or int(quota) / int(period) * 100 > cpu_percent + 0.01
            or memory == 'max' or int(memory) > memory_mib * 1048576
            or swap != '0' or processes == 'max' or int(processes) > pids):
        raise ValueError('Actual cgroup limits do not match the requested protection')


def launch_command(root, unit, request, command):
    props = {'CPUQuota': str(request['cpu_percent']) + '%', 'MemoryMax': str(request['memory_mib']) + 'M',
             'MemoryHigh': str(max(1, request['memory_mib'] * 9 // 10)) + 'M', 'MemorySwapMax': '0',
             'TasksMax': str(request['pids']), 'RuntimeMaxSec': str(request['runtime_seconds']),
             'TimeoutStopSec': '5', 'KillMode': 'control-group', 'OOMPolicy': 'kill', 'Type': 'exec'}
    return ['systemd-run', '--user', '--wait', '--collect', '--pipe', '--quiet', '--no-ask-password',
            '--expand-environment=no', '--description=AgentHarbor enrolled job', '--unit=' + unit,
            '--working-directory=' + str(root), *['--property=' + k + '=' + v for k, v in props.items()],
            '--', sys.executable, str(Path(__file__).resolve()), '--gate', str(request['cpu_percent']),
            str(request['memory_mib']), str(request['pids']), '--', *command]


def admit(db, policy, job_id, metrics, request, hold=None):
    with db:
        db.execute('BEGIN IMMEDIATE')
        reap_waiters(db)
        first = db.execute("SELECT id FROM jobs WHERE state='queued' ORDER BY seq LIMIT 1").fetchone()
        if not first or first['id'] != job_id:
            return 'queue-order'
        active = [dict(row) for row in db.execute("SELECT * FROM jobs WHERE state IN ('launching','running','needs-review')")]
        # An opt-in host watch hold defers new jobs only; running jobs are never touched.
        reason = hold or decision(policy, metrics, active, request)
        if reason:
            db.execute('UPDATE jobs SET reason=? WHERE id=?', (reason, job_id))
            return reason
        db.execute("UPDATE jobs SET state='launching',reason='',dispatch_state=CASE WHEN dispatch_state='queued-v1' THEN 'reserved-v1' ELSE dispatch_state END WHERE id=?", (job_id,))
    return None


def unit_finished(unit, allow_missing=True):
    result = subprocess.run(['systemctl', '--user', 'show', unit, '--property=LoadState',
                             '--property=ActiveState'], text=True, capture_output=True, timeout=5)
    fields = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
    return (allow_missing and fields.get('LoadState') == 'not-found' or
            result.returncode == 0 and fields.get('LoadState') == 'loaded'
            and fields.get('ActiveState') in ('inactive', 'failed'))


def run(root, path, args):
    command = args.job_command
    if command and command[0] == '--':
        command = command[1:]
    if not command or not root.is_dir():
        raise ValueError('Existing project directory and command after -- are required')
    if not 0 <= args.wait_seconds <= 3600:
        raise ValueError('Queue wait must be 0–3600 seconds')
    backend_check()
    db, policy = connect(path)
    request = {name: getattr(args, name) if getattr(args, name) is not None else policy['default_' + name]
               for name in ('cpu_percent', 'memory_mib', 'pids', 'runtime_seconds')}
    if any(isinstance(value, bool) or not isinstance(value, int) or value <= 0 for value in request.values()):
        db.close()
        raise ValueError('All requested job limits must be positive integers')
    job_id = uuid.uuid4().hex
    unit = 'agentharbor-' + job_id + '.service'
    try:
        with db:
            ensure_dispatch_journal(db)
            db.execute("INSERT INTO jobs(id,unit,state,cpu_percent,memory_mib,pid,identity,created,reason,dispatch_state) VALUES (?,?,?,?,?,?,?,?,?,'queued-v1')",
                       (job_id, unit, 'queued', request['cpu_percent'], request['memory_mib'], os.getpid(),
                        process_identity(os.getpid()), int(time.time()), ''))
        deadline = time.monotonic() + args.wait_seconds
        try:
            while True:
                try:
                    metrics = sample()
                except (OSError, ValueError, KeyError):
                    metrics = {}
                import host_watch
                reason = admit(db, policy, job_id, metrics, request, host_watch.hold_reason(path))
                if reason is None:
                    break
                if time.monotonic() >= deadline:
                    with db:
                        db.execute("UPDATE jobs SET state='cancelled',reason=? WHERE id=?", (reason, job_id))
                    return {'job': job_id, 'state': 'cancelled', 'reason': reason, 'exit_code': 75}
                time.sleep(min(1, max(0, deadline - time.monotonic())))
            # Once launch is possible, uncertainty preserves its reservation.
            mark_dispatch(db, job_id)
            result = subprocess.run(launch_command(root, unit, request, command), stdout=sys.stderr, stderr=sys.stderr)
            finished = unit_finished(unit)
            state = 'finished' if finished else 'needs-review'
            with db:
                db.execute('UPDATE jobs SET state=?,exit_code=? WHERE id=?', (state, result.returncode, job_id))
            return {'job': job_id, 'unit': unit, 'state': state, 'exit_code': result.returncode if finished else 75,
                    'limits': request}
        except BaseException:
            with db:
                db.execute("UPDATE jobs SET state=CASE WHEN state='queued' THEN 'cancelled' ELSE 'needs-review' END,reason='runner-interrupted' WHERE id=?", (job_id,))
            raise
    finally:
        db.close()


def never_dispatched_plan(path, db, policy, identity):
    row = db.execute('SELECT * FROM jobs WHERE id=?', (identity,)).fetchone()
    if row is None:
        raise ValueError('Unknown Guard reservation')
    record = dict(row)
    reasons = []
    if not re.fullmatch('[a-f0-9]{32}', identity) or record['unit'] != 'agentharbor-' + identity + '.service':
        reasons.append('invalid enrolled unit identity')
    if record['state'] not in ('launching', 'needs-review') or record.get('dispatch_state') != 'reserved-v1':
        reasons.append('no journaled never-dispatched reservation; preserve for manual review')
    if not isinstance(record['pid'], int) or record['pid'] <= 0:
        reasons.append('invalid runner identity')
    if not reasons:
        if not runner_gone(record['pid'], record['identity']):
            reasons.append('runner is alive or runner death cannot be proved')
    if not reasons:
        try:
            result = subprocess.run(['systemctl', '--user', 'show', record['unit'],
                '--property=LoadState', '--property=ActiveState'], text=True, capture_output=True, timeout=5)
            fields = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
            if (result.returncode not in (0, 4) or fields.get('LoadState') != 'not-found'
                    or fields.get('ActiveState') != 'inactive'):
                reasons.append('enrolled unit absence is unproved; reservation preserved')
        except (OSError, subprocess.TimeoutExpired):
            reasons.append('systemd proof unavailable; reservation preserved')
    proposed = {'job': identity, 'state': record['state'], 'dispatch_state': record.get('dispatch_state', 'unknown'),
                'eligible': not reasons, 'reasons': reasons, 'signals_sent': False,
                'effect': 'cancel only this journaled never-dispatched reservation'}
    if not reasons:
        proposed['review'] = hashlib.sha256(json.dumps({'directory': str(path.resolve()),
            'uid': os.getuid(), 'record': record, 'policy': policy}, sort_keys=True).encode()).hexdigest()
    return proposed


def recover_never_dispatched(path, db, policy, args):
    if args.action == 'preview-recover':
        return never_dispatched_plan(path, db, policy, args.id)
    with db:
        db.execute('BEGIN IMMEDIATE')
        proposed = never_dispatched_plan(path, db, policy, args.id)
        if not proposed['eligible'] or args.review != proposed.get('review'):
            raise ValueError('Reservation proof or review changed; preserve and preview again')
        changed = db.execute("UPDATE jobs SET state='cancelled',reason='reviewed-never-dispatched' WHERE id=? AND state IN ('launching','needs-review') AND dispatch_state='reserved-v1'", (args.id,)).rowcount
        if changed != 1:
            raise ValueError('Reservation changed; preserved')
    return {'job': args.id, 'state': 'cancelled', 'reason': 'reviewed-never-dispatched',
            'signals_sent': False, 'unit_changed': False}


def execute(root, args):
    path = args.state_dir or Path.home() / '.local/state/agentharbor/guard'
    if args.action == 'init':
        return initialize(path)
    if args.action == 'run':
        return run(root, path, args)
    db, policy = connect(path)
    try:
        if args.action == 'status':
            return {'policy': policy, 'jobs': [dict(row) for row in db.execute('SELECT * FROM jobs ORDER BY seq DESC LIMIT 100')],
                    'scope': 'one guard directory for this Unix user; no host-wide daemon'}
        if args.action in ('preview-recover', 'recover'):
            return recover_never_dispatched(path, db, policy, args)
        # Explicit review only, no process signals or automatic release of uncertain launches.
        row = db.execute('SELECT * FROM jobs WHERE id=?', (args.id,)).fetchone()
        if not row or row['state'] not in ('launching', 'running', 'needs-review'):
            raise ValueError('Only a held launch may be reconciled')
        if not runner_gone(row['pid'], row['identity']):
            raise ValueError('Runner is alive or runner death cannot be proved; reservation must remain')
        if not re.fullmatch(r'agentharbor-[a-f0-9]{32}\.service', row['unit']) or not unit_finished(row['unit'], allow_missing=False):
            raise ValueError('Cannot prove the enrolled unit has finished; hold preserved')
        with db:
            db.execute("UPDATE jobs SET state='finished',reason='reconciled-inactive-unit' WHERE id=?", (args.id,))
        return {'job': args.id, 'state': 'finished', 'signals_sent': False}
    finally:
        db.close()


if __name__ == '__main__':
    # Internal payload gate: systemd invokes this inside the constrained unit.
    try:
        if len(sys.argv) < 7 or sys.argv[1] != '--gate' or sys.argv[5] != '--':
            raise ValueError('Internal guard gate expects limits and a command')
        verified_limits(*map(int, sys.argv[2:5]))
        os.execvp(sys.argv[6], sys.argv[6:])
    except (OSError, ValueError):
        print('AgentHarbor: payload refused because resource enforcement could not be verified', file=sys.stderr)
        raise SystemExit(78)
