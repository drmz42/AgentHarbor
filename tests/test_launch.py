from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import agentharbor
import launch


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        environment = patch.dict(os.environ, {'XDG_CONFIG_HOME': str(self.base / 'config'),
                                              'XDG_STATE_HOME': str(self.base / 'state')})
        environment.start()
        self.addCleanup(environment.stop)
        self.project = self.base / 'project path'
        self.project.mkdir()
        self.sentinel = self.project / 'AGENTS.md'
        self.sentinel.write_text('Preserve owner instructions')

    def cli(self, *argv):
        stream = io.StringIO()
        with redirect_stdout(stream):
            status = agentharbor.main(list(argv))
        raw = stream.getvalue()
        return status, json.loads(raw) if raw.startswith('{') else raw

    def test_first_task_review_cancel_accept_and_repeat(self):
        self.cli('projects', 'add', 'demo', '--path', str(self.project))
        def start(*steps):
            with patch('sys.stdin.isatty', return_value=True), patch(
                    'builtins.input', side_effect=['1', '2', *steps, '0']):
                self.assertEqual(self.cli('start')[0], 0)
        start('n')
        self.assertFalse((self.project / '.agentharbor').exists())
        start('да', '1', 'Первая задача')
        start('1', 'Second task')
        self.assertEqual(self.sentinel.read_text(), 'Preserve owner instructions')
        status, tasks = self.cli('--project', str(self.project), 'tasks', 'list')
        self.assertEqual(status, 0)
        self.assertEqual({row['title'] for row in json.loads(tasks)}, {'Первая задача', 'Second task'})

    def test_setup_menu_and_client_use_explicit_project(self):
        with (patch('sys.stdin.isatty', return_value=True),
              patch('launch.platform_bridge.trusted_binary', side_effect=OSError),
              patch('builtins.input', side_effect=['demo', str(self.project), 'codex', 'local', 'off'])):
            self.assertEqual(self.cli('setup')[0], 0)
        profile = self.base / 'config/agentharbor/launcher.json'
        self.assertEqual(profile.stat().st_mode & 0o777, 0o600)
        with (patch('sys.stdin.isatty', return_value=True),
              patch('builtins.input', side_effect=['1', '1']),
              patch('launch.shutil.which', return_value='/example/bin/codex'),
              patch('launch.subprocess.run') as run):
            run.return_value.returncode = 7
            self.assertEqual(self.cli('start')[0], 7)
        run.assert_called_once_with(['/example/bin/codex'], cwd=self.project)
        self.assertEqual(self.sentinel.read_text(), 'Preserve owner instructions')
        self.assertFalse((self.project / '.agentharbor').exists())

    def test_import_hl_preserves_existing_projects_and_skips_unreadable(self):
        self.assertEqual(self.cli('projects', 'add', 'demo', '--path', str(self.project))[0], 0)
        imports = f'demo {self.project} readable Demo\nnew {self.project} readable New\nlocked /missing no-access Locked\n'
        with patch('launch.platform_bridge.platform_output', return_value=imports):
            status, projects = self.cli('projects', 'import-hl', '--agent', 'claude')
        self.assertEqual(status, 0)
        self.assertEqual(set(projects), {'demo', 'new'})
        self.assertEqual(projects['demo']['todo'], 'local')
        self.assertEqual((projects['new']['todo'], projects['new']['agent']), ('hl', 'claude'))

    def test_scratch_expiry_honors_mode_age_and_run_interval(self):
        status, slot = self.cli('maintenance', 'scratch', '--task', 'DEMO-1')
        self.assertEqual(status, 0)
        allocated = Path(slot['path'])
        unrelated = allocated.with_name('owner-notes')
        unrelated.write_text('retain me')
        recent = Path(launch.allocate('DEMO-2')['path'])
        os.utime(recent, (allocated.stat().st_mtime + launch.DAY, allocated.stat().st_mtime + launch.DAY))
        now = allocated.stat().st_mtime + 2 * launch.DAY + 10
        with patch('launch.time.time', return_value=now):
            self.assertEqual(self.cli('maintenance', 'run')[1]['status'], 'disabled')
            before = launch.profile()
            policy = {'mode': 'scheduled', 'interval_days': 3, 'retention_days': 2}
            launch.save_profile(before, before | {'cleanup': policy})
            self.assertEqual(self.cli('maintenance', 'preview')[1]['candidates'], 1)
            self.assertTrue(allocated.exists())
            self.assertEqual(self.cli('maintenance', 'tick')[1]['removed'], 1)
            self.assertEqual(self.cli('maintenance', 'tick')[1]['status'], 'not-due')
        self.assertFalse(allocated.exists())
        self.assertTrue(recent.exists())
        self.assertEqual(unrelated.read_text(), 'retain me')
        self.assertEqual(self.sentinel.read_text(), 'Preserve owner instructions')
