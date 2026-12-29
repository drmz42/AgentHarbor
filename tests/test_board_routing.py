"""Loopback panel contract, without a real client or on-disk credentials."""
from contextlib import closing
import http.client
import json
from pathlib import Path
import secrets
import tempfile
import threading
import unittest
from unittest.mock import patch

import agentharbor as ah
import test_web_panel
import web_panel
import work_cycle


class RoutingTests(unittest.TestCase):
    request = test_web_panel.PanelTests.request
    stop = test_web_panel.PanelTests.stop

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        ah.initialize(self.root)
        self.token = secrets.token_hex(32)
        # The Linux-only token file permissions are tested separately in test_web_panel.
        with patch.object(web_panel, 'load_token', return_value=self.token):
            self.server = web_panel.make_server(self.root, 0, ah.confined, ah.database, ah.tasks)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)

    def add(self, *flags):
        args = ah.parser().parse_args(['tasks', 'add', '--title', 'Synthetic', *flags])
        return ah.tasks(self.root, args)['id']

    def test_intent_is_saved_without_opening_an_http_file_input(self):
        status, _, result = self.request(body={'action': 'add', 'title': 'Test', 'why': 'Safe', 'success': 'Visible'})
        self.assertEqual(status, 200)
        with closing(ah.database(self.root)) as db:
            row = work_cycle.details(db, json.loads(result)['id'])
            self.assertEqual((row['why'], row['success']), ('Safe', 'Visible'))
        for extra in [{'acceptance': 'AGENTS.md'}, {'why': 3}, {'success': 'a' * 501}]:
            self.assertEqual(self.request(body={'action': 'add', 'title': 'Invalid', **extra})[0], 409)
        self.assertEqual(len(json.loads(self.request()[2])), 1)

    def test_page_reveals_blockers_and_workflow_stage_only(self):
        first = self.add()
        dependent = self.add('--depends', first)
        (self.root / 'plan.json').write_bytes((ah.SOURCE / 'examples/acceptance.json').read_bytes())
        task = self.add('--acceptance', 'plan.json')
        path = '/api/tasks/page?status=all'
        self.assertEqual(self.request(path, token=False)[0], 401)
        def page():
            status, _, raw = self.request(path)
            self.assertEqual(status, 200)
            self.assertNotIn(b'receipt.txt', raw)
            self.assertNotIn(b'private-note', raw)
            return {item['id']: item for item in json.loads(raw)['items']}
        self.assertEqual(page()[dependent]['blocked_by'], 1)
        self.assertEqual(page()[task]['workflow'], 'required')
        for action in ['claim', 'done']:
            self.assertEqual(self.request(body={'action': action, 'id': first, 'owner': 'a'})[0], 200)
        self.assertNotIn('blocked_by', page()[dependent])
        self.assertEqual(self.request(body={'action': 'claim', 'id': task, 'owner': 'a'})[0], 200)
        self.assertEqual(self.request(body={'action': 'done', 'id': task, 'owner': 'a'})[0], 409)
        with closing(ah.database(self.root)) as db, db:
            db.execute('CREATE TABLE review_packets(seq INTEGER PRIMARY KEY,task_id TEXT,decision TEXT,summary TEXT)')
            db.executemany("INSERT INTO review_packets VALUES(NULL,?,?,'private-note')",
                           [(task, 'returned'), (task, 'pending')])
        self.assertEqual(page()[task]['workflow'], 'pending')

    def test_duplicate_origin_and_incomplete_bodies_cannot_mutate(self):
        port = self.server.server_port
        for duplicate in (True, False):
            with closing(http.client.HTTPConnection('127.0.0.1', port, timeout=6)) as conn:
                data = b'{"action":"add","title":"No"}'
                conn.putrequest('POST', '/api/tasks')
                conn.putheader('Authorization', 'Bearer ' + self.token)
                conn.putheader('Origin', f'http://127.0.0.1:{port}')
                if duplicate:
                    conn.putheader('Origin', 'http://another.invalid')
                conn.putheader('Content-Length', str(len(data) + int(not duplicate)))
                conn.putheader('Content-Type', 'application/json')
                conn.endheaders(data)
                conn.sock.shutdown(1)
                response = conn.getresponse()
                self.assertIn(response.status, (403, 409))
                response.read()
        self.assertEqual(json.loads(self.request()[2]), [])
