import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import jobs


class JobTests(unittest.TestCase):
    def test_preview_execution_reuse_and_invalidation(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / 'repo'
            root.mkdir()
            def git(repo, *args):
                return subprocess.check_output(['git', '-C', str(repo), *args], text=True).strip()
            git(root, 'init', '-qb', 'main')
            git(root, '-c', 'user.name=Fixture', '-c', 'user.email=test@example.invalid',
                'commit', '--allow-empty', '-qm', 'fixture')
            proof = base / 'proof.txt'
            command = ['check', [sys.executable, '-c',
                                  f'open({str(proof)!r}, "a").write("ABTEST-JOBS\\n")']]
            plan = base / 'plan.json'
            plan.write_text(json.dumps({'jobs': [{'id': command[0], 'argv': command[1],
                                                 'timeout_seconds': 5, 'cache_key': 'fixture'}]}))
            options = {'plan': plan, 'budget_seconds': 10}
            with patch.dict(os.environ, {'XDG_STATE_HOME': str(base / 'state')}):
                self.assertEqual(jobs.execute(root, SimpleNamespace(action='preview', **options))['concurrency'], 1)
                self.assertFalse(proof.exists())
                self.assertEqual(jobs.execute(root, SimpleNamespace(action='run', **options))['jobs'][0]['status'],
                                 'passed')
                self.assertEqual(jobs.execute(root, SimpleNamespace(action='run', **options))['jobs'][0]['status'],
                                 'reused')
                (root / 'new-input').write_text('Changed inputs')
                self.assertEqual(jobs.execute(root, SimpleNamespace(action='run', **options))['jobs'][0]['status'],
                                 'passed')
            self.assertEqual(proof.read_text().splitlines(), ['ABTEST-JOBS', 'ABTEST-JOBS'])

    def test_timeout_kills_the_fixture_job_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            entry = {'argv': [sys.executable, '-c', 'import time; time.sleep(30)']}
            self.assertEqual(jobs.run_job(Path(tmp), entry, 0.1), ('timed-out', None))

    def test_slow_cache_probe_cannot_dispatch_after_deadline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = root / 'plan.json'
            plan.write_text(json.dumps({'jobs': [{'id': 'probe', 'argv': [sys.executable],
                                                  'timeout_seconds': 1, 'cache_key': 'fixture'}]}))
            args = SimpleNamespace(action='run', plan=plan, budget_seconds=1)
            with (patch.dict(os.environ, {'XDG_STATE_HOME': str(root / 'state')}),
                  patch('jobs.time.monotonic', side_effect=[0, 0, 2]),
                  patch('jobs.fingerprint', return_value=None),
                  patch('jobs.run_job') as run):
                self.assertEqual(jobs.execute(root, args)['jobs'][0]['status'], 'budget-exhausted')
            run.assert_not_called()
