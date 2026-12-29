"""Bounded, non-mutating CLI/MCP routing and usage reporting."""
from contextlib import closing
import json
import time
import unittest

import agentharbor as ah
import insights
import mcp_server
import operator_reports
import test_agentharbor as core


class BriefTests(unittest.TestCase):
    setUp = core.HarborTests.setUp
    call = core.HarborTests.call

    def ok(self, *args):
        code, row = self.call(*args)
        self.assertEqual(code, 0, row)
        return row

    def test_large_unrelated_history_does_not_hide_late_records(self):
        task = self.ok('tasks', 'add', '--title', 'Verify only linked items')['id']
        self.ok('tasks', 'claim', task, '--owner', 'a')
        with closing(ah.database(self.root)) as db, db:
            db.execute('CREATE TABLE workspace_lifecycle(path TEXT PRIMARY KEY, contract TEXT NOT NULL)')
            db.execute('CREATE TABLE artifact_lifecycle(path TEXT PRIMARY KEY, contract TEXT NOT NULL)')
            for index in range(1002):
                name = str(index)
                raw = json.dumps({'task_id': 'other-' + name})
                db.execute("INSERT INTO workspaces VALUES (?, 'base', 'a', 'released')", (name,))
                db.execute('INSERT INTO workspace_lifecycle VALUES (?, ?)', (name, raw))
                db.execute("INSERT INTO artifacts VALUES (?, 'retain', 'reason', 'a', 'when', '')", (name,))
                db.execute('INSERT INTO artifact_lifecycle VALUES (?, ?)', (name, raw))
        self.assertEqual(self.ok('tasks', 'brief', task)['next'], 'verify-outcome')
        for table in ['workspace_lifecycle', 'artifact_lifecycle']:
            def link_to(identifier):
                with closing(ah.database(self.root)) as db, db:
                    record = json.dumps({'task_id': identifier, 'review_on': '2030-01-01'})
                    db.execute("UPDATE " + table + " SET contract=? WHERE path='1001'", (record,))
            link_to(task)
            self.assertEqual(self.call('tasks', 'done', task, '--owner', 'a')[0], 1)
            self.assertEqual(self.ok('tasks', 'show', task)['status'], 'doing')
            link_to('other')
        self.assertEqual(self.ok('tasks', 'done', task, '--owner', 'a')['status'], 'done')

    def test_task_limit_and_invalid_history_never_return_partial_matches(self):
        records = [{'contract': '{"task_id":"held"}'}] * 100
        read = ah.workspace_lifecycle.task_records
        self.assertEqual(len(read(records, 'held')), 100)
        for item in ['{"task_id":"held"}', '[]', '{', 'x' * 65537]:
            with self.assertRaises(ValueError):
                read(records + [{'contract': item}], 'held')

    def test_policy_dependencies_and_current_claim(self):
        prereq = self.ok('tasks', 'add', '--title', 'First')['id']
        task = self.ok('tasks', 'add', '--title', 'Next', '--depends', prereq)['id']
        self.assertEqual(self.ok('tasks', 'brief', task)['blocked_by'], [prereq])
        self.assertEqual(self.ok('tasks', 'brief', task)['next'], 'resolve-dependencies')
        self.ok('tasks', 'claim', prereq, '--owner', 'a')
        self.ok('tasks', 'done', prereq, '--owner', 'a')
        self.assertEqual(self.ok('tasks', 'brief', prereq)['next'], 'completed')
        self.assertEqual(self.ok('tasks', 'brief', task)['next'], 'claim')
        self.ok('tasks', 'claim', task, '--owner', 'a')
        path = self.root / '.agentharbor/config.json'
        path.write_text(json.dumps(json.loads(path.read_bytes()) | {'cycle': {'minimum_evidence_level': 'flow-checked'}}))
        for level, route in [('changed', 'record-review'), ('flow-checked', 'verify-outcome')]:
            self.ok('cycle', 'review', task, '--owner', 'a', '--checks', 'private fixture', '--summary', 'checked',
                    '--evidence-level', level, '--evidence-environment', 'test')
            self.assertEqual(self.ok('tasks', 'brief', task)['next'], route)
        self.ok('tasks', 'release', task, '--owner', 'a', '--reason', 'recheck')
        self.ok('tasks', 'claim', task, '--owner', 'a')
        self.assertEqual(self.ok('tasks', 'brief', task)['next'], 'record-review')
        self.assertEqual(self.call('tasks', 'brief', 'AH-MISSING')[0], 1)

    def test_long_history_not_sent_and_cli_matches_real_mcp(self):
        task = self.ok('tasks', 'add', '--title', 'One task', '--why', 'x' * 2000)['id']
        self.ok('tasks', 'claim', task, '--owner', 'a')
        for _ in range(10):
            self.ok('cycle', 'review', task, '--owner', 'a', '--checks', 'private fixture' * 100,
                    '--summary', 's' * 2000)
        db = self.root / '.agentharbor/state.sqlite3'
        original = db.read_bytes()
        brief = self.ok('tasks', 'brief', task)
        exact = self.ok('tasks', 'show', task)
        self.assertNotIn('private fixture', json.dumps(brief))
        self.assertLess(len(json.dumps(brief)), len(json.dumps(exact)) // 10)
        answer = mcp_server.call(self.root, 'ah_task_brief', {'id': task})
        self.assertFalse(answer['isError'])
        self.assertEqual(json.loads(answer['content'][0]['text']), brief)
        self.assertEqual(original, db.read_bytes())

    def test_large_usage_sample_is_newest_first_and_flags_overlapping_tasks(self):
        now = int(time.time())
        with closing(ah.database(self.root)) as db, db:
            operator_reports.usage_tables(db)
            db.executemany("INSERT INTO session_usage VALUES (?,'example',?,'[]',1,?,0,0,?)",
                [(str(i), now-5000+i, 100 if i == 0 else 1, '["a","b"]' if i == 5000 else '[]')
                 for i in range(5001)])
        data = insights.context(self.root, ah.database)
        measured = data['measured']
        self.assertTrue(measured['truncated'])
        self.assertEqual(measured['multi_task_sessions'], 1)
        self.assertEqual(measured['sessions'], 5000)
        self.assertEqual(data['harnesses']['codex']['skill_count'], 7)
        usage = operator_reports.usage_report(self.root, ah.database, 30)
        self.assertTrue(usage['truncated'])
        self.assertEqual(usage['tokens']['output'], 5000)
