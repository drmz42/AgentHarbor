import contextlib
import io
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah
import init_recovery as recovery


class InitRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'project'
        self.root.mkdir()
        self.args = SimpleNamespace(action='preview-recover', owner='owner', reason='Inspect interrupted onboarding')

    def interrupted(self, onboard=False):
        if onboard:
            (self.root / 'AGENTS.md').write_text('Unique owner contract')
        review = ah.onboarding_plan(self.root)['review'] if onboard else None
        original_open = Path.open
        calls = []
        def failing(path, *args, **kwargs):
            if args and args[0] in ('x', 'xb'):
                calls.append(path)
                if len(calls) == 3:
                    raise OSError('Injected interruption')
            return original_open(path, *args, **kwargs)
        with patch.object(Path, 'open', failing), self.assertRaises(OSError):
            ah.initialize(self.root, review)
        self.assertTrue((self.root / '.agentharbor/init-journal.json').is_file())
        self.assertFalse((self.root / '.agentharbor/init-complete.json').exists())

    def snapshot(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def preview(self):
        return recovery.execute(self.root, self.args, ah.SOURCE, ah.confined)

    def apply(self, plan):
        args = SimpleNamespace(**vars(self.args))
        args.action = 'recover'; args.review = plan['review']
        return recovery.execute(self.root, args, ah.SOURCE, ah.confined)

    def test_preview_is_read_only_and_apply_fills_only_missing(self):
        self.interrupted()
        before = self.snapshot()
        plan = self.preview()
        self.assertTrue(plan['missing'])
        self.assertEqual(before, self.snapshot())
        result = self.apply(plan)
        self.assertTrue(result['recovered'])
        self.assertFalse(result['database_reinitialized'])
        after = self.snapshot()
        for path, raw in before.items():
            self.assertEqual(raw, after[path])
        self.assertTrue(ah.documentation(self.root)['ok'])
        with self.assertRaises(ValueError):
            self.preview()

    def test_runtime_tasks_created_before_recovery_survive(self):
        self.interrupted()
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            self.assertEqual(ah.main(['--project', str(self.root), 'tasks', 'add', '--title', 'Keep work']), 0)
        db = self.root / '.agentharbor/state.sqlite3'
        before = db.read_bytes()
        self.apply(self.preview())
        self.assertEqual(before, db.read_bytes())

    def test_changed_database_refuses_stale_review_without_template_writes(self):
        self.interrupted()
        plan = self.preview()
        with contextlib.closing(ah.database(self.root)) as db, db:
            db.execute("INSERT INTO tasks VALUES ('keep','unique','open',NULL,1)")
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.apply(plan)
        self.assertEqual(before, self.snapshot())

    def test_existing_owner_contract_and_changed_contract_preserved(self):
        self.interrupted(onboard=True)
        original = self.root / 'AGENTS.md'
        original.write_text('Owner revised authoritative contract')
        self.apply(self.preview())
        self.assertEqual(original.read_text(), 'Owner revised authoritative contract')
        self.assertEqual((self.root / '.agentharbor/template-candidates/AGENTS.md').read_bytes(),
                         (ah.SOURCE / 'templates/AGENTS.md').read_bytes())

    def test_modified_created_file_is_preserved_and_refused(self):
        self.interrupted()
        journal = json.loads((self.root / '.agentharbor/init-journal.json').read_text())
        target = next(self.root / e['target'] for e in journal['entries'] if (self.root / e['target']).exists())
        target.write_text('Unique edits')
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.preview()
        self.assertEqual(before, self.snapshot())

    def test_old_partial_state_without_journal_is_not_adopted(self):
        state = self.root / '.agentharbor'; state.mkdir(mode=0o700)
        (state / 'unknown').write_text('unique state')
        before = self.snapshot()
        with self.assertRaises(OSError):
            self.preview()
        self.assertEqual(before, self.snapshot())

    def test_source_change_refused(self):
        self.interrupted()
        source = Path(self.temp.name) / 'source'; source.mkdir()
        shutil.copytree(ah.SOURCE / 'templates', source / 'templates')
        (source / 'templates/AGENTS.md').write_text('New version')
        before = self.snapshot()
        with self.assertRaises(ValueError):
            recovery.execute(self.root, self.args, source, ah.confined)
        self.assertEqual(before, self.snapshot())

    def test_linked_target_refused_without_writing_external_file(self):
        self.interrupted()
        plan = self.preview()
        target = self.root / plan['missing'][0]
        target.parent.mkdir(parents=True, exist_ok=True)
        outside = Path(self.temp.name) / 'outside'; outside.write_text('private')
        target.symlink_to(outside)
        with self.assertRaises(ValueError):
            self.preview()
        self.assertEqual(outside.read_text(), 'private')

    def test_journal_and_completion_links_refused(self):
        self.interrupted()
        journal = self.root / '.agentharbor/init-journal.json'
        outside = Path(self.temp.name) / 'journal-copy'; outside.write_bytes(journal.read_bytes())
        journal.unlink(); journal.symlink_to(outside)
        with self.assertRaises(ValueError):
            self.preview()
        journal.unlink(); journal.write_bytes(outside.read_bytes()); journal.chmod(0o600)
        (self.root / '.agentharbor/init-complete.json').symlink_to(Path(self.temp.name) / 'missing')
        with self.assertRaises(ValueError):
            self.preview()

    def test_journal_sidecars_are_preserved(self):
        self.interrupted()
        for suffix in ('-wal', '-shm', '-journal'):
            sidecar = self.root / ('.agentharbor/state.sqlite3' + suffix)
            sidecar.write_text('unique journal')
            before = self.snapshot()
            with self.assertRaises(ValueError):
                self.preview()
            self.assertEqual(before, self.snapshot())
            sidecar.unlink()

    def test_unknown_schema_is_preserved(self):
        self.interrupted()
        with contextlib.closing(ah.database(self.root)) as db, db:
            db.execute('PRAGMA user_version=99')
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.preview()
        self.assertEqual(before, self.snapshot())

    def test_review_binds_owner_and_reason(self):
        self.interrupted()
        plan = self.preview()
        before = self.snapshot()
        self.args.owner = 'different'
        with self.assertRaises(ValueError):
            self.apply(plan)
        self.assertEqual(before, self.snapshot())

    def test_recovery_can_resume_after_another_interruption(self):
        self.interrupted()
        plan = self.preview()
        original = recovery.write_new
        def fail(path, raw, private=False):
            if path == self.root / plan['missing'][1]:
                raise OSError('Injected second interruption')
            return original(path, raw, private)
        with patch.object(recovery, 'write_new', fail), self.assertRaises(OSError):
            self.apply(plan)
        after_partial = self.snapshot()
        new_plan = self.preview()
        self.assertEqual(len(new_plan['missing']), len(plan['missing']) - 1)
        self.apply(new_plan)
        for path, raw in after_partial.items():
            self.assertEqual(raw, self.snapshot()[path])

    def test_cli_recovery_preview_and_apply(self):
        self.interrupted()
        common = ['--project', str(self.root), 'onboard']
        fields = ['--owner', 'owner', '--reason', 'Inspected interruption']
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            self.assertEqual(ah.main([*common, 'preview-recover', *fields]), 0)
        plan = json.loads(stream.getvalue())
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            self.assertEqual(ah.main([*common, 'recover', *fields, '--review', plan['review']]), 0)
        self.assertTrue(json.loads(stream.getvalue())['recovered'])
