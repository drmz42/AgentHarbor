import contextlib
from contextlib import closing
import io
import json
import os
from pathlib import Path
import sqlite3
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah
import project_doctor as doctor


class DoctorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def finding(self, code):
        return next(f for f in doctor.diagnose(self.root, 'test')['findings'] if f['code'] == code)

    def snapshot(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def test_uninitialized_preview_no_writes(self):
        before = self.snapshot()
        f = self.finding('state')
        self.assertEqual(f['next_command'][-2:], ['onboard', 'preview'])
        self.assertEqual(before, self.snapshot())

    def test_claimed_state_no_write_or_private_title(self):
        ah.initialize(self.root)
        with closing(ah.database(self.root)) as db, db:
            db.execute("INSERT INTO tasks VALUES ('id','PRIVATE-TITLE','doing','PRIVATE-OWNER',1)")
        before = self.snapshot()
        report = doctor.diagnose(self.root, 'test')
        state = next(f for f in report['findings'] if f['code'] == 'state')
        self.assertIn('1 claimed tasks', state['message'])
        self.assertNotIn('PRIVATE', json.dumps(report))
        self.assertEqual(before, self.snapshot())

    def test_linked_state_refused(self):
        target = self.root / 'outside'; target.mkdir()
        (self.root / '.agentharbor').symlink_to(target, target_is_directory=True)
        self.assertEqual(self.finding('state')['status'], 'warning')
        self.assertEqual(list(target.iterdir()), [])

    def test_partial_state_preserved(self):
        state = self.root / '.agentharbor'; state.mkdir()
        (state / 'unknown').write_bytes(b'unique')
        before = self.snapshot()
        self.assertEqual(self.finding('state')['status'], 'warning')
        self.assertEqual(before, self.snapshot())

    def test_corrupt_database_sanitized(self):
        ah.initialize(self.root)
        (self.root / '.agentharbor/state.sqlite3').write_bytes(b'PRIVATE DATABASE')
        before = self.snapshot()
        f = self.finding('state')
        self.assertEqual(f['status'], 'warning')
        self.assertNotIn('PRIVATE', json.dumps(f))
        self.assertEqual(before, self.snapshot())

    def test_journal_not_opened(self):
        ah.initialize(self.root)
        for suffix in ('-wal', '-shm', '-journal'):
            path = self.root / ('.agentharbor/state.sqlite3' + suffix)
            path.write_bytes(b'private')
            with patch.object(doctor.sqlite3, 'connect', side_effect=AssertionError('must not open')):
                self.assertEqual(self.finding('state')['status'], 'unknown')
            path.unlink()

    def test_unknown_schema_preserved(self):
        ah.initialize(self.root)
        with closing(ah.database(self.root)) as db, db:
            db.execute('PRAGMA user_version=99')
        before = self.snapshot()
        self.assertEqual(self.finding('state')['status'], 'warning')
        self.assertEqual(before, self.snapshot())

    @unittest.skipUnless(shutil.which('git'), 'Git is not installed')
    def test_git_dirty_without_paths_or_index_write(self):
        subprocess.run(['git', 'init', '-q', str(self.root)], check=True)
        p = self.root / 'private-name'; p.write_text('private')
        subprocess.run(['git', '-C', str(self.root), 'add', 'private-name'], check=True)
        index = (self.root / '.git/index').read_bytes()
        f = self.finding('git')
        self.assertEqual(f['status'], 'warning')
        self.assertNotIn('private-name', json.dumps(f))
        self.assertEqual(index, (self.root / '.git/index').read_bytes())
        self.assertFalse((self.root / '.git/index.lock').exists())

    def test_git_timeout_is_unknown(self):
        with patch.object(doctor.shutil, 'which', return_value='/bin/git'), patch.object(
                doctor.subprocess, 'run', side_effect=subprocess.TimeoutExpired('git', 3)):
            self.assertEqual(self.finding('git')['status'], 'unknown')

    def test_cli_reports_findings(self):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            code = ah.main(['--project', str(self.root), 'doctor'])
        self.assertEqual(code, 0)
        report = json.loads(stream.getvalue())
        self.assertTrue(report['read_only'])
        self.assertFalse(report['ok'])
        self.assertTrue(report['findings'])
