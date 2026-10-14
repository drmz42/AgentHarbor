import contextlib
from datetime import date, timedelta
import io
import json
from pathlib import Path
import sqlite3
import unittest
import agentharbor as ah
import workspace_lifecycle as implementation
import test_workspace_lifecycle as baseline


class CompletionTests(unittest.TestCase):
    setUp = baseline.WorkspaceLifecycleTests.setUp
    git = baseline.WorkspaceLifecycleTests.git
    call = baseline.WorkspaceLifecycleTests.call

    def cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ah.main(['--project', str(self.root), *args])
        return code, json.loads(out.getvalue())

    def linked(self):
        _, task = self.cli('tasks', 'add', '--title', 'Validate retained source and artifact completion')
        self.assertEqual(self.cli('tasks', 'claim', task['id'], '--owner', 'agent')[0], 0)
        self.assertEqual(self.call('annotate', '--path', str(self.path), '--owner', 'agent', '--task', task['id'],
            '--purpose', 'Validate retained source and artifact completion')[0], 0)
        return task['id']

    def retain_args(self):
        return ['--reason', 'Original completion proof needs owner review', '--dependency', 'Owner acceptance',
            '--release-when', 'Owner accepts retained source and evidence',
            '--review-on', (date.today() + timedelta(days=7)).isoformat()]

    def disposition(self, path=None, action='ready', completed=False):
        return self.call(action, '--path', str(path or self.path), '--owner', 'agent', *self.retain_args(),
            '--retain-ref', 'refs/heads/main', *(['--completed'] if completed else []))

    def test_missing_purpose_refuses_before_any_folder_or_record_creation(self):
        path = self.base / 'unknown'
        before = self.cli('workspace', 'list')[1]
        self.assertEqual(self.cli('workspace', 'create', '--path', str(path), '--owner', 'agent')[0], 1)
        self.assertFalse(path.exists())
        self.assertEqual(self.cli('workspace', 'list')[1], before)

    def test_task_link_requires_claimed_owner_and_is_immutable(self):
        task = self.linked()
        _, other = self.cli('tasks', 'add', '--title', 'Another independent maintenance task')
        self.cli('tasks', 'claim', other['id'], '--owner', 'agent')
        self.assertEqual(self.call('annotate', '--path', str(self.path), '--owner', 'agent', '--task', other['id'],
            '--purpose', 'Attempt to replace another linked task identity')[0], 1)
        self.assertEqual(self.call('status', '--path', str(self.path))[1]['contract']['task_id'], task)
        path = self.base / 'wrong-owner'
        self.assertEqual(self.cli('workspace', 'create', '--path', str(path), '--owner', 'other', '--task', task,
            '--purpose', 'Attempt another owner claimed task workspace')[0], 1)
        self.assertFalse(path.exists())

    def test_all_linked_workspaces_must_finish_before_task_done(self):
        task = self.linked()
        other = self.base / 'second'
        self.assertEqual(self.cli('workspace', 'create', '--path', str(other), '--owner', 'agent', '--task', task,
            '--purpose', 'Second independent source validation workspace')[0], 0)
        self.assertEqual(self.disposition()[0], 0)
        self.assertEqual(self.cli('tasks', 'done', task, '--owner', 'agent')[0], 1)
        self.assertEqual(self.disposition(other, 'retain')[0], 0)
        self.assertEqual(self.cli('tasks', 'done', task, '--owner', 'agent')[0], 1)
        self.assertEqual(self.disposition(other, 'retain', True)[0], 0)
        self.assertEqual(self.cli('tasks', 'done', task, '--owner', 'agent')[0], 0)
        self.assertIn('locked agentharbor-active', self.git(self.root, 'worktree', 'list', '--porcelain'))
        self.assertTrue(other.is_dir(), 'completion must not delete or unlock retained source')

    def test_unknown_outputs_and_artifact_hold_cannot_be_bypassed(self):
        task = self.linked()
        exclude = Path(self.git(self.root, 'rev-parse', '--git-path', 'info/exclude'))
        if not exclude.is_absolute():
            exclude = self.root / exclude
        exclude.write_text(exclude.read_text() + '\nproof/\n')
        (self.path / 'proof').mkdir()
        (self.path / 'proof/original').write_text('original synthetic evidence')
        self.assertEqual(self.disposition(action='retain', completed=True)[0], 1)
        self.assertEqual(self.call('register-artifact', '--path', str(self.path), '--owner', 'agent', '--artifact', 'proof',
            '--policy', 'retain', '--kind', 'evidence', *self.retain_args())[0], 0)
        self.assertEqual(self.call('register-artifact', '--path', str(self.path), '--owner', 'agent', '--artifact', 'proof',
            '--policy', 'reproducible', '--reason', 'Attempt to erase original custody', '--recipe', 'do not execute')[0], 1)
        self.assertEqual(self.disposition(action='retain', completed=True)[0], 0)
        self.assertEqual(self.call('finish-check', '--path', str(self.path), '--owner', 'agent')[0], 0)
        self.assertEqual(self.cli('tasks', 'done', task, '--owner', 'agent')[0], 0)
        self.assertEqual((self.path / 'proof/original').read_text(), 'original synthetic evidence')

    def test_dirty_and_unretained_source_refuses_completion(self):
        task = self.linked()
        self.assertEqual(self.disposition(action='retain', completed=True)[0], 0)
        (self.path / 'source.txt').write_text('unfinished source')
        self.assertEqual(self.cli('tasks', 'done', task, '--owner', 'agent')[0], 1)
        self.git(self.path, 'add', 'source.txt')
        self.git(self.path, 'commit', '-qm', 'private candidate')
        self.assertEqual(self.disposition(action='retain', completed=True)[0], 1)
        self.assertEqual(self.cli('tasks', 'show', task)[1]['status'], 'doing')

    def test_resume_preserves_task_purpose_and_artifact_contract(self):
        task = self.linked()
        self.assertEqual(self.disposition(action='retain')[0], 0)
        self.assertEqual(self.call('resume', '--path', str(self.path), '--owner', 'agent', '--reason', 'Resume source acceptance')[0], 0)
        data = self.call('status', '--path', str(self.path))[1]['contract']
        self.assertEqual(data['task_id'], task)
        self.assertEqual(data['dependency'], 'Owner acceptance')
        self.assertEqual(data['purpose'], 'Validate retained source and artifact completion')
        self.assertEqual(self.call('finish-check', '--path', str(self.path), '--owner', 'agent')[0], 1)

    def test_audit_detects_overdue_review_and_preserves_legacy_contract(self):
        self.linked()
        self.assertEqual(self.disposition(action='retain')[0], 0)
        with contextlib.closing(sqlite3.connect(self.root / '.agentharbor/state.sqlite3')) as db:
            value = json.loads(db.execute('SELECT contract FROM workspace_lifecycle WHERE path=?', (str(self.path),)).fetchone()[0])
            value['review_on'] = '2000-01-01'
            db.execute('UPDATE workspace_lifecycle SET contract=? WHERE path=?', (json.dumps(value), str(self.path)))
            db.commit()
        before = (self.root / '.agentharbor/state.sqlite3').read_bytes()
        code, report = self.cli('workspace', 'audit')
        self.assertEqual(code, 0)
        self.assertIn('review-overdue', report['workspaces'][0]['findings'])
        self.assertEqual(before, (self.root / '.agentharbor/state.sqlite3').read_bytes())
        self.assertTrue(self.path.is_dir())

    def test_report_fixed_names_limit_and_previous_complete_preservation(self):
        self.assertEqual(self.cli('workspace', 'audit', '--save')[0], 0)
        path = self.root / '.agentharbor/workspace-review.json'
        first = path.read_bytes()
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(ValueError):
            implementation.save_report(self.root, {'checked_at': 'fixture', 'complete': True, 'padding': 'x' * 1048576})
        self.assertEqual(first, path.read_bytes())
        status = json.loads((self.root / '.agentharbor/workspace-review-status.json').read_text())
        self.assertEqual(status['result'], 'FAIL')
        self.assertEqual(self.cli('workspace', 'audit', '--save')[0], 0)
        self.assertEqual(len(list((self.root / '.agentharbor').glob('workspace-review*.json'))), 2)
        self.assertFalse(list((self.root / '.agentharbor').glob('.workspace-report-*')))

    def test_metadata_only_recipe_never_executes(self):
        marker = self.path / 'never-created'
        self.assertEqual(self.call('register-artifact', '--path', str(self.path), '--owner', 'agent', '--artifact', 'cache',
            '--policy', 'reproducible', '--reason', 'Generated fixture dependencies from retained source',
            '--recipe', 'touch ' + str(marker))[0], 0)
        self.assertFalse(marker.exists())

    def test_project_artifacts_need_dates_and_checkpoint_preserves_new_contract(self):
        _, task = self.cli('tasks', 'add', '--title', 'Retain original project artifact custody')
        self.cli('tasks', 'claim', task['id'], '--owner', 'agent')
        args = ['artifacts', 'register', '--path', 'evidence', '--owner', 'agent', '--policy', 'retain',
            '--reason', 'Original project evidence needs scoped owner review', '--release-when', 'Owner accepts original evidence']
        self.assertEqual(self.cli(*args)[0], 1, 'new retained artifacts require a review date and dependency')
        self.assertEqual(self.cli(*args, '--dependency', 'Original evidence review', '--review-on', date.today().isoformat(), '--task', task['id'])[0], 0)
        receipt = self.cli('artifacts', 'list')[1]['artifacts'][0]['retention']
        self.assertEqual(receipt['task_id'], task['id'])
        self.assertEqual(receipt['review_on'], date.today().isoformat())
        import project_backup
        counts = project_backup.inspect_database(self.root / '.agentharbor/state.sqlite3')
        self.assertEqual(counts['artifact_lifecycle'], 1)
        with contextlib.closing(sqlite3.connect(self.root / '.agentharbor/state.sqlite3')) as db:
            self.assertEqual([r[1] for r in db.execute('PRAGMA table_info(artifacts)')],
                             ['path', 'policy', 'reason', 'owner', 'release_when', 'recipe'])
        import checkpoint_restore
        self.assertIn('artifact_lifecycle', checkpoint_restore.protected_state(self.root / '.agentharbor/state.sqlite3')[1])


if __name__ == '__main__':
    unittest.main()
