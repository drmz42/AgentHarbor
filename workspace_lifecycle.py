"""Owner-recorded workspace retention and reviewed Git-lock release; no deletion."""
from datetime import date
import hashlib
import json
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


def verified_worktree(root, target, git):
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
            if lock != 'locked agentharbor-active':
                raise ValueError('Expected the exact AgentHarbor workspace lock')
            return git(target, 'rev-parse', '--verify', 'HEAD^{commit}')
    raise ValueError('Workspace registration is missing')


def clean(target, git):
    # Include ignored files: generated data is not automatically disposable.
    status = git(target, 'status', '--porcelain=v1', '--untracked-files=all', '--ignored=matching')
    if status:
        raise ValueError('Workspace has modified, untracked or ignored files; preserve and review them')


def release_plan(root, target, row, contract, retain_ref, git):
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
              'operation': 'unlock-only', 'deletion_supported': False}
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
        if args.action == 'status':
            return {**dict(row), 'contract': metadata(db, str(target)), 'deletion_supported': False}
        if not args.owner.strip() or args.owner != row['owner']:
            raise ValueError('Only the recorded workspace owner can change its lifecycle')
        if args.action == 'preview-release':
            return release_plan(root, target, row, metadata(db, str(target)), args.retain_ref, git)
        with db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM workspaces WHERE path=?', (str(target),)).fetchone()
            if row['status'] not in ('active', 'retain', 'ready'):
                raise ValueError('Workspace lifecycle needs manual review or is already released')
            if args.action in ('retain', 'ready'):
                head = verified_worktree(root, target, git)
                for name in ('reason', 'dependency', 'release_when'):
                    value = getattr(args, name)
                    if not value.strip() or '\n' in value or '\r' in value or len(value) > 500:
                        raise ValueError('Retention fields must be nonempty single lines of at most 500 characters')
                if date.fromisoformat(args.review_on) < date.today():
                    raise ValueError('Review date must be today or later')
                if args.action == 'ready':
                    clean(target, git)
                contract = {'state': args.action, 'head': head, 'owner': args.owner,
                            'reason': args.reason, 'dependency': args.dependency,
                            'release_when': args.release_when, 'review_on': args.review_on}
                save(db, str(target), contract)
                db.execute('UPDATE workspaces SET status=? WHERE path=?', (args.action, str(target)))
                return {'path': str(target), 'contract': contract, 'locked': True}
            proposed = release_plan(root, target, row, metadata(db, str(target)), args.retain_ref, git)
            if proposed['review'] != args.review:
                raise ValueError('Stale release review; preview again')
            git(root, 'worktree', 'unlock', str(target))
            contract = proposed['contract'] | {'state': 'released', 'retain_ref': args.retain_ref,
                                              'retain_tip': proposed['retain_tip']}
            save(db, str(target), contract)
            db.execute("UPDATE workspaces SET status='released' WHERE path=?", (str(target),))
            return {'path': str(target), 'locked': False, 'retained_head': proposed['head'],
                    'deletion_supported': False, 'note': 'Directory and all files remain; release only removes the Git lock.'}
    finally:
        db.close()
