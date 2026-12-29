"""Real command line walkthrough on an isolated disposable repository."""
from contextlib import closing
import copy
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import uuid

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))
import acceptance
import project_backup

PLAN = json.loads((SOURCE / 'examples/acceptance.json').read_bytes())


def proof(task, head, marker):
    return {
        'task': task, 'head': head, 'environment': 'local fixture',
        'negative': 'Direct closure refused while doing',
        'results': {
            'stored': {'level': 'effect-confirmed', 'passed': True, 'observed': 'Found in coordinator object store',
                       'marker': marker, 'readback': 'git show receipt.txt returned ' + marker},
            'isolated': {'level': 'behavior-checked', 'passed': True, 'observed': 'Original bytes preserved'},
            'guard': {'level': 'behavior-checked', 'passed': True, 'observed': 'Exit 1, task still doing'}
        }
    }


class ContractTests(unittest.TestCase):
    def test_strict_shape_and_risk(self):
        for item in ([], None, {}, PLAN | {'risk': 'other'}, PLAN | {'boundary': ' '},
                     PLAN | {'criteria': PLAN['criteria'] * 2}, PLAN | {'criteria': PLAN['criteria'][:2]},
                     PLAN | {'criteria': [c | {'minimum': 'changed'} for c in PLAN['criteria']]}):
            with self.assertRaises(ValueError):
                acceptance.validate(item)

    def test_unearned_evidence_cannot_be_recorded(self):
        sample = proof('task', 'head', 'flag')
        for key, value in [('head', 'other'), ('task', 'other'), ('environment', 'other'),
                           ('negative', ''), ('results', {})]:
            with self.assertRaises(ValueError):
                acceptance.verify(PLAN, sample | {key: value}, 'task', 'head', 'behavior-checked', 'local fixture')
        for changes in [{'passed': 1}, {'passed': False}, {'observed': ' '}, {'level': 'changed'},
                        {'readback': 'unrelated'}, {'marker': ''}]:
            invalid = copy.deepcopy(sample)
            invalid['results']['stored'].update(changes)
            with self.assertRaises(ValueError):
                acceptance.verify(PLAN, invalid, 'task', 'head', 'behavior-checked', 'local fixture')
        with self.assertRaises(ValueError):
            acceptance.verify(PLAN, sample, 'task', 'head', 'effect-confirmed', 'local fixture')
        with self.assertRaises(ValueError):
            acceptance.verify(PLAN | {'risk': 'restricted'}, sample, 'task', 'head', 'behavior-checked', 'local fixture')

    def test_draft_has_no_earned_results(self):
        for risk in ['low', 'medium', 'high', 'restricted']:
            plan = PLAN | {'risk': risk}
            draft = acceptance.draft(plan, 'task', 'head', 'local')
            self.assertEqual('negative' in draft, risk != 'low')
            self.assertEqual('authorization' in draft, risk == 'restricted')
            self.assertEqual(draft['results']['stored']['marker'], '')
            self.assertNotIn('marker', draft['results']['guard'])
            for row in draft['results'].values():
                self.assertIs(row['passed'], False)
                self.assertEqual(row['observed'], '')
            with self.assertRaises(ValueError):
                acceptance.verify(plan, draft, 'task', 'head', 'behavior-checked', 'local')

    def test_duplicate_and_excess_input(self):
        with tempfile.TemporaryDirectory() as base:
            path = Path(base) / 'invalid.json'
            for data in [b'{"a":0,"a":1}', b' ' * 16384 + b'{}', b'\xff', b'[' * 1200]:
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    acceptance.read(path)


