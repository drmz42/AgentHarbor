from datetime import date
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import shutil
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah
import cleanup_guard


class CleanupGuardTests(unittest.TestCase):
    def setUp(self):
        # Model a fully inspectable test scope, not the shared CI host. Unknown
        # visibility is injected separately and must still refuse cleanup.
        scan = cleanup_guard.processes_using
        class TestProcesses:
            def iterdir(self):
                me = os.getpid()
                children = Path('/proc/self/task/%d/children' % me).read_text().split()
                return iter([Path('/proc') / str(me), *[Path('/proc') / pid for pid in children]])
        def scoped_scan(path, proc=None):
            return scan(path, TestProcesses() if proc is None else proc)
        process_scope = patch.object(cleanup_guard, 'processes_using', scoped_scan)
        process_scope.start()
        self.addCleanup(process_scope.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / 'project'
        self.root.mkdir()
        for args in (('init', '-q', '-b', 'main'), ('config', 'user.name', 'F'), ('config', 'user.email', 'f@x.invalid')):
            subprocess.run(['git', '-C', str(self.root), *args], check=True)
        (self.root / 'src.py').write_text('print(1)\n')
        subprocess.run(['git', '-C', str(self.root), 'add', 'src.py'], check=True)
        subprocess.run(['git', '-C', str(self.root), 'commit', '-qm', 'init'], check=True)
        self.assertEqual(self.call('init')[0], 0)
        self.build = self.root / 'build'
        (self.build / 'sub').mkdir(parents=True)
        (self.build / 'sub/out.js').write_text('x' * 1000)
        (self.build / 'link').symlink_to('/etc')
        self.register('build')

    def call(self, *args):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            status = ah.main(['--project', str(self.root), *args])
        return status, json.loads(stream.getvalue())

    def register(self, path, policy='reproducible', owner='agent'):
        extra = ['--recipe', 'npm run build'] if policy == 'reproducible' else ['--release-when', 'never', '--dependency', 'Fixture custody', '--review-on', date.today().isoformat()]
        self.assertEqual(self.call('artifacts', 'register', '--path', path, '--policy', policy,
                                   '--reason', 'fixture', '--owner', owner, *extra)[0], 0)

    def preview(self, path='build', owner='agent'):
        return self.call('cleanup', 'preview-delete', '--path', path, '--owner', owner)[1]

    def test_delete_moves_to_trash_and_restore_brings_it_back(self):
        plan = self.preview()
        self.assertTrue(plan['eligible'], plan['reasons'])
        self.assertEqual((plan['bytes'], plan['entries']), (1000, 4))
        status, moved = self.call('cleanup', 'delete', '--path', 'build', '--owner', 'agent', '--review', plan['review'])
        self.assertEqual(status, 0)
        self.assertFalse(self.build.exists())
        self.assertTrue(Path('/etc').is_dir())  # symlink target untouched
        self.assertEqual(self.call('cleanup', 'restore', '--id', str(moved['id']), '--owner', 'other')[0], 1)
        self.assertEqual(self.call('cleanup', 'restore', '--id', str(moved['id']), '--owner', 'agent')[0], 0)
        self.assertEqual((self.build / 'sub/out.js').read_text(), 'x' * 1000)
        self.assertEqual(self.call('cleanup', 'trash')[1]['trash'][0]['state'], 'restored')

    def test_purge_needs_hold_and_its_own_review(self):
        plan = self.preview()
        moved = self.call('cleanup', 'delete', '--path', 'build', '--owner', 'agent', '--review', plan['review'])[1]
        self.assertEqual(self.call('cleanup', 'preview-purge', '--id', str(moved['id']), '--owner', 'agent')[0], 1)
        recovery = self.base / 'retained-copy'
        held = self.root / '.agentharbor/trash'
        shutil.copytree(next(held.iterdir()), recovery, symlinks=True)
        later = time.time() + cleanup_guard.HOLD_SECONDS + 5
        with patch('cleanup_guard.time.time', return_value=later):
            purge = self.call('cleanup', 'preview-purge', '--id', str(moved['id']), '--owner', 'agent', '--recovery-copy', str(recovery))[1]
            self.assertEqual(self.call('cleanup', 'purge', '--id', str(moved['id']), '--owner', 'agent', '--recovery-copy', str(recovery),
                                       '--review', plan['review'])[0], 1)
            self.assertEqual(self.call('cleanup', 'purge', '--id', str(moved['id']), '--owner', 'agent', '--recovery-copy', str(recovery),
                                       '--review', purge['review'])[0], 0)
        self.assertEqual(list((self.root / '.agentharbor/trash').iterdir()), [])
        self.assertTrue(Path('/etc').is_dir())

    def test_changed_content_after_preview_is_refused(self):
        plan = self.preview()
        (self.build / 'new.txt').write_text('late output')
        status, result = self.call('cleanup', 'delete', '--path', 'build', '--owner', 'agent', '--review', plan['review'])
        self.assertEqual(status, 1)
        self.assertTrue((self.build / 'new.txt').exists())

    def refused(self, needle, path='build', owner='agent'):
        plan = self.preview(path, owner)
        self.assertFalse(plan.get('eligible'), plan)
        self.assertNotIn('review', plan)
        self.assertTrue(any(needle in reason for reason in plan['reasons']), plan['reasons'])

    def test_preservation_checks_refuse(self):
        self.refused('only the registered owner', owner='intruder')
        (self.build / '.env').write_text('A=1')
        self.refused('sensitive names')
        (self.build / '.env').unlink()
        (self.build / 'cache.sqlite3').write_text('')
        self.refused('sensitive names')
        (self.build / 'cache.sqlite3').unlink()
        process = subprocess.Popen(['sleep', '30'], cwd=self.build / 'sub')
        try:
            self.refused('in use by process')
        finally:
            process.kill(); process.wait()
        subprocess.run(['git', '-C', str(self.root), 'add', '-f', 'build/sub/out.js'], check=True)
        self.refused('Git-tracked')
        subprocess.run(['git', '-C', str(self.root), 'rm', '-q', '--cached', 'build/sub/out.js'], check=True)
        self.assertTrue(self.preview()['eligible'])

    def test_policy_workspace_state_and_tracked_paths_refuse(self):
        keep = self.root / 'keep'; keep.mkdir(); (keep / 'a').write_text('a')
        self.register('keep', policy='retain')
        self.refused('policy is retain', path='keep')
        self.register('src.py')
        self.refused('Git state is tracked', path='src.py')
        self.register('.agentharbor/trash')
        (self.root / '.agentharbor/trash').mkdir(exist_ok=True)
        self.refused('AgentHarbor state', path='.agentharbor/trash')
        workspace = self.root / 'wt'
        self.assertEqual(self.call('workspace', 'create', '--purpose', 'Verify isolated workspace creation and preservation fixtures', '--path', str(workspace), '--owner', 'agent')[0], 0)
        self.register('wt')
        self.refused('overlaps a recorded workspace', path='wt')
        self.assertEqual(self.call('cleanup', 'preview-delete', '--path', 'missing', '--owner', 'agent')[0], 1)

    def test_symlinked_artifact_path_is_refused(self):
        (self.root / 'alias').symlink_to(self.build)
        status, _ = self.call('artifacts', 'register', '--path', 'alias', '--policy', 'reproducible',
                              '--reason', 'r', '--owner', 'agent', '--recipe', 'x')
        self.assertEqual(status, 1)  # symlinked paths cannot even be registered
        self.assertEqual(self.call('cleanup', 'preview-delete', '--path', 'alias', '--owner', 'agent')[0], 1)

    def test_uninspectable_other_users_preserve_even_private_paths(self):
        with patch('cleanup_guard.processes_using', return_value=([], 0, 3)):
            os.chmod(self.base, 0o755)
            with patch('cleanup_guard.closed_to_others', return_value=False):
                self.refused('cannot be inspected')
            with patch('cleanup_guard.closed_to_others', return_value=True):
                self.assertFalse(self.preview()['eligible'])
        with patch('cleanup_guard.processes_using', return_value=([], 1, 0)):
            self.refused('your own processes')
        with patch('cleanup_guard.processes_using', return_value=([4242], 0, 0)):
            self.refused('in use by process ids [4242]')
        os.chmod(self.base, 0o700)
        self.assertTrue(cleanup_guard.closed_to_others(self.build))

    def test_equal_size_change_with_restored_mtime_invalidates_review(self):
        plan = self.preview()
        file = self.build / 'sub/out.js'
        before = file.stat()
        file.write_text('y' * 1000)
        os.utime(file, ns=(before.st_atime_ns, before.st_mtime_ns))
        status, _ = self.call('cleanup', 'delete', '--path', 'build', '--owner', 'agent', '--review', plan['review'])
        self.assertEqual(status, 1)
        self.assertEqual(file.read_text(), 'y' * 1000)

    def test_content_fingerprint_budget_refuses_without_moving(self):
        with patch.object(cleanup_guard, 'MAX_FINGERPRINT_BYTES', 1):
            plan = self.preview()
        self.assertFalse(plan['eligible'])
        self.assertTrue((self.build / 'sub/out.js').is_file())

    def move_and_copy(self, hardlinks=False):
        plan = self.preview()
        status, moved = self.call('cleanup', 'delete', '--path', 'build', '--owner', 'agent', '--review', plan['review'])
        self.assertEqual(status, 0)
        held = next((self.root / '.agentharbor/trash').iterdir())
        recovery = self.base / 'retained-copy'
        shutil.copytree(held, recovery, symlinks=True, copy_function=os.link if hardlinks else shutil.copy2)
        return moved, held, recovery

    def test_purge_without_independent_matching_copy_preserves_trash(self):
        moved, held, recovery = self.move_and_copy()
        later = time.time() + cleanup_guard.HOLD_SECONDS + 5
        with patch('cleanup_guard.time.time', return_value=later):
            self.assertEqual(self.call('cleanup', 'preview-purge', '--id', str(moved['id']), '--owner', 'agent')[0], 1)
            (recovery / 'sub/out.js').write_text('Changed copy')
            self.assertEqual(self.call('cleanup', 'preview-purge', '--id', str(moved['id']), '--owner', 'agent',
                                       '--recovery-copy', str(recovery))[0], 1)
        self.assertEqual((held / 'sub/out.js').read_text(), 'x' * 1000)

    def test_hardlinked_recovery_copy_is_refused(self):
        moved, held, recovery = self.move_and_copy(hardlinks=True)
        with patch('cleanup_guard.time.time', return_value=time.time() + cleanup_guard.HOLD_SECONDS + 5):
            self.assertEqual(self.call('cleanup', 'preview-purge', '--id', str(moved['id']), '--owner', 'agent',
                                       '--recovery-copy', str(recovery))[0], 1)
        self.assertTrue(held.exists())

    def test_active_or_unknown_trash_and_new_sensitive_data_preserved(self):
        moved, held, recovery = self.move_and_copy()
        command = ('cleanup', 'preview-purge', '--id', str(moved['id']), '--owner', 'agent', '--recovery-copy', str(recovery))
        with patch('cleanup_guard.time.time', return_value=time.time() + cleanup_guard.HOLD_SECONDS + 5):
            with (held / 'sub/out.js').open() as handle:
                self.assertEqual(self.call(*command)[0], 1)
            with (recovery / 'sub/out.js').open() as handle:
                self.assertEqual(self.call(*command)[0], 1)
            with patch.object(cleanup_guard, 'processes_using', return_value=([], 0, 1)):
                self.assertEqual(self.call(*command)[0], 1)
            (held / '.env').write_text('Preserve sensitive state')
            self.assertEqual(self.call(*command)[0], 1)
        self.assertTrue(held.exists())

    def test_trash_listing_and_purge_preview_leave_database_unchanged(self):
        state = self.root / '.agentharbor/state.sqlite3'
        before = state.read_bytes()
        self.assertEqual(self.call('cleanup', 'trash')[1]['trash'], [])
        self.assertEqual(state.read_bytes(), before)
        moved, held, recovery = self.move_and_copy()
        before = state.read_bytes()
        with patch('cleanup_guard.time.time', return_value=time.time() + cleanup_guard.HOLD_SECONDS + 5):
            self.assertEqual(self.call('cleanup', 'preview-purge', '--id', str(moved['id']), '--owner', 'agent',
                                       '--recovery-copy', str(recovery))[0], 0)
        self.assertEqual(state.read_bytes(), before)

    def test_interrupted_purge_keeps_discoverable_recovery_obligation(self):
        moved, held, recovery = self.move_and_copy()
        fields = ('--id', str(moved['id']), '--owner', 'agent', '--recovery-copy', str(recovery))
        with patch('cleanup_guard.time.time', return_value=time.time() + cleanup_guard.HOLD_SECONDS + 5):
            plan = self.call('cleanup', 'preview-purge', *fields)[1]
            with patch.object(cleanup_guard.shutil, 'rmtree', side_effect=OSError('Injected interruption')):
                self.assertEqual(self.call('cleanup', 'purge', *fields, '--review', plan['review'])[0], 1)
        row = self.call('cleanup', 'trash')[1]['trash'][0]
        self.assertEqual(row['state'], 'purge-pending')
        self.assertEqual(row['recovery_path'], str(recovery))
        self.assertTrue(recovery.exists())
        self.assertTrue(held.exists())

    def test_closed_descriptor_does_not_hide_another_active_descriptor(self):
        proc = self.base / 'proc'; process = proc / '123'; descriptors = process / 'fd'
        descriptors.mkdir(parents=True)
        (process / 'cwd').symlink_to(self.base, target_is_directory=True)
        (descriptors / '4').symlink_to(self.build / 'sub/out.js')
        (descriptors / '5').symlink_to(self.base / 'missing')
        original = os.readlink
        def read(path, *args, **kwargs):
            if Path(path) == descriptors / '5': raise FileNotFoundError('Closed descriptor')
            return original(path, *args, **kwargs)
        with patch.object(cleanup_guard.os, 'readlink', read):
            users, _, _ = cleanup_guard.processes_using(self.build, proc)
        self.assertEqual(users, [123])


if __name__ == '__main__':
    unittest.main()
