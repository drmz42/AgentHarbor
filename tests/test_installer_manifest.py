"""Offline installer input and retained manifest coverage on synthetic prefixes."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import install


class InstallerManifestTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.prefix = self.base / 'prefix'

    def legacy_fixture(self, old_leaf='token_waste.py'):
        # No launcher is executed. Compute the hashes just as a retained release would.
        files, version = install.selected_payload(['waste'])
        files[old_leaf] = files.pop('waste_sessions.py')
        identity = install.release_id(files)
        release = {f'releases/{identity}/{name}': data for name, data in files.items()}
        release['bin/agentharbor'] = install.launcher()
        self.prefix.mkdir(mode=0o700)
        for name, data in release.items():
            path = self.prefix / name
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            path.write_bytes(data)
            path.chmod(0o700 if name == 'bin/agentharbor' else 0o600)
        record = {'schema': 1, 'active': identity, 'version': version,
                  'files': {name: install.digest(data) for name, data in release.items()}}
        (self.prefix / 'manifest.json').write_bytes(json.dumps(record).encode())
        return identity

    def test_legacy_waste_survives_integrity_check_and_new_payload_selection(self):
        old = self.legacy_fixture()
        manifest, _ = install.load(self.prefix)
        self.assertEqual(manifest['active'], old)
        modules = install.update_modules(manifest)
        self.assertEqual(modules, ['waste'])
        selected, _ = install.selected_payload(modules)
        self.assertIn('waste_sessions.py', selected)
        self.assertNotIn('token_waste.py', selected)
        self.assertNotIn('jobs.py', selected)
        target = self.prefix / 'releases' / old / 'token_waste.py'
        target.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'changed'):
            install.load(self.prefix)
        self.assertEqual(target.read_bytes(), b'changed')

    def test_legacy_exception_is_exact_even_with_valid_hashes(self):
        self.legacy_fixture('custom/token_waste.py')
        with self.assertRaisesRegex(ValueError, 'unsupported payload'):
            install.load(self.prefix)

    def test_source_payload_uses_posix_names_and_handles_crlf_versions(self):
        files, _ = install.payload()
        self.assertEqual(set(files), set(install.MODULES) | install.TEMPLATES)
        self.assertIn('templates/.agents/skills/agentharbor-tasks/SKILL.md', files)
        self.assertTrue(all('\\' not in name for name in files))
        self.assertEqual(install.runtime_version(b"VERSION = 'fixture'\r\n"), 'fixture')
        for name in ('templates\\AGENTS.md', 'templates/../AGENTS.md', '/etc/notes', 'C:notes',
                     'templates//AGENTS.md', 'templates/AGENTS.md:stream'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                install.safe_path(self.base, name)

    def test_unreviewed_files_or_missing_template_stop_payload_preparation(self):
        source = self.base / 'source'
        source.mkdir()
        for name in install.MODULES:
            shutil.copyfile(install.SOURCE / name, source / name)
        shutil.copytree(install.SOURCE / 'templates', source / 'templates')
        with patch.object(install, 'SOURCE', source):
            for name in ('AGENTS.md.bak', 'private-notes.md'):
                extra = source / 'templates' / name
                extra.write_bytes(b'owner notes')
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'Unmanaged'):
                    install.payload()
                self.assertEqual(extra.read_bytes(), b'owner notes')
                extra.rename(self.base / name)
            (source / 'templates/AGENTS.md').rename(self.base / 'saved.md')
            with self.assertRaisesRegex(ValueError, 'incomplete'):
                install.payload()
            self.assertFalse(self.prefix.exists())

    @unittest.skipUnless(sys.platform == 'linux', 'Requires Linux installer ownership and flock')
    def test_legacy_waste_real_reviewed_update_and_rollback(self):
        old = self.legacy_fixture()
        notes = self.prefix / 'notes'
        notes.write_bytes(b'owner notes')
        plan = install.plan(self.prefix, 'update')
        self.assertEqual(plan['modules'], ['waste'])
        current = install.apply(self.prefix, 'update', plan['review'])['release']
        self.assertNotEqual(current, old)
        self.assertTrue((self.prefix / 'releases' / current / 'waste_sessions.py').is_file())
        rollback = install.plan(self.prefix, 'rollback', old)
        install.apply(self.prefix, 'rollback', rollback['review'], old)
        self.assertEqual(install.load(self.prefix)[0]['active'], old)
        self.assertEqual(notes.read_bytes(), b'owner notes')

    @unittest.skipUnless(os.name == 'nt', 'Native Windows pilot boundary')
    def test_windows_refusal_is_json_and_creates_no_prefix(self):
        for action in ('wizard', 'apply', 'preview', 'status'):
            with self.subTest(action=action):
                result = subprocess.run([sys.executable, '-B', install.__file__, action, '--prefix', self.prefix],
                                        capture_output=True, stdin=subprocess.DEVNULL, timeout=15)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn('Linux', json.loads(result.stdout)['error'])
                self.assertFalse(result.stderr)
                self.assertFalse(self.prefix.exists())
