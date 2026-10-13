"""Opt-in guarded cleanup: reviewed move to a private trash, restore, then reviewed purge.

Only registered `reproducible` artifacts are eligible, and only when every check
passes on a fresh inspection: inside the project on its device, no symlinked
path, not Git-tracked and containing no tracked files, no overlap with recorded
workspaces or AgentHarbor state, no sensitive names (keys, env files, databases,
backups), complete bounded inspection, no visible process using it, and an owner
review token bound to the exact content fingerprint. Age, size, recipes or a
released state alone never authorize removal. Purge is a second reviewed step
after a 24-hour hold, so a mistaken cleanup can be restored.
"""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import time

import maintenance

MAX_FINGERPRINT_ENTRIES = 20000
HOLD_SECONDS = 24 * 3600
SENSITIVE_NAMES = ('.env', '.ssh', '.agentharbor', '.git', '.gnupg')
SENSITIVE_SUFFIXES = ('.key', '.pem', '.p12', '.pfx', '.sqlite', '.sqlite3', '.db', '.dump', '.bak')


def tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS cleanup_log(seq INTEGER PRIMARY KEY,path TEXT NOT NULL,
                  trash TEXT NOT NULL,owner TEXT NOT NULL,fingerprint TEXT NOT NULL,bytes INTEGER NOT NULL,
                  state TEXT NOT NULL,moved INTEGER NOT NULL,finished INTEGER)''')


def fingerprint(path):
    """Hash of every entry's relative path, type, size, mtime and inode; refuses unbounded trees."""
    digest, entries, total = hashlib.sha256(), 0, 0
    sensitive = []

    def visit(location, relative):
        nonlocal entries, total
        info = location.lstat()
        entries += 1
        if entries > MAX_FINGERPRINT_ENTRIES:
            raise ValueError('Artifact exceeds %d entries; split it or clean manually' % MAX_FINGERPRINT_ENTRIES)
        name = location.name.casefold()
        if (name.startswith('.env') or name in SENSITIVE_NAMES or name.endswith(SENSITIVE_SUFFIXES)
                or 'backup' in name or name.startswith(('id_rsa', 'id_ed25519', 'id_ecdsa'))):
            sensitive.append(relative or '.')
        kind = 'l' if stat.S_ISLNK(info.st_mode) else 'd' if stat.S_ISDIR(info.st_mode) else \
            'f' if stat.S_ISREG(info.st_mode) else 'o'
        if kind == 'o':
            raise ValueError('Special file inside artifact: ' + (relative or '.'))
        if kind == 'f':
            total += info.st_size
        digest.update(('%s\0%s\0%d\0%d\0%d\n' % (relative, kind, info.st_size, info.st_mtime_ns, info.st_ino)).encode())
        if kind == 'd':
            for child in sorted(os.listdir(location)):
                visit(location / child, (relative + '/' if relative else '') + child)

    visit(path, '')
    return digest.hexdigest(), entries, total, sensitive


def closed_to_others(path):
    """True when some directory on the path denies traversal to group and others."""
    for directory in [path, *path.parents]:
        try:
            mode = directory.stat().st_mode
        except OSError:
            return False
        if stat.S_ISDIR(mode) and not mode & 0o011:
            return True
    return False


def processes_using(path, proc=Path('/proc')):
    """Visible cwd/fd users of path, plus processes whose descriptors could not be read."""
    me, users, hidden_same_user, hidden_other_users = os.getuid(), [], 0, 0
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            owner = entry.stat().st_uid
            locations = [os.readlink(entry / 'cwd')] + [os.readlink(fd) for fd in (entry / 'fd').iterdir()]
        except FileNotFoundError:
            continue  # exited during the scan
        except PermissionError:
            if owner == me:
                hidden_same_user += 1
            else:
                hidden_other_users += 1
            continue
        except OSError:
            hidden_same_user += 1
            continue
        for location in locations:
            location = Path(location.removesuffix(' (deleted)'))
            if location == path or path in location.parents:
                users.append(int(entry.name))
                break
    return users, hidden_same_user, hidden_other_users


def inspect(root, relative, confined, database):
    """Fresh full safety inspection of one registered artifact. Returns (record, path)."""
    with closing(database(root)) as db:
        row = db.execute('SELECT * FROM artifacts WHERE path=?', (relative,)).fetchone()
        workspaces = [Path(r[0]) for r in db.execute('SELECT path FROM workspaces LIMIT 1001')]
    if row is None:
        raise ValueError('Not a registered artifact')
    path = confined(root, relative)  # refuses absolute, parent and symlinked path components
    record = {'path': relative, 'owner': row['owner'], 'policy': row['policy'], 'recipe': row['recipe'],
              'reasons': []}
    reasons = record['reasons']
    if row['policy'] != 'reproducible':
        reasons.append('policy is %s; only reproducible artifacts with a recipe are eligible' % row['policy'])
    if not path.exists() or path.is_symlink():
        reasons.append('missing or symlink')
        return record, path
    if path == root or root in path.parents and path.relative_to(root).parts[0] in ('.git', '.agentharbor'):
        reasons.append('project root, Git or AgentHarbor state')
    if any(maintenance.overlap(path, workspace) for workspace in workspaces):
        reasons.append('overlaps a recorded workspace')
    if len(workspaces) > 1000:
        reasons.append('workspace coverage incomplete')
    git = maintenance.tracked(root, relative)
    if git != 'not-tracked':
        reasons.append('Git state is %s' % git)
    listed = subprocess.run(['git', '-C', str(root), 'ls-files', '-z', '--', relative], capture_output=True, timeout=10)
    if listed.returncode not in (0, 128) or (listed.returncode == 0 and listed.stdout):
        reasons.append('contains Git-tracked files')
    if path.stat().st_dev != root.stat().st_dev:
        reasons.append('different filesystem')
    size = maintenance.measure(path, root.stat().st_dev, {'left': MAX_FINGERPRINT_ENTRIES,
                                                         'deadline': time.monotonic() + 10}, base=root)
    if not size['complete'] or size['mount_boundaries']:
        reasons.append('inspection incomplete or crosses a mount')
    users, hidden_same, hidden_other = processes_using(path)
    record['processes_not_inspectable'] = {'same_user': hidden_same, 'other_users': hidden_other}
    if users:
        reasons.append('in use by process ids %s' % users[:5])
    if hidden_same:
        # Non-dumpable own processes (ssh-agent, CI runners) hide their descriptors. The move is
        # restorable and purge re-checks visible use, so this warns instead of blocking forever.
        record.setdefault('warnings', []).append(
            '%d of your own processes could not be inspected (for example ssh-agent); visible use was checked'
            % hidden_same)
    if hidden_other and not closed_to_others(path):
        reasons.append('%d processes of other users cannot be inspected and the path is reachable by them; '
                       'run as their owner/root or make a parent directory private (chmod o-x,g-x)' % hidden_other)
    try:
        digest, entries, total, sensitive = fingerprint(path)
        record.update(fingerprint=digest, entries=entries, bytes=total)
        if sensitive:
            reasons.append('sensitive names inside: %s' % ', '.join(sensitive[:5]))
    except (OSError, ValueError) as exc:
        reasons.append(str(exc) if isinstance(exc, ValueError) else 'unreadable entries')
    record['eligible'] = not reasons
    return record, path


def token(record, owner, operation):
    payload = {k: record.get(k) for k in ('path', 'fingerprint', 'entries', 'bytes')}
    return hashlib.sha256(json.dumps({**payload, 'owner': owner, 'operation': operation},
                                     sort_keys=True).encode()).hexdigest()


def trash_dir(root):
    directory = root / '.agentharbor/trash'
    if directory.is_symlink():
        raise ValueError('Unsafe trash directory')
    directory.mkdir(mode=0o700, exist_ok=True)
    return directory


def execute(root, args, confined, database):
    action = args.action
    if action == 'trash':
        with closing(database(root)) as db:
            tables(db)
            return {'trash': [dict(r) for r in db.execute('SELECT * FROM cleanup_log ORDER BY seq DESC LIMIT 100')],
                    'hold_hours': HOLD_SECONDS // 3600}
    owner = (args.owner or '').strip()
    if not owner:
        raise ValueError('Owner is required')
    if action in ('preview-delete', 'delete'):
        record, path = inspect(root, args.path, confined, database)
        if owner != record['owner']:
            record['reasons'].append('only the registered owner may remove it')
            record['eligible'] = False
        if action == 'preview-delete':
            if record['eligible']:
                record['review'] = token(record, owner, 'delete')
                record['next'] = 'cleanup delete --path %s --owner %s --review TOKEN' % (args.path, owner)
            record['effect'] = 'moves into .agentharbor/trash; restorable until a separately reviewed purge'
            return record
        if not record['eligible']:
            raise ValueError('Not eligible: ' + '; '.join(record['reasons']))
        if args.review != token(record, owner, 'delete'):
            raise ValueError('Artifact changed since preview or wrong token; preview again')
        stamp = time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())
        target = trash_dir(root) / ('%s-%s' % (stamp, hashlib.sha256(args.path.encode()).hexdigest()[:12]))
        with closing(database(root)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            tables(db)
            os.rename(path, target)  # same device was verified; atomic, no copying
            db.execute('INSERT INTO cleanup_log(path,trash,owner,fingerprint,bytes,state,moved) VALUES (?,?,?,?,?,?,?)',
                       (args.path, str(target.relative_to(root)), owner, record['fingerprint'], record['bytes'],
                        'trashed', int(time.time())))
            seq = db.execute('SELECT last_insert_rowid()').fetchone()[0]
        return {'trashed': args.path, 'id': seq, 'bytes': record['bytes'], 'restorable': True,
                'purge_after': time.strftime('%Y-%m-%dT%H:%MZ', time.gmtime(time.time() + HOLD_SECONDS))}
    with closing(database(root)) as db:
        tables(db)
        row = db.execute('SELECT * FROM cleanup_log WHERE seq=?', (args.id,)).fetchone()
    if row is None or row['state'] != 'trashed':
        raise ValueError('Unknown trash entry or already restored/purged')
    if owner != row['owner']:
        raise ValueError('Only the owner who trashed it may restore or purge it')
    held = root / row['trash']
    if held.is_symlink() or not held.exists() or not held.resolve().is_relative_to((root / '.agentharbor/trash').resolve()):
        raise ValueError('Trash entry missing or unsafe; preserved for manual review')
    if action == 'restore':
        destination = confined(root, row['path'])
        if destination.exists() or destination.is_symlink():
            raise ValueError('Original path is occupied; nothing moved')
        destination.parent.mkdir(parents=True, exist_ok=True)
        os.rename(held, destination)
        state = 'restored'
        result = {'restored': row['path']}
    else:
        users = processes_using(held)[0]
        if users:
            raise ValueError('Trashed copy is in use by process ids %s; preserved' % users[:5])
        digest = fingerprint(held)[0]
        review = hashlib.sha256(('purge\0%d\0%s\0%s' % (row['seq'], digest, owner)).encode()).hexdigest()
        if time.time() - row['moved'] < HOLD_SECONDS:
            raise ValueError('Purge is allowed 24 hours after trashing; restore is available until then')
        if action == 'preview-purge':
            return {'id': row['seq'], 'path': row['path'], 'bytes': row['bytes'], 'review': review,
                    'effect': 'permanent deletion of the trashed copy'}
        if args.review != review:
            raise ValueError('Trash entry changed or wrong token; preview again')
        shutil.rmtree(held) if held.is_dir() else held.unlink()  # rmtree never follows symlinks
        state = 'purged'
        result = {'purged': row['path'], 'bytes': row['bytes']}
    with closing(database(root)) as db, db:
        db.execute('UPDATE cleanup_log SET state=?,finished=? WHERE seq=?', (state, int(time.time()), row['seq']))
    return result
