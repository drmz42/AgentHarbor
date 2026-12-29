"""Synthetic SQLite and CLI-response checks, with no installed clients or host activation."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import agentharbor as ah
import checkpoint_restore as restore
import insights
import operator_reports as reports
import project_backup as backup


class UsageRecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.root = base / 'project'
        self.root.mkdir()
        ah.initialize(self.root)
        self.state = self.root / '.agentharbor/state.sqlite3'
        self.transcript = base / 'example.jsonl'
        self.transcript.write_text(json.dumps({'message': {'id': 'example', 'usage': {
            'input_tokens': 17, 'output_tokens': 3}}}), encoding='utf-8')
        self.imports = base / 'imports'
        self.imports.mkdir()
        (self.imports / 'projects.json').write_text('{"projects": {}}')

    def test_usage_survives_sqlite_backup_and_is_protected_from_active_restore(self):
        # Test the storage layer. The Windows pilot does not offer active restore.
        reports.record_session_usage(self.root, 'synthetic', self.transcript)
        before = self.state.read_bytes()
        copy = self.root.parent / 'copy.sqlite3'
        with closing(ah.database(self.root)) as source, closing(sqlite3.connect(copy)) as target:
            source.backup(target)
            self.assertEqual(target.execute('SELECT input,output FROM session_usage').fetchall(), [(17, 3)])
        for path in (self.state, copy):
            counts, reasons = restore.protected_state(path)
            self.assertEqual(counts['session_usage'], 1)
            self.assertIn('session_usage', reasons)
            if os.name == 'nt':
                self.assertIn('foreign or Windows pilot database', reasons)
        self.assertEqual(self.state.read_bytes(), before)

    def test_empty_usage_table_does_not_block_task_only_restore(self):
        with closing(ah.database(self.root)) as db:
            reports.usage_tables(db)
        counts, reasons = restore.protected_state(self.state)
        self.assertEqual(counts['session_usage'], 0)
        self.assertNotIn('session_usage', reasons)

    def test_unknown_usage_schema_is_preserved_and_refused(self):
        with closing(ah.database(self.root)) as db:
            db.execute('CREATE TABLE session_usage(unexpected TEXT)')
        before = self.state.read_bytes()
        with self.assertRaisesRegex(ValueError, 'usage schema'):
            backup.inspect_database(self.state)
        self.assertEqual(self.state.read_bytes(), before)

    def test_writers_cannot_bypass_a_refused_project_connection(self):
        before = self.state.read_bytes()
        for writer, args in [(reports.record_session_usage, ('session', self.transcript)),
                             (insights.import_codex, (self.imports, 30)),
                             (insights.import_gemini, (self.imports, 30))]:
            with self.subTest(writer=writer.__name__), patch.object(
                    ah, 'database', side_effect=ValueError('busy')) as connect:
                with self.assertRaisesRegex(ValueError, 'busy'):
                    writer(self.root, *args)
                connect.assert_called_once_with(self.root)
                self.assertEqual(self.state.read_bytes(), before)


class RestoreCopyChecks(unittest.TestCase):
    tasks = [{'id': 'task', 'title': 'Synthetic', 'status': 'open'}]
    events = [{'seq': 1, 'id': 'task', 'action': 'add'}]
    state_ok = {'code': 'state', 'status': 'ok'}
    doctor = {'ok': False, 'findings': [{'code': 'git', 'status': 'unknown'}, state_ok]}

    def check(self, tasks, history, doctor, total=1):
        with patch.object(restore, 'cli', side_effect=[(0, tasks), (0, history), (0, doctor)]):
            return restore.check_copy(Path('fixture'), {'tasks': total, 'events': total})

    def test_partial_history_or_wrong_shape_is_refused_despite_zero_exit(self):
        for tasks, events in [(self.tasks, []), (self.tasks, {}), (self.tasks, [{}]), ([{}], self.events)]:
            with self.subTest(tasks=tasks, events=events), self.assertRaises(ValueError):
                self.check(tasks, events, self.doctor)

    def test_missing_failed_or_ambiguous_state_is_refused_despite_zero_exit(self):
        for doctor in [{}, [], {'findings': []}, {'findings': [{'code': 'state', 'status': 'warning'}]},
                       {'findings': [self.state_ok, self.state_ok]}]:
            with self.subTest(doctor=doctor), self.assertRaisesRegex(ValueError, 'Doctor'):
                self.check(self.tasks, self.events, doctor)

    def test_bounded_page_and_unavailable_git_are_accepted_if_state_is_ok(self):
        result = self.check(self.tasks * 100, self.events * 100, self.doctor, total=101)
        self.assertEqual(result, {'tasks_listed': 100, 'history_listed': 100, 'doctor_state': 'ok'})
