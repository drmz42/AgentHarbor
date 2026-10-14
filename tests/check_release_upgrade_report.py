"""Validate exact installed-upgrade report inputs; Actions provenance is separate."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import install
import release_upgrade

FLAGS=('project_bytes_preserved_on_executable_update','owner_config_db_preserved_on_template_upgrade',
       'independent_guard_preserved','prior_release_retained','installed_tasks_show_verified','explicit_template_upgrade_verified')
CASES={'normal-installed-update','interrupted-update-reviewed-recovery'}


def validate(report,candidate):
    if (not re.fullmatch('[a-f0-9]{40}',candidate) or report.get('candidate')!=candidate
            or report.get('baseline_commit')!=release_upgrade.BASELINE or report.get('schema')!=1
            or report.get('passed') is not True):raise ValueError('Candidate/baseline/acceptance mismatch')
    for name in ['install.py',*install.MODULES,'tests/release_upgrade.py']:
        if hashlib.sha256((release_upgrade.SOURCE/name).read_bytes()).hexdigest()!=report.get('source_sha256',{}).get(name):
            raise ValueError('Source fingerprint mismatch')
    rows=report.get('cases',[])
    if len(rows)!=2 or {r.get('case') for r in rows}!=CASES:raise ValueError('Incomplete upgrade/recovery coverage')
    expected=install.release_id(install.payload()[0])
    for row in rows:
        if (row.get('passed') is not True or any(row.get(flag) is not True for flag in FLAGS)
                or row.get('new_release')!=expected or row.get('old_release')==expected):
            raise ValueError('Upgrade identity or preservation not proven')
        if row['case']=='interrupted-update-reviewed-recovery' and row.get('orphan_release')!=expected:
            raise ValueError('Recovery orphan identity mismatch')
    if rows[0]['old_release']!=rows[1]['old_release']:raise ValueError('Historical release identity mismatch')
    return {'compatible':True,'candidate':candidate,'cases':2}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--report',type=Path,required=True);parser.add_argument('--candidate',required=True);args=parser.parse_args()
    if args.report.stat().st_size>2*1024*1024:raise SystemExit('Oversized report')
    print(json.dumps(validate(json.loads(args.report.read_text()),args.candidate)))
