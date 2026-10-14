import copy
import hashlib
import unittest
import install
import release_upgrade
import check_release_upgrade_report as checker


class UpgradeReportTests(unittest.TestCase):
    def report(self):
        identity=install.release_id(install.payload()[0])
        return {'schema':1,'candidate':'a'*40,'baseline_commit':release_upgrade.BASELINE,'passed':True,
                'source_sha256':{name:hashlib.sha256((release_upgrade.SOURCE/name).read_bytes()).hexdigest()
                                 for name in ['install.py',*install.MODULES,'tests/release_upgrade.py']},
                'cases':[{'case':name,'passed':True,'old_release':'historical-fixture','new_release':identity,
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
