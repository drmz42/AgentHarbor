import contextlib
import sqlite3
import unittest
from pathlib import Path
import test_agentharbor as core
import agentharbor as ah


class TaskShowTests(unittest.TestCase):
    setUp = core.HarborTests.setUp
    call = core.HarborTests.call
    process = core.HarborTests.process

    def snapshot(self):
        return {name: (self.root / '.agentharbor' / name).read_bytes()
                for name in ('state.sqlite3', 'config.json')}

    def test_actual_cli_show_matches_cycle_including_completed_task(self):
        task = self.call('tasks', 'add', '--title', 'Inspection fixture', '--why', 'Inspect intent', '--success', 'Checked')[1]
        self.call('tasks', 'claim', task['id'], '--owner', 'fixture')
        self.call('tasks', 'done', task['id'], '--owner', 'fixture')
        before = self.snapshot()
        code, result = self.process('tasks', 'show', task['id'])
        self.assertEqual(code, 0, result)
        self.assertEqual(result, self.call('cycle', 'show', task['id'])[1])
        self.assertEqual((result['status'], result['owner'], result['why']), ('done', 'fixture', 'Inspect intent'))
        self.assertEqual(before, self.snapshot())

    def test_dependencies_and_reviews_are_read_without_transition_events(self):
        prerequisite = self.call('tasks', 'add', '--title', 'Prerequisite')[1]['id']
        task = self.call('tasks', 'add', '--title', 'Dependent', '--depends', prerequisite)[1]['id']
        before = self.snapshot()
        result = self.call('tasks', 'show', task)[1]
        self.assertTrue(result['blocked'])
        self.assertEqual(result['depends_on'], [{'id': prerequisite, 'status': 'open'}])
        self.assertEqual(before, self.snapshot())
        self.assertEqual(self.call('tasks', 'claim', prerequisite, '--owner', 'reviewer')[0], 0)
        self.assertEqual(self.call('tasks', 'done', prerequisite, '--owner', 'reviewer')[0], 0)
        self.assertEqual(self.call('tasks', 'claim', task, '--owner', 'reviewer')[0], 0)
        self.assertEqual(self.call('cycle', 'review', task, '--owner', 'reviewer', '--reviewer', 'reviewer', '--checks', 'Fixture reviewed', '--summary', 'No mutation')[0], 0)
        before = self.snapshot()
        result = self.call('tasks', 'show', task)[1]
        self.assertEqual(result['reviews'][0]['reviewer'], 'reviewer')
        self.assertEqual(before, self.snapshot())

    def test_legacy_core_schema_never_creates_optional_tables(self):
        path = self.root / '.agentharbor/state.sqlite3'
        with contextlib.closing(sqlite3.connect(path)) as db:
            db.execute('INSERT INTO tasks VALUES (?,?,?,?,?)', ('AH-LEGACY', 'Legacy', 'open', None, 0))
            db.commit()
        before = self.snapshot()
        code, result = self.call('tasks', 'show', 'AH-LEGACY')
        self.assertEqual(code, 0, result)
        self.assertEqual((result['why'], result['success'], result['depends_on'], result['reviews']), ('', '', [], []))
        self.assertEqual(before, self.snapshot())
        with contextlib.closing(sqlite3.connect(path)) as db:
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name='task_details'").fetchone())

    def test_unknown_and_sql_input_preserve_database_and_config(self):
        before = self.snapshot()
        for value in ('AH-UNKNOWN', "AH-' OR 1=1 --"):
            code, result = self.call('tasks', 'show', value)
            self.assertEqual(code, 1)
            self.assertEqual(result['error'], 'Unknown task ID')
            self.assertEqual(before, self.snapshot())

    def test_lookup_works_with_an_existing_reserved_writer(self):
        task = self.call('tasks', 'add', '--title', 'Stable read')[1]['id']
        with contextlib.closing(sqlite3.connect(self.root / '.agentharbor/state.sqlite3')) as writer:
            writer.execute('BEGIN IMMEDIATE')
            code, result = self.process('tasks', 'show', task)
            self.assertEqual(code, 0, result)
            self.assertEqual(result['title'], 'Stable read')
            writer.rollback()
