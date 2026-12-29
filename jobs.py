"""Opt-in heavy checks and bounded unattended plans."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import time

import launch
from git_checks import git_probe

MAX_JOBS = 16
MAX_INDEX_BYTES = 1024 * 1024
JOB_ID = re.compile(r'[a-z0-9][a-z0-9-]{0,63}')


def read_plan(path):
    if path.is_symlink():
        raise ValueError('Job plans require a regular file')
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError('Job plans require a regular file')
        data = handle.read(65537)
    if len(data) > 65536:
        raise ValueError('Job plan exceeds 64 KiB')
    plan = json.loads(data)
    if not isinstance(plan, dict) or set(plan) != {'jobs'} or not isinstance(plan['jobs'], list):
        raise ValueError('Expected a job plan with a jobs list')
    if not 1 <= len(plan['jobs']) <= MAX_JOBS:
        raise ValueError(f'Select 1 to {MAX_JOBS} jobs')
    entries = []
    seen = set()
    for row in plan['jobs']:
        if not isinstance(row, dict) or set(row) - {'id', 'argv', 'timeout_seconds', 'cache_key'}:
            raise ValueError('Unexpected job fields')
        name, argv, timeout = row.get('id'), row.get('argv'), row.get('timeout_seconds')
        key = row.get('cache_key')
        if (not isinstance(name, str) or not JOB_ID.fullmatch(name) or name in seen
                or not isinstance(argv, list) or not 1 <= len(argv) <= 40
                or not all(isinstance(value, str) and 0 < len(value) <= 2000 and '\0' not in value for value in argv)
                or type(timeout) is not int or not 1 <= timeout <= 14400
                or (key is not None and (not isinstance(key, str) or not JOB_ID.fullmatch(key)))):
            raise ValueError('Invalid job ID, command, timeout or cache key')
        if key and sum(row.get('cache_key') is not None for row in plan['jobs'] if isinstance(row, dict)) > 8:
            raise ValueError('At most 8 cached checks per plan')
        seen.add(name)
        entries.append({'id': name, 'argv': argv, 'timeout_seconds': timeout, 'cache_key': key})
    return entries


def stop_group(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait()


def run_job(root, entry, timeout):
    deadline = time.monotonic() + timeout
    interrupted = False

    def cancel(signum, frame):
        nonlocal interrupted
        interrupted = True

    handlers = {name: signal.signal(name, cancel) for name in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)}
    try:
        with subprocess.Popen(entry['argv'], cwd=root, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True) as process:
            try:
                while True:
                    if interrupted:
                        return 'interrupted', None
                    # Keep the leader unreaped until group cleanup so its ID cannot be recycled.
                    if os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOWAIT | os.WNOHANG) is not None:
                        break
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return 'timed-out', None
                    time.sleep(min(0.05, remaining))
            finally:
                stop_group(process)
            status = process.returncode
            return ('passed' if status == 0 else 'failed'), status
    finally:
        for name, handler in handlers.items():
            signal.signal(name, handler)


def fingerprint(root, entry, deadline):
    key = entry['cache_key']
    if not key or any(k in os.environ for k in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE',
                                                'GIT_COMMON_DIR', 'GIT_OBJECT_DIRECTORY',
                                                'GIT_ALTERNATE_OBJECT_DIRECTORIES')):
        return None

    try:
        # --show-prefix emits an empty line only at the root of the worktree.
        ref = ('rev-parse', '--show-prefix', '--verify', 'HEAD^{commit}')
        commit = git_probe(root, deadline, 80, *ref)
        if not re.fullmatch(rb'\n(?:[a-f0-9]{40}|[a-f0-9]{64})\n', commit):
            return None
        index = git_probe(root, deadline, MAX_INDEX_BYTES, 'ls-files', '-v', '--stage', '-z')
        # Lowercase means assume-unchanged, S means skip-worktree. Links,
        # submodules, conflicts and tracked private state cannot prove clean inputs.
        for record in index.split(b'\0'):
            if not record:
                continue
            if not record.startswith((b'H 100644 ', b'H 100755 ')):
                return None
            name = record.partition(b'\t')[2]
            if not name or name.partition(b'/')[0] == b'.agentharbor':
                return None
        git_probe(root, deadline, 0, 'status', '--porcelain=v1', '-z', '--untracked-files=normal',
                  '--ignored', '--ignore-submodules=none', '--', '.', ':(exclude).agentharbor')
        if git_probe(root, deadline, 80, *ref) != commit:
            return None
        argv = entry['argv']
        search = os.pathsep.join(str(root / part) for part in os.get_exec_path())
        executable = shutil.which(str(root / argv[0]) if os.path.dirname(argv[0]) else argv[0], path=search)
        if executable is None:
            return None
        info = os.stat(executable)
        if not stat.S_ISREG(info.st_mode) or info.st_size > 64 * 1024 * 1024:
            return None
        digest = hashlib.sha256()
        with open(executable, 'rb') as handle:
            for block in iter(lambda: handle.read(65536), b''):
                if time.monotonic() >= deadline:
                    return None
                digest.update(block)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None
    payload = ('clean-tree-v2', str(root), commit.decode('ascii'), argv, entry['timeout_seconds'], key, executable,
               digest.hexdigest(), sorted(os.environ.items()))
    result = hashlib.sha256(json.dumps(payload).encode()).hexdigest()
    return result if time.monotonic() < deadline else None


def reusable_checks(report, now):
    """Never import partial results or refresh timestamps through repeated reuse."""
    if (not isinstance(report, dict) or report.get('complete') is not True
            or type(report.get('started')) is not int or not 0 <= report['started'] <= now
            or not isinstance(report.get('jobs'), list) or not 1 <= len(report['jobs']) <= MAX_JOBS):
        return {}
    checked = {}
    for row in report['jobs']:
        if (not isinstance(row, dict) or not isinstance(row.get('id'), str)
                or not JOB_ID.fullmatch(row['id']) or row['id'] in checked
                or row.get('status') not in ('passed', 'reused')
                or type(row.get('exit_code')) is not int or row['exit_code'] != 0
                or type(row.get('checked')) is not int or not 0 <= row['checked'] <= now
                or (row['status'] == 'passed' and row['checked'] < report['started'])
                or (row['status'] == 'reused' and 'fingerprint' not in row)
                or ('fingerprint' in row and (not isinstance(row['fingerprint'], str)
                                             or not re.fullmatch('[a-f0-9]{64}', row['fingerprint'])))):
            return {}
        checked[row['id']] = row
    return {name: item for name, item in checked.items()
            if 'fingerprint' in item and now - item['checked'] <= 3600}


def prior_result(parent, name):
    try:
        return launch.read_private(parent, name)
    except FileNotFoundError:
        return {}


def report_name(root):
    return hashlib.sha256(os.fsencode(root)).hexdigest() + '.json'


def execute(root, args):
    if os.name == 'nt':
        raise ValueError('Heavy job execution requires Linux')
    import fcntl
    store = launch.user_root('XDG_STATE_HOME', '.local/state') / 'jobs'
    if args.action == 'report':
        try:
            with launch.private_root(store) as fd:
                return prior_result(fd, report_name(root))
        except FileNotFoundError:
            return {}
    entries = read_plan(args.plan)
    preview = [{'id': row['id'], 'timeout_seconds': row['timeout_seconds'], 'cache': bool(row['cache_key'])}
               for row in entries]
    if args.action == 'preview':
        return {'jobs': preview, 'budget_seconds': args.budget_seconds, 'concurrency': 1}
    with launch.private_root(store, create=True) as fd:
        deadline = time.monotonic() + args.budget_seconds
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise ValueError('Heavy job slot was busy for the full budget') from None
                time.sleep(min(0.2, max(0, deadline - time.monotonic())))
        filename = report_name(root)
        previous = reusable_checks(prior_result(fd, filename), time.time())
        completed = []
        report = {'started': int(time.time()), 'complete': False, 'jobs': completed}
        launch.write_private(store / filename, report)
        for entry in entries:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                completed.append({'id': entry['id'], 'status': 'budget-exhausted'})
                continue
            key = fingerprint(root, entry, deadline)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                completed.append({'id': entry['id'], 'status': 'budget-exhausted'})
                continue
            old = previous.get(entry['id'], {})
            if key and old.get('fingerprint') == key and 0 <= time.time() - old['checked'] <= 3600:
                item = {'status': 'reused', 'fingerprint': key, 'checked': old['checked'], 'exit_code': 0}
            else:
                try:
                    status, code = run_job(root, entry, min(remaining, entry['timeout_seconds']))
                except OSError:
                    status, code = 'unavailable', None
                item = {'status': status, 'exit_code': code, 'checked': int(time.time())}
                if status == 'passed' and key and time.monotonic() < deadline and fingerprint(root, entry, deadline) == key:
                    item['fingerprint'] = key
            completed.append({'id': entry['id']} | item)
            launch.write_private(store / filename, report)
            if item['status'] == 'interrupted':
                os.fsync(fd)
                return report
        report['complete'] = True
        launch.write_private(store / filename, report)
        os.fsync(fd)
        return report
