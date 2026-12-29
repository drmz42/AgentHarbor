"""Portable, synthetic tests for cache eligibility. No jobs or services launched."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import jobs


class FingerprintTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.entry = {'id': 'unit', 'cache_key': 'suite', 'argv': [sys.executable, '-V'], 'timeout_seconds': 30}
        self.git('init', '-qb', 'main')
        self.source = self.root / 'source'
        self.source.write_bytes(b'original')
        (self.root / '.gitignore').write_bytes(b'output/\n')
        self.git('add', '--', 'source', '.gitignore')
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 '-c', 'commit.gpgSign=false', 'commit', '-qm', 'Fixture')

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.root), *args], stderr=subprocess.PIPE, timeout=10)

    def key(self, root=None, **fields):
        return jobs.fingerprint(root or self.root, self.entry | fields, time.monotonic() + 10)

    def test_explicit_key_stable_on_clean_tree_and_sensitive_to_inputs(self):
        original = self.key()
        self.assertRegex(original, r'^[a-f0-9]{64}$')
        self.assertEqual(self.key(), original)
        for fields in [{'cache_key': 'other'}, {'timeout_seconds': 1}, {'argv': [sys.executable, '-h']}]:
            self.assertNotEqual(self.key(**fields), original)
        with patch.object(os, 'environ', dict(os.environ, AH_FIXTURE_MODE='changed')):
            self.assertNotEqual(self.key(), original)
        with patch.object(jobs, 'git_probe', side_effect=AssertionError('No implicit cache')):
            self.assertIsNone(self.key(cache_key=None))

    def test_nested_project_does_not_hide_parent_changes(self):
        nested = self.root / 'nested'
        nested.mkdir()
        self.source.write_bytes(b'new parent input')
        self.assertIsNone(self.key(nested))
        self.assertIsNone(self.key())

    def test_index_flags_cannot_hide_edited_source(self):
        for flag in ('assume-unchanged', 'skip-worktree'):
            with self.subTest(flag=flag):
                self.git('update-index', '--' + flag, 'source')
                self.source.write_bytes(b'hidden edit')
                self.assertFalse(self.git('status', '--porcelain=v1'))
                self.assertIsNone(self.key())
                self.source.write_bytes(b'original')
                self.git('update-index', '--no-' + flag, 'source')

    def test_ignored_output_blocks_reuse_but_untracked_runtime_state_is_excluded(self):
        private = self.root / '.agentharbor'
        private.mkdir()
        (private / 'fixture').write_bytes(b'private')
        self.assertIsNotNone(self.key())
        output = self.root / 'output'
        output.mkdir()
        (output / 'input').write_bytes(b'ignored')
        self.assertIsNone(self.key())

    def test_growing_index_override_or_elapsed_deadline_cannot_prove_clean_inputs(self):
        with patch.object(jobs, 'MAX_INDEX_BYTES', 8):
            self.assertIsNone(self.key())
        with patch.object(os, 'environ', dict(os.environ, GIT_WORK_TREE=str(self.root))):
            self.assertIsNone(self.key())
        with patch.object(subprocess, 'Popen', side_effect=AssertionError('No probe after deadline')):
            self.assertIsNone(jobs.fingerprint(self.root, self.entry, time.monotonic() - 1))


class ReportTests(unittest.TestCase):
    def test_incomplete_ambiguous_failed_expired_or_invalid_prior_results_are_not_reused(self):
        good = {'id': 'unit', 'fingerprint': 'a' * 64, 'checked': 5000, 'status': 'passed', 'exit_code': 0}
        report = {'complete': True, 'started': 4990, 'jobs': [good]}
        self.assertEqual(jobs.reusable_checks(report, 5001), {'unit': good})
        reused = report | {'started': 6000, 'jobs': [good | {'status': 'reused'}]}
        self.assertEqual(jobs.reusable_checks(reused, 6000)['unit']['checked'], 5000)
        self.assertFalse(jobs.reusable_checks(reused, 8601))
        for invalid in [[], None, report | {'complete': False}, report | {'complete': 1},
                        report | {'jobs': [good, good]}, report | {'jobs': [good, None]},
                        report | {'jobs': [good, good | {'id': 'second', 'status': 'failed'}]}]:
            self.assertFalse(jobs.reusable_checks(invalid, 5001))
        for fields in [{'exit_code': False}, {'exit_code': 1}, {'checked': 5100},
                       {'checked': '5000'}, {'fingerprint': False}, {'fingerprint': 'invalid'}]:
            self.assertFalse(jobs.reusable_checks(report | {'jobs': [good | fields]}, 5001))

    def test_both_guide_examples_discover_the_tests_directory(self):
        for guide in ('portable-workflow.md', 'portable-workflow.ru.md'):
            text = (Path(jobs.__file__).parent / 'docs' / guide).read_text(encoding='utf-8')
            plan = json.loads(re.search(r'^\{"jobs":.+$', text, re.M).group())
            self.assertEqual(plan['jobs'][0]['argv'],
                             ['python3', '-B', '-m', 'unittest', 'discover', '-s', 'tests', '-q'])
