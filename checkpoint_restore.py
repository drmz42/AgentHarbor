"""Checkpoint restore proof and reviewed active restore.

`restore-test` copies a verified checkpoint into a throwaway project and runs the
real CLI against it, proving the state is usable, then removes the throwaway
copy. `restore` replaces the active project state only with an owner review
token bound to the checkpoint and the current state, after taking a fresh
pre-restore checkpoint, and refuses while another visible process holds the
database open. Workspaces, Git, project files and external state are untouched.
"""
from contextlib import closing
import hashlib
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


def restore_test(root, confined, identity):
    path, proof = checkpoint(root, confined, identity)
    with tempfile.TemporaryDirectory(prefix='agentharbor-restore-test-') as temp:
        project = Path(temp) / 'project'
        state = project / '.agentharbor'
        state.mkdir(parents=True, mode=0o700)
        for name in ('state.sqlite3', 'config.json'):
            shutil.copyfile(path / name, state / name)
            os.chmod(state / name, 0o600)
        status, tasks = cli(project, 'tasks', 'list', '--all', '--limit', '100')
        if status != 0 or not isinstance(tasks, list):
            raise ValueError('Restored copy is not usable by the CLI')
        expected = proof['rows']['tasks']
        if len(tasks) != min(expected, 100):
            raise ValueError('Restored task count differs from the checkpoint')
        status, history = cli(project, 'tasks', 'history', '--limit', '100')
        status_doctor, doctor = cli(project, 'doctor')
        if status != 0 or status_doctor != 0:
            raise ValueError('Restored copy failed history or doctor')
    return {'checkpoint': identity, 'restore_test': 'passed', 'tasks_listed': len(tasks),
            'history_listed': len(history), 'rows': proof['rows'], 'throwaway_project_removed': True,
            'active_project_changed': False}


def file_hash(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def review_token(root, path, owner):
    receipt = json.loads((path / 'receipt.json').read_text())
    current = root / '.agentharbor/state.sqlite3'
    return hashlib.sha256(json.dumps({'checkpoint': path.name, 'checkpoint_sha256': receipt['sha256'],
                                      'current_state': file_hash(current),
                                      'current_config': file_hash(root / '.agentharbor/config.json'),
                                      'owner': owner}, sort_keys=True).encode()).hexdigest()


def holders(root):
    import cleanup_guard
    state = root / '.agentharbor/state.sqlite3'
    users, _, _ = cleanup_guard.processes_using(state)
    return [pid for pid in users if pid != os.getpid()]


def restore(root, confined, database, identity, owner, review=None):
    owner = (owner or '').strip()
    if not owner or len(owner) > 200:
        raise ValueError('Owner is required')
    path, proof = checkpoint(root, confined, identity)
    busy = holders(root)
    token = review_token(root, path, owner)
    plan = {'checkpoint': identity, 'rows_after_restore': proof['rows'], 'owner': owner,
            'pre_restore_checkpoint': 'created automatically before the swap',
            'unchanged': 'workspaces, Git, project files, Guard queue, external state', 'blocked_by_processes': busy}
    if review is None:
        if not busy:
            plan['review'] = token
        return plan
    if busy:
        raise ValueError('State database is open in process ids %s; stop those agents first' % busy[:5])
    if review != token:
        raise ValueError('Checkpoint or current state changed since preview; preview again')
    safety = project_backup.create(root, SimpleNamespace(
        owner=owner, reason='automatic pre-restore checkpoint before restoring ' + identity,
        release_when='owner confirms the restore', review_on=(date.today() + timedelta(days=14)).isoformat()),
        confined, database)
    state_dir = root / '.agentharbor'
    staged = {}
    try:
        for name in ('state.sqlite3', 'config.json'):
            target = state_dir / ('.restore-%s.%d' % (name, os.getpid()))
            shutil.copyfile(path / name, target)
            os.chmod(target, 0o600)
            staged[name] = target
        if project_backup.inspect_database(staged['state.sqlite3']) != proof['rows']:
            raise ValueError('Staged copy differs from the checkpoint')
        # Hold an exclusive lock on the live database during the swap so no cooperating writer commits mid-way.
        with closing(sqlite3.connect(state_dir / 'state.sqlite3', timeout=10)) as live:
            live.execute('BEGIN EXCLUSIVE')
            os.replace(staged.pop('state.sqlite3'), state_dir / 'state.sqlite3')
            os.replace(staged.pop('config.json'), state_dir / 'config.json')
            live.rollback()
    finally:
        for leftover in staged.values():
            leftover.unlink(missing_ok=True)
    for suffix in ('-wal', '-shm', '-journal'):
        stale = state_dir / ('state.sqlite3' + suffix)
        if stale.exists() and not stale.is_symlink():
            stale.unlink()  # belonged to the replaced database file
    status, tasks = cli(root, 'tasks', 'list', '--all', '--limit', '100')
    if status != 0:
        raise ValueError('Restored state failed to open; restore %s to roll back' % Path(safety['created']).name)
    return {'restored': identity, 'pre_restore_checkpoint': Path(safety['created']).name,
            'rows': proof['rows'], 'tasks_listed': len(tasks),
            'rollback': 'backup restore %s with a fresh preview' % Path(safety['created']).name}


def execute(root, args, confined, database):
    if args.action == 'restore-test':
        return restore_test(root, confined, args.id)
    return restore(root, confined, database, args.id, args.owner,
                   getattr(args, 'review', None) if args.action == 'restore' else None)
