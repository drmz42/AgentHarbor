"""Exact historical installed-upgrade proof on synthetic prefixes; no host activation."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import install

BASELINE = 'd08314657c0a0e6450addb91c80f157f5a2db853'
SOURCE = Path(__file__).resolve().parents[1]
BASELINE_ARCHIVE = SOURCE / 'tests/fixtures/release-baseline.tar'
BASELINE_ARCHIVE_SHA256 = 'e464a2cfef43433c7c50172c31f52a9febfe072dfab0cec46a327816688009c8'


def call(command, expected=0):
    result = subprocess.run([str(p) for p in command], text=True, capture_output=True, timeout=30)
    if result.returncode != expected:
        raise ValueError('Installed-upgrade command failed; no host runtime was changed')
    return json.loads(result.stdout) if result.stdout.strip() else None


def snapshot(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob('*')) if p.is_file()}


def export_baseline(destination):
    # A reviewed source-only fixture makes the proof runnable without private Git history.
    if BASELINE_ARCHIVE.exists():
        archive = BASELINE_ARCHIVE.read_bytes()
        if hashlib.sha256(archive).hexdigest() != BASELINE_ARCHIVE_SHA256:
            raise ValueError('Release baseline source checksum changed; preserve for review')
    else:
        if subprocess.check_output(['git', '-C', str(SOURCE), 'rev-parse', 'v0.1.0^{commit}'], text=True).strip() != BASELINE:
            raise ValueError('Historical release tag identity changed; preserve for review')
        archive = subprocess.check_output(['git', '-C', str(SOURCE), 'archive', BASELINE, '--',
                                           'install.py', *install.MODULES, 'templates'])
        if hashlib.sha256(archive).hexdigest() != BASELINE_ARCHIVE_SHA256:
            raise ValueError('Historical baseline source checksum changed; preserve for review')
    with tarfile.open(fileobj=io.BytesIO(archive)) as package:
        for entry in package:
            path = Path(entry.name)
            if path.is_absolute() or '..' in path.parts or not (entry.isfile() or entry.isdir()):
                raise ValueError('Unsupported historical source entry')
            target = destination / path
            if entry.isdir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open('xb') as output:
                    output.write(package.extractfile(entry).read())
    return hashlib.sha256(archive).hexdigest()


def operation(source, prefix, action):
    command = [sys.executable, '-B', source / 'install.py']
    plan = call([*command, 'preview', '--operation', action, '--prefix', prefix])
    return call([*command, 'apply', '--operation', action, '--prefix', prefix, '--review', plan['review']])


def scenario(root, old_source, interrupted):
    prefix = root / 'runtime'
    project = root / 'project'
    project.mkdir()
    first = operation(old_source, prefix, 'install')
    launcher = prefix / 'bin/agentharbor'
    args = [launcher, '--project', project]
    call([*args, 'init'])
    dependency = call([*args, 'tasks', 'add', '--title', 'Prerequisite'])['id']
    task = call([*args, 'tasks', 'add', '--title', 'Retained task', '--why', 'Upgrade fixture',
                 '--success', 'Retained state', '--depends', dependency])['id']
    call([*args, 'tasks', 'claim', dependency, '--owner', 'fixture'])
    call([*args, 'tasks', 'done', dependency, '--owner', 'fixture'])
    call([*args, 'tasks', 'claim', task, '--owner', 'fixture'])
    call([*args, 'cycle', 'review', task, '--owner', 'fixture', '--checks', 'Synthetic check', '--summary', 'Retain review'])
    config = project / '.agentharbor/config.json'
    data = json.loads(config.read_text());data['operator_extension'] = {'setting': 'Synthetic custom setting'}
    config.write_text(json.dumps(data, indent=2)+'\n')
    agents = project / 'AGENTS.md';agents.write_text(agents.read_text()+'\nSynthetic owner rule: preserve this instruction.\n')
    notes = prefix / 'operator-notes';notes.write_text('Synthetic private notes')
    guard = root / 'independent-guard'
    call([*args, 'guard', '--state-dir', guard, 'init'])
    before = snapshot(project); guard_before = snapshot(guard)
    original = call([*args, 'cycle', 'show', task])
    old_active = json.loads((prefix/'manifest.json').read_text())['active']
    orphan_identity = None
    if interrupted:
        code = "import sys,os;sys.path.insert(0,sys.argv[1]);import install;install.atomic_manifest=lambda *a,**k:os._exit(86);p=install.plan(install.Path(sys.argv[2]),'update');install.apply(install.Path(sys.argv[2]),'update',p['review'])"
        call([sys.executable, '-B', '-c', code, SOURCE, prefix], expected=86)
        assert json.loads((prefix/'manifest.json').read_text())['active'] == old_active
        assert call([*args, 'cycle', 'show', task]) == original
        assert snapshot(project) == before and snapshot(guard) == guard_before
        orphan_identity = install.release_id(install.payload()[0])
        assert (prefix/'releases'/orphan_identity).is_dir()
        # A blind retry refuses; complete orphan adoption requires a fresh exact review.
        blind = call([sys.executable, '-B', SOURCE/'install.py', 'preview', '--operation', 'update', '--prefix', prefix])
        call([sys.executable, '-B', SOURCE/'install.py', 'apply', '--operation', 'update', '--prefix', prefix, '--review', blind['review']], expected=1)
        assert json.loads((prefix/'manifest.json').read_text())['active'] == old_active
        updated = operation(SOURCE, prefix, 'recover-update')
    else:
        updated = operation(SOURCE, prefix, 'update')
    assert updated['release'] != first['release']
    assert json.loads((prefix/'manifest.json').read_text())['active'] == updated['release']
    assert (prefix/'releases'/first['release']).is_dir()
    assert notes.read_text() == 'Synthetic private notes'
    assert snapshot(project) == before and snapshot(guard) == guard_before
    assert call([*args, 'tasks', 'show', task]) == original
    assert call([*args, 'docs', 'check'])['ok'] is True
    # Explicit project-template review follows, separately from executable update.
    raw_database = (project/'.agentharbor/state.sqlite3').read_bytes()
    raw_config = config.read_bytes(); owner_rules = agents.read_bytes()
    review_args = ['--owner', 'fixture', '--reason', 'Reviewed template refresh']
    plan = call([*args, 'upgrade', 'preview', *review_args])
    upgraded = call([*args, 'upgrade', 'apply', *review_args, '--review', plan['review']])
    assert (project/'.agentharbor/state.sqlite3').read_bytes() == raw_database
    assert config.read_bytes() == raw_config and agents.read_bytes() == owner_rules
    assert snapshot(guard) == guard_before
    assert 'tasks show ID' in (project/'.agents/skills/agentharbor-tasks/SKILL.md').read_text()
    assert call([*args, 'tasks', 'show', task]) == original
    return {'case': 'interrupted-update-reviewed-recovery' if interrupted else 'normal-installed-update',
            'passed': True, 'old_release': first['release'], 'new_release': updated['release'],
            'orphan_release': orphan_identity, 'project_bytes_preserved_on_executable_update': True,
            'owner_config_db_preserved_on_template_upgrade': True, 'independent_guard_preserved': True,
            'prior_release_retained': True, 'installed_tasks_show_verified': True,
            'explicit_template_upgrade_verified': True}


def run():
    with tempfile.TemporaryDirectory(prefix='agentharbor-exact-upgrade-') as temporary:
        root = Path(temporary);old_source = root/'baseline';old_source.mkdir()
        archive_hash = export_baseline(old_source)
        rows = []
        for interrupted in (False, True):
            folder=root/('recovery' if interrupted else 'normal');folder.mkdir()
            rows.append(scenario(folder, old_source, interrupted))
        return {'schema':1,'baseline_commit':BASELINE,'baseline_archive_sha256':archive_hash,
                'candidate':subprocess.check_output(['git','-C',str(SOURCE),'rev-parse','HEAD'],text=True).strip(),
                'source_sha256':{name:hashlib.sha256((SOURCE/name).read_bytes()).hexdigest()
                                 for name in ['install.py',*install.MODULES,'tests/release_upgrade.py']},
                'python_version':sys.version.split()[0],'cases':rows,'passed':True,
                'limits':['Synthetic disposable prefixes and projects only; no installed host runtime changed.',
                          'Actual child exit after complete staged release before manifest commit; not a power-loss or general corrupt-state proof.',
                          'Executable update preserves project templates; separate reviewed template upgrade tested.',
                          'Both sources may report0.1.0; content-addressed identities and new CLI prove the actual switch.',
                          'No model sessions, tag creation, publication or privileged service changes.']}


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    try:
        report=run()
    except (ValueError, AssertionError, OSError, subprocess.SubprocessError) as error:
        report={'schema':1,'baseline_commit':BASELINE,'passed':False,'failure_type':type(error).__name__}
    with args.output.open('x') as output:json.dump(report,output,indent=2);output.write('\n')
    print(json.dumps({'passed':report['passed'],'baseline':BASELINE,'cases':len(report.get('cases',[]))}))
    raise SystemExit(0 if report['passed'] else 1)
