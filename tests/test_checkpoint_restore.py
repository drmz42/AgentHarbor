import contextlib
import os
import fcntl
import sqlite3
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
import checkpoint_restore
import cleanup_guard


class CheckpointRestoreTests(unittest.TestCase):
    def setUp(self):
        scan = cleanup_guard.processes_using
        class TestProcesses:
            def iterdir(self):
                me = os.getpid()
                children = Path('/proc/self/task/%d/children' % me).read_text().split()
                return iter([Path('/proc') / str(me), *[Path('/proc') / pid for pid in children]])
        scope = patch.object(cleanup_guard, 'processes_using', lambda path: scan(path, TestProcesses()))
        scope.start()
        self.addCleanup(scope.stop)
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

    def test_usage_checkpoint_reopens_but_live_restore_refuses_either_direction(self):
        import operator_reports
        empty = self.checkpoint()
        transcript = self.root / 'example.jsonl'
        transcript.write_text(json.dumps({'message': {'id': 'example', 'usage': {'output_tokens': 19}}}))
        operator_reports.record_session_usage(self.root, 'example', transcript)
        with_usage = self.checkpoint()
        status, proof = self.call('backup', 'verify', with_usage)
        self.assertEqual(status, 0, proof)
        self.assertEqual(proof['rows']['session_usage'], 1)
        status, proof = self.call('backup', 'restore-test', with_usage)
        self.assertEqual(status, 0, proof)
        self.assertEqual(proof['doctor_state'], 'ok')
        for identity in (empty, with_usage):
            if identity == with_usage:
                with contextlib.closing(ah.database(self.root)) as db, db:
                    db.execute('DELETE FROM session_usage')
            state = self.root / '.agentharbor/state.sqlite3'
            before = state.read_bytes()
            status, plan = self.call('backup', 'preview-restore', identity, '--owner', 'ops')
            self.assertEqual(status, 0, plan)
            self.assertFalse(plan['eligible'])
            self.assertIn('session_usage', ' '.join(plan['reasons']))
            self.assertNotIn('review', plan)
            self.assertEqual(state.read_bytes(), before)

    def test_reviewed_restore_rolls_back_and_keeps_pre_restore_checkpoint(self):
        identity = self.checkpoint()
        later = self.call('tasks', 'add', '--title', 'Added after checkpoint')[1]['id']
        status, plan = self.call('backup', 'preview-restore', identity, '--owner', 'ops')
        self.assertEqual(status, 0, plan)
        self.assertEqual(self.call('backup', 'restore', identity, '--owner', 'ops', '--review', '0' * 64)[0], 1)
        inode = (self.root / '.agentharbor/state.sqlite3').stat().st_ino
        config = (self.root / '.agentharbor/config.json').read_bytes()
        status, done = self.call('backup', 'restore', identity, '--owner', 'ops', '--review', plan['review'])
        self.assertEqual((self.root / '.agentharbor/state.sqlite3').stat().st_ino, inode)
        self.assertEqual((self.root / '.agentharbor/config.json').read_bytes(), config)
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


    def test_unknown_process_visibility_refuses_even_without_visible_holders(self):
        identity = self.checkpoint()
        before = (self.root / '.agentharbor/state.sqlite3').read_bytes()
        with patch.object(cleanup_guard, 'processes_using', return_value=([], 1, 2)):
            status, plan = self.call('backup', 'preview-restore', identity, '--owner', 'ops')
            self.assertEqual(status, 0)
            self.assertFalse(plan['eligible'])
            self.assertNotIn('review', plan)
            self.assertEqual(self.call('backup', 'restore', identity, '--owner', 'ops', '--review', '0'*64)[0], 1)
        self.assertEqual((self.root / '.agentharbor/state.sqlite3').read_bytes(), before)

    def test_different_config_is_preserved_and_never_swapped(self):
        identity = self.checkpoint()
        config = self.root / '.agentharbor/config.json'
        config.write_bytes(config.read_bytes() + b' ')
        before = config.read_bytes()
        status, plan = self.call('backup', 'preview-restore', identity, '--owner', 'ops')
        self.assertEqual(status, 0)
        self.assertFalse(plan['eligible'])
        self.assertNotIn('review', plan)
        self.assertEqual(config.read_bytes(), before)

    def test_live_or_checkpoint_task_claims_are_never_replayed_or_lost(self):
        identity = self.checkpoint()
        self.assertEqual(self.call('tasks', 'claim', self.first, '--owner', 'agent')[0], 0)
        plan = self.call('backup', 'preview-restore', identity, '--owner', 'ops')[1]
        self.assertFalse(plan['eligible'])
        doing = self.checkpoint()
        self.assertEqual(self.call('tasks', 'done', self.first, '--owner', 'agent')[0], 0)
        self.assertFalse(self.call('backup', 'preview-restore', doing, '--owner', 'ops')[1]['eligible'])
        self.assertEqual(self.call('tasks', 'list', '--all')[1][0]['status'], 'done')

    def test_protected_operational_tables_refuse_in_either_current_or_target(self):
        clean = self.checkpoint()
        for table in ('workspaces', 'artifacts', 'workspace_lifecycle', 'workspace_edit_scopes', 'cleanup_log'):
            with self.subTest(table=table):
                with contextlib.closing(ah.database(self.root)) as db, db:
                    if table == 'workspaces':
                        db.execute("INSERT INTO workspaces VALUES ('/protected','base','owner','retain')")
                    elif table == 'artifacts':
                        db.execute("INSERT INTO artifacts VALUES ('protected','retain','unique','owner','review','')")
                    else:
                        db.execute('CREATE TABLE IF NOT EXISTS '+table+'(protected TEXT)')
                        db.execute('INSERT INTO '+table+" VALUES ('obligation')")
                self.assertFalse(self.call('backup', 'preview-restore', clean, '--owner', 'ops')[1]['eligible'])
                retained = self.checkpoint()
                with contextlib.closing(ah.database(self.root)) as db, db:
                    db.execute('DELETE FROM '+table)
                self.assertFalse(self.call('backup', 'preview-restore', retained, '--owner', 'ops')[1]['eligible'])

    def test_existing_cooperative_connection_blocks_restore_before_checkpoint(self):
        identity = self.checkpoint()
        plan = self.call('backup', 'preview-restore', identity, '--owner', 'ops')[1]
        before = self.call('backup', 'list')[1]
        with contextlib.closing(ah.database(self.root)):
            self.assertEqual(self.call('backup', 'restore', identity, '--owner', 'ops', '--review', plan['review'])[0], 1)
        self.assertEqual(self.call('backup', 'list')[1], before)

    def test_exclusive_project_lock_blocks_cooperative_reads_and_writes(self):
        import operator_reports
        transcript = self.root / 'example.jsonl'
        transcript.write_text('{}')
        descriptor = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(self.call('tasks', 'list')[0], 1)
            self.assertEqual(self.call('tasks', 'add', '--title', 'Cannot race restore')[0], 1)
            with self.assertRaisesRegex(ValueError, 'busy'):
                operator_reports.record_session_usage(self.root, 'example', transcript)
        finally:
            os.close(descriptor)
        self.assertEqual(len(self.call('tasks', 'list')[1]), 1)

    def test_sidecars_and_incomplete_initialization_are_preserved_and_refused(self):
        identity = self.checkpoint()
        for suffix in ('-wal', '-shm', '-journal'):
            sidecar = self.root / ('.agentharbor/state.sqlite3'+suffix)
            sidecar.write_bytes(b'Unknown recovery data')
            self.assertEqual(self.call('backup', 'preview-restore', identity, '--owner', 'ops')[0], 1)
            self.assertEqual(sidecar.read_bytes(), b'Unknown recovery data')
            sidecar.unlink()
        receipt = self.root / '.agentharbor/init-complete.json'
        original = receipt.read_bytes()
        receipt.unlink()
        self.assertEqual(self.call('backup', 'preview-restore', identity, '--owner', 'ops')[0], 1)
        receipt.write_bytes(original)

    def test_interrupted_sqlite_copy_rolls_back_and_retains_verified_recovery(self):
        # A real multi-page copy must fail before SQLite commits the destination.
        with contextlib.closing(ah.database(self.root)) as db, db:
            for n in range(100):
                db.execute("INSERT INTO events(id,action,owner,created) VALUES ('fixture','test',?,0)", ('x'*10000,))
        identity = self.checkpoint()
        self.call('tasks', 'add', '--title', 'Current state survives failed copy')
        before = (self.root / '.agentharbor/state.sqlite3').read_bytes()
        count_before = len(self.call('backup', 'list')[1]['checkpoints'])
        plan = self.call('backup', 'preview-restore', identity, '--owner', 'ops')[1]
        connect = sqlite3.connect
        class AbortCopy(sqlite3.Connection):
            def backup(self, target, **kwargs):
                def fail(status, remaining, total):
                    if status == sqlite3.SQLITE_OK:
                        raise ValueError('Injected mid-copy interruption')
                return super().backup(target, pages=4, progress=fail)
        def source_only(filename, *args, **kwargs):
            if isinstance(filename, str) and identity in filename and 'immutable=1' in filename:
                kwargs['factory'] = AbortCopy
            return connect(filename, *args, **kwargs)
        with patch.object(sqlite3, 'connect', source_only):
            status, result = self.call('backup', 'restore', identity, '--owner', 'ops', '--review', plan['review'])
        self.assertEqual(status, 1, result)
        self.assertIn('Injected mid-copy', result['error'])
        self.assertEqual((self.root / '.agentharbor/state.sqlite3').read_bytes(), before)
        self.assertEqual(len(self.call('tasks', 'list', '--all')[1]), 2)
        checkpoints = self.call('backup', 'list')[1]['checkpoints']
        self.assertEqual(len(checkpoints), count_before+1)
        for entry in checkpoints:
            self.assertEqual(self.call('backup', 'verify', entry['id'])[0], 0)


if __name__ == '__main__':
    unittest.main()
