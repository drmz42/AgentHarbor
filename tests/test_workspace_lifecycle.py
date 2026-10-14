import contextlib
from datetime import date, timedelta
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah


class WorkspaceLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / 'project'
        self.root.mkdir()
        self.git(self.root, 'init', '-q', '-b', 'main')
        self.git(self.root, 'config', 'user.name', 'Fixture')
        self.git(self.root, 'config', 'user.email', 'fixture@example.invalid')
        (self.root / 'source.txt').write_text('Original\n')
        self.git(self.root, 'add', 'source.txt')
        self.git(self.root, 'commit', '-qm', 'Initial')
        ah.initialize(self.root)
        self.path = self.base / 'workspace'
        self.assertEqual(self.call('create', '--purpose', 'Verify isolated workspace creation and preservation fixtures', '--path', str(self.path), '--owner', 'agent')[0], 0)

    def git(self, root, *args):
        return subprocess.check_output(['git', '-C', str(root), *args], text=True,
                                       stderr=subprocess.PIPE, timeout=10).strip()

    def call(self, *args):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            status = ah.main(['--project', str(self.root), 'workspace', *args])
        return status, json.loads(stream.getvalue())

    def record(self, action='ready', owner='agent', review=None):
        return self.call(action, '--path', str(self.path), '--owner', owner,
                         '--reason', 'Fixture reviewed', '--dependency', 'Retained branch',
                         '--release-when', 'Code retained and folder clean',
                         '--review-on', review or (date.today() + timedelta(days=7)).isoformat())

    def preview(self):
        return self.call('preview-release', '--path', str(self.path), '--owner', 'agent',
                         '--retain-ref', 'refs/heads/main')

    def test_ready_preview_release_keeps_directory_and_source(self):
        self.assertEqual(self.record()[0], 0)
        status, plan = self.preview()
        self.assertEqual(status, 0)
        result = self.call('release', '--path', str(self.path), '--owner', 'agent',
                           '--retain-ref', 'refs/heads/main', '--review', plan['review'])
        self.assertEqual(result[0], 0)
        self.assertFalse(result[1]['deletion_supported'])
        self.assertEqual((self.path / 'source.txt').read_text(), 'Original\n')
        self.assertNotIn('locked', self.git(self.root, 'worktree', 'list', '--porcelain'))
        self.assertEqual(self.call('status', '--path', str(self.path))[1]['status'], 'released')
        self.assertEqual(self.record()[0], 1)

    def test_retention_and_owner_enforced(self):
        self.assertEqual(self.record('retain')[0], 0)
        self.assertEqual(self.record(owner='other')[0], 1)
        self.assertEqual(self.preview()[0], 1)
        self.assertIn('locked agentharbor-active', self.git(self.root, 'worktree', 'list', '--porcelain'))
        status = self.call('status', '--path', str(self.path))[1]
        self.assertEqual(status['contract']['owner'], 'agent')
        self.assertIn('review_on', status['contract'])

    def test_dirty_untracked_and_ignored_files_block_ready(self):
        source = self.path / 'source.txt'
        source.write_text('Changed')
        self.assertEqual(self.record()[0], 1)
        source.write_text('Original\n')
        unknown = self.path / 'unique'
        unknown.write_text('Unique')
        self.assertEqual(self.record()[0], 1)
        unknown.unlink()
        ignored = self.path / '.agentharbor'
        ignored.mkdir()
        (ignored / 'private').write_text('Keep')
        self.assertEqual(self.record()[0], 1)
        self.assertEqual((ignored / 'private').read_text(), 'Keep')

    def test_detached_unique_commit_requires_retained_branch(self):
        (self.path / 'source.txt').write_text('Committed work\n')
        self.git(self.path, 'add', 'source.txt')
        self.git(self.path, 'commit', '-qm', 'Workspace work')
        self.assertEqual(self.record()[0], 0)
        self.assertEqual(self.preview()[0], 1)
        head = self.git(self.path, 'rev-parse', 'HEAD')
        self.git(self.root, 'update-ref', 'refs/heads/retained', head)
        self.assertEqual(self.call('preview-release', '--path', str(self.path), '--owner', 'agent',
                                   '--retain-ref', 'refs/heads/retained')[0], 0)

    def test_stale_preview_refuses_changed_branch_and_preserves_lock(self):
        self.record()
        _, plan = self.preview()
        (self.root / 'source.txt').write_text('Main change\n')
        self.git(self.root, 'add', 'source.txt')
        self.git(self.root, 'commit', '-qm', 'Main changed')
        self.assertEqual(self.call('release', '--path', str(self.path), '--owner', 'agent',
                                  '--retain-ref', 'refs/heads/main', '--review', plan['review'])[0], 1)
        self.assertIn('locked agentharbor-active', self.git(self.root, 'worktree', 'list', '--porcelain'))

    def test_missing_or_foreign_lock_fails_closed(self):
        self.git(self.root, 'worktree', 'unlock', str(self.path))
        self.git(self.root, 'worktree', 'lock', '--reason', 'Other owner', str(self.path))
        self.assertEqual(self.record()[0], 1)
        self.assertIn('locked Other owner', self.git(self.root, 'worktree', 'list', '--porcelain'))

    def test_expired_review_and_unknown_path_refused(self):
        self.assertEqual(self.record(review=(date.today() - timedelta(days=1)).isoformat())[0], 1)
        self.assertEqual(self.call('status', '--path', str(self.base / 'unknown'))[0], 1)

    def test_additive_metadata_does_not_reset_existing_tasks(self):
        args = ah.parser().parse_args(['tasks', 'add', '--title', 'Preserve task'])
        task = ah.tasks(self.root, args)
        self.assertEqual(self.record('retain')[0], 0)
        with contextlib.closing(sqlite3.connect(self.root / '.agentharbor/state.sqlite3')) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 1)
            self.assertEqual(db.execute('SELECT title FROM tasks WHERE id=?', (task['id'],)).fetchone()[0],
                             'Preserve task')
