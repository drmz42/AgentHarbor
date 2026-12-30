"""Owner-recorded workspace retention and reviewed Git-lock release; no deletion."""
from datetime import date, timedelta, datetime, timezone
import hashlib
import json
import os
import re
import tempfile
import time
import acceptance
import git_checks
import resource_guard
import cleanup_guard
from pathlib import Path

REPORT_LIMIT = 1024 * 1024


def artifact_metadata(db, path):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='artifact_lifecycle'").fetchone():
        return None
    row = db.execute('SELECT contract FROM artifact_lifecycle WHERE path=?', (path,)).fetchone()
    return json.loads(row[0]) if row else None


def save_artifact_metadata(db, path, contract):
    if len(json.dumps(contract).encode()) > 65536:
        raise ValueError('Artifact metadata exceeds budget')
    db.execute('CREATE TABLE IF NOT EXISTS artifact_lifecycle(path TEXT PRIMARY KEY,contract TEXT NOT NULL)')
    if contract.get('task_id'):
        task_records(db.execute('SELECT contract FROM artifact_lifecycle'), contract['task_id'], 99)
    db.execute('INSERT INTO artifact_lifecycle VALUES (?,?)', (path, json.dumps(contract, sort_keys=True)))


def purpose(value):
    if not isinstance(value, str) or len(value) < 20 or len(value) > 500 or len(value.split()) < 2 or any(ord(c) < 32 for c in value):
        raise ValueError('Workspace purpose must describe the deliverable in 20..500 characters, not a folder slug')
    return value


def task_link(db, task_id, owner):
    if task_id:
        row = db.execute('SELECT status,owner FROM tasks WHERE id=?', (task_id,)).fetchone()
        if not row or row['status'] != 'doing' or row['owner'] != owner:
            raise ValueError('Workspace task must be claimed by its recorded owner')
    return task_id or None


def task_records(cursor, task_id, limit=100):
    """Bound the scan separately from one task's matching contracts. Never truncate."""
    deadline = time.monotonic() + 3
    remaining = 32 * 1024 * 1024
    matches = []
    for row in cursor:
        raw = row['contract']
        if not isinstance(raw, str) or len(raw) > 65536:
            raise ValueError('Invalid lifecycle record')
        remaining -= len(raw.encode('utf-8'))
        if remaining < 0 or time.monotonic() > deadline:
            raise ValueError('Lifecycle scan exceeds project budget')
        try:
            contract = json.loads(raw)
        except RecursionError:
            raise ValueError('Invalid lifecycle contract') from None
        if not isinstance(contract, dict):
            raise ValueError('Invalid lifecycle contract')
        if contract.get('task_id') == task_id:
            if len(matches) >= limit:
                raise ValueError('Task lifecycle records exceed budget')
            matches.append((row, contract))
    return matches


def linked_workspaces(db, task_id, limit=100):
    rows = db.execute('SELECT w.*,l.contract FROM workspace_lifecycle l LEFT JOIN workspaces w USING(path)')
    matches = task_records(rows, task_id, limit)
    if any(row['path'] is None for row, _ in matches):
        raise ValueError('Missing linked workspace record')
    return matches


def check_task_link(db, task_id, target, *, exclusive=False):
    if task_id and not exclusive and acceptance.contract(db, task_id):
        raise ValueError('Use workflow take for a task with structured acceptance')
    if not task_id or not db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='workspace_lifecycle'").fetchone():
        return
    rows = db.execute('SELECT path,contract FROM workspace_lifecycle')
    linked = task_records(rows, task_id)
    if len(linked) == 100 and not any(row['path'] == str(target) for row, _ in linked):
        raise ValueError('Task lifecycle records exceed budget')
    for row, contract in linked:
        if row['path'] != str(target) and (exclusive or contract.get('workflow')):
            raise ValueError('This workflow task already has a linked workspace')


def artifacts(contract):
    return contract.get('artifacts', {})


def unknown_outputs(target, contract, git):
    output = git(target, 'ls-files', '--others', '--exclude-standard', '--ignored', '--directory', '-z')
    paths = [name.rstrip('/') for name in output.split('\0') if name]
    registered = artifacts(contract)
    return sorted(name for name in paths if not any(name == path or name.startswith(path + '/') for path in registered))


