import contextlib
from datetime import date, timedelta
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah


class CheckpointRestoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'project'
        self.root.mkdir()
        self.assertEqual(self.call('init')[0], 0)
        self.first = self.call('tasks', 'add', '--title', 'Kept')[1]['id']

    def call(self, *args):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            status = ah.main(['--project', str(self.root), *args])
        return status, json.loads(stream.getvalue())

    def checkpoint(self):
        status, result = self.call('backup', 'create', '--owner', 'ops', '--reason', 'before change',
                                   '--release-when', 'reviewed', '--review-on', (date.today() + timedelta(days=7)).isoformat())
        self.assertEqual(status, 0, result)
        return Path(result['created']).name

    def test_restore_test_proves_usable_copy_without_touching_project(self):
        identity = self.checkpoint()
        before = (self.root / '.agentharbor/state.sqlite3').read_bytes()
        status, proof = self.call('backup', 'restore-test', identity)
        self.assertEqual(status, 0, proof)
        self.assertEqual((proof['restore_test'], proof['tasks_listed'], proof['active_project_changed']),
                         ('passed', 1, False))
        self.assertEqual((self.root / '.agentharbor/state.sqlite3').read_bytes(), before)
        self.assertEqual(self.call('backup', 'restore-test', 'checkpoint-' + '0' * 32)[0], 1)

    def test_reviewed_restore_rolls_back_and_keeps_pre_restore_checkpoint(self):
        identity = self.checkpoint()
        later = self.call('tasks', 'add', '--title', 'Added after checkpoint')[1]['id']
        status, plan = self.call('backup', 'preview-restore', identity, '--owner', 'ops')
        self.assertEqual(status, 0, plan)
        self.assertEqual(self.call('backup', 'restore', identity, '--owner', 'ops', '--review', '0' * 64)[0], 1)
        status, done = self.call('backup', 'restore', identity, '--owner', 'ops', '--review', plan['review'])
        self.assertEqual(status, 0, done)
        ids = [t['id'] for t in self.call('tasks', 'list', '--all')[1]]
        self.assertEqual(ids, [self.first])
        # Roll back with the automatic pre-restore checkpoint.
        safety = done['pre_restore_checkpoint']
        plan = self.call('backup', 'preview-restore', safety, '--owner', 'ops')[1]
        self.assertEqual(self.call('backup', 'restore', safety, '--owner', 'ops', '--review', plan['review'])[0], 0)
        self.assertEqual(sorted(t['id'] for t in self.call('tasks', 'list', '--all')[1]), sorted([self.first, later]))

    def test_restore_refuses_changed_state_and_open_database(self):
        identity = self.checkpoint()
        plan = self.call('backup', 'preview-restore', identity, '--owner', 'ops')[1]
        self.call('tasks', 'add', '--title', 'Concurrent change')
        self.assertEqual(self.call('backup', 'restore', identity, '--owner', 'ops', '--review', plan['review'])[0], 1)
        holder = subprocess.Popen([sys.executable, '-c', 'import sqlite3,sys,time;c=sqlite3.connect(sys.argv[1]);'
                                   'c.execute("select 1").fetchall();print("ready",flush=True);time.sleep(30)',
                                   str(self.root / '.agentharbor/state.sqlite3')], stdout=subprocess.PIPE, text=True)
        try:
            holder.stdout.readline()
            plan = self.call('backup', 'preview-restore', identity, '--owner', 'ops')[1]
            self.assertEqual(plan['blocked_by_processes'], [holder.pid])
            self.assertNotIn('review', plan)
        finally:
            holder.kill(); holder.wait(); holder.stdout.close()
        self.assertEqual(len(self.call('tasks', 'list', '--all')[1]), 2)


if __name__ == '__main__':
    unittest.main()
