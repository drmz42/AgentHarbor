from datetime import date, timedelta
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch
import test_workspace_lifecycle as lifecycle
import workspace_lifecycle as implementation


class RecoveryTests(unittest.TestCase):
    setUp = lifecycle.WorkspaceLifecycleTests.setUp
    git = lifecycle.WorkspaceLifecycleTests.git
    call = lifecycle.WorkspaceLifecycleTests.call
    record = lifecycle.WorkspaceLifecycleTests.record
    preview = lifecycle.WorkspaceLifecycleTests.preview

    def interrupted(self):
        self.assertEqual(self.call('preflight', '--path', str(self.path), '--owner', 'agent',
                                  '--base-ref', 'refs/heads/main', '--target', 'source.txt')[0], 0)
        self.assertEqual(self.record()[0], 0)
        _, proposed = self.preview()
        with patch.object(implementation, 'save', side_effect=sqlite3.OperationalError('interrupted')):
            result = self.call('release', '--path', str(self.path), '--owner', 'agent',
                               '--retain-ref', 'refs/heads/main', '--review', proposed['review'])
        self.assertEqual(result[0], 1)
        self.assertNotIn('locked', self.git(self.root, 'worktree', 'list', '--porcelain'))
        self.assertEqual(self.call('status', '--path', str(self.path))[1]['status'], 'ready')

    def recover(self, action='preview-recover-lock', review=None, owner='agent'):
        args = [action, '--path', str(self.path), '--owner', owner, '--reason', 'Interrupted release reviewed',
                '--dependency', 'New acceptance review', '--release-when', 'Revalidated and retained branch',
                '--review-on', (date.today() + timedelta(days=7)).isoformat()]
        if review is not None:
            args.extend(['--review', review])
        return self.call(*args)

    def test_interrupted_release_restores_lock_retention_and_reservations(self):
        self.interrupted()
        status, preview = self.recover()
        self.assertEqual(status, 0)
        self.assertFalse(preview['deletion_supported'])
        self.assertNotIn('locked', self.git(self.root, 'worktree', 'list', '--porcelain'))
        self.assertEqual(self.recover('recover-lock', preview['review'])[0], 0)
        self.assertIn('locked agentharbor-active', self.git(self.root, 'worktree', 'list', '--porcelain'))
        self.assertEqual(self.call('status', '--path', str(self.path))[1]['status'], 'retain')
        self.assertEqual(self.call('claims', '--path', str(self.path))[1]['scopes'][0]['status'], 'active')
        self.assertEqual((self.path / 'source.txt').read_text(), 'Original\n')
        self.assertEqual(self.recover('recover-lock', preview['review'])[0], 1)

    def test_dirty_files_are_preserved_and_stale_status_requires_new_preview(self):
        self.interrupted()
        _, preview = self.recover()
        (self.path / 'unique-evidence').write_text('Keep it')
        self.assertEqual(self.recover('recover-lock', preview['review'])[0], 1)
        status, refreshed = self.recover()
        self.assertEqual(status, 0)
        self.assertTrue(refreshed['dirty'])
        self.assertEqual(self.recover('recover-lock', refreshed['review'])[0], 0)
        self.assertEqual((self.path / 'unique-evidence').read_text(), 'Keep it')
        self.assertEqual(self.record()[0], 1)  # It cannot become ready while evidence is untracked.

    def test_foreign_lock_wrong_owner_changed_head_and_missing_path_fail_closed(self):
        self.interrupted()
        self.assertEqual(self.recover(owner='intruder')[0], 1)
        self.git(self.root, 'worktree', 'lock', '--reason', 'External owner', str(self.path))
        self.assertEqual(self.recover()[0], 1)
        self.git(self.root, 'worktree', 'unlock', str(self.path))
        (self.path / 'source.txt').write_text('New committed work\n')
        self.git(self.path, 'add', 'source.txt')
        self.git(self.path, 'commit', '-qm', 'Changed head')
        self.assertEqual(self.recover()[0], 1)
        self.path.rename(self.base / 'moved')
        self.assertEqual(self.recover()[0], 1)
        self.assertEqual(self.call('claims', '--path', str(self.path))[1]['scopes'][0]['status'], 'active')

    def test_committed_release_is_never_reclassified_as_interruption(self):
        self.record()
        _, preview = self.preview()
        self.assertEqual(self.call('release', '--path', str(self.path), '--owner', 'agent',
                                  '--retain-ref', 'refs/heads/main', '--review', preview['review'])[0], 0)
        self.assertEqual(self.recover()[0], 1)
        self.assertNotIn('locked', self.git(self.root, 'worktree', 'list', '--porcelain'))

    def test_failed_recovery_after_lock_can_finish_using_guarded_retain(self):
        self.interrupted()
        _, preview = self.recover()
        with patch.object(implementation, 'save', side_effect=sqlite3.OperationalError('interrupted')):
            self.assertEqual(self.recover('recover-lock', preview['review'])[0], 1)
        self.assertIn('locked agentharbor-active', self.git(self.root, 'worktree', 'list', '--porcelain'))
        self.assertEqual(self.recover()[0], 1)  # Never replace a lock on blind retry.
        self.assertEqual(self.record('retain')[0], 0)
        self.assertEqual(self.call('status', '--path', str(self.path))[1]['status'], 'retain')