def finish(root, target, row, contract, db, git, completing=False):
    if not contract:
        raise ValueError('Missing workspace contract; owner annotation required')
    purpose(contract.get('purpose'))
    if row['status'] not in ('retain', 'ready', 'released') or contract.get('state') != row['status']:
        raise ValueError('Workspace needs an explicit retained or ready disposition')
    observed = inspect_worktree(root, target, git)
    expected_lock = None if row['status'] == 'released' else 'locked agentharbor-active'
    if observed['lock'] != expected_lock or observed['head'] != contract.get('head'):
        raise ValueError('Workspace lock or HEAD changed after its disposition')
    for name, item in artifacts(contract).items():
        if item['policy'] == 'retain':
            date.fromisoformat(item['review_on'])
            for key in ('reason', 'dependency', 'release_when', 'owner'):
                if not isinstance(item.get(key), str) or not item[key].strip():
                    raise ValueError('Incomplete artifact retention: ' + name)
        elif item['policy'] != 'reproducible' or not item.get('recipe'):
            raise ValueError('Invalid artifact policy: ' + name)
    if unknown_outputs(target, contract, git):
        raise ValueError('Unclassified ignored outputs remain; register their custody first')
    date.fromisoformat(contract['review_on'])
    if completing:
        if row['status'] == 'retain' and not contract.get('completed'):
            raise ValueError('Retained unfinished work cannot complete its task')
        git_checks.visible_index(target)
        if git(target, '-c', 'core.fsmonitor=false', 'status', '--porcelain=v1', '--untracked-files=all',
               '--ignore-submodules=none'):
            raise ValueError('Uncommitted source remains in the workspace')
        retaining(root, observed['head'], contract.get('retain_ref') or contract.get('completion_ref'), git)
    return {'path': str(target), 'state': row['status'], 'task_id': contract.get('task_id'),
            'purpose': contract['purpose'], 'result': 'PASS', 'deletion_supported': False}


def retaining(root, head, ref, git):
    if not ref or not ref.startswith(('refs/heads/', 'refs/remotes/')) or ref.startswith('-'):
        raise ValueError('Completion needs an explicit local retaining branch/ref')
    tip = git(root, 'show-ref', '--verify', '--hash', ref)
    if git(root, 'merge-base', head, tip) != head:
        raise ValueError('Workspace source is not retained by the declared ref')
    return tip


def require_completion(root, db, task_id, git):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='artifact_lifecycle'").fetchone():
        records = db.execute('SELECT a.path,a.policy,l.contract FROM artifact_lifecycle l LEFT JOIN artifacts a USING(path)')
        for item, held in task_records(records, task_id):
            if item['path'] is None:
                raise ValueError('Missing linked artifact record')
            if item['policy'] == 'retain':
                date.fromisoformat(held['review_on'])
                if any(not held.get(key) for key in ('owner', 'reason', 'dependency', 'release_when')):
                    raise ValueError('Incomplete retained task artifact custody')
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='workspace_lifecycle'").fetchone():
        return  # Non-editing tasks may have no workspaces; no identity is inferred.
    for row, contract in linked_workspaces(db, task_id):
        finish(root, Path(row['path']), row, contract, db, git, completing=True)


