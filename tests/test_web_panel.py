from contextlib import closing
import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah
import web_panel as web


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        ah.initialize(self.root)
        web.initialize(self.root, ah.confined, ah.database)
        self.token = (self.root / '.agentharbor/web-token').read_text().strip()
        self.server = web.make_server(self.root, 0, ah.confined, ah.database, ah.tasks)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def request(self, path='/api/tasks', body=None, token=True, headers=None, method=None):
        with closing(http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)) as connection:
            values = {'Authorization': 'Bearer ' + self.token} if token else {}
            if body is not None:
                values['Content-Type'] = 'application/json'
            values.update(headers or {})
            connection.request(method or ('POST' if body is not None else 'GET'), path,
                               json.dumps(body) if body is not None else None, values)
            response = connection.getresponse()
            raw = response.read()
            return response.status, dict(response.getheaders()), raw

    def test_loopback_shell_has_no_private_data_and_requires_token_for_api(self):
        self.assertEqual(self.server.server_address[0], '127.0.0.1')
        code, headers, raw = self.request('/', token=False)
        self.assertEqual(code, 200)
        self.assertNotIn(self.token.encode(), raw)
        self.assertIn("frame-ancestors 'none'", headers['Content-Security-Policy'])
        self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertEqual(self.request(token=False)[0], 401)
        self.assertEqual(self.request(headers={'Authorization': 'Bearer wrong'})[0], 401)
        self.assertEqual(self.request(headers={'Authorization': 'Bearer \xe9'})[0], 401)

    def test_complete_task_lifecycle_and_owner_rejection(self):
        code, _, raw = self.request(body={'action': 'add', 'title': '<script>private title</script>'})
        self.assertEqual(code, 200)
        task = json.loads(raw)
        self.assertEqual(self.request(body={'action': 'claim', 'id': task['id'], 'owner': 'agent-a'})[0], 200)
        self.assertEqual(self.request(body={'action': 'done', 'id': task['id'], 'owner': 'agent-b'})[0], 409)
        self.assertEqual(self.request(body={'action': 'done', 'id': task['id'], 'owner': 'agent-a'})[0], 200)
        events = json.loads(self.request('/api/history')[2])
        self.assertEqual(len(events), 3)
        self.assertEqual(json.loads(self.request()[2]), [])
        self.assertEqual(json.loads(self.request('/api/tasks/all')[2])[0]['status'], 'done')

    def test_no_cookie_url_or_cross_origin_authentication(self):
        self.assertEqual(self.request(token=False, headers={'Cookie': 'token=' + self.token})[0], 401)
        self.assertEqual(self.request('/api/tasks?token=' + self.token, token=False)[0], 401)
        self.assertEqual(self.request(headers={'Origin': 'http://attacker.invalid'})[0], 403)
        self.assertEqual(self.request(body={'action': 'add', 'title': 'No'}, headers={'Origin': 'http://attacker.invalid'})[0], 403)
        self.assertEqual(json.loads(self.request()[2]), [])

    def test_host_rebinding_and_unknown_routes_refused(self):
        self.assertEqual(self.request('/', headers={'Host': 'attacker.invalid'})[0], 403)
        self.assertEqual(self.request('/api/commands')[0], 404)
        self.assertEqual(self.request('/api/commands', body={'command': 'anything'})[0], 404)
        self.assertEqual(self.request(method='OPTIONS')[0], 501)

    def test_body_type_size_fields_and_content_type_bounded(self):
        for body in ([], {'action': 'run'}, {'action': 'add', 'title': 42},
                     {'action': 'add', 'title': 'title', 'command': 'extra'},
                     {'action': 'add', 'title': 'x' * 9000}):
            self.assertEqual(self.request(body=body)[0], 409)
        self.assertEqual(self.request(body={'action': 'add', 'title': 'a'}, headers={'Content-Type': 'text/plain'})[0], 400)
        self.assertEqual(self.request(body={'action': 'add', 'title': 'a'}, headers={'Transfer-Encoding': 'chunked'})[0], 400)
        self.assertEqual(json.loads(self.request()[2]), [])

    def test_token_initialization_preserves_existing_secret_and_permissions_checked(self):
        with self.assertRaises(FileExistsError):
            web.initialize(self.root, ah.confined, ah.database)
        path = self.root / '.agentharbor/web-token'
        self.assertEqual(path.read_text().strip(), self.token)
        path.chmod(0o644)
        with self.assertRaises(ValueError):
            web.load_token(self.root, ah.confined)
        path.chmod(0o600)

    def test_duplicate_authentication_and_host_headers_rejected(self):
        with closing(http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)) as connection:
            connection.putrequest('GET', '/api/tasks', skip_host=True)
            host = '127.0.0.1:' + str(self.server.server_port)
            connection.putheader('Host', host)
            connection.putheader('Host', host)
            connection.putheader('Authorization', 'Bearer ' + self.token)
            connection.endheaders()
            self.assertEqual(connection.getresponse().status, 403)

    def test_deep_invalid_json_is_bounded_and_does_not_break_server(self):
        with closing(http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)) as connection:
            connection.request('POST', '/api/tasks', '[' * 1500 + '0' + ']' * 1500,
                               {'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json'})
            response = connection.getresponse()
            self.assertEqual(response.status, 409)
            response.read()
        self.assertEqual(self.request()[0], 200)
