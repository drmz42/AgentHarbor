"""Checkpoint restore proof and reviewed active restore.

`restore-test` copies a verified checkpoint into a throwaway project and runs the
real CLI against it, proving the state is usable, then removes the throwaway
copy. `restore` copies only task state into the existing database inode through the
transactional SQLite backup API after a verified recovery checkpoint. Config
must be byte-identical; any protected workspace/artifact/claim or incomplete
process proof refuses the operation. A project exclusive lock serializes all
cooperating AgentHarbor clients. External state and configuration stay unchanged.
"""
from contextlib import closing
import hashlib
import time
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from datetime import date, timedelta

import project_backup

SOURCE = Path(__file__).resolve().parent


def checkpoint(root, confined, identity):
    import re
    if not re.fullmatch('checkpoint-[a-f0-9]{32}', identity or ''):
        raise ValueError('Expected an exact checkpoint ID')
    path = project_backup.directory(root, confined) / identity
    proof = project_backup.verify(path)
    return path, proof


def cli(project, *args):
    result = subprocess.run([sys.executable, '-B', str(SOURCE / 'agentharbor.py'), '--project', str(project), *args],
                            capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    return result.returncode, json.loads(result.stdout or '{}')


def check_copy(project, rows):
    """Check the bounded CLI pages and the state finding, independent of host diagnostics."""
    status, tasks = cli(project, 'tasks', 'list', '--all', '--limit', '100')
    if (status != 0 or not isinstance(tasks, list) or len(tasks) != min(rows['tasks'], 100)
            or any(not isinstance(t, dict) or not {'id', 'title', 'status'} <= t.keys() for t in tasks)):
        raise ValueError('Restored task list differs from the checkpoint or failed')
    status, history = cli(project, 'tasks', 'history', '--limit', '100')
    if (status != 0 or not isinstance(history, list) or len(history) != min(rows['events'], 100)
            or any(not isinstance(e, dict) or not {'seq', 'id', 'action'} <= e.keys() for e in history)):
        raise ValueError('Restored event history differs from the checkpoint or failed')
    status, doctor = cli(project, 'doctor')
    findings = doctor.get('findings') if isinstance(doctor, dict) else None
    if (status != 0 or not isinstance(findings, list)
            or any(not isinstance(f, dict) for f in findings)
            or [f.get('status') for f in findings if f.get('code') == 'state'] != ['ok']):
        raise ValueError('Doctor could not confirm the restored database state')
    return {'tasks_listed': len(tasks), 'history_listed': len(history), 'doctor_state': 'ok'}


def restore_test(root, confined, identity):
    path, proof = checkpoint(root, confined, identity)
    with tempfile.TemporaryDirectory(prefix='agentharbor-restore-test-') as temp:
        project = Path(temp) / 'project'
        state = project / '.agentharbor'
        state.mkdir(parents=True, mode=0o700)
        for name in ('state.sqlite3', 'config.json'):
            shutil.copyfile(path / name, state / name)
            os.chmod(state / name, 0o600)
        checks = check_copy(project, proof['rows'])
    return {'checkpoint': identity, 'restore_test': 'passed', **checks,
            'rows': proof['rows'], 'throwaway_project_removed': True,
            'active_project_changed': False}


def file_hash(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def state_path(root, confined):
    state = confined(root, '.agentharbor')
    current = confined(root, '.agentharbor/state.sqlite3')
    if confined(root, '.agentharbor/init-journal.json').exists() and not confined(root, '.agentharbor/init-complete.json').is_file():
        raise ValueError('Incomplete initialization is protected; finish reviewed init recovery first')
    if not state.is_dir() or state.stat().st_uid != os.getuid() or state.stat().st_mode & 0o077:
        raise ValueError('Restore requires private user-owned state')
    info = current.lstat()
    if not current.is_file() or info.st_uid != os.getuid() or info.st_nlink != 1:
        raise ValueError('Restore requires an ordinary user-owned unlinked database')
    for suffix in ('-wal', '-shm', '-journal'):
        sidecar = confined(root, '.agentharbor/state.sqlite3' + suffix)
        if sidecar.exists():
            raise ValueError('SQLite sidecar exists; preserve it for owner recovery review')
    with current.open('rb') as handle:
        header = handle.read(20)
    if len(header) != 20 or header[18:20] != b'\x01\x01':
        raise ValueError('Active restore supports SQLite DELETE journal mode only')
    return current


def protected_state(path):
    counts = project_backup.inspect_database(path)
    protected = ('workspaces', 'artifacts', 'workspace_lifecycle', 'workspace_edit_scopes', 'cleanup_log', 'artifact_lifecycle',
                 'review_packets', 'workflow_handoffs', 'session_usage')
    reasons = [name for name in protected if counts.get(name, 0)]
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True, timeout=2)) as db:
        if db.execute('PRAGMA application_id').fetchone()[0] != 0:
            reasons.append('foreign or Windows pilot database')
        if db.execute("SELECT count(*) FROM tasks WHERE status='doing' OR status NOT IN ('open','doing','done')").fetchone()[0]:
            reasons.append('active or unknown task claims')
    return counts, reasons


def review_token(root, path, owner, current):
    receipt = json.loads((path / 'receipt.json').read_text())
    info = current.stat()
    return hashlib.sha256(json.dumps({'project': str(root), 'checkpoint': path.name,
                                      'checkpoint_sha256': receipt['sha256'],
                                      'current_state': file_hash(current),
                                      'current_identity': [info.st_dev, info.st_ino],
                                      'current_config': file_hash(root / '.agentharbor/config.json'),
                                      'owner': owner}, sort_keys=True).encode()).hexdigest()