class Journey(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / 'test project'
        self.root.mkdir()
        self.env = dict(os.environ, XDG_STATE_HOME=temp.name, PYTHONUTF8='1',
                        GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
        self.git(self.root, 'init', '-q', '-b', 'main')
        self.git(self.root, 'config', 'user.name', 'Fixture')
        self.git(self.root, 'config', 'user.email', 'test@example.invalid')
        (self.root / 'receipt.txt').write_bytes(b'original')
        self.commit(self.root)
        self.cli('init')
        self.state = self.root / '.agentharbor'
        (self.state / 'plan.json').write_text(json.dumps(PLAN))

    def git(self, path, *args):
        return subprocess.check_output(['git', '-C', str(path), *args], env=self.env,
                                       stderr=subprocess.PIPE, text=True, timeout=20).strip()

    def commit(self, path):
        self.git(path, 'add', 'receipt.txt')
        self.git(path, 'commit', '-qm', 'Save receipt')
        return self.git(path, 'rev-parse', 'HEAD')

    def cli(self, *args, code=0):
        proc = subprocess.run([sys.executable, '-B', str(SOURCE / 'agentharbor.py'), '--project',
                               str(self.root), *args], capture_output=True, timeout=30, env=self.env)
        self.assertEqual(proc.returncode, code, (args, proc.stdout, proc.stderr))
        return json.loads(proc.stdout)

    def test_contract_rejection_is_atomic(self):
        for path in ['../outside', '.agentharbor/config.json']:
            self.cli('tasks', 'add', '--title', 'Reject me', '--acceptance', path, code=1)
        self.assertEqual(self.cli('tasks', 'list'), [])
        self.assertEqual(self.cli('tasks', 'history'), [])

    def test_draft_preflight_and_changed_head(self):
        task = self.cli('tasks', 'add', '--title', 'Draft', '--acceptance', '.agentharbor/plan.json')['id']
        target = Path(self.cli('workflow', 'take', task, '--owner', 'a')['workspace'])
        args = (task, '--owner', 'a', '--environment', 'local fixture')
        draft = ('workflow', 'draft', *args)
        check = ('workflow', 'check-proof', *args, '--proof', '.agentharbor/proof.json')
        self.cli('workflow', 'draft', task, '--owner', 'b', '--environment', 'test', code=1)
        (target / 'receipt.txt').write_bytes(b'fixture')
        self.cli(*draft, code=1)
        head = self.commit(target)
        before = self.cli('workflow', 'status', task)
        doc = self.cli(*draft)
        self.assertEqual(doc, acceptance.draft(PLAN, task, head, 'local fixture'))
        file = self.state / 'proof.json'
        file.write_text(json.dumps(doc))
        self.cli(*check, code=1)
        file.write_text(json.dumps(proof(task, head, 'fixture')))
        brief = self.cli(*check)
        self.assertFalse(brief['submitted'])
        self.assertEqual(brief['level'], 'behavior-checked')
        self.assertNotIn('results', brief)
        self.assertEqual(self.cli('workflow', 'status', task), before)
        self.assertFalse(self.git(self.root, 'for-each-ref', 'refs/heads/agentharbor'))
        (target / 'receipt.txt').write_bytes(b'new')
        self.commit(target)
        self.cli(*check, code=1)
        self.assertNotEqual(self.cli(*draft)['head'], head)

    def test_submit_return_correct_transfer_accept(self):
        task = self.cli('tasks', 'add', '--title', 'Verify receipt', '--acceptance', '.agentharbor/plan.json')['id']
        (self.state / 'plan.json').write_text('{}')
        self.assertEqual(self.cli('tasks', 'show', task)['acceptance'], PLAN)
        self.assertEqual(self.cli('tasks', 'brief', task)['next'], 'workflow-take')
        self.cli('tasks', 'claim', task, '--owner', 'a')
        self.cli('tasks', 'done', task, '--owner', 'a', code=1)
        self.assertEqual(self.cli('tasks', 'show', task)['status'], 'doing')
        unrelated = self.root.parent / 'manual-copy'
        self.cli('workspace', 'create', '--task', task, '--path', str(unrelated), '--owner', 'a',
                 '--purpose', 'Manual link must not strand the task', code=1)
        self.assertFalse(unrelated.exists())
        target = Path(self.cli('workflow', 'take', task, '--owner', 'a')['workspace'])
        self.assertNotEqual(target, self.root)
        marker = 'TEST-' + uuid.uuid4().hex
        (target / 'receipt.txt').write_text(marker)
        head = self.commit(target)
        args = ('--level', 'behavior-checked', '--checks', 'git show and state checks',
                '--environment', 'local fixture', '--summary', 'Marker read back')
        submit = ('workflow', 'submit', task, '--owner', 'a', *args)
        self.cli(*submit, code=1)
        self.assertEqual(self.cli('workflow', 'status', task)['review_packets'], [])
        file = self.state / 'proof.json'
        ref = 'refs/heads/agentharbor/' + task
        def observe(sha, expected):
            value = self.git(self.root, 'show', sha + ':receipt.txt')
            self.assertEqual(value, expected)
            self.assertEqual((self.root / 'receipt.txt').read_bytes(), b'original')
            file.write_text(json.dumps(proof(task, sha, value)))
        observe(head, marker)
        evidence = ('--proof', '.agentharbor/proof.json')
        self.git(target, 'update-index', '--assume-unchanged', 'receipt.txt')
        self.cli(*submit, *evidence, code=1)
        self.git(target, 'update-index', '--no-assume-unchanged', 'receipt.txt')
        first = self.cli(*submit, *evidence)
        summary = self.cli('tasks', 'brief', task)
        self.assertEqual(summary['next'], 'review-packet')
        self.assertEqual(summary['packet']['seq'], first['seq'])
        self.assertNotIn(marker, json.dumps(summary))
        self.cli('workflow', 'return', task, '--packet', str(first['seq']), '--reviewer', 'reviewer',
                 '--feedback', 'Use the revised test marker')
        self.cli('workflow', 'transfer', task, '--owner', 'a', '--to', 'b', '--summary', 'Update the marker')
        self.assertEqual(self.cli('tasks', 'brief', task)['next'], 'workflow-resume')
        self.cli('workflow', 'resume', task, '--owner', 'b')
        marker += '-revised'
        (target / 'receipt.txt').write_text(marker)
        new_head = self.commit(target)
        retry = ('workflow', 'submit', task, '--owner', 'b', *args, *evidence)
        self.cli(*retry, code=1)
        self.assertEqual(self.git(self.root, 'rev-parse', ref), head)
        observe(new_head, marker)
        second = self.cli(*retry)
        self.assertEqual(second['proof']['head'], new_head)
        accept = ('workflow', 'accept', task, '--feedback', 'Read back revised receipt')
        self.cli(*accept, '--reviewer', 'reviewer', '--packet', str(first['seq']), code=1)
        self.cli(*accept, '--reviewer', 'B', '--packet', str(second['seq']), code=1)
        self.cli(*accept, '--reviewer', 'A', '--packet', str(second['seq']), code=1)
        self.assertEqual(self.cli('tasks', 'brief', task)['next'], 'review-packet')
        self.git(target, 'update-index', '--skip-worktree', 'receipt.txt')
        (target / 'receipt.txt').write_text('hidden edit')
        self.assertFalse(self.git(target, 'status', '--porcelain'))
        self.cli(*accept, '--reviewer', 'reviewer', '--packet', str(second['seq']), code=1)
        self.assertEqual((target / 'receipt.txt').read_text(), 'hidden edit')
        (target / 'receipt.txt').write_text(marker)
        self.git(target, 'update-index', '--no-skip-worktree', 'receipt.txt')
        file.write_text('{}')
        self.cli(*accept, '--reviewer', 'reviewer', '--packet', str(second['seq']))
        self.assertEqual(self.git(self.root, 'show', ref + ':receipt.txt'), marker)
        dbfile = self.state / 'state.sqlite3'
        self.assertEqual(project_backup.inspect_database(dbfile)['acceptance_contracts'], 1)
        with closing(sqlite3.connect(dbfile.as_uri() + '?mode=ro', uri=True)) as db:
            self.assertEqual(db.execute('SELECT status,owner FROM tasks').fetchall(), [('done', 'b')])
            self.assertEqual(db.execute('SELECT decision FROM review_packets ORDER BY seq').fetchall(),
                             [('returned',), ('accepted',)])
            saved = json.loads(db.execute("SELECT proof FROM review_packets WHERE decision='accepted'").fetchone()[0])
            self.assertEqual(saved['results']['stored']['marker'], marker)


if __name__ == '__main__':
    unittest.main(verbosity=2)
