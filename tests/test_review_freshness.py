"""Task completion must use current evidence and persistent Git references."""
from contextlib import closing
from datetime import date
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import unittest

import test_agentharbor as core


class ReviewFreshnessTests(unittest.TestCase):
    setUp = core.HarborTests.setUp
    call = core.HarborTests.call

    def ok(self, *args):
        code, body = self.call(*args)
        self.assertEqual(code, 0, body)
        return body

    def policy(self, **cycle):
        path = self.root / '.agentharbor/config.json'
        settings = json.loads(path.read_bytes())
        path.write_text(json.dumps(settings | {'cycle': cycle}), encoding='utf-8')

    def claim(self):
        task = self.ok('tasks', 'add', '--title', 'Verify a review on a claimed task')['id']
        self.ok('tasks', 'claim', task, '--owner', 'first')
        return task

    def review(self, task, owner='first', level='flow-checked'):
        self.ok('cycle', 'review', task, '--owner', owner, '--checks', 'Inspect fixture',
                '--summary', 'Observed in test', '--evidence-level', level,
                '--evidence-environment', 'isolated project')

    def refused(self, task, owner='first'):
        before = self.ok('tasks', 'history')
        code, body = self.call('tasks', 'done', task, '--owner', owner)
        self.assertEqual(code, 1, body)
        self.assertEqual(self.ok('tasks', 'history'), before)
        self.assertEqual(self.ok('tasks', 'show', task)['status'], 'doing')

    def test_release_invalidates_reviews_even_if_reclaimed_in_the_same_second(self):
        for owner, policy in [('first', {'require_review': True}),
                              ('second', {'minimum_evidence_level': 'flow-checked'})]:
            with self.subTest(owner=owner):
                self.policy(**policy)
                task = self.claim()
                self.review(task)
                self.ok('tasks', 'release', task, '--owner', 'first', '--reason', 'Return to queue')
                self.ok('tasks', 'claim', task, '--owner', owner)
                # Force a timestamp collision independent of the speed of the CLI.
                with closing(sqlite3.connect(self.root / '.agentharbor/state.sqlite3')) as db, db:
                    db.execute('UPDATE events SET created=100 WHERE id=?', (task,))
                    db.execute('UPDATE task_reviews SET created=100 WHERE id=?', (task,))
                self.refused(task, owner)
                self.review(task, owner)
                self.ok('tasks', 'done', task, '--owner', owner)
                self.assertEqual(len(self.ok('tasks', 'show', task)['reviews']), 2)

    def test_recent_weaker_evidence_supersedes_an_earlier_pass(self):
        self.policy(minimum_evidence_level='flow-checked')
        task = self.claim()
        self.review(task)
        self.review(task, level='changed')
        self.refused(task)
        self.review(task)
        self.ok('tasks', 'done', task, '--owner', 'first')

    def test_invalid_policy_does_not_disable_completion_checks(self):
        for field, value in [('require_review', []), ('require_review', 0),
                             ('minimum_evidence_level', None), ('minimum_evidence_level', 'unknown')]:
            with self.subTest(field=field, value=value):
                self.policy(require_review=False)
                task = self.claim()
                self.policy(**{field: value})
                self.refused(task)
                self.policy(require_review=False)
                self.ok('tasks', 'done', task, '--owner', 'first')

    def test_owner_must_fit_the_review_record(self):
        task = self.ok('tasks', 'add', '--title', 'Bounded owner')['id']
        self.assertEqual(self.call('tasks', 'claim', task, '--owner', 'a' * 201)[0], 1)
        self.assertEqual(self.ok('tasks', 'show', task)['status'], 'open')
        self.ok('tasks', 'claim', task, '--owner', 'a' * 200)
        self.review(task, 'a' * 200)

    def test_legacy_review_and_matching_event_still_allow_completion(self):
        self.policy(require_review=True)
        task = self.claim()
        with closing(sqlite3.connect(self.root / '.agentharbor/state.sqlite3')) as db, db:
            db.execute('''CREATE TABLE task_reviews(
                seq INTEGER PRIMARY KEY, id TEXT NOT NULL, owner TEXT NOT NULL,
                reviewer TEXT NOT NULL, checks TEXT NOT NULL, summary TEXT NOT NULL,
                created INTEGER NOT NULL)''')
            stamp = db.execute('SELECT max(created) FROM events WHERE id=?', (task,)).fetchone()[0]
            db.execute('INSERT INTO task_reviews VALUES(NULL,?,?,?,?,?,?)',
                       (task, 'first', 'self', 'Old checks', 'Old result', stamp))
            db.execute('INSERT INTO events(id,action,owner,created) VALUES(?,?,?,?)',
                       (task, 'review', 'first', stamp))
        self.ok('tasks', 'done', task, '--owner', 'first')
        self.assertEqual(self.ok('tasks', 'show', task)['reviews'][0]['summary'], 'Old result')

    def test_git_revision_expressions_cannot_stand_in_for_a_retaining_branch(self):
        def git(*args):
            return subprocess.check_output(['git', '-C', str(self.root), *args],
                                           stderr=subprocess.PIPE, text=True, timeout=20).strip()

        git('init', '-q', '-b', 'main')
        git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
            'commit', '-q', '--allow-empty', '-m', 'Disposable commit')
        head = git('rev-parse', 'HEAD')
        args = ('--path', str(Path(self.temp.name) / 'retention'), '--owner', 'first')
        self.ok('workspace', 'create', *args, '--purpose', 'Verify persistent retention references')
        ready = ('workspace', 'ready', *args, '--reason', 'Test retention', '--dependency', 'Local branch',
                 '--release-when', 'Source retained', '--review-on', date.today().isoformat(), '--retain-ref')
        branch = 'refs/heads/main'
        expression = branch + '~0'
        self.assertEqual(git('rev-parse', '--verify', expression + '^{commit}'), head)
        self.assertEqual(self.call(*ready, expression)[0], 1)
        self.ok(*ready, branch)
        if os.name == 'posix':
            preview = ('workspace', 'preview-release', *args, '--retain-ref')
            self.assertEqual(self.call(*preview, expression)[0], 1)
            self.ok(*preview, branch)
        self.assertIn('locked agentharbor-active', git('worktree', 'list', '--porcelain'))
