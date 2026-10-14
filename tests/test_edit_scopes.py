import concurrent.futures
from pathlib import Path
import subprocess
import sys
import unittest
import test_workspace_lifecycle as lifecycle


class EditScopeTests(unittest.TestCase):
    setUp = lifecycle.WorkspaceLifecycleTests.setUp
    git = lifecycle.WorkspaceLifecycleTests.git
    call = lifecycle.WorkspaceLifecycleTests.call
    record = lifecycle.WorkspaceLifecycleTests.record
    preview = lifecycle.WorkspaceLifecycleTests.preview
    def second(self):
        second = self.base / 'second'
        self.assertEqual(self.call('create', '--purpose', 'Verify isolated workspace creation and preservation fixtures', '--path', str(second), '--owner', 'other')[0], 0)
        return second

    def preflight(self, *targets, path=None, owner='agent'):
        args = ['preflight', '--path', str(path or self.path), '--owner', owner, '--base-ref', 'refs/heads/main']
        for target in targets:
            args.extend(['--target', target])
        return self.call(*args)

    def test_overlapping_directories_block_other_workspace_atomically(self):
        second = self.second()
        self.assertEqual(self.preflight('src', 'docs/owner.md')[0], 0)
        self.assertEqual(self.preflight('src/file.py', 'independent.py', path=second, owner='other')[0], 1)
        self.assertEqual(self.call('claims', '--path', str(second))[1]['scopes'], [])
        self.assertEqual(self.preflight('src-other/file.py', path=second, owner='other')[0], 0)

    def test_inverse_directory_overlap_and_idempotent_owner_claim(self):
        second = self.second()
        self.assertEqual(self.preflight('src/file.py')[0], 0)
        self.assertEqual(self.preflight('src/file.py')[0], 0)
        self.assertEqual(len(self.call('claims', '--path', str(self.path))[1]['scopes']), 1)
        self.assertEqual(self.preflight('src', path=second, owner='other')[0], 1)
        self.assertEqual(self.preflight('other.py', owner='intruder')[0], 1)

    def test_stale_base_and_dirty_workspace_do_not_reserve_targets(self):
        (self.root / 'source.txt').write_text('Main changed\n')
        self.git(self.root, 'add', 'source.txt')
        self.git(self.root, 'commit', '-qm', 'New main')
        self.assertEqual(self.preflight('source.txt')[0], 1)
        self.assertEqual(self.call('claims', '--path', str(self.path))[1]['scopes'], [])
        self.git(self.path, 'checkout', '--detach', 'main')
        # Initial recorded base stays stale even if HEAD was moved manually.
        self.assertEqual(self.preflight('source.txt')[0], 1)

    def test_unsafe_scope_paths_and_symlinks_refused(self):
        for target in ('.', '../escape', '/tmp/file', './source.txt', '.git/config', '.agentharbor/state.sqlite3', 'src/*'):
            self.assertEqual(self.preflight(target)[0], 1, target)
        (self.path / 'link').symlink_to(self.root, target_is_directory=True)
        self.assertEqual(self.preflight('link/source.txt')[0], 1)
        self.assertEqual(self.call('claims', '--path', str(self.path))[1]['scopes'], [])

    def test_retention_missing_folder_and_resume_preserve_reservations(self):
        second = self.second()
        self.assertEqual(self.preflight('source.txt')[0], 0)
        self.assertEqual(self.record('retain')[0], 0)
        self.assertEqual(self.preflight('other.txt')[0], 1)
        self.assertEqual(self.preflight('source.txt', path=second, owner='other')[0], 1)
        self.assertEqual(self.call('resume', '--path', str(self.path), '--owner', 'agent', '--reason', 'Continue')[0], 0)
        self.assertEqual(self.preflight('source.txt')[0], 0)
        self.path.rename(self.base / 'temporarily-moved')
        self.assertEqual(self.preflight('source.txt', path=second, owner='other')[0], 1)

    def test_release_closes_scopes_without_deleting_workspace(self):
        second = self.second()
        self.preflight('source.txt')
        self.record()
        _, review = self.preview()
        self.assertEqual(len(review['scopes']), 1)
        self.assertEqual(self.call('release', '--path', str(self.path), '--owner', 'agent',
                                  '--retain-ref', 'refs/heads/main', '--review', review['review'])[0], 0)
        self.assertTrue(self.path.is_dir())
        self.assertEqual(self.call('claims', '--path', str(self.path))[1]['scopes'][0]['status'], 'closed')
        self.assertEqual(self.preflight('source.txt', path=second, owner='other')[0], 0)

    def test_competing_processes_reserve_one_scope_only(self):
        second = self.second()
        def claim(pair):
            path, owner = pair
            command = [sys.executable, str(ah_path()), '--project', str(self.root), 'workspace', 'preflight',
                       '--path', str(path), '--owner', owner, '--base-ref', 'refs/heads/main', '--target', 'shared.py']
            return subprocess.run(command, capture_output=True, text=True, timeout=20).returncode
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(claim, [(self.path, 'agent'), (second, 'other')])), [0, 1])


def ah_path():
    return Path(__file__).resolve().parents[1] / 'agentharbor.py'
