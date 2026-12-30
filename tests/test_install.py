import concurrent.futures
import contextlib
import io
import json
from pathlib import Path
import shutil
import http.client
import selectors
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import install as installer


class InstallerTests(unittest.TestCase):
    def test_modules_cover_every_local_import_of_installed_files(self):
        import ast
        root = Path(installer.__file__).resolve().parent
        local = {path.stem for path in root.glob('*.py')}
        missing = set()
        for module in installer.MODULES:
            if not module.endswith('.py'):
                continue
            for node in ast.walk(ast.parse((root / module).read_text())):
                names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else \
                    [node.module] if isinstance(node, ast.ImportFrom) and node.module and node.level == 0 else []
                missing |= {name.split('.')[0] + '.py' for name in names if name.split('.')[0] in local}
        self.assertEqual(sorted(missing - set(installer.MODULES)), [])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.prefix = self.base / 'installed'

    def apply(self, operation='install'):
        plan = installer.plan(self.prefix, operation)
        return installer.apply(self.prefix, operation, plan['review'])

    def test_wizard_selects_real_files_and_cancel_writes_nothing(self):
        command = [sys.executable, '-B', installer.__file__, 'wizard', '--lang', 'ru', '--prefix', self.prefix]
        cancelled = subprocess.run(command, input='a\n\n\n', text=True, capture_output=True, check=True)
        self.assertIn('База + web + jobs + mcp + waste', cancelled.stdout)
        self.assertFalse(self.prefix.exists())
        subprocess.run(command, input='9\n1, 2\n\nда\n', text=True, capture_output=True, check=True)
        manifest, _ = installer.load(self.prefix)
        active = self.prefix / 'releases' / manifest['active']
        self.assertTrue((active / 'web_ui.html').is_file())
        self.assertFalse((active / 'waste_sessions.py').exists())
        self.assertFalse((active / 'token_waste.py').exists())
        self.assertFalse((active / 'mcp_server.py').exists())
        self.assertEqual(installer.plan(self.prefix, 'update')['modules'], ['web', 'jobs'])
        self.assertEqual(installer.plan(self.prefix, 'update')['release'], manifest['active'])

    def test_core_selection_review_and_component_rollback(self):
        plan = installer.plan(self.prefix, 'install', modules='core')
        with self.assertRaises(ValueError):
            installer.apply(self.prefix, 'install', plan['review'], modules='web')
        with self.assertRaises(ValueError):
            installer.plan(self.prefix, 'install', modules='unknown')
        installer.apply(self.prefix, 'install', plan['review'], modules='core')
        cli = self.prefix / 'bin/agentharbor'
        def run(*args):
            return subprocess.check_output([cli, *args], text=True)
        help_text = run('--help')
        for command in installer.OPTIONS:
            self.assertNotIn(command + ',', help_text)
        project = self.base / 'project'
        project.mkdir()
        run('--project', project, 'init')
        self.assertEqual(json.loads(run('--project', project, 'health'))['jobs'], {'installed': False})
        upgrade = installer.plan(self.prefix, 'update', modules='waste,mcp')
        installer.apply(self.prefix, 'update', upgrade['review'], modules='mcp,waste')
        run('waste', 'sessions', '--help')

        run('mcp', 'serve', '--help')
        rollback = installer.plan(self.prefix, 'rollback', plan['release'])
        self.assertEqual(rollback['modules'], [])
        installer.apply(self.prefix, 'rollback', rollback['review'], plan['release'])
        self.assertEqual(run('--help'), help_text)
        self.apply('uninstall')
        self.assertTrue((project / '.agentharbor/state.sqlite3').exists())

    def test_team_preset_selects_the_safe_team_modules(self):
        command = [sys.executable, '-B', installer.__file__, 'wizard', '--lang', 'en', '--prefix', self.prefix]
        result = subprocess.run(command, input='p\n2\n\nn\n', text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0)
        self.assertIn('Preset team', result.stdout)
        self.assertIn('Core + web + jobs + mcp', result.stdout)
        self.assertFalse(self.prefix.exists())

    def test_existing_waste_component_remains_selected_after_update(self):
        manifest = {'active': 'old', 'files': {
            'releases/old/launch.py': {},
            'releases/old/token_waste.py': {},
        }}
        self.assertEqual(installer.update_modules(manifest), ['waste'])

    def test_install_launcher_and_project_state_survive_uninstall(self):
        project = self.base / 'project'
        project.mkdir()
        result = self.apply()
        command = [str(self.prefix / 'bin/agentharbor'), '--project', str(project)]
        subprocess.run([*command, 'init'], check=True, capture_output=True, timeout=10)
        created = subprocess.run([*command, 'tasks', 'add', '--title', 'Keep task'],
                                 check=True, capture_output=True, text=True, timeout=10)
        task = json.loads(created.stdout)
        state = (project / '.agentharbor/state.sqlite3').read_bytes()
        self.assertEqual(installer.load(self.prefix)[0]['active'], result['release'])
        self.apply('uninstall')
        self.assertFalse(self.prefix.exists())
        self.assertEqual((project / '.agentharbor/state.sqlite3').read_bytes(), state)
        self.assertIn(task['id'].encode(), state)

    def test_installed_session_discovery_is_explicit_and_can_be_disabled(self):
        self.apply()
        project = self.base / 'project'
        project.mkdir()
        command = [str(self.prefix / 'bin/agentharbor'), '--project', str(project),
                   'confab', 'local', '--provider', 'gemini']
        result = subprocess.run(command, env={'PATH': f'{Path(sys.executable).parent}:/usr/bin:/bin', 'HOME': str(self.base),
                                               'AGENTHARBOR_DISABLE_SESSION_DISCOVERY': '1'},
                                check=True, capture_output=True, timeout=10)
        self.assertEqual(json.loads(result.stdout),
                         {'enabled': False, 'provider': 'gemini', 'sessions': []})
        self.assertEqual(list(project.iterdir()), [])

    def test_installed_launcher_reads_opencode_metadata(self):
        self.apply()
        project = self.base / 'project'
        project.mkdir()
        path = self.base / 'opencode-fixture.db'
        identity = 'ses_installed123'
        with contextlib.closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE session (id TEXT, directory TEXT, time_updated INTEGER)')
            db.execute('INSERT INTO session VALUES (?,?,?)', (identity, str(project), int(time.time() * 1000)))
        command = [str(self.prefix / 'bin/agentharbor'), '--project', str(project),
                   'confab', 'local', '--provider', 'opencode']
        result = subprocess.run(command, env={'PATH': f'{Path(sys.executable).parent}:/usr/bin:/bin',
                                               'HOME': str(self.base), 'OPENCODE_DB': str(path)},
                                check=True, capture_output=True, timeout=10)
        self.assertEqual([session['id'] for session in json.loads(result.stdout)['sessions']], [identity])
        self.assertEqual(list(project.iterdir()), [])

    def test_installed_doctor_reports_without_changing_project_state(self):
        self.apply()
        project = self.base / 'doctor-project'
        project.mkdir()
        command = [str(self.prefix / 'bin/agentharbor'), '--project', str(project)]
        subprocess.run([*command, 'init'], check=True, capture_output=True, timeout=10)
        state = (project / '.agentharbor/state.sqlite3').read_bytes()
        result = subprocess.run([*command, 'doctor'], check=True, capture_output=True,
                                text=True, timeout=15)
        report = json.loads(result.stdout)
        self.assertTrue(report['read_only'])
        self.assertTrue(any(f['code'] == 'state' and f['status'] == 'ok'
                            for f in report['findings']))
        self.assertEqual(state, (project / '.agentharbor/state.sqlite3').read_bytes())
        self.assertFalse((project / '.agentharbor/state.sqlite3-shm').exists())

    def test_installed_cli_panel_serves_authenticated_project(self):
        self.apply()
        project = self.base / 'panel-project'
        project.mkdir()
        command = [str(self.prefix / 'bin/agentharbor'), '--project', str(project)]
        subprocess.run([*command, 'init'], check=True, capture_output=True, timeout=10)
        initialized = subprocess.run([*command, 'web', 'init'], check=True,
                                     capture_output=True, text=True, timeout=10)
        token = (project / '.agentharbor/web-token').read_text().strip()
        self.assertNotIn(token, initialized.stdout)
        process = subprocess.Popen([*command, 'web', 'serve', '--port', '0'],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                self.assertTrue(selector.select(timeout=10), 'Installed panel failed to start')
            started = json.loads(process.stdout.readline())
            port = int(started['url'].rsplit(':', 1)[1])
            with contextlib.closing(http.client.HTTPConnection('127.0.0.1', port, timeout=5)) as connection:
                connection.request('GET', '/')
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertIn(b'Project tasks', response.read())
            with contextlib.closing(http.client.HTTPConnection('127.0.0.1', port, timeout=5)) as connection:
                connection.request('POST', '/api/tasks', json.dumps({'action': 'add', 'title': 'Installed panel task'}),
                                   {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(json.loads(response.read())['title'], 'Installed panel task')
        finally:
            process.send_signal(signal.SIGINT)
            process.communicate(timeout=5)
        self.assertEqual(process.returncode, 0)
        self.apply('uninstall')
        self.assertTrue((project / '.agentharbor/state.sqlite3').is_file())

    def test_fresh_account_parents_are_created_only_inside_home_on_apply(self):
        home = self.base / 'home'
        home.mkdir()
        prefix = home / '.local/share/agentharbor'
        with patch.object(installer.Path, 'home', return_value=home):
            plan = installer.plan(prefix, 'install')
            self.assertEqual(plan['creates_parent_directories'], [str(home / '.local'), str(home / '.local/share')])
            self.assertFalse((home / '.local').exists())  # preview writes nothing
            with self.assertRaises(ValueError):
                installer.apply(prefix, 'install', '0' * 64)
            self.assertFalse((home / '.local').exists())
            installer.apply(prefix, 'install', plan['review'])
            self.assertTrue((prefix / 'bin/agentharbor').is_file())
            self.assertEqual((home / '.local').stat().st_mode & 0o777, 0o700)
            with self.assertRaises(ValueError):  # outside home, missing parents are still refused
                installer.plan(self.base / 'elsewhere/missing/agentharbor', 'install')

    def test_preview_writes_nothing_and_stale_review_refused(self):
        plan = installer.plan(self.prefix, 'install')
        self.assertFalse(self.prefix.exists())
        self.prefix.mkdir()
        with self.assertRaises(ValueError):
            installer.apply(self.prefix, 'install', plan['review'])
        self.assertEqual(list(self.prefix.iterdir()), [])

    def test_modified_managed_file_blocks_update_and_uninstall(self):
        self.apply()
        manifest, _ = installer.load(self.prefix)
        modified = self.prefix / 'releases' / manifest['active'] / 'agentharbor.py'
        modified.write_text('Owner edit')
        for operation in ('update', 'uninstall'):
            with self.assertRaises(ValueError):
                installer.plan(self.prefix, operation)
        self.assertEqual(modified.read_text(), 'Owner edit')

    def test_unknown_files_survive_update_and_uninstall(self):
        self.apply()
        unknown = self.prefix / 'notes.txt'
        unknown.write_text('Unique notes')
        self.apply('update')
        self.assertEqual(unknown.read_text(), 'Unique notes')
        self.apply('uninstall')
        self.assertEqual(unknown.read_text(), 'Unique notes')
        self.assertFalse((self.prefix / 'manifest.json').exists())

    def test_update_retains_old_release_and_changes_launcher_version(self):
        first = self.apply()
        source = self.base / 'source'
        source.mkdir()
        for name in installer.MODULES:
            shutil.copyfile(installer.SOURCE / name, source / name)
        shutil.copytree(installer.SOURCE / 'templates', source / 'templates')
        cli = source / 'agentharbor.py'
        version = installer.runtime_version(cli.read_bytes())
        cli.write_text(cli.read_text().replace(f"VERSION = '{version}'", "VERSION = '0.1.0-alpha.99'", 1))
        with patch.object(installer, 'SOURCE', source):
            result = self.apply('update')
        self.assertNotEqual(first['release'], result['release'])
        self.assertTrue((self.prefix / 'releases' / first['release']).is_dir())
        version = subprocess.check_output([str(self.prefix / 'bin/agentharbor'), '--version'], text=True, timeout=10)
        self.assertEqual(version.strip(), '0.1.0-alpha.99')
        installer.load(self.prefix)
        self.apply('uninstall')
        self.assertFalse(self.prefix.exists())

    def test_legacy_installation_updates_without_new_module_in_old_release(self):
        files, version = installer.payload()
        files.pop('workspace_lifecycle.py')
        files['agentharbor.py'] = files['agentharbor.py'].replace(b'import workspace_lifecycle\n', b'')
        with patch.object(installer, 'payload', return_value=(files, version)):
            first = self.apply()
        self.assertNotIn('releases/' + first['release'] + '/workspace_lifecycle.py',
                         installer.load(self.prefix)[0]['files'])
        result = self.apply('update')
        self.assertNotEqual(first['release'], result['release'])
        self.assertTrue((self.prefix / 'releases' / result['release'] / 'workspace_lifecycle.py').is_file())
        self.apply('uninstall')
        self.assertFalse(self.prefix.exists())

    def test_symlink_file_and_prefix_refused(self):
        self.apply()
        manifest, _ = installer.load(self.prefix)
        path = self.prefix / 'releases' / manifest['active'] / 'LICENSE'
        path.unlink()
        path.symlink_to(installer.SOURCE / 'LICENSE')
        with self.assertRaises(ValueError):
            installer.load(self.prefix)
        alias = self.base / 'alias'
        alias.symlink_to(self.prefix, target_is_directory=True)
        with self.assertRaises(ValueError):
            installer.plan(alias, 'update')

    def test_manifest_cannot_own_files_outside_prefix(self):
        self.apply()
        path = self.prefix / 'manifest.json'
        manifest = json.loads(path.read_text())
        manifest['files']['../unique'] = installer.digest(b'unique')
        path.write_text(json.dumps(manifest))
        unique = self.base / 'unique'
        unique.write_bytes(b'unique')
        with self.assertRaises(ValueError):
            installer.plan(self.prefix, 'uninstall')
        self.assertEqual(unique.read_bytes(), b'unique')

    def test_reviewed_rollback_selects_only_a_verified_retained_release(self):
        old = self.apply()['release']
        source, version = installer.payload()
        source['LICENSE'] += b'\nUpdate fixture\n'
        with patch.object(installer, 'payload', return_value=(source, version)):
            current = self.apply('update')['release']
        with self.assertRaisesRegex(ValueError, 'not registered'):
            installer.plan(self.prefix, 'rollback', 'a' * 64)
        with self.assertRaisesRegex(ValueError, 'different retained'):
            installer.plan(self.prefix, 'rollback', current)
        with patch.object(installer, 'payload', side_effect=AssertionError('rollback uses installed files')):
            plan = installer.plan(self.prefix, 'rollback', old)
            with self.assertRaisesRegex(ValueError, 'Stale'):
                installer.apply(self.prefix, 'rollback', '0' * 64, old)
            before = installer.load(self.prefix)[0]
            self.assertEqual(installer.apply(self.prefix, 'rollback', plan['review'], old)['release'], old)
        after = installer.load(self.prefix)[0]
        self.assertEqual(after, before | {'active': old})

    def test_interrupted_update_keeps_active_release(self):
        self.apply()
        original, _ = installer.load(self.prefix)
        source, version = installer.payload()
        source['LICENSE'] += b'\nFixture\n'
        with patch.object(installer, 'payload', return_value=(source, version)):
            review = installer.plan(self.prefix, 'update')['review']
            with patch.object(installer, 'atomic_manifest', side_effect=OSError('interrupted')):
                with self.assertRaises(OSError):
                    installer.apply(self.prefix, 'update', review)
            self.assertEqual(installer.load(self.prefix)[0]['active'], original['active'])
            with self.assertRaises(ValueError):
                self.apply('update')
        self.apply('uninstall')
        self.assertTrue(self.prefix.exists())  # Unregistered interrupted-release files are preserved.

    def test_concurrent_installs_only_one_succeeds(self):
        review = installer.plan(self.prefix, 'install')['review']
        def apply(_):
            try:
                installer.apply(self.prefix, 'install', review)
                return True
            except (OSError, ValueError):
                return False
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(apply, range(2))), [False, True])
        installer.load(self.prefix)

    def test_uninstall_stale_manifest_review_refused(self):
        self.apply()
        review = installer.plan(self.prefix, 'uninstall')['review']
        path = self.prefix / 'manifest.json'
        path.write_text(path.read_text() + ' ')
        with self.assertRaises(ValueError):
            installer.apply(self.prefix, 'uninstall', review)
        self.assertTrue((self.prefix / 'bin/agentharbor').exists())