def review_report(root, args, git, database):
    db = database(root)
    deadline = time.monotonic() + 20
    result = {'schema': 1, 'checked_at': datetime.now(timezone.utc).isoformat(), 'complete': True,
              'workspaces': [], 'deletion_supported': False}
    def local_git(path, *commands):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ValueError('Workspace audit deadline exceeded')
        import subprocess
        return subprocess.check_output(['git', '-c', 'core.fsmonitor=false', '-C', str(path), *commands],
            text=True, stderr=subprocess.PIPE, timeout=remaining,
            env={**os.environ, 'GIT_OPTIONAL_LOCKS': '0'}).strip()
    try:
        rows = db.execute('SELECT * FROM workspaces ORDER BY path LIMIT ?', (args.limit + 1,)).fetchall()
        result['complete'] = len(rows) <= args.limit
        for row in rows[:args.limit]:
            if time.monotonic() > deadline:
                result['complete'] = False
                break
            item = dict(row)
            contract = metadata(db, row['path']) or {}
            item.update(purpose=contract.get('purpose'), task_id=contract.get('task_id'),
                review_on=contract.get('review_on'), reason=contract.get('reason'),
                dependency=contract.get('dependency'), release_when=contract.get('release_when'),
                artifacts=artifacts(contract), findings=[])
            item['active_scopes'] = [scope for scope in scopes(db, row['path']) if scope['status'] == 'active']
            task = db.execute('SELECT title,status FROM tasks WHERE id=?', (contract.get('task_id'),)).fetchone()
            item['task'] = dict(task) if task else None
            if contract.get('task_id') and not task:
                item['findings'].append('linked-task-missing')
            if not contract.get('purpose'):
                item['findings'].append('legacy-purpose-missing')
            if contract.get('review_on') and contract['review_on'] < date.today().isoformat():
                item['findings'].append('review-overdue')
            if task and task['status'] == 'done' and row['status'] == 'active':
                item['findings'].append('completed-task-still-active')
            updated = contract.get('updated_at')
            item['active_review_due'] = datetime.fromtimestamp(updated + 86400, timezone.utc).isoformat() if updated and row['status'] == 'active' else None
            if row['status'] == 'active' and (not updated or time.time() - updated > 86400):
                item['findings'].append('stale-or-legacy-active')
            try:
                observed = inspect_worktree(root, Path(row['path']), local_git)
                item.update(git_lock=observed['lock'], head=observed['head'],
                            unclassified=unknown_outputs(Path(row['path']), contract, local_git))
                if item['unclassified']:
                    item['findings'].append('unclassified-artifacts')
                item['artifact_reviews_overdue'] = [name for name, artifact in artifacts(contract).items()
                    if artifact.get('review_on') and artifact['review_on'] < date.today().isoformat()]
                if item['artifact_reviews_overdue']:
                    item['findings'].append('artifact-review-overdue')
                if row['status'] != 'active':
                    finish(root, Path(row['path']), row, contract, db, local_git)
            except Exception as error:
                item['findings'].append('inspection-or-disposition-needs-review')
                item['diagnostic'] = type(error).__name__
            result['workspaces'].append(item)
    finally:
        db.close()
    result['complete'] = result['complete'] and time.monotonic() <= deadline
    if args.save:
        save_report(root, result)
    return result


def save_report(root, report):
    # Same fixed names, private atomic replacement; no accumulating history.
    folder = root / '.agentharbor'
    payload = (json.dumps(report, ensure_ascii=False, indent=2) + '\n').encode()
    status = {'checked_at': report['checked_at'], 'result': 'PASS'}
    if not report['complete'] or len(payload) > REPORT_LIMIT:
        status.update(result='FAIL', error='incomplete-audit' if not report['complete'] else 'report-budget-exceeded')
    else:
        atomic_report(folder, 'workspace-review.json', payload)
    atomic_report(folder, 'workspace-review-status.json', (json.dumps(status) + '\n').encode())
    if status['result'] != 'PASS':
        raise ValueError(status['error'] + '; previous complete report preserved')


def atomic_report(folder, name, payload):
    if len(payload) > (REPORT_LIMIT if name == 'workspace-review.json' else 4096):
        raise ValueError('Report storage budget exceeded')
    destination = folder / name
    if destination.is_symlink():
        raise ValueError('Report symlinks are refused')
    fd, temporary = tempfile.mkstemp(prefix='.workspace-report-', dir=folder)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def metadata(db, path):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='workspace_lifecycle'").fetchone():
        return None
    row = db.execute('SELECT contract FROM workspace_lifecycle WHERE path=?', (path,)).fetchone()
    value = json.loads(row[0]) if row else None
    if value is not None and (not isinstance(value, dict) or not isinstance(value.get('artifacts', {}), dict)):
        raise ValueError('Invalid workspace metadata; preserve for manual review')
    return value