def holders(root):
    import cleanup_guard
    users, hidden_same, hidden_other = cleanup_guard.processes_using(root / '.agentharbor/state.sqlite3')
    return [pid for pid in users if pid != os.getpid()], hidden_same, hidden_other


def restore(root, confined, database, identity, owner, review=None):
    if os.name == 'nt':
        raise ValueError('Active checkpoint restore requires Linux')
    import fcntl
    owner = (owner or '').strip()
    if not owner or len(owner) > 200 or any(c in owner for c in '\n\r'):
        raise ValueError('Bounded single-line owner is required')
    descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(descriptor, (fcntl.LOCK_SH if review is None else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Project database or exclusive operation is busy; restore refused')
        path, proof = checkpoint(root, confined, identity)
        current = state_path(root, confined)
        _, current_protected = protected_state(current)
        with (path / 'state.sqlite3').open('rb') as handle:
            if handle.read(20)[18:20] != b'\x01\x01':
                raise ValueError('Checkpoint journal mode is unsupported for active restore')
        _, target_protected = protected_state(path / 'state.sqlite3')
        busy, hidden_same, hidden_other = holders(root)
        reasons = []
        if current_protected or target_protected:
            reasons.append('protected current/checkpoint records: ' + ', '.join(sorted(set(current_protected + target_protected))))
        if busy:
            reasons.append('database is open in another process')
        if hidden_same or hidden_other:
            reasons.append('process-use inspection is incomplete')
        config = project_backup.config_bytes(root, confined)
        if config != (path / 'config.json').read_bytes():
            reasons.append('checkpoint configuration differs; active restore keeps config unchanged')
        token = review_token(root, path, owner, current)
        plan = {'checkpoint': identity, 'rows_after_restore': proof['rows'], 'owner': owner,
                'pre_restore_checkpoint': 'verified and retained before mutation',
                'unchanged': 'configuration, workspaces, Git, project files, Guard queue and external state',
                'blocked_by_processes': busy, 'processes_not_inspectable': {'same_user': hidden_same, 'other_users': hidden_other},
                'eligible': not reasons, 'reasons': reasons}
        if review is None:
            if not reasons:
                plan['review'] = token
            return plan
        if reasons:
            raise ValueError('Restore refused: ' + '; '.join(reasons))
        if review != token:
            raise ValueError('Checkpoint or current state changed since preview; preview again')
        # The exclusive directory lock excludes cooperating database clients and
        # project-config upgrades. Bypass only our own shared connection wrapper
        # for this bounded read-only recovery snapshot.
        def readonly_database(_):
            return sqlite3.connect(current.as_uri() + '?mode=ro', uri=True, timeout=2)
        safety = project_backup.create(root, SimpleNamespace(
            owner=owner, reason='automatic pre-restore checkpoint before restoring ' + identity,
            release_when='owner confirms restore; never delete automatically',
            review_on=(date.today() + timedelta(days=14)).isoformat()), confined, readonly_database)
        restore_test(root, confined, identity)
        checkpoint(root, confined, identity)
        if state_path(root, confined) != current or review_token(root, path, owner, current) != review:
            raise ValueError('Restore inputs changed before mutation; recovery checkpoint retained')
        busy, hidden_same, hidden_other = holders(root)
        if busy or hidden_same or hidden_other:
            raise ValueError('Process proof changed before mutation; recovery checkpoint retained')
        original_identity = (current.stat().st_dev, current.stat().st_ino)
        deadline = time.monotonic() + 5
        def progress(status, remaining, total):
            # A completed copy is already committed; never report it as rolled back.
            if status != sqlite3.SQLITE_DONE and time.monotonic() > deadline:
                raise ValueError('Restore transaction deadline exceeded; recovery checkpoint retained')
        with closing(sqlite3.connect((path / 'state.sqlite3').as_uri() + '?mode=ro&immutable=1', uri=True, timeout=2)) as source, \
                closing(sqlite3.connect(current, timeout=.1)) as destination:
            destination.execute('PRAGMA synchronous=FULL')
            source.backup(destination, pages=64, progress=progress, sleep=.01)
        # SQLite commits/rolls back the single destination transaction, preserving
        # its inode and handling its own journals. Never delete journal sidecars.
        if (current.stat().st_dev, current.stat().st_ino) != original_identity or project_backup.inspect_database(current) != proof['rows']:
            raise ValueError('Restored state proof failed; retained recovery checkpoint: ' + Path(safety['created']).name)
        if project_backup.config_bytes(root, confined) != config:
            raise ValueError('External config changed outside cooperative lock; retained recovery checkpoint: ' + Path(safety['created']).name)
        return {'restored': identity, 'pre_restore_checkpoint': Path(safety['created']).name,
                'rows': proof['rows'], 'configuration_unchanged': True, 'database_inode_preserved': True,
                'rollback': 'backup preview-restore then restore the retained pre-restore checkpoint',
                'scope': 'schema-v1 task state without protected workspaces, artifacts, session usage or active claims'}
    finally:
        os.close(descriptor)


def execute(root, args, confined, database):
    if args.action == 'restore-test':
        return restore_test(root, confined, args.id)
    return restore(root, confined, database, args.id, args.owner,
                   getattr(args, 'review', None) if args.action == 'restore' else None)
