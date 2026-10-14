"""Disposable real-Git/child-process proof for interrupted creation retention."""
import contextlib
from datetime import date, timedelta
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest
from unittest.mock import patch
import test_workspace_lifecycle as lifecycle
import workspace_lifecycle as implementation
import project_backup


class CreationRecoveryTests(unittest.TestCase):
    def setUp(self):
        lifecycle.WorkspaceLifecycleTests.setUp(self)
        # Inspect real procfs for this fixture and its own subprocesses; unrelated host
        # processes are outside disposable acceptance, never presumed inspectable.
        scan = implementation.cleanup_guard.processes_using
        class FixtureProcesses:
            def iterdir(self):
                me = os.getpid()
                children = Path('/proc/self/task/%d/children' % me).read_text().split()
                return iter([Path('/proc') / str(me), *[Path('/proc') / pid for pid in children]])
        scope = patch.object(implementation.cleanup_guard, 'processes_using', lambda path: scan(path, FixtureProcesses()))
        scope.start()
        self.addCleanup(scope.stop)
    git = lifecycle.WorkspaceLifecycleTests.git
    call = lifecycle.WorkspaceLifecycleTests.call

    def interrupted(self, caught=False):
        self.path = self.base / ('interrupted-' + str(len(list(self.base.iterdir()))))
        # Only this disposable child exits. The real add finishes before injected failure.
        source = str(Path(implementation.__file__).parent)
        code = """import os,sys,subprocess
sys.path.insert(0,sys.argv[1])
import agentharbor as ah
real = ah.git
def interrupted(root,*args):
    result = real(root,*args)
    if args[:2] == ('worktree','add'):
        if sys.argv[4] == 'caught':
            raise subprocess.CalledProcessError(1,['fixture'])
        os._exit(86)
    return result
ah.git = interrupted
raise SystemExit(ah.main(['--project',sys.argv[2],'workspace','create','--purpose','Verify interrupted creation preserves original source and identity','--path',sys.argv[3],'--owner','agent']))
"""
        result = subprocess.run([sys.executable, '-B', '-c', code, source, str(self.root), str(self.path),
                                 'caught' if caught else 'exit'], capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 1 if caught else 86, result.stderr)
        row = self.call('status', '--path', str(self.path))[1]
        self.assertEqual(row['status'], 'needs-review' if caught else 'creating')
        self.assertEqual(row['contract']['state'], 'creating')
        return row

    def recover(self, action='preview-recover-create', review=None, owner='agent'):
        args = [action, '--path', str(self.path), '--owner', owner, '--reason', 'Inspected interrupted creation',
                '--dependency', 'Fresh acceptance', '--release-when', 'Owner reviews retained work',
                '--review-on', (date.today() + timedelta(days=7)).isoformat()]
        if review is not None:
            args.extend(['--review', review])
        return self.call(*args)

    def state_bytes(self):
        return (self.root / '.agentharbor/state.sqlite3').read_bytes()

    def change_contract(self, callback):
        with contextlib.closing(sqlite3.connect(self.root / '.agentharbor/state.sqlite3')) as db:
            value = json.loads(db.execute('SELECT contract FROM workspace_lifecycle WHERE path=?', (str(self.path),)).fetchone()[0])
            callback(value)
            db.execute('UPDATE workspace_lifecycle SET contract=? WHERE path=?', (json.dumps(value), str(self.path)))
            db.commit()

    def test_real_child_death_readonly_preview_and_reviewed_retention(self):
        row = self.interrupted()
        config = (self.root / '.agentharbor/config.json').read_bytes()
        before = self.state_bytes()
        inode = (self.root / '.agentharbor/state.sqlite3').stat().st_ino
        status, plan = self.recover()
        self.assertEqual(status, 0, plan)
        self.assertEqual(before, self.state_bytes())
        self.assertEqual(plan['operation'], 'retain-interrupted-creation')
        self.assertFalse(plan['deletion_supported'])
        status, result = self.recover('recover-create', plan['review'])
        self.assertEqual(status, 0, result)
        self.assertTrue(result['files_preserved'])
        self.assertEqual(self.call('status', '--path', str(self.path))[1]['status'], 'retain')
        self.assertEqual(self.git(self.path, 'rev-parse', 'HEAD'), row['base'])
        self.assertIn('locked agentharbor-active', self.git(self.root, 'worktree', 'list', '--porcelain'))
        self.assertEqual((self.path / 'source.txt').read_text(), 'Original\n')
        self.assertEqual((self.root / '.agentharbor/config.json').read_bytes(), config)
        self.assertEqual((self.root / '.agentharbor/state.sqlite3').stat().st_ino, inode)
        self.assertEqual(self.recover('recover-create', plan['review'])[0], 1)
        self.assertEqual(self.call('resume', '--path', str(self.path), '--owner', 'agent', '--reason', 'Reviewed')[0], 0)

    def test_caught_add_failure_with_complete_locked_tree_can_be_retained(self):
        self.interrupted(caught=True)
        status, plan = self.recover()
        self.assertEqual(status, 0, plan)
        self.assertEqual(self.recover('recover-create', plan['review'])[0], 0)

    def test_dirty_ignored_files_other_rows_and_scopes_survive(self):
        self.interrupted()
        (self.path / 'source.txt').write_text('Owner changes\n')
        (self.path / 'unique-evidence').write_text('Retain me')
        private = self.path / '.agentharbor'
        private.mkdir()
        (private / 'private').write_text('Synthetic fixture')
        with contextlib.closing(sqlite3.connect(self.root / '.agentharbor/state.sqlite3')) as db:
            db.execute('CREATE TABLE workspace_edit_scopes(workspace TEXT,target TEXT,owner TEXT,base TEXT,status TEXT)')
            db.execute('INSERT INTO workspace_edit_scopes VALUES (?,?,?,?,?)', (str(self.path), 'source.txt', 'agent', 'fixture', 'active'))
            db.commit()
            rows = db.execute('SELECT * FROM workspaces WHERE path!=?', (str(self.path),)).fetchall()
        status, plan = self.recover()
        self.assertEqual(status, 0, plan)
        self.assertTrue(plan['dirty'])
        self.assertEqual(self.recover('recover-create', plan['review'])[0], 0)
        self.assertEqual((self.path / 'unique-evidence').read_text(), 'Retain me')
        self.assertEqual((private / 'private').read_text(), 'Synthetic fixture')
        self.assertEqual((self.path / 'source.txt').read_text(), 'Owner changes\n')
        self.assertEqual(self.call('claims', '--path', str(self.path))[1]['scopes'][0]['status'], 'active')
        with contextlib.closing(sqlite3.connect(self.root / '.agentharbor/state.sqlite3')) as db:
            self.assertEqual(rows, db.execute('SELECT * FROM workspaces WHERE path!=?', (str(self.path),)).fetchall())

    def test_live_or_uninspectable_creator_blocks_without_git_probe(self):
        self.interrupted()
        original = implementation.resource_guard.process_identity
        for value in (lambda pid: original(os.getpid()), lambda pid: (_ for _ in ()).throw(PermissionError())):
            self.change_contract(lambda c: c.update(creator_identity=original(os.getpid())))
            with patch.object(implementation.resource_guard, 'process_identity', side_effect=value), patch.object(implementation, 'inspect_worktree', side_effect=AssertionError('Unexpected Git probe')):
                before = self.state_bytes()
                self.assertEqual(self.recover()[0], 1)
                self.assertEqual(before, self.state_bytes())

    def test_stale_wrong_owner_and_changed_journal_refuse(self):
        self.interrupted()
        _, plan = self.recover()
        self.assertEqual(self.recover(owner='other')[0], 1)
        self.assertEqual(self.recover('recover-create', '0' * 64)[0], 1)
        (self.path / 'new-evidence').write_text('Preserve')
        self.assertEqual(self.recover('recover-create', plan['review'])[0], 1)
        _, refreshed = self.recover()
        self.change_contract(lambda c: c.update(owner='other'))
        before = self.state_bytes()
        self.assertEqual(self.recover('recover-create', refreshed['review'])[0], 1)
        self.assertEqual(before, self.state_bytes())

    def test_missing_foreign_unlocked_changed_head_and_symlink_refuse(self):
        for condition in ('missing', 'foreign-lock', 'unlocked', 'head', 'symlink', 'foreign-repository'):
            with self.subTest(condition=condition):
                self.interrupted()
                if condition == 'missing':
                    self.path.rename(self.base / ('moved-' + self.path.name))
                elif condition in ('foreign-lock', 'unlocked'):
                    self.git(self.root, 'worktree', 'unlock', str(self.path))
                    if condition == 'foreign-lock':
                        self.git(self.root, 'worktree', 'lock', '--reason', 'Other owner', str(self.path))
                elif condition == 'head':
                    (self.path / 'source.txt').write_text('Unique committed work')
                    self.git(self.path, 'add', 'source.txt')
                    self.git(self.path, 'commit', '-qm', 'Unique')
                elif condition == 'symlink':
                    moved = self.base / ('moved-' + self.path.name)
                    self.path.rename(moved)
                    self.path.symlink_to(moved, target_is_directory=True)
                else:
                    moved = self.base / ('moved-' + self.path.name)
                    self.path.rename(moved)
                    self.path.mkdir()
                    self.git(self.path, 'init', '-q')
                before = self.state_bytes()
                self.assertEqual(self.recover()[0], 1)
                self.assertEqual(before, self.state_bytes())

    def test_legacy_or_invalid_identity_and_active_records_never_adopted(self):
        self.interrupted()
        self.change_contract(lambda c: c.pop('creator_identity'))
        before = self.state_bytes()
        self.assertEqual(self.recover()[0], 1)
        self.assertEqual(before, self.state_bytes())
        for status in ('active', 'retain', 'ready', 'released'):
            with contextlib.closing(sqlite3.connect(self.root / '.agentharbor/state.sqlite3')) as db:
                db.execute('UPDATE workspaces SET status=? WHERE path=?', (status, str(self.path)))
                db.commit()
            self.assertEqual(self.recover()[0], 1)
        with contextlib.closing(sqlite3.connect(self.root / '.agentharbor/state.sqlite3')) as db:
            db.execute('UPDATE workspaces SET status=? WHERE path=?', ('creating', str(self.path)))
            db.execute('DELETE FROM workspace_lifecycle WHERE path=?', (str(self.path),))
            db.commit()
        self.assertEqual(self.recover()[0], 1)

    def test_failed_transaction_preserves_lock_and_allows_fresh_retry(self):
        self.interrupted()
        _, plan = self.recover()
        before = self.state_bytes()
        with patch.object(implementation, 'save', side_effect=sqlite3.OperationalError('Injected failure')):
            self.assertEqual(self.recover('recover-create', plan['review'])[0], 1)
        self.assertEqual(before, self.state_bytes())
        self.assertIn('locked agentharbor-active', self.git(self.root, 'worktree', 'list', '--porcelain'))
        self.assertEqual(self.recover('recover-create', plan['review'])[0], 0)

    def test_checkpoint_preserves_creation_authority_and_restore_protects_it(self):
        self.interrupted()
        args = ['backup', 'create', '--owner', 'ops', '--reason', 'Recovery fixture', '--release-when', 'Reviewed',
                '--review-on', (date.today() + timedelta(days=7)).isoformat()]
        import agentharbor as ah
        result = ah.project_backup.execute(self.root, ah.parser().parse_args(args), ah.confined, ah.database)
        checkpoint = Path(result['created'])
        project_backup.verify(checkpoint)
        with contextlib.closing(sqlite3.connect(checkpoint / 'state.sqlite3')) as db:
            contract = json.loads(db.execute('SELECT contract FROM workspace_lifecycle WHERE path=?', (str(self.path),)).fetchone()[0])
            self.assertEqual(contract['state'], 'creating')
            self.assertIn('creator_identity', contract)
        import checkpoint_restore
        _, reasons = checkpoint_restore.protected_state(self.root / '.agentharbor/state.sqlite3')
        self.assertIn('workspace_lifecycle', reasons)
        self.assertIn('workspaces', reasons)


    def test_active_child_or_unknown_visibility_blocks_and_preserves_state(self):
        self.interrupted()
        child = subprocess.Popen([sys.executable, '-c', "import os,sys,time;os.write(1,b'ready');time.sleep(30)"],
                                 cwd=self.path, stdout=subprocess.PIPE)
        try:
            self.assertEqual(child.stdout.read(5), b'ready')
            before = self.state_bytes()
            self.assertEqual(self.recover()[0], 1)
            self.assertEqual(before, self.state_bytes())
        finally:
            child.terminate()
            child.wait(timeout=5)
            child.stdout.close()
        for observed in (([], True, False), ([], False, True)):
            with patch.object(implementation.cleanup_guard, 'processes_using', return_value=observed):
                self.assertEqual(self.recover()[0], 1)
                self.assertEqual(before, self.state_bytes())
        self.assertEqual(self.recover()[0], 0)

    def test_creator_and_process_proof_are_rechecked_before_apply(self):
        row = self.interrupted()
        _, plan = self.recover()
        before = self.state_bytes()
        with patch.object(implementation.resource_guard, 'process_identity', return_value=row['contract']['creator_identity']):
            self.assertEqual(self.recover('recover-create', plan['review'])[0], 1)
        with patch.object(implementation.cleanup_guard, 'processes_using', return_value=([987654], False, False)):
            self.assertEqual(self.recover('recover-create', plan['review'])[0], 1)
        self.assertEqual(before, self.state_bytes())
        self.assertEqual(self.recover('recover-create', plan['review'])[0], 0)
