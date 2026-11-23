import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah
import secret_registry as registry


def write_map(path, secrets, ignore=None, **extra):
    path.write_text(json.dumps({'schemaVersion': 1, 'secrets': secrets, 'ignore': ignore or [], **extra}))
    return path


class SecretRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.host = self.base / 'host'
        for rel in ('etc/app/app.env', 'etc/app/bot-token', 'etc/app/app.env.example', 'etc/app/settings.py',
                    'home/u/.ssh/backup_key_file', 'home/u/.ssh/id_ed25519.pub', 'home/u/.ssh/known_hosts',
                    'srv/site/fullchain.pem', 'srv/site/privkey.pem', 'srv/site/node_modules/x/token',
                    'etc/ssh/ssh_host_ed25519_key', 'etc/old/app.env.bak-1'):
            target = self.host / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('fixture, not a secret\n')
        os.symlink(self.host / 'etc/app/app.env', self.host / 'etc/app/linked.env')

    def paths(self, items):
        return sorted(str(Path(item['path']).relative_to(self.host)) for item in items)

    def test_names(self):
        for name in ('.env', 'prod.env', 'x.env.bak', 'bot-token', 'id_rsa', 'deploy_ed25519', 'ssh_host_rsa_key',
                     'site_deploy', 'privkey.pem', 'tls.key', 'rclone.conf', '.netrc', 'auth.json', '.htpasswd'):
            self.assertTrue(registry.is_secret_name(name), name)
        for name in ('id_rsa.pub', '.env.example', 'token.py', 'fullchain.pem', 'secret-notes.md', 'secrets-map.json',
                     'password-reset.html', 'tokens.service'):
            self.assertFalse(registry.is_secret_name(name), name)

    def test_scan_never_follows_links_and_skips_public_and_pruned_files(self):
        found, unreadable, truncated = registry.scan((str(self.host),))
        self.assertEqual(self.paths(found), ['etc/app/app.env', 'etc/app/bot-token', 'etc/old/app.env.bak-1',
                                             'etc/ssh/ssh_host_ed25519_key', 'home/u/.ssh/backup_key_file',
                                             'srv/site/privkey.pem'])
        self.assertEqual((unreadable, truncated), (0, False))
        self.assertTrue(all(set(item) == {'path', 'owner', 'mode', 'bytes'} for item in found))

    def test_coverage_first_match_wins_and_reports_missing(self):
        h = str(self.host)
        data = registry.load_map(write_map(self.base / 'map.json', [
            {'path': h + '/etc/app/app.env', 'restore': 'escrow', 'required': True},
            {'path': h + '/etc/app/gone.env', 'restore': 'escrow'},
            {'path': h + '/etc/old/', 'restore': 'stale'},
            {'path': h + '/home/*/.ssh/', 'restore': 'backup'},
            {'path': h + '/etc/ssh/ssh_host_*', 'restore': 'reissue'},
            {'path': h + '/srv/old-site/', 'restore': 'stale'}], [h + '/srv/site/*']))
        found, _, _ = registry.scan((h,))
        report = registry.coverage(found, data)
        self.assertEqual(self.paths(report['unregistered']), ['etc/app/bot-token'])
        self.assertEqual(report['missing'], [h + '/etc/app/gone.env'])
        self.assertEqual(report['classes'], {'backup': 1, 'escrow': 1, 'ignore': 1, 'reissue': 1, 'stale': 1,
                                             'unregistered': 1})

    def test_map_validation(self):
        good = {'path': '/etc/app.env', 'restore': 'escrow'}
        cases = [{'schemaVersion': 2, 'secrets': [good]}, {'schemaVersion': 1, 'secrets': {}},
                 {'schemaVersion': 1, 'secrets': [{**good, 'restore': 'keep'}]},
                 {'schemaVersion': 1, 'secrets': [{**good, 'path': 'etc/app.env'}]},
                 {'schemaVersion': 1, 'secrets': [{**good, 'path': '/etc/../app.env'}]},
                 {'schemaVersion': 1, 'secrets': [{**good, 'path': '/etc/'}]},
                 {'schemaVersion': 1, 'secrets': [{**good, 'path': '/etc/*.env'}]},
                 {'schemaVersion': 1, 'secrets': [good, good]},
                 {'schemaVersion': 1, 'secrets': [{**good, 'mode': '600'}]},
                 {'schemaVersion': 1, 'secrets': [{**good, 'owner': 'Root;x'}]},
                 {'schemaVersion': 1, 'secrets': [{**good, 'required': 'yes'}]},
                 {'schemaVersion': 1, 'secrets': [good], 'ignore': ['relative/*']},
                 {'schemaVersion': 1, 'secrets': [good], 'restore': {'custom': 'x'}}]
        target = self.base / 'map.json'
        target.write_text(json.dumps({'schemaVersion': 1, 'secrets': [{**good, 'mode': '0640', 'group': 'www-data'}]}))
        registry.load_map(target)
        for case in cases:
            with self.subTest(case=case):
                target.write_text(json.dumps(case))
                with self.assertRaises(ValueError):
                    registry.load_map(target)

    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ah.main(['--project', str(self.base), 'secrets', 'inventory', '--root', str(self.host), *args])
        return code, json.loads(out.getvalue())

    def test_cli_listing_coverage_and_state(self):
        code, result = self.run_cli()
        self.assertEqual((code, result['found'], result['values_shown']), (0, 6, False))
        self.assertNotIn('fixture', json.dumps(result))
        h = str(self.host)
        write_map(self.base / 'map.json', [{'path': h + '/etc/app/app.env', 'restore': 'escrow'},
                                           {'path': h + '/etc/', 'restore': 'reissue'}])
        state = self.base / 'seen.json'
        code, result = self.run_cli('--map', str(self.base / 'map.json'), '--state', str(state))
        self.assertEqual(code, 1)
        self.assertEqual(result['new'], [h + '/home/u/.ssh/backup_key_file', h + '/srv/site/privkey.pem'])
        self.assertEqual(state.stat().st_mode & 0o777, 0o600)
        code, result = self.run_cli('--map', str(self.base / 'map.json'), '--state', str(state))
        self.assertEqual((code, result['new'], len(result['unregistered'])), (1, [], 2))
        write_map(self.base / 'map.json', [{'path': h + '/', 'restore': 'reissue'}])
        code, result = self.run_cli('--map', str(self.base / 'map.json'))
        self.assertEqual((code, result['ok'], result['unregistered']), (0, True, []))

    def test_cli_refuses_state_without_map_and_bad_maps(self):
        code, result = self.run_cli('--state', str(self.base / 'seen.json'))
        self.assertEqual((code, result['error']), (1, '--state needs --map'))
        (self.base / 'bad.json').write_text('{"schemaVersion": 1, "secrets": [{"path": "x", "restore": "escrow"}]}')
        code, result = self.run_cli('--map', str(self.base / 'bad.json'))
        self.assertEqual(code, 1)
        self.assertIn('absolute', result['error'])


if __name__ == '__main__':
    unittest.main()
