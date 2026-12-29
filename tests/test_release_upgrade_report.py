import copy
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import install
import release_upgrade
import check_release_upgrade_report as checker


class UpgradeReportTests(unittest.TestCase):
    def report(self):
        identity=install.release_id(install.payload()[0])
        return {'schema':1,'candidate':'a'*40,'baseline_commit':release_upgrade.BASELINE,'passed':True,
                'baseline_archive_sha256':release_upgrade.BASELINE_ARCHIVE_SHA256,
                'source_sha256':{name:hashlib.sha256((release_upgrade.SOURCE/name).read_bytes()).hexdigest()
                                 for name in ['install.py',*install.MODULES,'tests/release_upgrade.py']},
                'cases':[{'case':name,'passed':True,'old_release':checker.BASELINE_RELEASE,'new_release':identity,
                          'orphan_release':identity if name.startswith('interrupted') else None,
                          **{key:True for key in checker.FLAGS}} for name in sorted(checker.CASES)]}

    def test_complete_scope_accepted_and_missing_preservation_refused(self):
        report=self.report();self.assertTrue(checker.validate(report,'a'*40)['compatible'])
        for flag in checker.FLAGS:
            broken=copy.deepcopy(report);broken['cases'][0].pop(flag)
            with self.assertRaises(ValueError):checker.validate(broken,'a'*40)

    def test_wrong_source_candidate_and_incomplete_cases_refused(self):
        for key,value in [('candidate','b'*40),('baseline_commit','b'*40),('passed',False),('source_sha256',{}),('cases',[])]:
            report=self.report();report[key]=value
            with self.assertRaises(ValueError):checker.validate(report,'a'*40)

    def test_missing_switch_and_wrong_orphan_refused(self):
        for field,value in [('new_release','unknown'),('old_release',install.release_id(install.payload()[0])),('orphan_release','unknown')]:
            report=self.report();row=next(r for r in report['cases'] if r['case'].startswith('interrupted'));row[field]=value
            with self.assertRaises(ValueError):checker.validate(report,'a'*40)

    def test_exact_baseline_payload_derived_without_running_historical_code(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            release_upgrade.export_baseline(root)
            files = {p.relative_to(root).as_posix(): p.read_bytes()
                     for p in root.rglob('*') if p.is_file() and p != root / 'install.py'}
            self.assertEqual(install.release_id(files), checker.BASELINE_RELEASE)

    def test_missing_or_changed_archive_and_identically_wrong_old_ids_are_refused(self):
        report = self.report()
        for value in ('0' * 64, None):
            with self.assertRaises(ValueError):
                checker.validate(report | {'baseline_archive_sha256': value}, 'a' * 40)
        with tempfile.TemporaryDirectory() as temp:
            changed = Path(temp) / 'changed.tar'
            changed.write_bytes(b'changed')
            with patch.object(release_upgrade, 'BASELINE_ARCHIVE', changed), self.assertRaises(ValueError):
                checker.validate(report, 'a' * 40)
        for row in report['cases']:
            row['old_release'] = 'f' * 64
        with self.assertRaises(ValueError):
            checker.validate(report, 'a' * 40)

    def test_normal_case_must_not_report_an_orphan_or_hide_missing_cases(self):
        report = self.report()
        for rows in [None, [None, None], [{'case': []}, {}], [report['cases'][0]] * 2]:
            with self.assertRaises(ValueError):
                checker.validate(report | {'cases': rows}, 'a' * 40)
        normal = next(row for row in report['cases'] if row['case'].startswith('normal'))
        normal['orphan_release'] = normal['new_release']
        with self.assertRaises(ValueError):
            checker.validate(report, 'a' * 40)
