"""Run the upgrade transaction on actual SQLite, file bytes and interruptions.

On Windows only, substitute the POSIX permission, lock and directory fsync
boundary in this fixture. No Windows upgrade command is enabled.
"""
import contextlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import agentharbor as ah
import template_upgrade as upgrade
import init_recovery


class UpgradeBindingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.root = base / 'project'
        self.root.mkdir()
        if os.name == 'nt':
            # Model the Linux format only in this disposable storage fixture.
            self.enterContext(patch.object(ah.windows_pilot, 'APP_ID', 0))
        ah.initialize(self.root)
        self.state = self.root / '.agentharbor'
        self.source = base / 'source'
        shutil.copytree(ah.SOURCE / 'templates', self.source / 'templates')
        self.owner = self.root / 'AGENTS.md'
        self.owner.write_bytes(b'keep my instructions\r\n')
        self.new = self.source / 'templates/new.md'
        self.new.write_bytes(b'template\r\n')
        self.execute = upgrade.execute
        if os.name == 'nt':
            self.execute = upgrade._execute_locked
            bounded = init_recovery.bounded

            def write_new(path, raw, private=False):
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open('xb') as stream:
                    stream.write(raw)
            self.enterContext(patch.object(upgrade, 'private_directory', lambda p: p.is_dir()))
            self.enterContext(patch.object(init_recovery, 'bounded', lambda p, private=False: bounded(p)))
            self.enterContext(patch.object(init_recovery, 'write_new', write_new))

    def call(self, action='preview', token=None, identity=None):
        args = SimpleNamespace(action=action, review=token, id=identity, owner='owner', reason='Upgrade fixture')
        return self.execute(self.root, args, self.source, ah.confined, ah.default_config())

    def add_task(self):
        with contextlib.closing(ah.database(self.root)) as db, db:
            db.execute("INSERT INTO tasks VALUES ('added','Preserve me','open',NULL,1)")

    def snapshot(self):
        return {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def test_foreign_state_fails_before_mutation(self):
        with contextlib.closing(ah.database(self.root)) as db:
            db.execute('PRAGMA application_id=12345')
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, 'Linux project'):
            self.call()
        with self.assertRaises(ValueError):
            ah.database(self.root).close()
        self.assertEqual(self.snapshot(), before)

    def test_task_edit_invalidates_review_without_changing_bundle(self):
        initial = self.call()
        self.add_task()
        before = self.snapshot()
        fresh = self.call()
        self.assertNotEqual(initial['review'], fresh['review'])
        self.assertEqual(initial['bundle_id'], fresh['bundle_id'])
        with self.assertRaisesRegex(ValueError, 'stale'):
            self.call('apply', initial['review'])
        self.assertEqual(before, self.snapshot())
        self.call('apply', fresh['review'])
        self.assertEqual(self.owner.read_bytes(), b'keep my instructions\r\n')

    def test_interruption_and_reapproval_preserve_later_task_and_owner_files(self):
        initial = self.call()
        write = init_recovery.write_new
        def interrupt(path, raw, private=False):
            if path.name == 'complete.json':
                raise OSError('stop before receipt')
            write(path, raw, private)
        with patch.object(init_recovery, 'write_new', interrupt), self.assertRaisesRegex(OSError, 'stop'):
            self.call('apply', initial['review'])
        identity = initial['bundle_id']
        old = self.call('preview-recover', identity=identity)
        self.add_task()
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, 'stale'):
            self.call('recover', old['review'], identity)
        self.assertEqual(before, self.snapshot())
        current = self.call('preview-recover', identity=identity)
        self.assertTrue(self.call('recover', current['review'], identity)['recovered'])
        after = self.snapshot()
        self.assertEqual({p: after[p] for p in before}, before)
        self.assertEqual([p.name for p in after.keys() - before.keys()], ['complete.json'])
        self.assertEqual(self.owner.read_bytes(), b'keep my instructions\r\n')
        self.assertEqual((self.root / 'new.md').read_bytes(), self.new.read_bytes())
        self.assertEqual((self.state / 'upgrades' / identity / 'originals/AGENTS.md').read_bytes(),
                         self.owner.read_bytes())
        with contextlib.closing(ah.database(self.root)) as db:
            self.assertEqual(db.execute('SELECT title FROM tasks').fetchone()[0], 'Preserve me')
        self.assertEqual(json.loads((self.state / 'config.json').read_bytes()), ah.default_config())
        self.call()

    def test_init_copies_exact_template_bytes(self):
        with tempfile.TemporaryDirectory() as base:
            root = Path(base).resolve()
            marked = b'# Example\r\n\r\nKeep the line endings.\r\n'
            (self.source / 'templates/AGENTS.md').write_bytes(marked)
            with patch.object(ah, 'SOURCE', self.source):
                ah.initialize(root)
            self.assertEqual((root / 'AGENTS.md').read_bytes(), marked)

    def test_history_name_must_match_plan(self):
        initial = self.call()
        self.call('apply', initial['review'])
        folder = self.state / 'upgrades' / initial['bundle_id']
        folder.rename(folder.parent / ('upgrade-' + '0' * 64))
        with self.assertRaisesRegex(ValueError, 'integrity'):
            self.call()
