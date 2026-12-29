from contextlib import closing, redirect_stdout
from datetime import date
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import agentharbor


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.root = base / 'repo'
        self.root.mkdir()
        if os.name != 'nt':  # Windows pilot worktrees are siblings of the disposable project.
            environment = patch.dict(os.environ, {'XDG_STATE_HOME': str(base / 'state')})
            environment.start()
            self.addCleanup(environment.stop)
        self.git(self.root, 'init', '-q', '-b', 'main')
        self.git(self.root, 'config', 'user.name', 'Fixture')
        self.git(self.root, 'config', 'user.email', 'fixture@example.invalid')
        (self.root / 'owned.txt').write_text('original')
        self.git(self.root, 'add', 'owned.txt')
        self.git(self.root, 'commit', '-qm', 'fixture base')
        self.ok('init')
        self.task = self.ok('tasks', 'add', '--title', 'ABTEST-WORKFLOW submit and accept')['id']

    def git(self, root, *args):
        return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()

    def call(self, *args):
        stream = io.StringIO()
        with redirect_stdout(stream):
            status = agentharbor.main(['--project', str(self.root), *args])
        return status, json.loads(stream.getvalue())

    def ok(self, *args):
        status, output = self.call(*args)
        self.assertEqual(status, 0, output)
        return output

    def test_task_survives_transfer_return_and_accept_with_exact_source(self):
        task_id = self.task
        initial = self.ok('workflow', 'take', task_id, '--owner', 'worker-a')
        target = Path(initial['workspace'])
        self.assertEqual(self.call('workflow', 'draft', task_id, '--owner', 'worker-a',
                                   '--environment', 'local')[0], 1)
        self.assertEqual(self.ok('workflow', 'take', task_id, '--owner', 'worker-a')['workspace'], str(target))
        self.assertEqual(self.call('workflow', 'take', task_id, '--owner', 'wrong-owner')[0], 1)
        self.ok('workflow', 'transfer', task_id, '--owner', 'worker-a', '--to', 'worker-b', '--summary', 'Ready for integration')
        self.assertEqual(self.call('workflow', 'resume', task_id, '--owner', 'worker-a')[0], 1)
        self.assertEqual(self.ok('workflow', 'resume', task_id, '--owner', 'worker-b')['workspace'], str(target))
        (target / 'owned.txt').write_text('ABTEST-WORKFLOW accepted bytes')
        submit = ('workflow', 'submit', task_id, '--owner', 'worker-b', '--summary', 'Marker committed',
                  '--checks', 'Read back original and workspace', '--level', 'effect-confirmed', '--environment', 'fixture')
        self.assertEqual(self.call(*submit)[0], 1)
        self.git(target, 'add', 'owned.txt')
        self.git(target, 'commit', '-qm', 'Store marked result')
        first = self.ok(*submit)
        self.assertEqual(self.call('tasks', 'done', task_id, '--owner', 'worker-b')[0], 1)
        self.ok('workflow', 'return', task_id, '--packet', str(first['seq']), '--reviewer', 'reviewer',
                '--feedback', 'Request another pass')
        second = self.ok(*submit)
        self.assertEqual(self.call('workflow', 'accept', task_id, '--packet', str(first['seq']), '--reviewer', 'reviewer',
                                   '--feedback', 'Stale')[0], 1)
        packet = self.ok('workflow', 'accept', task_id, '--packet', str(second['seq']), '--reviewer', 'reviewer',
                         '--feedback', 'Verified exact result')
        self.assertEqual(packet['decision'], 'accepted')
        self.assertEqual(self.git(self.root, 'show', f'{packet["retaining_ref"]}:owned.txt'), 'ABTEST-WORKFLOW accepted bytes')
        self.assertEqual((self.root / 'owned.txt').read_text(), 'original')
        with closing(sqlite3.connect(self.root / '.agentharbor/state.sqlite3')) as db:
            self.assertEqual(db.execute('SELECT status,owner FROM tasks WHERE id=?', (task_id,)).fetchone(),
                             ('done', 'worker-b'))
            self.assertEqual(db.execute('SELECT decision FROM review_packets ORDER BY seq').fetchall(),
                             [('returned',), ('accepted',)])
        status = self.ok('workflow', 'status', task_id)
        self.assertEqual(status['handoffs'][0]['next_owner'], 'worker-b')
        self.assertEqual(status['task']['reviews'][0]['evidence_level'], 'effect-confirmed')

    def test_workflow_requires_its_own_packet_and_review_level(self):
        task_id = self.task
        target = self.ok('workflow', 'take', task_id, '--owner', 'worker-a')['workspace']
        self.assertEqual(self.call('tasks', 'release', task_id, '--owner', 'worker-a', '--reason', 'leave')[0], 1)
        self.assertEqual(self.call(
            'workspace', 'create', '--path', str(self.root.parent / 'duplicate'), '--owner', 'worker-a',
            '--purpose', 'A duplicate fixture workspace', '--task', task_id)[0], 1)
        self.ok('workspace', 'ready', '--path', target, '--owner', 'worker-a',
                '--reason', 'fixture', '--dependency', 'fixture', '--release-when', 'review',
                '--review-on', str(date.today()), '--retain-ref', 'refs/heads/main')
        self.assertEqual(self.call('tasks', 'done', task_id, '--owner', 'worker-a')[0], 1)
        self.ok('workflow', 'resume', task_id, '--owner', 'worker-a')
        self.ok('cycle', 'review', task_id, '--owner', 'worker-a', '--checks', 'Earlier proof',
                '--summary', 'Earlier summary', '--evidence-level', 'flow-checked', '--evidence-environment', 'fixture')
        config = self.root / '.agentharbor/config.json'
        config.write_text(json.dumps(json.loads(config.read_text()) |
                                     {'cycle': {'minimum_evidence_level': 'flow-checked'}}))
        packet = self.ok('workflow', 'submit', task_id, '--owner', 'worker-a', '--summary', 'Low evidence',
                         '--checks', 'Existence only', '--level', 'changed', '--environment', 'fixture')
        self.assertEqual(self.call('workflow', 'accept', task_id, '--packet', str(packet['seq']),
                                   '--reviewer', 'reviewer', '--feedback', 'Should refuse')[0], 1)
        self.assertEqual(self.ok('workflow', 'status', task_id)['review_packets'][0]['decision'], 'pending')