def save(db, path, contract):
    contract['updated_at'] = int(time.time())
    if len(json.dumps(contract).encode()) > 65536:
        raise ValueError('Workspace metadata exceeds 64 KiB budget')
    db.execute('CREATE TABLE IF NOT EXISTS workspace_lifecycle(path TEXT PRIMARY KEY,contract TEXT NOT NULL)')
    db.execute('INSERT OR REPLACE INTO workspace_lifecycle VALUES (?,?)',
               (path, json.dumps(contract, sort_keys=True)))


def inspect_worktree(root, target, git):
    if not target.is_dir() or target != target.resolve():
        raise ValueError('Workspace is missing or uses symlink components')
    root_common = git(root, 'rev-parse', '--path-format=absolute', '--git-common-dir')
    target_common = git(target, 'rev-parse', '--path-format=absolute', '--git-common-dir')
    if root_common != target_common:
        raise ValueError('Workspace belongs to a different repository')
    listing = git(root, 'worktree', 'list', '--porcelain', '-z')
    if len(listing) > 1024 * 1024:
        raise ValueError('Worktree metadata exceeds budget')
    for block in listing.split('\0\0'):
        fields = block.split('\0')
        if not fields or not fields[0].startswith('worktree '):
            continue
        registered = fields[0][len('worktree '):]
        if (Path(registered) == target if os.name == 'nt' else registered == str(target)):
            lock = next((field for field in fields if field.startswith('locked')), None)
            return {'head': git(target, 'rev-parse', '--verify', 'HEAD^{commit}'), 'lock': lock}
    raise ValueError('Workspace registration is missing')


def verified_worktree(root, target, git):
    observed = inspect_worktree(root, target, git)
    if observed['lock'] != 'locked agentharbor-active':
        raise ValueError('Expected the exact AgentHarbor workspace lock')
    return observed['head']


def retention_fields(args):
    if re.search(r'just in case|might be useful', args.reason, re.I):
        raise ValueError('Retention needs a concrete purpose, not speculative usefulness')
    for name in ('reason', 'dependency', 'release_when'):
        value = getattr(args, name)
        if not value.strip() or any(c in value for c in '\n\r') or len(value) > 500:
            raise ValueError('Retention fields must be nonempty single lines of at most 500 characters')
    if not date.today() <= date.fromisoformat(args.review_on) <= date.today() + timedelta(days=30):
        raise ValueError('Review date must be today through 30 days ahead; expiry never permits deletion')
    return {name: getattr(args, name) for name in ('reason', 'dependency', 'release_when', 'review_on')}


def recovery_plan(root, target, row, args, db, git):
    contract = metadata(db, str(target))
    if row['status'] != 'ready' or not contract or contract.get('state') != 'ready':
        raise ValueError('Recovery only supports recorded ready work whose release was interrupted')
    observed = inspect_worktree(root, target, git)
    if observed['lock'] is not None:
        raise ValueError('Recovery requires an unlocked worktree; existing locks are never replaced')
    if observed['head'] != contract.get('head'):
        raise ValueError('Workspace HEAD changed since ready; preserve it for manual review')
    fields = retention_fields(args)
    status = git(target, 'status', '--porcelain=v1', '--untracked-files=all', '--ignored=matching')
    result = {'operation': 'restore-lock-and-retain', 'root': str(root), 'path': str(target),
              'record': dict(row), 'contract': contract, 'scopes': scopes(db, str(target)),
              'head': observed['head'], 'dirty': bool(status),
              'status_sha256': hashlib.sha256(status.encode()).hexdigest(), 'retention': fields,
              'deletion_supported': False, 'note': 'Preserves files and reservations; never completes a release.'}
    result['review'] = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    return result



def creation_intent(owner, base, deliverable='', task_id=None):
    # Persist in the same FULL-synchronous transaction as the creating row.
    pid = os.getpid()
    identity = None if os.name == 'nt' else resource_guard.process_identity(pid)
    if os.name != 'nt' and not resource_guard.valid_process_identity(identity):
        raise ValueError('Invalid creation identity; preserve for manual review')
    return {'state': 'creating', 'schema': 1, 'owner': owner, 'base': base,
            'purpose': deliverable, 'task_id': task_id, 'artifacts': {},
            'creator_pid': pid, 'creator_identity': identity}


