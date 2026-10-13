import contextlib
import io
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah
import template_upgrade as upgrade


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.root = base / 'project'; self.root.mkdir()
        ah.initialize(self.root)
        self.source = base / 'source'; self.source.mkdir()
        shutil.copytree(ah.SOURCE / 'templates', self.source / 'templates')
        self.defaults = ah.default_config()
        self.args = SimpleNamespace(action='preview', owner='owner', reason='Reviewed current template changes')

    def snapshot(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def call(self, action=None, review=None):
        args = SimpleNamespace(**vars(self.args))
        if action: args.action = action
        if review: args.review = review
        return upgrade.execute(self.root, args, self.source, ah.confined, self.defaults)

    def change(self, relative='AGENTS.md'):
        p = self.source / 'templates' / relative
        p.write_bytes(p.read_bytes() + b'\nNew template revision.\n')
        return p.read_bytes()

    def bundle(self):
        return next((self.root / '.agentharbor/upgrades').iterdir())

    def recover(self, action, review=None):
        args = SimpleNamespace(action=action, id=self.bundle().name, owner='owner', reason='Inspected interrupted upgrade')
        if review: args.review = review
        return upgrade.execute(self.root, args, self.source, ah.confined, self.defaults)

    def test_preview_no_writes_and_owned_update_keeps_original(self):
        expected = self.change()
        before = self.snapshot()
        plan = self.call()
        self.assertEqual(before, self.snapshot())
        entry = next(e for e in plan['plan']['entries'] if e['path'] == 'AGENTS.md')
        self.assertEqual(entry['action'], 'update-owned')
        result = self.call('apply', plan['review'])
        self.assertEqual((self.root / 'AGENTS.md').read_bytes(), expected)
        bundle = Path(result['bundle'])
        self.assertEqual((bundle / 'originals/AGENTS.md').read_bytes(), before['AGENTS.md'])
        self.assertEqual((self.root / '.agentharbor/state.sqlite3').read_bytes(), before['.agentharbor/state.sqlite3'])
        self.assertEqual((self.root / '.agentharbor/config.json').read_bytes(), before['.agentharbor/config.json'])
        self.assertEqual(self.call()['plan']['entries'][0]['action'] in ('keep','candidate-only'), True)

    def test_owner_edits_are_candidates_only(self):
        self.change()
        path = self.root / 'AGENTS.md'; path.write_text('Unique contract')
        plan = self.call()
        entry = next(e for e in plan['plan']['entries'] if e['path'] == 'AGENTS.md')
        self.assertEqual(entry['action'], 'candidate-only')
        result = self.call('apply', plan['review'])
        self.assertEqual(path.read_text(), 'Unique contract')
        self.assertIn('AGENTS.md', result['merge_candidates'])
        self.assertEqual((self.bundle() / 'originals/AGENTS.md').read_text(), 'Unique contract')

    def test_legacy_without_baseline_protects_existing_files(self):
        (self.root / '.agentharbor/init-journal.json').unlink()
        self.change()
        plan = self.call()
        entry = next(e for e in plan['plan']['entries'] if e['path'] == 'AGENTS.md')
        self.assertEqual(entry['action'], 'candidate-only')

    def test_new_template_created_with_private_history(self):
        new = self.source / 'templates/docs/agentharbor/new-module.md'; new.write_text('New module')
        plan = self.call()
        result = self.call('apply', plan['review'])
        self.assertIn('docs/agentharbor/new-module.md', result['updated'])
        self.assertEqual((self.root / 'docs/agentharbor/new-module.md').read_text(), 'New module')
        self.assertEqual(self.bundle().stat().st_mode & 0o077, 0)

    def test_config_only_missing_defaults_filled_custom_values_preserved(self):
        config = self.root / '.agentharbor/config.json'
        value = json.loads(config.read_text()); value['resources']['min_available_mib'] = 1777
        value['custom'] = {'private': 'KEEP'}; del value['budgets']['doc']
        config.write_text(json.dumps(value))
        before = config.read_bytes()
        plan = self.call(); self.assertEqual(plan['plan']['config']['action'], 'fill-defaults')
        result = self.call('apply', plan['review'])
        self.assertTrue(result['configuration_changed'])
        after = json.loads(config.read_text())
        self.assertEqual(after['resources']['min_available_mib'], 1777)
        self.assertEqual(after['custom'], value['custom'])
        self.assertEqual(after['budgets']['doc'], self.defaults['budgets']['doc'])
        self.assertEqual((self.bundle() / 'config-before.json').read_bytes(), before)
        self.assertNotIn('KEEP', json.dumps(plan))

    def test_stale_project_or_source_preview_refused(self):
        self.change(); plan = self.call()
        (self.root / 'AGENTS.md').write_text('Owner changes after preview')
        before = self.snapshot()
        with self.assertRaises(ValueError): self.call('apply', plan['review'])
        self.assertEqual(before, self.snapshot())
        plan = self.call(); self.change()
        before = self.snapshot()
        with self.assertRaises(ValueError): self.call('apply', plan['review'])
        self.assertEqual(before, self.snapshot())

    def test_pending_init_refuses_upgrade(self):
        (self.root / '.agentharbor/init-complete.json').unlink()
        before = self.snapshot()
        with self.assertRaises(ValueError): self.call()
        self.assertEqual(before, self.snapshot())

    def test_symlink_target_refuses_upgrade_and_preserves_external_file(self):
        target = self.root / 'AGENTS.md'; target.unlink()
        outside = Path(self.temp.name) / 'outside'; outside.write_text('private')
        target.symlink_to(outside)
        with self.assertRaises(ValueError): self.call()
        self.assertEqual(outside.read_text(), 'private')

    def test_parallel_operation_lock_is_respected(self):
        import fcntl, os
        descriptor = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(OSError): self.call()
        finally: os.close(descriptor)

    def test_interrupted_apply_recovers_forward_from_verified_bundle(self):
        self.change('AGENTS.md'); self.change('docs/agentharbor/project-map.md')
        plan = self.call()
        original = upgrade.replace_checked; count = [0]
        def fail(root, relative, expected, raw, confined):
            if not relative.startswith('.agentharbor/'):
                count[0] += 1
                if count[0] == 2: raise OSError('Injected interruption')
            return original(root, relative, expected, raw, confined)
        with patch.object(upgrade, 'replace_checked', fail), self.assertRaises(OSError):
            self.call('apply', plan['review'])
        with self.assertRaises(ValueError): self.call()
        preview = self.recover('preview-recover')
        before = (self.root / '.agentharbor/state.sqlite3').read_bytes()
        self.assertTrue(self.recover('recover', preview['review'])['recovered'])
        self.assertEqual((self.root / '.agentharbor/state.sqlite3').read_bytes(), before)
        self.assertEqual((self.root / 'AGENTS.md').read_bytes(), (self.source / 'templates/AGENTS.md').read_bytes())
        self.call()

    def test_interrupted_after_baseline_switch_recovers_completion_only(self):
        self.change(); plan = self.call(); original = upgrade.init_recovery.write_new
        def fail(path, raw, private=False):
            if path.name == 'complete.json': raise OSError('Injected interruption')
            return original(path, raw, private)
        with patch.object(upgrade.init_recovery, 'write_new', fail), self.assertRaises(OSError):
            self.call('apply', plan['review'])
        before = self.snapshot(); preview = self.recover('preview-recover')
        self.recover('recover', preview['review'])
        after = self.snapshot()
        for path, raw in before.items(): self.assertEqual(after[path], raw)

    def test_recovery_refuses_modified_original_and_project_edits(self):
        self.change(); plan = self.call()
        with patch.object(upgrade, 'install_plan', side_effect=OSError('Injected interruption')), self.assertRaises(OSError):
            self.call('apply', plan['review'])
        original = self.bundle() / 'originals/AGENTS.md'; preserved = original.read_bytes(); original.write_text('changed')
        with self.assertRaises(ValueError): self.recover('preview-recover')
        original.write_bytes(preserved)
        (self.root / 'AGENTS.md').write_text('Unique edit')
        with self.assertRaises(ValueError): self.recover('preview-recover')
        self.assertEqual((self.root / 'AGENTS.md').read_text(), 'Unique edit')

    def test_recovery_token_owner_and_current_state_bound(self):
        self.change(); plan = self.call()
        with patch.object(upgrade, 'install_plan', side_effect=OSError('Injected interruption')), self.assertRaises(OSError):
            self.call('apply', plan['review'])
        preview = self.recover('preview-recover')
        (self.root / 'AGENTS.md').write_bytes((self.source / 'templates/AGENTS.md').read_bytes())
        with self.assertRaises(ValueError): self.recover('recover', preview['review'])
        wrong = SimpleNamespace(action='preview-recover', id=self.bundle().name, owner='foreign', reason='review')
        with self.assertRaises(ValueError): upgrade.execute(self.root, wrong, self.source, ah.confined, self.defaults)

    def test_unknown_or_corrupt_core_state_refused(self):
        (self.root / '.agentharbor/state.sqlite3').write_bytes(b'private unknown state')
        before = self.snapshot()
        with self.assertRaises((ValueError, sqlite3.Error)): self.call()
        self.assertEqual(before, self.snapshot())

    def test_retained_original_readback_failure_prevents_source_switch(self):
        self.change(); plan = self.call(); original = upgrade.init_recovery.write_new
        def corrupt(path, raw, private=False):
            result = original(path, raw, private)
            if 'originals' in path.parts and path.name == 'AGENTS.md':
                path.write_bytes(b'Corrupt retained copy')
            return result
        before = (self.root / 'AGENTS.md').read_bytes()
        with patch.object(upgrade.init_recovery, 'write_new', corrupt), self.assertRaises(ValueError):
            self.call('apply', plan['review'])
        self.assertEqual((self.root / 'AGENTS.md').read_bytes(), before)

    def test_cli_upgrade_and_repeat_preview_work(self):
        common = ['--project', str(self.root), 'upgrade']
        fields = ['--owner', 'owner', '--reason', 'Reviewed templates']
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            self.assertEqual(ah.main([*common, 'preview', *fields]), 0)
        plan = json.loads(stream.getvalue())
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            self.assertEqual(ah.main([*common, 'apply', *fields, '--review', plan['review']]), 0)
        self.assertTrue(json.loads(stream.getvalue())['already_current'])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ah.main([*common, 'preview', *fields]), 0)

    def test_already_current_does_not_create_upgrade_artifacts(self):
        plan = self.call(); before = self.snapshot()
        result = self.call('apply', plan['review'])
        self.assertTrue(result['already_current'])
        self.assertEqual(before, self.snapshot())

    def test_candidate_only_apply_is_idempotent(self):
        self.change(); (self.root / 'AGENTS.md').write_text('Owner contract')
        plan = self.call(); self.call('apply', plan['review'])
        before = self.snapshot()
        result = self.call('apply', self.call()['review'])
        self.assertTrue(result['already_complete'])
        self.assertEqual(before, self.snapshot())
