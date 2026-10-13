import contextlib
import http.server
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah
import harness_hooks
import notify
import operator_reports as reports


class Handler(http.server.BaseHTTPRequestHandler):
    received = []

    def do_GET(self):
        code = int(self.path.strip('/') or 200)
        self.send_response(code)
        if code == 302:
            self.send_header('Location', '/200')
        self.end_headers()

    def do_POST(self):
        Handler.received.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *args):
        pass


class OperatorReportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'project'
        self.root.mkdir()
        self.assertEqual(self.call('init')[0], 0)

    def call(self, *args, stdin=None):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream), patch('sys.stdin', io.StringIO(stdin or '')):
            status = ah.main(['--project', str(self.root), *args])
        return status, json.loads(stream.getvalue())

    def server(self):
        httpd = http.server.HTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return 'http://127.0.0.1:%d' % httpd.server_address[1]

    def test_agents_view_combines_tasks_workspaces_and_processes(self):
        task = self.call('tasks', 'add', '--title', 'Fix')[1]['id']
        self.call('tasks', 'claim', task, '--owner', 'codex-1')
        status, view = self.call('agents')
        self.assertEqual(status, 0)
        self.assertEqual(view['claimed_tasks'][0]['owner'], 'codex-1')
        self.assertIsInstance(view['processes'], list)
        for process in view['processes']:
            self.assertEqual(set(process), {'pid', 'agent', 'user', 'running_minutes', 'cwd'})

    def test_host_audit_and_updates_are_read_only_reports(self):
        status, audit = self.call('audit', 'host')
        self.assertEqual(status, 0)
        self.assertTrue(audit['read_only'])
        codes = {f['code'] for f in audit['findings']}
        self.assertTrue({'firewall', 'open-ports', 'reboot', 'swap'} <= codes)
        self.assertTrue(all(f['status'] in ('ok', 'warning', 'info', 'unknown') for f in audit['findings']))
        with patch('operator_reports.shutil.which', return_value=None):
            self.assertIsNone(reports.updates()['manager'])

    def test_sshd_first_value_wins_and_drop_ins_first(self):
        etc = Path(self.temp.name) / 'ssh'
        (etc / 'sshd_config.d').mkdir(parents=True)
        (etc / 'sshd_config').write_text('PermitRootLogin yes\nPasswordAuthentication yes\nMatch User x\nPasswordAuthentication no\n')
        (etc / 'sshd_config.d/50.conf').write_text('PasswordAuthentication no\n')
        real = Path
        with patch('operator_reports.Path', side_effect=lambda p: real(str(p).replace('/etc/ssh', str(etc)))):
            values = reports.sshd_settings()
        self.assertEqual((values['permitrootlogin'], values['passwordauthentication']), ('yes', 'no'))

    def test_gate_is_single_shot_and_does_not_follow_redirects(self):
        base = self.server()
        status, result = self.call('gate', '--url', base + '/200', '--url', base + '/401=401')
        self.assertEqual((status, result['ok']), (0, True))
        status, result = self.call('gate', '--url', base + '/302', '--url', base + '/500')
        self.assertEqual(status, 1)
        self.assertEqual([c['status'] for c in result['checks']], [302, 500])
        self.assertEqual(self.call('gate', '--url', 'file:///etc/passwd')[0], 1)
        result = self.call('gate', '--url', 'http://127.0.0.1:9/')[1]
        self.assertIsNone(result['checks'][0]['status'])

    def test_usage_recorded_from_transcript_per_claimed_task(self):
        task = self.call('tasks', 'add', '--title', 'Measure')[1]['id']
        self.call('tasks', 'claim', task, '--owner', 'claude')
        transcript = Path(self.temp.name) / 't.jsonl'
        lines = [{'message': {'id': 'm1', 'model': 'claude-x', 'usage': {'input_tokens': 10, 'output_tokens': 5,
                                                                            'cache_read_input_tokens': 100}}},
                 {'message': {'id': 'm1', 'model': 'claude-x', 'usage': {'input_tokens': 10, 'output_tokens': 5}}},
                 {'message': {'id': 'm2', 'model': 'claude-x', 'usage': {'input_tokens': 1, 'output_tokens': 2,
                                                                            'cache_creation_input_tokens': 7}}},
                 'not json {"usage"']
        transcript.write_text('\n'.join(l if isinstance(l, str) else json.dumps(l) for l in lines) + '\n')
        harness_hooks.run(json.dumps({'hook_event_name': 'SessionEnd', 'session_id': 's1', 'cwd': str(self.root),
                                      'transcript_path': str(transcript)}))
        status, report = self.call('usage', 'report')
        self.assertEqual(status, 0)
        self.assertEqual(report['tokens'], {'input': 11, 'output': 7, 'cache_write': 7, 'cache_read': 100})
        self.assertEqual(report['by_task'][task]['sessions'], 1)

    def test_notifications_are_opt_in_private_and_never_print_the_url(self):
        self.assertFalse(self.call('notify', 'status')[1]['configured'])
        self.assertEqual(self.call('notify', 'test')[0], 1)
        base = self.server()
        self.assertEqual(self.call('notify', 'setup', '--format', 'slack', stdin='http://insecure\n')[0], 1)
        status, result = self.call('notify', 'setup', '--format', 'slack', stdin='https://hooks.example.invalid/x\n')
        self.assertEqual((status, result['url_shown']), (0, False))
        config = self.root / '.agentharbor/notify.json'
        self.assertEqual(stat.S_IMODE(config.stat().st_mode), 0o600)
        # Point the private config at the loopback fixture (setup itself only accepts https).
        config.write_text(json.dumps(json.loads(config.read_text()) | {'url': base + '/hook'}))
        self.assertEqual(stat.S_IMODE(config.stat().st_mode), 0o600)
        self.assertNotIn('127.0.0.1', json.dumps(self.call('notify', 'status')[1]))
        Handler.received.clear()
        self.assertTrue(self.call('notify', 'test', '--message', 'hello')[1]['sent'])
        opened = self.call('cycle', 'incident-open', '--title', 'Disk full', '--owner', 'a')[1]
        self.assertTrue(opened['notified'])
        self.assertEqual([m['text'] for m in Handler.received][0], '[AgentHarbor] hello')
        self.assertIn('Disk full', Handler.received[1]['text'])
        os.chmod(config, 0o644)
        self.assertEqual(self.call('notify', 'test')[0], 1)
        self.assertFalse(self.call('notify', 'disable')[1]['configured'])


if __name__ == '__main__':
    unittest.main()