def creator_gone(contract):
    pid, identity = contract.get('creator_pid'), contract.get('creator_identity')
    if type(pid) is not int or pid <= 0 or not resource_guard.valid_process_identity(identity):
        raise ValueError('Missing or invalid creation identity; preserve for manual review')
    try:
        boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        if not resource_guard.valid_process_identity(boot + ':0'):
            raise ValueError('Invalid process boot identity')
        # A validated boot change proves the old creator gone even if its PID
        # now belongs to an uninspectable process. No process is signalled.
        if identity.split(':', 1)[0] != boot:
            return True
        try:
            current = resource_guard.process_identity(pid)
        except FileNotFoundError:
            # The shared reader proves readable procfs and an absent PID.
            return True
        if not resource_guard.valid_process_identity(current):
            raise ValueError('Invalid current creation identity')
        return current != identity
    except (OSError, ValueError, IndexError):
        raise ValueError('Unknown process visibility; preserve for manual review') from None


def creation_recovery_plan(root, target, row, args, db, git):
    contract = metadata(db, str(target))
    if (row['status'] not in ('creating', 'needs-review') or not isinstance(contract, dict)
            or contract.get('state') != 'creating' or contract.get('schema') != 1
            or contract.get('owner') != row['owner'] or contract.get('base') != row['base']):
        raise ValueError('Only journaled interrupted creation supports recovery; preserve for manual review')
    if not creator_gone(contract):
        raise ValueError('Original workspace creator is still running; preserve its work')
    observed = inspect_worktree(root, target, git)
    if observed['lock'] != 'locked agentharbor-active' or observed['head'] != row['base']:
        raise ValueError('Creation lock or HEAD changed; preserve for manual review')
    for path in (root, target):
        users, hidden_same, hidden_other = cleanup_guard.processes_using(path)
        if any(pid != os.getpid() for pid in users) or hidden_same or hidden_other:
            raise ValueError('Active or uninspectable project processes; preserve for manual review')
    fields = retention_fields(args)
    status = git(target, 'status', '--porcelain=v1', '--untracked-files=all', '--ignored=matching')
    result = {'operation': 'retain-interrupted-creation', 'root': str(root), 'path': str(target),
              'record': dict(row), 'contract': contract, 'scopes': scopes(db, str(target)),
              'head': observed['head'], 'dirty': bool(status),
              'status_sha256': hashlib.sha256(status.encode()).hexdigest(), 'retention': fields,
              'deletion_supported': False, 'note': 'Preserves the existing lock, files and reservations; explicit resume is required.'}
    result['review'] = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    return result

def clean(target, git):
    git_checks.visible_index(target)
    # Include ignored files: generated data is not automatically disposable.
    status = git(target, 'status', '--porcelain=v1', '--untracked-files=all', '--ignored=matching')
    if status:
        raise ValueError('Workspace has modified, untracked or ignored files; preserve and review them')


def scopes(db, workspace):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='workspace_edit_scopes'").fetchone():
        return []
    rows = db.execute('SELECT target,owner,base,status FROM workspace_edit_scopes WHERE workspace=? ORDER BY target LIMIT 101',
                      (workspace,)).fetchall()
    if len(rows) > 100:
        raise ValueError('Workspace scope budget exceeds 100 records')
    return [dict(row) for row in rows]


def overlaps(first, second):
    return first == second or first.startswith(second + '/') or second.startswith(first + '/')


