import copy
import hashlib
import unittest

import check_systemd_report as checker


class ReportTests(unittest.TestCase):
    def fixture(self):
        report = {'candidate': 'a'*40, 'schema_version': 1, 'passed': True, 'fixture_retained': False,
                  'scope': 'real systemd user manager and guard CLI',
                  'cases': [{'case': name, 'passed': True} for name in sorted(checker.CASES)]}
        for file, key in [('resource_guard.py', 'guard_sha256'), ('agentharbor.py', 'cli_sha256'),
                          ('tests/systemd_acceptance.py', 'runner_sha256')]:
            report[key] = hashlib.sha256((checker.SOURCE / file).read_bytes()).hexdigest()
        cases = {row['case']: row for row in report['cases']}
        cases['cpu']['metrics'] = {'cpu_seconds': 0.75, 'wall_seconds': 3, 'throttled_periods': 30}
        cases['pids']['metrics'] = {'started_threads': 15, 'kernel_pid_limit_hits': 1}
        cases['memory-oom']['oom_journal_confirmed'] = True
        cases['runtime-limit']['elapsed_seconds'] = 2
        return report

    def test_complete_fixture_matches_source_but_does_not_prove_provenance(self):
        result = checker.validate(self.fixture(), 'a'*40)
        self.assertTrue(result['compatible'])
        self.assertIn('separately verify', result['provenance'])

    def test_wrong_source_candidate_failure_or_cleanup_refused(self):
        for change in ({'candidate': 'b'*40}, {'guard_sha256': '0'*64}, {'passed': False},
                       {'fixture_retained': True}, {'scope': 'Docker kernel only'}):
            with self.assertRaises(ValueError):
                checker.validate(self.fixture() | change, 'a'*40)

    def test_missing_or_duplicate_case_refused(self):
        for duplicate in (False, True):
            report = self.fixture()
            if duplicate:
                report['cases'][-1] = copy.deepcopy(report['cases'][0])
            else:
                report['cases'].pop()
            with self.assertRaises(ValueError):
                checker.validate(report, 'a'*40)

    def test_unbounded_cpu_or_missing_oom_evidence_refused(self):
        report = self.fixture()
        next(row for row in report['cases'] if row['case'] == 'cpu')['metrics']['cpu_seconds'] = 3
        with self.assertRaises(ValueError):
            checker.validate(report, 'a'*40)
        report = self.fixture()
        next(row for row in report['cases'] if row['case'] == 'memory-oom')['oom_journal_confirmed'] = False
        with self.assertRaises(ValueError):
            checker.validate(report, 'a'*40)


if __name__ == '__main__':
    unittest.main()
