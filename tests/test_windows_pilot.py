"""Real Windows pilot smoke tests. They never install the runtime or connect clients."""
from contextlib import closing, redirect_stdout
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah


@unittest.skipUnless(os.name == 'nt', 'Requires Windows byte locking and Git for Windows')
class WindowsPilotTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / 'Учебный проект'
        self.root.mkdir()
        self.state = self.root / '.agentharbor'

    def cli(self, *args, expected=0, project=True):
        stream = io.StringIO()
        with redirect_stdout(stream):
            status = ah.main([*(['--project', str(self.root)] if project else []), *args])
        self.assertEqual(status, expected, stream.getvalue())
        return json.loads(stream.getvalue())

    def test_unicode_documents_and_task_review(self):
        self.cli('init')
        self.assertTrue(self.cli('docs', 'check')['ok'])
        task = self.cli('tasks', 'add', '--title', 'Проверить результат', '--success', 'Маркер виден')
        self.cli('tasks', 'claim', task['id'], '--owner', 'исполнитель')
        self.cli('cycle', 'review', task['id'], '--owner', 'исполнитель', '--summary', 'Готово',
                 '--checks', 'Прочитан маркер', '--evidence-level', 'behavior-checked',
                 '--evidence-environment', 'Windows')
        self.cli('tasks', 'done', task['id'], '--owner', 'исполнитель')
        shown = self.cli('tasks', 'show', task['id'])
        self.assertEqual(shown['status'], 'done')
        self.assertEqual(shown['reviews'][0]['checks'], 'Прочитан маркер')

    def test_requires_explicit_project_and_refuses_host_operations(self):
        self.cli('tasks', 'list', project=False, expected=1)
        for args in [('setup',), ('workflow', 'take', 'AH-0123456789AB', '--owner', 'a', '--agent', 'codex'),
                     ('onboard', 'preview'), ('web', 'init'), ('backup', 'list'), ('inventory', 'scan')]:
            with self.subTest(args=args):
                self.assertIn('Windows pilot', self.cli(*args, expected=1)['error'])
        self.assertFalse(self.state.exists())

    def test_interrupted_init_is_not_usable_or_overwritten(self):
        with patch.object(ah.windows_pilot, 'finish_init', side_effect=OSError('fixture interrupt')):
            self.cli('init', expected=1)
        import init_recovery
        original = {p.name: p.read_bytes() for p in self.state.iterdir()}
        self.assertFalse((self.state / 'windows-pilot').exists())
        with self.assertRaisesRegex(ValueError, 'Linux project'):
            init_recovery.state_snapshot(self.root, ah.confined)
        self.cli('tasks', 'add', '--title', 'No mutation', expected=1)
        self.cli('init', expected=1)
        self.assertEqual(original, {p.name: p.read_bytes() for p in self.state.iterdir()})

    def test_owner_files_and_other_database_are_preserved(self):
        instructions = self.root / 'AGENTS.md'
        instructions.write_bytes(b'owner instructions')
        self.cli('init', expected=1)
        self.assertEqual(instructions.read_bytes(), b'owner instructions')
        self.assertFalse(self.state.exists())
        self.state.mkdir()
        db_path = self.state / 'state.sqlite3'
        with closing(sqlite3.connect(db_path)) as db:
            db.execute('PRAGMA user_version=1')
        original = db_path.read_bytes()
        self.cli('tasks', 'list', expected=1)
        (self.state / 'windows-pilot').write_bytes(str(self.root.resolve()).encode())
        (self.state / 'config.json').write_bytes(b'{}')
        self.assertIn('pilot database', self.cli('tasks', 'list', expected=1)['error'])
        self.assertEqual(db_path.read_bytes(), original)

    def test_refuses_hardlinked_config(self):
        self.cli('init')
        target = self.root / 'linked'
        target.hardlink_to(self.state / 'config.json')
        self.assertIn('hard links', self.cli('tasks', 'list', expected=1)['error'])

    def test_unversioned_child_cannot_enroll_parent_repository(self):
        parent = self.root.parent
        subprocess.run(['git', '-C', str(parent), 'init', '-q'], check=True, timeout=20)
        exclude = parent / '.git/info/exclude'
        original = exclude.read_bytes()
        self.assertIn('nested', self.cli('init', expected=1)['error'])
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(exclude.read_bytes(), original)

    def test_git_actions_refused_before_lock_or_claim_without_own_repository(self):
        self.cli('init')
        task = self.cli('tasks', 'add', '--title', 'No parent discovery')['id']
        target = self.root.parent / 'new-worktree'
        with patch.object(subprocess, 'check_output', side_effect=AssertionError('No parent discovery')):
            self.assertIn('standalone', self.cli('workflow', 'take', task, '--owner', 'a', expected=1)['error'])
            self.assertIn('standalone', self.cli('workspace', 'create', '--path', str(target),
                          '--owner', 'a', '--purpose', 'No upstream worktree operation', expected=1)['error'])
            with self.assertRaisesRegex(ValueError, 'local Git'):
                ah.git(self.root, 'rev-parse', 'HEAD')
        self.assertFalse((self.state / 'workflow-locks').exists())
        self.assertFalse(target.exists())
        self.assertEqual(self.cli('tasks', 'show', task)['status'], 'open')

    def test_redirected_git_exclusion_rejected_before_append(self):
        subprocess.run(['git', '-C', str(self.root), 'init', '-q'], check=True, timeout=20)
        exclude = self.root / '.git/info/exclude'
        original = exclude.read_bytes()
        (self.root.parent / 'other').hardlink_to(exclude)
        self.assertIn('hard links', self.cli('init', expected=1)['error'])
        self.assertEqual(exclude.read_bytes(), original)
        self.assertFalse(self.state.exists())

    def test_existing_git_directory_cannot_be_replaced_by_redirect(self):
        self.cli('init')
        task = self.cli('tasks', 'add', '--title', 'No redirects')['id']
        redirect = self.root / '.git'
        redirect.write_text('gitdir: ../elsewhere\n', encoding='utf-8')
        self.assertIn('standalone', self.cli('workflow', 'take', task, '--owner', 'a', expected=1)['error'])
        self.assertFalse((self.state / 'workflow-locks').exists())

    def test_other_process_cannot_enter_held_workflow(self):
        subprocess.run(['git', '-C', str(self.root), 'init', '-q'], check=True, timeout=20)
        self.cli('init')
        task = self.cli('tasks', 'add', '--title', 'Serialize workflow')['id']
        with ah.workflow.task_lock(self.root, task):
            result = subprocess.run([sys.executable, '-B', str(ah.SOURCE / 'agentharbor.py'),
                                     '--project', str(self.root), 'workflow', 'take', task, '--owner', 'b'],
                                    capture_output=True, timeout=20)
            self.assertEqual(result.returncode, 1)
            self.assertIn('active AgentHarbor workflow', json.loads(result.stdout)['error'])
        with ah.workflow.task_lock(self.root, task):
            self.assertEqual(self.cli('tasks', 'show', task)['status'], 'open')