def claim_scopes(root, target, row, args, db, git):
    if row['status'] != 'active':
        raise ValueError('Workspace must be active; explicitly resume retained work first')
    head = verified_worktree(root, target, git)
    clean(target, git)
    if not args.base_ref.startswith(('refs/heads/', 'refs/remotes/')):
        raise ValueError('Base ref must name an existing local branch or remote-tracking ref')
    expected = git(root, 'rev-parse', '--verify', args.base_ref + '^{commit}')
    if row['base'] != expected or git(root, 'merge-base', head, expected) != expected:
        raise ValueError('Workspace base is stale or HEAD lost its base; preserve work and review a fresh workspace')
    if not 1 <= len(args.target) <= 20:
        raise ValueError('Preflight accepts 1-20 explicit target paths')
    targets = sorted(set(args.target))
    for name in targets:
        relative = Path(name)
        if (not name or not relative.parts or name == '.' or relative.is_absolute() or '..' in relative.parts or str(relative) != name
                or relative.parts[0] in ('.git', '.agentharbor') or any(c in name for c in '*?[]\\\n\r')
                or len(name) > 500):
            raise ValueError('Targets must be canonical relative source paths, without glob patterns')
        destination = target / relative
        if destination != destination.resolve():
            raise ValueError('Symlink target paths are refused')
        for parent in destination.parents:
            if parent == target:
                break
            if parent.exists() and not parent.is_dir():
                raise ValueError('Target parent must be a directory')
    db.execute("""CREATE TABLE IF NOT EXISTS workspace_edit_scopes(
        workspace TEXT NOT NULL,target TEXT NOT NULL,owner TEXT NOT NULL,base TEXT NOT NULL,
        status TEXT NOT NULL,PRIMARY KEY(workspace,target))""")
    claims = db.execute("SELECT workspace,target FROM workspace_edit_scopes WHERE status='active' LIMIT 2001").fetchall()
    if len(claims) > 2000:
        raise ValueError('Project scope budget exceeded; review retained work')
    for existing in claims:
        if existing['workspace'] != str(target) and any(overlaps(name, existing['target']) for name in targets):
            raise ValueError('Target overlaps a reserved workspace scope: ' + existing['target'])
    additional = set(targets) - {item['target'] for item in claims if item['workspace'] == str(target)}
    if len(claims) + len(additional) > 2000:
        raise ValueError('Project scope budget exceeded; review retained work')
    previous = scopes(db, str(target))
    if len({item['target'] for item in previous} | set(targets)) > 100:
        raise ValueError('Workspace scope budget exceeds 100 targets')
    for name in targets:
        db.execute('INSERT OR IGNORE INTO workspace_edit_scopes VALUES (?,?,?,?,?)',
                   (str(target), name, args.owner, expected, 'active'))
    return {'workspace': str(target), 'owner': args.owner, 'base': expected, 'head': head,
            'targets': targets, 'scope_reserved': True, 'coordination': 'cooperative, single project database'}


def release_plan(root, target, row, contract, retain_ref, git, db):
    if row['status'] != 'ready' or not contract or contract.get('state') != 'ready':
        raise ValueError('Record ready with an explicit retention contract first')
    if contract.get('workflow'):
        task = db.execute('SELECT status FROM tasks WHERE id=?', (contract.get('task_id'),)).fetchone()
        if not task or task['status'] != 'done':
            raise ValueError('Accept the workflow task before unlocking its workspace')
    purpose(contract.get('purpose'))
    if date.fromisoformat(contract['review_on']) < date.today():
        raise ValueError('Retention review expired; record ready again')
    head = verified_worktree(root, target, git)
    clean(target, git)
    if head != contract.get('head'):
        raise ValueError('Workspace HEAD changed after readiness; record ready again')
    if not retain_ref.startswith('refs/heads/') or retain_ref.startswith('refs/heads/-'):
        raise ValueError('Retain ref must name an existing local branch: refs/heads/NAME')
    tip = git(root, 'show-ref', '--verify', '--hash', retain_ref)
    # Check ancestry without printing arbitrary git output or contacting a remote.
    merged = git(root, 'merge-base', head, tip)
    if merged != head:
        raise ValueError('Workspace commits are not retained by the named local branch')
    result = {'path': str(target), 'owner': row['owner'], 'head': head,
              'retain_ref': retain_ref, 'retain_tip': tip, 'contract': contract,
              'operation': 'unlock-only', 'deletion_supported': False, 'scopes': scopes(db, str(target))}
    result['review'] = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    return result


