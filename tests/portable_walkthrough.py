"""Installed, non-privileged workflow acceptance on a disposable project."""
from contextlib import closing
from datetime import date
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile


def exercise(base):
    source = Path(__file__).resolve().parents[1]
    prefix = base / 'installed'
    env = os.environ | {'XDG_CONFIG_HOME': str(base / 'config'),
                        'XDG_STATE_HOME': str(base / 'state'), 'PYTHONDONTWRITEBYTECODE': '1'}

    def call(*argv, status=0):
        result = subprocess.run([str(arg) for arg in argv], env=env, text=True,
                                capture_output=True, timeout=25, check=False)
        if result.returncode != status:
            raise AssertionError(f'Unexpected status {result.returncode}: {result.stdout}')
        return json.loads(result.stdout)

    def install(operation):
        command = [sys.executable, '-B', source / 'install.py']
        preview = call(*command, 'preview', '--prefix', prefix, '--operation', operation)
        call(*command, 'apply', '--prefix', prefix, '--operation', operation, '--review', preview['review'])

    def git(root, *args):
        return subprocess.check_output(['git', '-C', str(root), *args], env=env, text=True).strip()

    install('install')
    ah = prefix / 'bin/agentharbor'
    root = base / 'project'
    root.mkdir()
    git(root, 'init', '-qb', 'main')
    git(root, 'config', 'user.name', 'Portable acceptance')
    git(root, 'config', 'user.email', 'acceptance@example.invalid')
    checked = root / 'result.txt'
    checked.write_text('owner baseline')
    git(root, 'add', 'result.txt')
    git(root, 'commit', '-qm', 'Fixture baseline')
    local = [ah, '--project', root]
    call(*local, 'init')
    config_path = root / '.agentharbor/config.json'
    config_bytes = config_path.read_bytes()
    owner_instructions = (root / 'AGENTS.md').read_bytes()
    call(ah, 'projects', 'add', 'demo', '--path', root)
    task = call(*local, 'tasks', 'add', '--title', 'ABTEST-PORTABLE-001')['id']

    clients = base / 'clients'
    clients.mkdir(mode=0o700)
    client = clients / 'codex'
    client.write_text('#!/bin/sh\nset -eu\nprintf "%s\\n" "$AGENTHARBOR_TASK" > result.txt\n'
                      'git add result.txt\ngit commit -qm "Record identified fixture result"\n')
    client.chmod(0o700)
    env['PATH'] = str(clients) + os.pathsep + env['PATH']
    taken = call(*local, 'workflow', 'take', task, '--owner', 'first', '--agent', 'codex')
    workspace = Path(taken['workspace'])
    assert (workspace / 'result.txt').read_text().strip() == task
    call(*local, 'workflow', 'resume', task, '--owner', 'unknown', status=1)
    call(*local, 'workflow', 'transfer', task, '--owner', 'first', '--to', 'second', '--summary', 'Verify fixture')
    storage = call(*local, 'workflow', 'storage', task, '--owner', 'second', '--scratch')
    Path(storage['scratch']['path']).write_text('temporary fixture')
    Path(storage['evidence'], 'verified.txt').write_text(task)
    call(*local, 'artifacts', 'register', '--path', 'result.txt', '--policy', 'retain', '--owner', 'second',
         '--reason', 'Preserve original fixture', '--dependency', 'Task review',
         '--release-when', 'Explicit owner review', '--review-on', date.today().isoformat(), '--task', task)
    packet = call(*local, 'workflow', 'submit', task, '--owner', 'second', '--summary', 'Stored fixture',
                  '--checks', 'Marker read directly from worktree', '--level', 'effect-confirmed',
                  '--environment', 'disposable Linux account')
    call(*local, 'workflow', 'accept', task, '--packet', packet['seq'], '--reviewer', 'acceptance',
         '--feedback', 'Retained commit checked')
    assert git(root, 'show', packet['retaining_ref'] + ':result.txt') == task
    database_path = root / '.agentharbor/state.sqlite3'
    with closing(sqlite3.connect(database_path)) as con:
        assert con.execute('SELECT status,owner FROM tasks WHERE id=?', (task,)).fetchone() == ('done', 'second')
        assert con.execute('SELECT decision,head FROM review_packets WHERE task_id=?', (task,)).fetchone() == (
            'accepted', taken['head'])
    backup = call(*local, 'backup', 'create', '--owner', 'acceptance', '--reason', 'Fixture checkpoint',
                  '--release-when', 'Walkthrough completes', '--review-on', date.today().isoformat())
    assert call(*local, 'health', '--verify-backup')['backup']['verified']
    assert backup['verified']

    proof = base / 'job-proof.txt'
    plan = base / 'plan.json'
    command = [sys.executable, '-c', f'open({str(proof)!r},"w").write({task!r})']
    plan.write_text(json.dumps({'jobs': [{'id': 'fixture', 'argv': command, 'timeout_seconds': 5}]}))
    call(*local, 'jobs', 'preview', '--plan', plan)
    assert not proof.exists()
    assert call(*local, 'jobs', 'run', '--plan', plan)['jobs'][0]['status'] == 'passed'
    assert proof.read_text() == task
    assert call(*local, 'jobs', 'report')['complete']

    retained_db = database_path.read_bytes()
    install('uninstall')
    assert checked.read_text() == 'owner baseline'
    assert config_path.read_bytes() == config_bytes
    assert (root / 'AGENTS.md').read_bytes() == owner_instructions
    assert database_path.read_bytes() == retained_db
    assert (workspace / 'result.txt').read_text().strip() == task
    print('PORTABLE_WALKTHROUGH_OK')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='agentharbor-portable-') as temporary:
        exercise(Path(temporary))
