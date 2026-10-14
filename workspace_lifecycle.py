"""Owner-recorded workspace retention and reviewed Git-lock release; no deletion."""
from datetime import date
import hashlib
import json
import os
import re
import resource_guard
import cleanup_guard
from pathlib import Path


def metadata(db, path):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='workspace_lifecycle'").fetchone():
        return None
    row = db.execute('SELECT contract FROM workspace_lifecycle WHERE path=?', (path,)).fetchone()
    return json.loads(row[0]) if row else None


def save(db, path, contract):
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
        if fields and fields[0] == 'worktree ' + str(target):
            lock = next((field for field in fields if field.startswith('locked')), None)
            return {'head': git(target, 'rev-parse', '--verify', 'HEAD^{commit}'), 'lock': lock}
    raise ValueError('Workspace registration is missing')


def verified_worktree(root, target, git):
    observed = inspect_worktree(root, target, git)
    if observed['lock'] != 'locked agentharbor-active':
        raise ValueError('Expected the exact AgentHarbor workspace lock')
    return observed['head']


def retention_fields(args):
    for name in ('reason', 'dependency', 'release_when'):
        value = getattr(args, name)
        if not value.strip() or any(c in value for c in '\n\r') or len(value) > 500:
            raise ValueError('Retention fields must be nonempty single lines of at most 500 characters')
    if date.fromisoformat(args.review_on) < date.today():
        raise ValueError('Review date must be today or later')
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



def creation_intent(owner, base):
    # Persist in the same FULL-synchronous transaction as the creating row.
    return {'state': 'creating', 'schema': 1, 'owner': owner, 'base': base,
            'creator_pid': os.getpid(), 'creator_identity': resource_guard.process_identity(os.getpid())}


def creator_gone(contract):
    pid, identity = contract.get('creator_pid'), contract.get('creator_identity')
    if (type(pid) is not int or pid <= 0 or not isinstance(identity, str)
            or not re.fullmatch(r'[a-f0-9-]{36}:[0-9]+', identity)):
        raise ValueError('Missing or invalid creation identity; preserve for manual review')
    try:
        boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        if not re.fullmatch(r'[a-f0-9-]{36}', boot):
            raise ValueError('Unknown process visibility; preserve for manual review')
        if identity.split(':', 1)[0] != boot:
            return True
        try:
            current = resource_guard.process_identity(pid)
        except FileNotFoundError:
            # Prove procfs is readable and that this is an absent PID, not a hidden stat file.
            Path('/proc/self/stat').read_text()
            if Path(f'/proc/{pid}').exists():
                raise ValueError('Unknown process visibility; preserve for manual review')
            return True
        return current != identity
    except (OSError, IndexError):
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
    if date.fromisoformat(contract['review_on']) < date.today():
        raise ValueError('Retention review expired; record ready again')
    head = verified_worktree(root, target, git)
    clean(target, git)
    if head != contract.get('head'):
        raise ValueError('Workspace HEAD changed after readiness; record ready again')
    if not retain_ref.startswith('refs/heads/') or retain_ref.startswith('refs/heads/-'):
        raise ValueError('Retain ref must name an existing local branch: refs/heads/NAME')
    tip = git(root, 'rev-parse', '--verify', retain_ref + '^{commit}')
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
        if args.action == 'preview-recover-create':
            return creation_recovery_plan(root, target, row, args, db, git)
        if args.action == 'preview-recover-lock':
            return recovery_plan(root, target, row, args, db, git)
        if args.action == 'preview-release':
            return release_plan(root, target, row, metadata(db, str(target)), args.retain_ref, git, db)
        with db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM workspaces WHERE path=?', (str(target),)).fetchone()
            if args.action == 'recover-create':
                if row is None or args.owner != row['owner']:
                    raise ValueError('Workspace record changed; preview again')
                proposed = creation_recovery_plan(root, target, row, args, db, git)
                if proposed['review'] != args.review:
                    raise ValueError('Stale creation recovery review; preview again')
                contract = {'state': 'retain', 'head': proposed['head'], 'owner': args.owner,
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
                contract = {'state': 'retain', 'head': proposed['head'], 'owner': args.owner,
                            **proposed['retention'], 'recovery': 'restored-lock-after-unconfirmed-release'}
                save(db, str(target), contract)
                db.execute("UPDATE workspaces SET status='retain' WHERE path=?", (str(target),))
                return {'path': str(target), 'contract': contract, 'locked': True,
                        'scopes_preserved': True, 'files_preserved': True}
            if args.action == 'preflight':
                return claim_scopes(root, target, row, args, db, git)
            if args.action == 'resume':
                if row['status'] != 'retain':
                    raise ValueError('Only retained work can be explicitly resumed')
                verified_worktree(root, target, git)
                if not args.reason.strip() or len(args.reason) > 500 or any(c in args.reason for c in '\n\r'):
                    raise ValueError('Resume requires a bounded single-line reason')
                contract = metadata(db, str(target))
                if not contract:
                    raise ValueError('Missing retention contract; inspect the workspace manually')
                contract.update(state='active', resume_reason=args.reason)
                save(db, str(target), contract)
                db.execute("UPDATE workspaces SET status='active' WHERE path=?", (str(target),))
                return {'path': str(target), 'contract': contract, 'locked': True, 'scopes_preserved': True}
            if args.action in ('retain', 'ready'):
                head = verified_worktree(root, target, git)
                retention_fields(args)
                if args.action == 'ready':
                    clean(target, git)
                contract = {'state': args.action, 'head': head, 'owner': args.owner,
                            'reason': args.reason, 'dependency': args.dependency,
                            'release_when': args.release_when, 'review_on': args.review_on}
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