def execute(root, args, git, database):
    target = Path(args.path).absolute()
    if target != target.resolve():
        raise ValueError('Workspace path must use its canonical absolute spelling')
    db = database(root)
    try:
        row = db.execute('SELECT * FROM workspaces WHERE path=?', (str(target),)).fetchone()
        if row is None:
            raise ValueError('Unknown recorded workspace')
        if args.action == 'claims':
            return {'path': str(target), 'scopes': scopes(db, str(target))}
        if args.action == 'status':
            return {**dict(row), 'contract': metadata(db, str(target)), 'deletion_supported': False}
        if not args.owner.strip() or args.owner != row['owner']:
            raise ValueError('Only the recorded workspace owner can change its lifecycle')
        if args.action == 'finish-check':
            return finish(root, target, row, metadata(db, str(target)), db, git)
        if args.action == 'preview-recover-create':
            return creation_recovery_plan(root, target, row, args, db, git)
        if args.action == 'preview-recover-lock':
            return recovery_plan(root, target, row, args, db, git)
        if args.action == 'preview-release':
            return release_plan(root, target, row, metadata(db, str(target)), args.retain_ref, git, db)
        with db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM workspaces WHERE path=?', (str(target),)).fetchone()
            if row is None or args.owner != row['owner']:
                raise ValueError('Workspace ownership changed; inspect its current lifecycle')
            previous = metadata(db, str(target)) or {}
            if args.action in ('annotate', 'register-artifact', 'resolve-artifact'):
                if row['status'] not in (('active', 'retain', 'ready') if args.action == 'annotate' else ('active', 'retain')):
                    raise ValueError('Only active or retained work can update its metadata')
                verified_worktree(root, target, git)
                contract = dict(previous)
                if args.action == 'annotate':
                    contract['purpose'] = purpose(args.purpose)
                    if args.task:
                        linked = task_link(db, args.task, args.owner)
                        check_task_link(db, linked, target)
                        if contract.get('task_id') and contract['task_id'] != linked:
                            raise ValueError('Workspace task identity cannot be replaced')
                        contract['task_id'] = linked
                else:
                    name = args.artifact
                    parts = Path(name).parts
                    if not parts or Path(name).is_absolute() or '..' in parts or name in ('.', '.git', '.agentharbor') or name.startswith(('.git/', '.agentharbor/')):
                        raise ValueError('Artifact must be a safe workspace-relative path')
                    path = target / name
                    if any(p.is_symlink() for p in (path, *[target.joinpath(*parts[:i]) for i in range(1, len(parts))])):
                        raise ValueError('Artifact symlinks require separate custody review')
                    held = dict(artifacts(contract))
                    if args.action == 'resolve-artifact':
                        if name not in held or path.exists():
                            raise ValueError('Resolve requires an absent registered artifact')
                        if len(args.reason) < 20 or len(args.reason) > 500 or '\n' in args.reason:
                            raise ValueError('Resolve needs exact custody/release evidence')
                        contract.setdefault('resolved_artifacts', []).append({'artifact': held.pop(name), 'path': name,
                            'evidence': args.reason, 'at': int(time.time())})
                    else:
                        if not args.reason.strip() or len(args.reason) > 500 or '\n' in args.reason:
                            raise ValueError('Artifact needs a bounded concrete reason')
                        if held.get(name, {}).get('policy') == 'retain' and args.policy != 'retain':
                            raise ValueError('Artifact retention cannot be downgraded to a recipe')
                        item = {'policy': args.policy, 'reason': args.reason, 'owner': args.owner,
                                'kind': args.kind or ('generated' if args.policy == 'reproducible' else 'evidence')}
                        if args.policy == 'retain':
                            item.update(retention_fields(args))
                        elif not args.recipe.strip() or len(args.recipe) > 500 or '\n' in args.recipe or item['kind'] in ('source', 'recovery'):
                            raise ValueError('Generated artifacts need a bounded metadata-only recipe; source/recovery stays retained')
                        else:
                            item['recipe'] = args.recipe
                        held[name] = item
                    contract['artifacts'] = held
                save(db, str(target), contract)
                return {'path': str(target), 'contract': contract, 'deletion_supported': False}
            if args.action == 'recover-create':
                if row is None or args.owner != row['owner']:
                    raise ValueError('Workspace record changed; preview again')
                proposed = creation_recovery_plan(root, target, row, args, db, git)
                if proposed['review'] != args.review:
                    raise ValueError('Stale creation recovery review; preview again')
                contract = previous | {'state': 'retain', 'head': proposed['head'], 'owner': args.owner,
                            **proposed['retention'], 'recovery': 'retained-interrupted-creation'}
                save(db, str(target), contract)
                db.execute("UPDATE workspaces SET status='retain' WHERE path=?", (str(target),))
                return {'path': str(target), 'contract': contract, 'locked': True,
                        'scopes_preserved': True, 'files_preserved': True, 'deletion_supported': False}
            if row['status'] not in ('active', 'retain', 'ready'):
                raise ValueError('Workspace lifecycle needs manual review or is already released')
            if args.action == 'recover-lock':
                proposed = recovery_plan(root, target, row, args, db, git)
                if proposed['review'] != args.review:
                    raise ValueError('Stale recovery review; preview again')
                git(root, 'worktree', 'lock', '--reason', 'agentharbor-active', str(target))
                contract = previous | {'state': 'retain', 'head': proposed['head'], 'owner': args.owner,
                            **proposed['retention'], 'recovery': 'restored-lock-after-unconfirmed-release'}
                save(db, str(target), contract)
                db.execute("UPDATE workspaces SET status='retain' WHERE path=?", (str(target),))
                return {'path': str(target), 'contract': contract, 'locked': True,
                        'scopes_preserved': True, 'files_preserved': True}
            if args.action == 'preflight':
                purpose(previous.get('purpose'))
                result = claim_scopes(root, target, row, args, db, git)
                if previous:
                    save(db, str(target), previous)
                return result
            if args.action == 'resume':
                if row['status'] not in ('retain', 'ready'):
                    raise ValueError('Only retained or ready work can be explicitly resumed')
                verified_worktree(root, target, git)
                if not args.reason.strip() or len(args.reason) > 500 or any(c in args.reason for c in '\n\r'):
                    raise ValueError('Resume requires a bounded single-line reason')
                contract = metadata(db, str(target))
                if not contract:
                    raise ValueError('Missing retention contract; inspect the workspace manually')
                if contract.get('task_id'):
                    task_link(db, contract['task_id'], args.owner)
                contract.update(state='active', completed=False, resume_reason=args.reason)
                save(db, str(target), contract)
                db.execute("UPDATE workspaces SET status='active' WHERE path=?", (str(target),))
                return {'path': str(target), 'contract': contract, 'locked': True, 'scopes_preserved': True}
            if args.action in ('retain', 'ready'):
                head = verified_worktree(root, target, git)
                retention_fields(args)
                if args.action == 'ready':
                    clean(target, git)
                purpose(previous.get('purpose'))
                contract = previous | {'state': args.action, 'head': head, 'owner': args.owner,
                            'reason': args.reason, 'dependency': args.dependency,
                            'release_when': args.release_when, 'review_on': args.review_on}
                contract['completed'] = args.action == 'ready' or getattr(args, 'completed', False)
                if args.retain_ref:
                    retaining(root, head, args.retain_ref, git)
                    contract.update(completion_ref=args.retain_ref)
                if args.action == 'retain' and unknown_outputs(target, contract, git):
                    raise ValueError('Unclassified ignored outputs remain; register their custody first')
                save(db, str(target), contract)
                db.execute('UPDATE workspaces SET status=? WHERE path=?', (args.action, str(target)))
                return {'path': str(target), 'contract': contract, 'locked': True}
            proposed = release_plan(root, target, row, metadata(db, str(target)), args.retain_ref, git, db)
            if proposed['review'] != args.review:
                raise ValueError('Stale release review; preview again')
            git(root, 'worktree', 'unlock', str(target))
            contract = proposed['contract'] | {'state': 'released', 'retain_ref': args.retain_ref,
                                              'retain_tip': proposed['retain_tip']}
            save(db, str(target), contract)
            db.execute("UPDATE workspaces SET status='released' WHERE path=?", (str(target),))
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='workspace_edit_scopes'").fetchone():
                db.execute("UPDATE workspace_edit_scopes SET status='closed' WHERE workspace=?", (str(target),))
            return {'path': str(target), 'locked': False, 'retained_head': proposed['head'],
                    'deletion_supported': False, 'note': 'Directory and all files remain; release only removes the Git lock.'}
    finally:
        db.close()
