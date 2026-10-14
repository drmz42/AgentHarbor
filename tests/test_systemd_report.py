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
                          ('tests/systemd_acceptance.py', 'runner_sha256'),
                          ('inventory_schedule.py', 'schedule_sha256'), ('host_inventory.py', 'inventory_sha256')]:
            report[key] = hashlib.sha256((checker.SOURCE / file).read_bytes()).hexdigest()
        report['executable_sha256'] = checker.schedule.executable_fingerprints(checker.SOURCE)
        cases = {row['case']: row for row in report['cases']}
        cases['cpu']['metrics'] = {'cpu_seconds': 0.75, 'wall_seconds': 3, 'throttled_periods': 30}
        cases['pids']['metrics'] = {'started_threads': 15, 'kernel_pid_limit_hits': 1}
        cases['memory-oom']['oom_journal_confirmed'] = True
        cases['runtime-limit']['elapsed_seconds'] = 2
        cases['journaled-pre-dispatch-recovery'].update(never_dispatched=True, payload_ran=False, reservation_cancelled=True, signals_sent=False)
        report['scheduled_cleanup_complete'] = True
        cases['timer-guarded-private-observation'].update(timer='agentharbor-inventory-'+'c'*24+'.timer',
            unit='agentharbor-'+'d'*32+'.service', snapshot_id='e'*64, registry_unchanged=True)
        return report

    def test_recovery_requires_positive_preservation_proof(self):
        for field in ('never_dispatched', 'payload_ran', 'reservation_cancelled', 'signals_sent'):
            report = self.fixture()
            del next(row for row in report['cases'] if row['case'] == 'journaled-pre-dispatch-recovery')[field]
            with self.assertRaises(ValueError):
                checker.validate(report, 'a'*40)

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

    def test_timer_coverage_cleanup_dependencies_and_source_required(self):
        for change in ({'scheduled_cleanup_complete': False}, {'schedule_sha256': '0'*64}, {'inventory_sha256': '0'*64}, {'executable_sha256': {}}):
            with self.assertRaises(ValueError): checker.validate(self.fixture() | change, 'a'*40)
        report = self.fixture()
        next(row for row in report['cases'] if row['case'] == 'timer-guarded-private-observation')['registry_unchanged'] = False
        with self.assertRaises(ValueError): checker.validate(report, 'a'*40)


if __name__ == '__main__':
    unittest.main()
