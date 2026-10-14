from datetime import date
import concurrent.futures
import contextlib
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah


class HarborTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'project'
        self.root.mkdir()
        self.assertEqual(self.call('init')[0], 0)

    def call(self, *args):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            status = ah.main(['--project', str(self.root), *args])
        return status, json.loads(stream.getvalue())

    def process(self, *args):
        command = [sys.executable, str(ah.SOURCE / 'agentharbor.py'), '--project', str(self.root), *args]
        result = subprocess.run(command, text=True, capture_output=True, timeout=20)
        return result.returncode, json.loads(result.stdout)

    def test_init_refuses_existing_files_without_overwrite(self):
        before = (self.root / 'AGENTS.md').read_bytes()
        self.assertEqual(self.call('init')[0], 1)
        self.assertEqual((self.root / 'AGENTS.md').read_bytes(), before)

    def test_existing_agent_contract_is_preserved(self):
        existing = Path(self.temp.name) / 'existing'
        existing.mkdir()
        (existing / 'AGENTS.md').write_text('Owner contract\n')
        with self.assertRaises(ValueError):
            ah.initialize(existing)
        self.assertFalse((existing / '.agentharbor').exists())
        self.assertEqual((existing / 'AGENTS.md').read_text(), 'Owner contract\n')

    def test_task_lifecycle_and_event_history(self):
        _, task = self.call('tasks', 'add', '--title', 'Verify behavior')
        task_id = task['id']
        self.assertEqual(self.call('tasks', 'done', task_id, '--owner', 'a')[0], 1)
        self.assertEqual(self.call('tasks', 'claim', task_id, '--owner', 'a')[0], 0)
        self.assertEqual(self.call('tasks', 'done', task_id, '--owner', 'b')[0], 1)
        self.assertEqual(self.call('tasks', 'done', task_id, '--owner', 'a')[0], 0)
        self.assertEqual(self.call('tasks', 'claim', task_id, '--owner', 'a')[0], 1)
        self.assertEqual(self.call('tasks', 'list')[1], [])
        self.assertEqual(len(self.call('tasks', 'history')[1]), 3)

    def test_concurrent_writes_do_not_lose_tasks(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda n: self.process('tasks', 'add', '--title', f'Task {n}'), range(12)))
        self.assertTrue(all(status == 0 for status, _ in results))
        ids = {record['id'] for _, record in results}
        self.assertEqual(len(ids), 12)
        self.assertEqual(len(self.call('tasks', 'list')[1]), 12)
        self.assertEqual(len(self.call('tasks', 'history')[1]), 12)

    def test_only_one_concurrent_claim_succeeds(self):
        _, task = self.call('tasks', 'add', '--title', 'Shared task')
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda owner: self.process('tasks', 'claim', task['id'], '--owner', owner), ['a', 'b']))
        self.assertEqual(sorted(status for status, _ in results), [0, 1])
        self.assertEqual(len(self.call('tasks', 'history')[1]), 2)

    def test_retention_requires_release_condition_and_recipe(self):
        base = ['artifacts', 'register', '--path', 'evidence', '--reason', 'Unfinished review', '--owner', 'a']
        self.assertEqual(self.call(*base, '--policy', 'retain')[0], 1)
        self.assertEqual(self.call(*base, '--policy', 'reproducible')[0], 1)
        self.assertEqual(self.call(*base, '--policy', 'retain', '--release-when', 'Review accepted', '--dependency', 'Fixture review', '--review-on', date.today().isoformat())[0], 0)
        (self.root / 'evidence').write_text('unique evidence')
        result = self.call('cleanup', 'preview')[1]
        self.assertFalse(result['deletion_supported'])
        self.assertEqual((self.root / 'evidence').read_text(), 'unique evidence')

    def test_path_escape_and_symlink_refused(self):
        for relative in ('../outside', '/etc/passwd'):
            with self.assertRaises(ValueError):
                ah.confined(self.root, relative)
        (self.root / 'link').symlink_to(Path(self.temp.name))
        with self.assertRaises(ValueError):
            ah.confined(self.root, 'link/output')

    def test_unknown_schema_refused(self):
        with contextlib.closing(sqlite3.connect(self.root / '.agentharbor/state.sqlite3')) as db, db:
            db.execute('PRAGMA user_version=99')
        self.assertEqual(self.call('tasks', 'list')[0], 1)

    def test_documentation_budgets_and_links(self):
        status, result = self.call('docs', 'check')
        self.assertEqual(status, 0)
        self.assertTrue(any(row['path'] == 'AGENTS.md' for row in result['files']))
        self.assertEqual(result['tokens'], 'not measured')
        (self.root / 'AGENTS.md').write_text('x' * 8001 + '\n[missing](missing.md)\n')
        status, result = self.call('docs', 'check')
        self.assertEqual(status, 1)
        issues = next(row['issues'] for row in result['files'] if row['path'] == 'AGENTS.md')
        self.assertIn('character-budget-exceeded', issues)
        self.assertIn('invalid-local-link:missing.md', issues)

    def test_missing_skill_is_not_silently_ignored(self):
        (self.root / '.agents/skills/agentharbor-docs/SKILL.md').unlink()
        status, result = self.call('docs', 'check')
        self.assertEqual(status, 1)
        self.assertTrue(any('missing-file' in row['issues'] for row in result['files']))

    def test_inventory_is_bounded_and_does_not_return_descriptions(self):
        lines = '\n'.join(f'unit-{i}.service loaded active running PRIVATE_DESCRIPTION' for i in range(205))
        with patch.object(ah.shutil, 'which', return_value='/usr/bin/systemctl'), \
             patch.object(ah.subprocess, 'check_output', return_value=lines):
            result = ah.inventory()
        self.assertEqual(len(result['services']), 200)
        self.assertTrue(result['services_truncated'])
        self.assertNotIn('PRIVATE_DESCRIPTION', json.dumps(result))

    def test_unavailable_resources_never_recommend_new_job(self):
        with patch.object(ah, 'inventory', return_value={'unknown': ['metrics unavailable']}):
            result = self.call('resources')[1]
        self.assertFalse(result['new_job_recommended'])
        self.assertFalse(result['enforcement'])

    def test_worktree_source_and_lock(self):
        def run(*args):
            return subprocess.check_output(['git', '-C', str(self.root), *args], text=True, stderr=subprocess.PIPE).strip()
        run('init', '-q')
        run('config', 'user.email', 'fixture@example.invalid')
        run('config', 'user.name', 'Fixture')
        (self.root / 'source.txt').write_text('accepted source\n')
        run('add', 'source.txt')
        run('commit', '-qm', 'Fixture source')
        base = run('rev-parse', 'HEAD')
        destination = Path(self.temp.name) / 'workspace'
        status, result = self.call('workspace', 'create', '--purpose', 'Verify isolated workspace creation and preservation fixtures', '--path', str(destination), '--owner', 'a')
        self.assertEqual(status, 0, result)
        self.assertEqual(result['base'], base)
        self.assertEqual((destination / 'source.txt').read_text(), 'accepted source\n')
        self.assertIn('locked agentharbor-active', run('worktree', 'list', '--porcelain'))
        self.assertEqual(self.call('workspace', 'create', '--purpose', 'Verify isolated workspace creation and preservation fixtures', '--path', str(destination), '--owner', 'b')[0], 1)
        self.assertEqual(self.call('workspace', 'list')[1][0]['status'], 'active')


if __name__ == '__main__':
    unittest.main()
