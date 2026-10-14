import copy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import host_inventory as inventory


def snapshot(rows=None, status='complete', scope='a'*64):
    report = {'schema_version': 1, 'collected_at': datetime.now(timezone.utc).isoformat(),
              'scope': 'synthetic local inventory fixture',
              'sections': {name: {'status': 'unavailable', 'items': [], 'scope_id': scope} for name in inventory.FIELDS}}
    report['sections']['services'] = {'status': status, 'items': rows or [], 'scope_id': scope}
    report['snapshot_id'] = inventory.digest(report)
    return report


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / '.agentharbor').mkdir(mode=0o700)

    def apply(self, report):
        review = inventory.preview(self.root, report)
        return inventory.apply(self.root, report, review['review_token'])

    def test_services_merge_installed_and_loaded_without_descriptions(self):
        values = ['a.service enabled enabled\nb.service disabled enabled\n',
                  json.dumps([{'unit': 'a.service', 'load': 'loaded', 'active': 'active', 'sub': 'running',
                               'description': 'PRIVATE_DESCRIPTION'}])]
        with patch.object(inventory, 'command', side_effect=values):
            report = inventory.services()
        self.assertEqual(report['status'], 'complete')
        self.assertEqual(len(report['items']), 2)
        self.assertNotIn('PRIVATE_DESCRIPTION', json.dumps(report))

    def test_unavailable_loaded_units_make_static_list_partial(self):
        with patch.object(inventory, 'command', side_effect=['a.service enabled\n', OSError()]):
            report = inventory.services()
        self.assertEqual(report['status'], 'partial')
        self.assertEqual(report['items'][0]['id'], 'a.service')

    def test_overmounted_paths_have_distinct_mount_ids(self):
        data = {'filesystems': [{'id': 101, 'target': '/synthetic', 'fstype': 'tmpfs'},
                                {'id': 102, 'target': '/synthetic', 'fstype': 'tmpfs'}]}
        with patch.object(inventory, 'command', return_value=json.dumps(data)):
            result = inventory.mounts()
        self.assertEqual(len({row['id'] for row in result['items']}), 2)

    def test_tool_outside_system_paths_is_not_executed(self):
        with patch.object(inventory.shutil, 'which', return_value='/synthetic/private-wrapper'), \
             patch.object(inventory, 'trusted_binary', return_value='/usr/bin/example'), \
             patch.object(inventory, 'command') as command:
            report = inventory.tools()
        command.assert_not_called()
        self.assertTrue(all(row['version'] is None for row in report['items']))

    def test_metadata_commands_do_not_inherit_credentials_or_remote_bus(self):
        with patch.dict(os.environ, {'AGENTHARBOR_SECRET': 'PRIVATE_SECRET',
                                    'DBUS_SYSTEM_BUS_ADDRESS': 'tcp:host=remote.invalid,port=1'}):
            text = inventory.command('python3', '-c',
                                     'import os;print(os.environ.get("AGENTHARBOR_SECRET","absent"));print(os.environ["DBUS_SYSTEM_BUS_ADDRESS"])')
        self.assertEqual(text.strip().splitlines(), ['absent', 'unix:path=/run/dbus/system_bus_socket'])

    def test_package_residual_configuration_is_not_an_installed_package(self):
        with patch.object(inventory.shutil, 'which', return_value='/usr/bin/dpkg-query'), \
             patch.object(inventory, 'command', return_value='active\t1\tinstalled\nremoved\t2\tconfig-files\n'):
            result = inventory.packages()
        self.assertEqual(result['items'], [{'id': 'active', 'version': '1'}])

    def test_write_budget_preserves_existing_registry(self):
        path = inventory.store(self.root, create=True) / 'registry.json'
        inventory.atomic(path, {'original': True})
        with patch.object(inventory, 'MAX_BYTES', 10):
            with self.assertRaises(ValueError): inventory.atomic(path, {'too_large': 'x'*100})
        self.assertEqual(json.loads(path.read_text()), {'original': True})

    def test_container_adapter_exports_only_metadata_fields(self):
        class Response:
            status = 200
            def __init__(self, version): self.version = version
            def read(self, count):
                if self.version: return b'{"ApiVersion":"1.53"}'
                return json.dumps([{'Id': 'fixture', 'Names': ['/synthetic'], 'Image': 'example:1', 'State': 'running',
                                    'Command': 'PRIVATE_COMMAND', 'Env': ['PRIVATE_SECRET']}]).encode()
        class Connection:
            def request(self, *args):
                self.request_args = args
            def getresponse(self): return Response(self.request_args[1] == '/version')
            def close(self): pass
        with patch.object(inventory, 'LocalDocker', return_value=Connection()):
            result = inventory.containers()
        self.assertNotIn('PRIVATE_', json.dumps(result))
        self.assertEqual(result['items'][0]['image'], 'example:1')

    def test_project_discovery_never_reads_marker_or_env_contents(self):
        projects = self.root / 'projects'; projects.mkdir()
        app = projects / 'app'; app.mkdir()
        (app / 'package.json').write_text('PRIVATE_MARKER_CONTENT')
        (app / '.env').write_text('PRIVATE_ENV_CONTENT')
        (projects / 'symlink').symlink_to(app, target_is_directory=True)
        with patch.object(Path, 'read_text', side_effect=AssertionError('No content reads allowed')):
            result = inventory.projects([projects])
        self.assertEqual(result['items'], [{'id': str(app), 'markers': ['package.json']}])
        self.assertNotIn('PRIVATE_', json.dumps(result))

    def test_depth_or_entry_limits_report_partial(self):
        catalog = self.root / 'catalog'
        path = catalog / 'a/b/c'; path.mkdir(parents=True)
        (path / 'go.mod').write_text('fixture')
        result = inventory.projects([catalog])
        self.assertEqual(result['status'], 'partial')
        with patch.object(inventory, 'LIMIT', 1):
            result = inventory.projects([catalog])
        self.assertEqual(result['status'], 'partial')

    def test_root_and_symlink_discovery_refused(self):
        alias = self.root / 'alias'; alias.symlink_to(self.root)
        self.assertEqual(inventory.projects([Path('/')])['status'], 'partial')
        self.assertEqual(inventory.projects([alias])['items'], [])

    def test_adapter_failure_and_budget_are_explicit(self):
        result = inventory.collect(lambda: (_ for _ in ()).throw(PermissionError()))
        self.assertEqual(result['status'], 'unavailable')
        with patch.object(inventory, 'LIMIT', 1):
            result = inventory.section([{'id': 'a'}, {'id': 'b'}])
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(len(result['items']), 1)

    def test_preview_does_not_write_registry(self):
        review = inventory.preview(self.root, snapshot([{'id': 'a.service', 'active': 'active'}]))
        self.assertEqual(review['changes'][0]['action'], 'add')
        self.assertFalse((self.root / '.agentharbor/inventory').exists())

    def test_apply_preserves_annotations_and_unknown_record_fields(self):
        self.apply(snapshot([{'id': 'a.service', 'active': 'active'}]))
        directory = inventory.store(self.root); current, _ = inventory.baseline(directory)
        row = current['sections']['services']['a.service']
        row['annotations'] = {'owner': 'human', 'purpose': 'reviewed purpose'}
        row['custom_note'] = 'Keep this note'
        inventory.atomic(directory / 'registry.json', current)
        self.apply(snapshot([{'id': 'a.service', 'active': 'inactive'}]))
        current, _ = inventory.baseline(directory)
        self.assertEqual(current['sections']['services']['a.service']['annotations']['owner'], 'human')
        self.assertEqual(current['sections']['services']['a.service']['custom_note'], 'Keep this note')

    def test_complete_same_scope_marks_missing_without_deletion(self):
        self.apply(snapshot([{'id': 'a.service'}]))
        result = self.apply(snapshot())
        registry, _ = inventory.baseline(inventory.store(self.root))
        self.assertEqual(result['deletions'], 0)
        self.assertTrue(registry['sections']['services']['a.service']['missing'])

    def test_partial_unavailable_or_changed_scope_preserves_unseen_records(self):
        for status, scope in [('partial', 'a'*64), ('unavailable', 'a'*64), ('complete', 'b'*64), ('complete', None)]:
            old = {'schema_version': 1, 'sections': {'services': {'a.service': {'facts': {'id': 'a.service'}, 'annotations': {}, 'missing': False}}},
                   'scopes': {'services': 'a'*64}}
            proposed, changes, preserved = inventory.plan(snapshot(status=status, scope=scope), old)
            self.assertFalse(proposed['sections']['services']['a.service']['missing'])
            self.assertIn('services', preserved)
            self.assertFalse(any(change['action'] == 'mark-missing' for change in changes))

    def test_restore_keeps_old_annotation(self):
        self.apply(snapshot([{'id': 'a.service'}])); self.apply(snapshot())
        review = inventory.preview(self.root, snapshot([{'id': 'a.service'}]))
        self.assertEqual(review['changes'][0]['action'], 'restore')

    def test_stale_review_refused_after_intervening_registry_write(self):
        first = snapshot([{'id': 'first.service'}]); review = inventory.preview(self.root, first)
        self.apply(snapshot([{'id': 'second.service'}]))
        with self.assertRaises(ValueError):
            inventory.apply(self.root, first, review['review_token'])

    def test_concurrent_same_baseline_only_one_update_succeeds(self):
        reports = [snapshot([{'id': 'a.service'}]), snapshot([{'id': 'b.service'}])]
        reviews = [inventory.preview(self.root, report)['review_token'] for report in reports]
        results = []
        def run(index):
            try: inventory.apply(self.root, reports[index], reviews[index]); results.append(True)
            except ValueError: results.append(False)
        threads = [threading.Thread(target=run, args=(index,)) for index in range(2)]
        for thread in threads: thread.start()
        for thread in threads: thread.join(5)
        self.assertEqual(sorted(results), [False, True])

    def test_private_storage_modes(self):
        self.apply(snapshot([{'id': 'a.service'}]))
        directory = inventory.store(self.root)
        self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
        self.assertEqual((directory / 'registry.json').stat().st_mode & 0o777, 0o600)

    def test_symlink_state_registry_and_lock_refused(self):
        directory = inventory.store(self.root, create=True)
        outside = self.root / 'outside.json'; outside.write_text('{}')
        (directory / 'registry.json').symlink_to(outside)
        with self.assertRaises(ValueError): inventory.preview(self.root, snapshot())
        (directory / 'registry.json').unlink()
        (directory / '.lock').symlink_to(outside)
        review = inventory.preview(self.root, snapshot())
        with self.assertRaises(OSError): inventory.apply(self.root, snapshot(), review['review_token'])
        self.assertEqual(outside.read_text(), '{}')

    def test_snapshot_tampering_and_unexpected_sensitive_fields_refused(self):
        report = snapshot([{'id': 'a.service'}]); report['sections']['services']['items'][0]['active'] = 'modified'
        with self.assertRaises(ValueError): inventory.validate_snapshot(report)
        report = snapshot([{'id': 'a.service', 'environment': 'PRIVATE_SECRET'}])
        with self.assertRaises(ValueError): inventory.validate_snapshot(report)

    def test_nested_unexpected_values_refused(self):
        report = snapshot([{'id': 'a.service', 'active': {'secret': 'PRIVATE_SECRET'}}])
        with self.assertRaises(ValueError): inventory.validate_snapshot(report)

    def test_malformed_top_level_and_section_refused(self):
        for report in (None, [], {'schema_version': 1}):
            with self.assertRaises(ValueError): inventory.validate_snapshot(report)
        report = snapshot(); report['sections']['services'] = None
        body = copy.deepcopy(report); body.pop('snapshot_id'); report['snapshot_id'] = inventory.digest(body)
        with self.assertRaises(ValueError): inventory.validate_snapshot(report)

    def test_non_json_or_symlink_input_refused(self):
        private = self.root / '.env'; private.write_text('PRIVATE_SECRET')
        with self.assertRaises(ValueError): inventory.read_json(private)
        alias = self.root / 'alias.json'; alias.symlink_to(private)
        with self.assertRaises(ValueError): inventory.read_json(alias)

    def test_drift_reports_changes_against_reviewed_registry_and_notifies_once(self):
        row = {'id': 'a.service', 'active': 'active'}
        self.assertIsNone(inventory.drift(self.root)['drift'])
        first = snapshot([row])
        inventory.observe(self.root, first)
        self.assertEqual(inventory.drift(self.root)['counts'], {'services:add': 1})
        self.apply(first)
        self.assertFalse(inventory.drift(self.root)['drift'])
        changed = snapshot([dict(row, active='failed'), dict(row, id='b.service')])
        inventory.observe(self.root, changed)
        sent = []
        with patch('notify.send', side_effect=lambda root, event, text: sent.append((event, text)) or {'sent': True}):
            report = inventory.drift(self.root, notify_changes=True)
            self.assertEqual(report['counts'], {'services:update': 1, 'services:add': 1})
            self.assertTrue(report['notified'])
            self.assertIn('inventory preview', report['next'])
            inventory.drift(self.root, notify_changes=True)  # same drift: no second message
        self.assertEqual([event for event, _ in sent], ['drift'])
        registry = json.loads((self.root / '.agentharbor/inventory/registry.json').read_text())
        self.assertEqual(registry['sections']['services']['a.service']['facts']['active'], 'active')
