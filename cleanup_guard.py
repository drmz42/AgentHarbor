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
import shlex
import stat
import subprocess
import time

import maintenance

MAX_FINGERPRINT_ENTRIES = 20000
MAX_FINGERPRINT_BYTES = 1024 * 1024 * 1024
FINGERPRINT_SECONDS = 10
HOLD_SECONDS = 24 * 3600
SENSITIVE_NAMES = ('.env', '.ssh', '.agentharbor', '.git', '.gnupg')
SENSITIVE_SUFFIXES = ('.key', '.pem', '.p12', '.pfx', '.sqlite', '.sqlite3', '.db', '.dump', '.bak')


def tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS cleanup_log(seq INTEGER PRIMARY KEY,path TEXT NOT NULL,
                  trash TEXT NOT NULL,owner TEXT NOT NULL,fingerprint TEXT NOT NULL,bytes INTEGER NOT NULL,
                  state TEXT NOT NULL,moved INTEGER NOT NULL,finished INTEGER)''')
    names = {row[1] for row in db.execute('PRAGMA table_info(cleanup_log)')}
    for name in ('recovery_path', 'recovery_sha256'):
        if name not in names:
            db.execute('ALTER TABLE cleanup_log ADD COLUMN ' + name + ' TEXT')


def fingerprint(path, metadata=True):
    """Hash of every entry's relative path, type, size, mtime and inode; refuses unbounded trees."""
    digest, entries, total = hashlib.sha256(), 0, 0
    sensitive = []
    deadline = time.monotonic() + FINGERPRINT_SECONDS

    def visit(location, relative):
        nonlocal entries, total
        info = location.lstat()
        entries += 1
        if time.monotonic() > deadline:
            raise ValueError('Artifact fingerprint deadline exceeded; preserved')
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
        content = ''
        if kind == 'f':
            total += info.st_size
            if total > MAX_FINGERPRINT_BYTES:
                raise ValueError('Artifact exceeds content fingerprint budget; preserved')
            file_digest = hashlib.sha256()
            descriptor = os.open(location, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(descriptor, 'rb') as handle:
                opened = os.fstat(handle.fileno())
                if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
                    raise ValueError('Artifact changed during fingerprint')
                while True:
                    if time.monotonic() > deadline:
                        raise ValueError('Artifact content fingerprint deadline exceeded')
                    chunk = handle.read(65536)
                    if not chunk:
                        break
                    file_digest.update(chunk)
                after = os.fstat(handle.fileno())
                if (after.st_size, after.st_mtime_ns, after.st_ctime_ns) != (info.st_size, info.st_mtime_ns, info.st_ctime_ns):
                    raise ValueError('Artifact content changed during fingerprint')
            content = file_digest.hexdigest()
        elif kind == 'l':
            content = os.readlink(location)
        identity = (info.st_mtime_ns, info.st_ino) if metadata else (0, 0)
        logical_size = info.st_size if kind == 'f' else 0
        digest.update(('%s\0%s\0%d\0%d\0%d\0%s\n' % (relative, kind, logical_size, *identity, content)).encode())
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
        owner, locations, unreadable = None, [], False
        try:
            owner = entry.stat().st_uid
        except FileNotFoundError:
            continue
        except OSError:
            hidden_other_users += 1
            continue
        try:
            locations.append(os.readlink(entry / 'cwd'))
        except FileNotFoundError:
            # Kernel threads/zombies can expose no cwd; inspect any remaining fds.
            pass
        except OSError:
            unreadable = True
        try:
            descriptors = list((entry / 'fd').iterdir())
            for descriptor in descriptors:
                try:
                    locations.append(os.readlink(descriptor))
                except FileNotFoundError:
                    # A descriptor can close during the scan without the process exiting.
                    continue
                except OSError:
                    unreadable = True
        except FileNotFoundError:
            if entry.exists(): unreadable = True
        except OSError:
            unreadable = True
        if unreadable:
            if owner == me: hidden_same_user += 1
            else: hidden_other_users += 1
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
        reasons.append('some of your own processes could not be inspected')
    if hidden_other:
        reasons.append('%d other-user processes cannot be inspected; private directories do not prove absence of old open descriptors' % hidden_other)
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


def retained_copy(held, raw_path):
    if not raw_path:
        raise ValueError('Permanent purge requires a separately retained private recovery copy')
    copy = Path(raw_path).absolute()
    if copy != copy.resolve() or not copy.exists() or copy == held or held in copy.parents or copy in held.parents:
        raise ValueError('Recovery copy must be a separate canonical path without symlink ancestors')
    if copy.stat().st_uid != os.getuid() or not closed_to_others(copy):
        raise ValueError('Recovery copy must be user-owned and inside a private directory')
    users, hidden_same, hidden_other = processes_using(copy)
    if users or hidden_same or hidden_other:
        raise ValueError('Recovery copy is active or process-use proof is incomplete')
    original_hash, _, _, original_sensitive = fingerprint(held, metadata=False)
    copied_hash, _, _, copied_sensitive = fingerprint(copy, metadata=False)
    # A backup directory name is retention metadata, not sensitive payload.
    copied_sensitive = [name for name in copied_sensitive if name != '.']
    if original_sensitive or copied_sensitive or original_hash != copied_hash:
        raise ValueError('Recovery copy does not match safe original contents')
    def file_identities(path):
        found = set()
        def visit(item):
            info = item.lstat()
            if stat.S_ISDIR(info.st_mode):
                for name in os.listdir(item): visit(item / name)
            elif stat.S_ISREG(info.st_mode):
                if info.st_uid != os.getuid(): raise ValueError('Recovery inputs must be user-owned')
                found.add((info.st_dev, info.st_ino))
        visit(path)
        return found
    if file_identities(held) & file_identities(copy):
        raise ValueError('Recovery copy must have independent file data, not shared hardlinks')
    return copy, copied_hash


def purge_safety(root, held, row, database):
    # Fresh checks apply to the held object, not its now-missing original pathname.
    digest, entries, total, sensitive = fingerprint(held)
    if sensitive:
        raise ValueError('Sensitive data added to trash; preserve it for review')
    size = maintenance.measure(held, held.stat().st_dev, {'left': MAX_FINGERPRINT_ENTRIES,
                                                       'deadline': time.monotonic() + 10}, base=root)
    if not size['complete'] or size['mount_boundaries']:
        raise ValueError('Trash has an unknown mount or incomplete inspection')
    users, hidden_same, hidden_other = processes_using(held)
    if users or hidden_same or hidden_other:
        raise ValueError('Trash process-use proof is incomplete or active; purge refused')
    with closing(database(root)) as db:
        artifact = db.execute('SELECT policy,owner FROM artifacts WHERE path=?', (row['path'],)).fetchone()
        workspaces = [Path(r[0]) for r in db.execute('SELECT path FROM workspaces LIMIT 1001')]
    if artifact is None or artifact['policy'] != 'reproducible' or artifact['owner'] != row['owner']:
        raise ValueError('Artifact retention/owner changed; preserve trash')
    if len(workspaces) > 1000 or any(maintenance.overlap(held, path) for path in workspaces):
        raise ValueError('Trash overlaps a recorded workspace or coverage is incomplete')
    return digest


def execute(root, args, confined, database):
    action = args.action
    if action == 'trash':
        with closing(database(root)) as db:
            exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cleanup_log'").fetchone()
            if not exists:
                return {'trash': [], 'hold_hours': HOLD_SECONDS // 3600}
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
                record['next'] = shlex.join(['cleanup', 'delete', '--path', args.path, '--owner', owner, '--review', 'TOKEN'])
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
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cleanup_log'").fetchone():
            raise ValueError('Unknown trash entry')
        row = db.execute('SELECT * FROM cleanup_log WHERE seq=?', (args.id,)).fetchone()
    if row is None or row['state'] != 'trashed':
        raise ValueError('Unknown trash entry or already restored/purged')
    if owner != row['owner']:
        raise ValueError('Only the owner who trashed it may restore or purge it')
    held = confined(root, row['trash'])
    confined(root, '.agentharbor/trash')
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
        digest = purge_safety(root, held, row, database)
        recovery, recovery_hash = retained_copy(held, getattr(args, 'recovery_copy', None))
        review = hashlib.sha256(('purge\0%d\0%s\0%s\0%s\0%s' %
            (row['seq'], digest, owner, str(recovery), recovery_hash)).encode()).hexdigest()
        if time.time() - row['moved'] < HOLD_SECONDS:
            raise ValueError('Purge is allowed 24 hours after trashing; restore is available until then')
        if action == 'preview-purge':
            return {'id': row['seq'], 'path': row['path'], 'bytes': row['bytes'], 'review': review,
                    'recovery_copy': str(recovery), 'recovery_sha256': recovery_hash,
                    'effect': 'delete only the held duplicate; preserve the verified recovery copy'}
        if args.review != review:
            raise ValueError('Trash entry changed or wrong token; preview again')
        # Record discoverable recovery before the irreversible filesystem step.
        with closing(database(root)) as db, db:
            tables(db)
            db.execute('UPDATE cleanup_log SET state=?,recovery_path=?,recovery_sha256=? WHERE seq=?',
                       ('purge-pending', str(recovery), recovery_hash, row['seq']))
        # Explicit operator approval is still required by the host/harness policy.
        retained_copy(held, str(recovery))
        shutil.rmtree(held) if held.is_dir() else held.unlink()  # rmtree never follows symlinks
        state = 'purged'
        result = {'purged': row['path'], 'bytes': row['bytes'], 'recovery_copy': str(recovery),
                  'recovery_copy_verified': True}
    with closing(database(root)) as db, db:
        if state == 'purged':
            db.execute('UPDATE cleanup_log SET recovery_path=?,recovery_sha256=? WHERE seq=?',
                       (str(recovery), recovery_hash, row['seq']))
        db.execute('UPDATE cleanup_log SET state=?,finished=? WHERE seq=?', (state, int(time.time()), row['seq']))
    return result
