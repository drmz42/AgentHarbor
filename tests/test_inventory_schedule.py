import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import host_inventory as inventory
import inventory_schedule as schedule
from test_host_inventory import snapshot


class ObservationScheduleTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / 'project $HOME %n "quote"'
        self.root.mkdir()
        (self.root / '.agentharbor').mkdir(mode=0o700)

    def test_cache_is_bounded_and_registry_is_untouched(self):
        first = snapshot([{'id': 'a.service'}])
        directory = inventory.store(self.root, create=True)
        inventory.atomic(directory / 'registry.json', {'schema_version': 1, 'sections': {}})
        before = (directory / 'registry.json').read_bytes()
        for index in range(10):
            report = snapshot([{'id': str(index) + '.service'}])
            inventory.observe(self.root, report)
        path = directory / 'observation.json'
        self.assertEqual(inventory.observation(inventory.read_json(path)), report)
        self.assertEqual(len(list(directory.glob('observation*.json'))), 1)
        self.assertEqual((directory / 'registry.json').read_bytes(), before)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertNotEqual(first['snapshot_id'], report['snapshot_id'])

    def test_changed_observation_invalidates_registry_review(self):
        path = Path(inventory.observe(self.root, snapshot())['observation'])
        arguments = SimpleNamespace(action='preview', snapshot=path, full=True, limit=20)
        review = inventory.execute(self.root, arguments)['review_token']
        inventory.observe(self.root, snapshot([{'id': 'new.service'}]))
        arguments.action = 'apply'; arguments.review = review
        with self.assertRaisesRegex(ValueError, 'changed'):
            inventory.execute(self.root, arguments)

    def test_unknown_cache_links_and_partial_failure_preserve_previous(self):
        directory = inventory.store(self.root, create=True)
        path = directory / 'observation.json'
        inventory.atomic(path, {'unknown': True})
        before = path.read_bytes()
        with self.assertRaises(ValueError): inventory.observe(self.root, snapshot())
        self.assertEqual(path.read_bytes(), before)
        path.unlink()
        inventory.observe(self.root, snapshot())
        before = path.read_bytes()
        with patch.object(inventory.os, 'replace', side_effect=OSError('injected')):
            with self.assertRaises(OSError): inventory.observe(self.root, snapshot())
        self.assertEqual(path.read_bytes(), before)
        other = directory / 'other.json'
        other.write_bytes(before); path.unlink(); path.symlink_to(other)
        with self.assertRaises(ValueError): inventory.observe(self.root, snapshot())
        self.assertEqual(other.read_bytes(), before)

    def test_schedule_guards_payload_and_does_not_activate(self):
        result = schedule.plan(self.root, 30)
        service = next(value for name, value in result['files'].items() if name.endswith('.service'))
        self.assertIn('ExecStart=:', service)
        self.assertIn('$HOME', service)
        self.assertIn('%%n', service)
        self.assertIn('\\"quote\\"', service)
        self.assertIn('"--runtime-seconds" "90"', service)
        self.assertNotIn('SuccessExitStatus', service)
        self.assertFalse(Path(result['directory']).exists())
        args = SimpleNamespace(action='apply', minutes=30, review=result['review_token'])
        written = schedule.execute(self.root, args)
        self.assertFalse(written['activated'])
        directory = Path(written['directory'])
        self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
        for name, value in result['files'].items():
            self.assertEqual((directory / name).read_text(), value)
            self.assertEqual((directory / name).stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError): schedule.execute(self.root, args)

    def test_stale_review_and_unsafe_directory_are_refused(self):
        result = schedule.plan(self.root, 30)
        args = SimpleNamespace(action='apply', minutes=31, review=result['review_token'])
        with self.assertRaises(ValueError): schedule.execute(self.root, args)
        parent = inventory.store(self.root, create=True) / 'schedules'
        parent.symlink_to(self.root, target_is_directory=True)
        args.minutes = 30
        with self.assertRaises(ValueError): schedule.execute(self.root, args)
        self.assertFalse((self.root / result['id']).exists())

    def test_unit_control_characters_and_invalid_intervals_are_refused(self):
        for value in ('a\nb', 'a\rb', 'a\0b'):
            with self.assertRaises(ValueError): schedule.argument(value)
        for minutes in (0, 4, 1441):
            with self.assertRaises(ValueError): schedule.plan(self.root, minutes)

    def test_new_runtime_module_changes_review_identity(self):
        source = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as folder:
            isolated = Path(folder)
            for file in source.glob('*.py'):
                (isolated / file.name).write_bytes(file.read_bytes())
            before = schedule.executable_fingerprints(isolated)
            (isolated / 'new_module.py').write_text('# new runtime dependency')
            after = schedule.executable_fingerprints(isolated)
            self.assertNotEqual(before, after)
            self.assertIn('new_module.py', after)
            (isolated / 'new_module.py').unlink()
            (isolated / 'new_module.py').symlink_to(source / 'agentharbor.py')
            with self.assertRaises(ValueError): schedule.executable_fingerprints(isolated)
