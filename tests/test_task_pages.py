from contextlib import closing
import json
import sqlite3
import unittest
from urllib.parse import urlencode
import test_web_panel as panel


class PageTests(unittest.TestCase):
    setUp = panel.PanelTests.setUp
    stop = panel.PanelTests.stop
    request = panel.PanelTests.request

    def seed(self, count=137):
        with closing(sqlite3.connect(self.root / '.agentharbor/state.sqlite3')) as db, db:
            db.executemany('INSERT INTO tasks VALUES (?,?,?,?,?)',
                           [(f'AH-{n:012X}', f'Task {n:03} ПрИвЕт % literal', 'done' if n % 3 == 0 else 'open',
                             None, 100) for n in range(count)])

    def page(self, **query):
        code, _, raw = self.request('/api/tasks/page?' + urlencode(query))
        return code, json.loads(raw)

    def test_more_than_100_tasks_have_no_duplicates_or_gaps_with_tied_timestamps(self):
        self.seed()
        seen = []
        cursor = ''
        while True:
            code, result = self.page(status='all', limit=20, **({'cursor': cursor} if cursor else {}))
            self.assertEqual(code, 200)
            seen.extend(item['id'] for item in result['items'])
            self.assertLessEqual(len(result['items']), 20)
            cursor = result['next_cursor']
            if not cursor:
                break
        self.assertEqual(seen, [f'AH-{n:012X}' for n in range(137)])

    def test_unicode_search_status_and_literal_wildcards(self):
        self.seed()
        code, result = self.page(status='done', search='привет %', limit=100)
        self.assertEqual(code, 200)
        self.assertEqual(len(result['items']), 46)
        self.assertTrue(all(item['status'] == 'done' for item in result['items']))
        self.assertEqual(self.page(search='nonexistent')[1]['items'], [])
        self.assertTrue(all(item['status'] != 'done' for item in self.page()[1]['items']))

    def test_cursor_tampering_and_filter_reuse_refused(self):
        self.seed()
        _, result = self.page(status='all', limit=20)
        cursor = result['next_cursor']
        self.assertEqual(self.page(status='done', limit=20, cursor=cursor)[0], 409)
        self.assertEqual(self.page(status='all', limit=40, cursor=cursor)[0], 409)
        self.assertEqual(self.page(status='all', limit=20, cursor=cursor[:-1]+('a' if cursor[-1]!='a' else 'b'))[0], 409)
        self.assertEqual(self.page(cursor='not-valid')[0], 409)
        self.assertEqual(self.request('/api/tasks/page?limit=20', token=False)[0], 401)

    def test_bounds_duplicate_and_unknown_parameters(self):
        for query in ('limit=0', 'limit=101', 'limit=bad', 'status=unknown', 'limit=20&limit=40',
                      'unknown=value', 'search='+'x'*101, 'cursor='+'a'*5000):
            self.assertEqual(self.request('/api/tasks/page?'+query)[0], 409, query[:30])

    def test_empty_and_completed_removal_are_live_not_snapshot(self):
        self.assertEqual(self.page()[1]['items'], [])
        self.seed(3)
        code, result = self.page(limit=1)
        self.assertEqual(code, 200)
        self.assertFalse(result['snapshot'])
        with closing(sqlite3.connect(self.root / '.agentharbor/state.sqlite3')) as db, db:
            db.execute("UPDATE tasks SET status='done' WHERE id='AH-000000000002'")
        self.assertEqual(self.page(limit=1, cursor=result['next_cursor'])[1]['items'], [])
