import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah
import harness_hooks
import secret_guard

# Fixture values are assembled at runtime so this file never contains a real-looking secret.
GITHUB = 'gh' + 'p_' + 'A' * 36
AWS = 'AK' + 'IA' + 'ABCDEFGHIJKLMNOP'
PEM = '-----BEGIN ' + 'OPENSSH PRIVATE KEY-----'
ASSIGNED = 'API_KEY' + ' = "' + 'q9X2v' * 4 + '"'


class SecretGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'project'
        self.root.mkdir()
        for args in (('init', '-q', '-b', 'main'), ('config', 'user.name', 'F'),
                     ('config', 'user.email', 'f@example.invalid')):
            self.git(*args)
        (self.root / 'app.py').write_text('print(1)\n')
        self.git('add', 'app.py')
        self.git('commit', '-qm', 'init')
        with contextlib.redirect_stdout(io.StringIO()):
            ah.main(['--project', str(self.root), 'init'])

    def git(self, *args, **kwargs):
        return subprocess.run(['git', '-C', str(self.root), *args], capture_output=True, text=True,
                              timeout=20, **kwargs)

    def call(self, *args):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            status = ah.main(['--project', str(self.root), *args])
        return status, json.loads(stream.getvalue())

    def test_patterns_detect_without_showing_values(self):
        for value in (GITHUB, AWS, PEM, ASSIGNED, 'postgres://user:' + 'hunter2hunter2' + '@db/x'):
            with self.subTest(value=value[:6]):
                findings = secret_guard.scan_text('x\n' + value + '\n', 'f')
                self.assertEqual(findings[0]['line'], 2)
                self.assertNotIn(value, json.dumps(findings))
        for safe in ('API_KEY = os.environ["API_KEY"]', 'password: ${DB_PASSWORD}', 'token = "changeme"',
                     GITHUB + '  # agentharbor:allow-secret', 'sha = "3f786850e387550fdab836ed7e6dc881de23001b"'):
            with self.subTest(safe=safe[:12]):
                self.assertEqual(secret_guard.scan_text(safe, 'f'), [])

    def test_assigned_values_depend_on_file_type(self):
        value = 'Xk29dLq8' + 'vP0zR'
        self.assertTrue(secret_guard.scan_text('DB_PASSWORD=' + value, '.env'))
        self.assertTrue(secret_guard.scan_text('api_key: ' + value, 'config/app.yaml'))
        self.assertTrue(secret_guard.scan_text('const API_KEY = "%s"' % value, 'a.js'))
        for line in ('password = secrets.token_hex(32)', 'secret = randomBytes(24).toString("hex")',
                     'DB_PASSWORD_FILE=/run/secrets/db1', "'secret': 'PRIVATE_SECRET'"):
            with self.subTest(line=line):
                self.assertEqual(secret_guard.scan_text(line, 'tool.py'), [])

    def test_scan_paths_and_staged(self):
        (self.root / 'config.py').write_text('TOKEN = "%s"\n' % GITHUB)
        (self.root / '.env').write_text('A=1\n')
        status, result = self.call('secrets', 'scan', '--path', '.')
        self.assertEqual(status, 1)
        self.assertEqual({(f['path'], f['pattern']) for f in result['findings']},
                         {('config.py', 'github-token'), ('.env', 'credential-file')})
        self.assertEqual(self.call('secrets', 'scan', '--staged')[0], 0)
        self.git('add', 'config.py')
        self.assertEqual(self.call('secrets', 'scan', '--staged')[1]['findings'][0]['path'], 'config.py')
        self.assertEqual(self.call('secrets', 'scan', '--path', '../')[0], 1)

    def test_git_hooks_block_secret_commit_and_force_push(self):
        status, result = self.call('githooks', 'install')
        self.assertEqual((status, len(result['installed'])), (0, 2))
        self.assertEqual(self.call('githooks', 'install')[1]['installed'], [])
        env = dict(os.environ)
        env.pop('AGENTHARBOR_BIN', None)
        (self.root / 'config.py').write_text('KEY = "%s"\n' % AWS)
        self.git('add', 'config.py')
        commit = self.git('commit', '-qm', 'add key', env=env)
        self.assertNotEqual(commit.returncode, 0)
        self.assertIn('aws-access-key', commit.stderr)
        self.assertNotIn(AWS, commit.stderr)
        (self.root / 'config.py').write_text('KEY = os.environ["KEY"]\n')
        self.git('add', 'config.py')
        self.assertEqual(self.git('commit', '-qm', 'safe', env=env).returncode, 0)
        remote = Path(self.temp.name) / 'remote.git'
        subprocess.run(['git', 'init', '-q', '--bare', str(remote)], check=True)
        self.git('remote', 'add', 'origin', str(remote))
        first = self.git('push', '-q', 'origin', 'main', env=env)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.git('commit', '-q', '--amend', '-m', 'rewritten', env=env)
        forced = self.git('push', '-q', '--force', 'origin', 'main', env=env)
        self.assertNotEqual(forced.returncode, 0)
        self.assertIn('force push', forced.stderr)
        deleted = self.git('push', '-q', 'origin', ':main', env=env)
        self.assertNotEqual(deleted.returncode, 0)

    def test_existing_hooks_are_never_replaced(self):
        hook = self.root / '.git/hooks/pre-commit'
        hook.write_text('#!/bin/sh\nexit 0\n')
        result = self.call('githooks', 'install')[1]
        self.assertEqual(result['kept_existing'], [str(hook)])
        self.assertEqual(hook.read_text(), '#!/bin/sh\nexit 0\n')

    def test_post_tool_use_warns_without_echo(self):
        event = {'hook_event_name': 'PostToolUse', 'tool_name': 'Bash', 'tool_response': {'stdout': 'k=' + GITHUB}}
        result = harness_hooks.run(json.dumps(event))
        context = result['hookSpecificOutput']['additionalContext']
        self.assertIn('github-token', context)
        self.assertNotIn(GITHUB, context)
        event['tool_response'] = {'stdout': 'all good'}
        self.assertIsNone(harness_hooks.run(json.dumps(event)))


if __name__ == '__main__':
    unittest.main()
