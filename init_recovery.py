"""Reviewed completion of journaled template initialization, preserving runtime state."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time

MAX_FILE = 2 * 1024 * 1024
MAX_DATABASE = 256 * 1024 * 1024


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def bounded(path, private=False):
    info = path.lstat()
    if (path.is_symlink() or not path.is_file() or info.st_nlink != 1
            or info.st_size > MAX_FILE or (private and (info.st_uid != os.getuid() or info.st_mode & 0o077))):
        raise ValueError('Unsafe or oversized initialization input; preserve for review')
    return path.read_bytes()


def write_new(path, raw, private=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600 if private else 0o644)
    with os.fdopen(descriptor, 'wb') as handle:
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())
    descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def prepare(root, source, destinations, collisions):
    entries = []
    for src, dst in sorted(destinations, key=lambda pair: str(pair[1])):
        relative = str(dst.relative_to(root))
        preserve = relative in collisions
        target = '.agentharbor/template-candidates/' + relative if preserve else relative
        entries.append({'path': relative, 'target': target, 'preserve': preserve,
                        'sha256': digest(bounded(src))})
    if not entries or len(entries) > 100:
        raise ValueError('Initialization template budget exceeded')
    journal = {'schema': 1, 'root': str(root), 'entries': entries}
    raw = (json.dumps(journal, sort_keys=True, indent=2) + '\n').encode()
    write_new(root / '.agentharbor/init-journal.json', raw, private=True)
    return journal


def finish(root, journal, owner='initializer', reason='Initialization finished'):
    raw = bounded(root / '.agentharbor/init-journal.json', private=True)
    receipt = {'schema': 1, 'journal_sha256': digest(raw), 'owner': owner,
               'reason': reason, 'templates': len(journal['entries'])}
    write_new(root / '.agentharbor/init-complete.json',
              (json.dumps(receipt, indent=2) + '\n').encode(), private=True)


def require_linux_state(db):
    if db.execute('PRAGMA application_id').fetchone()[0] != 0:
        raise ValueError('Isolated Windows pilot or foreign state is not a Linux project')
    if db.execute('PRAGMA user_version').fetchone()[0] != 1:
        raise ValueError('Unsupported state schema')


def state_snapshot(root, confined):
    config = bounded(confined(root, '.agentharbor/config.json'))
    parsed = json.loads(config)
    if not isinstance(parsed, dict) or parsed.get('schema_version') != 1:
        raise ValueError('Unknown configuration; preserve for owner review')
    path = confined(root, '.agentharbor/state.sqlite3')
    info = path.lstat()
    if not path.is_file() or path.is_symlink() or info.st_nlink != 1 or info.st_size > MAX_DATABASE:
        raise ValueError('Unknown state database; preserve for owner review')
    if any(Path(str(path) + suffix).exists() or Path(str(path) + suffix).is_symlink()
           for suffix in ('-wal', '-journal', '-shm')):
        raise ValueError('Journal state needs separate owner review; recovery refused')
    with path.open('rb') as handle:
        before = hashlib.file_digest(handle, 'sha256').hexdigest()
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        deadline = time.monotonic() + 2
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        db.execute('PRAGMA trusted_schema=OFF')
        require_linux_state(db)
        if db.execute('PRAGMA quick_check(1)').fetchall() != [('ok',)]:
            raise ValueError('Unsupported or corrupt state; preserve for owner review')
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'tasks', 'events', 'workspaces', 'artifacts'}.issubset(tables):
            raise ValueError('Incomplete state schema; recovery refused')
    with path.open('rb') as handle:
        after = hashlib.file_digest(handle, 'sha256').hexdigest()
    if after != before:
        raise ValueError('State changed during preview; retry after owner review')
    return {'database_sha256': after, 'config_sha256': digest(config)}


def preview(root, source, confined, owner, reason):
    for value in (owner, reason):
        if not isinstance(value, str) or not value.strip() or len(value) > 500 or any(c in value for c in '\n\r'):
            raise ValueError('Owner and reason must be bounded nonempty single lines')
    state = confined(root, '.agentharbor')
    if not state.is_dir() or state.stat().st_uid != os.getuid() or state.stat().st_mode & 0o077:
        raise ValueError('Initialization state must be private and user-owned')
    complete = confined(root, '.agentharbor/init-complete.json')
    if complete.exists():
        raise ValueError('Initialization is already marked complete; no recovery allowed')
    raw = bounded(confined(root, '.agentharbor/init-journal.json'), private=True)
    journal = json.loads(raw)
    if not isinstance(journal, dict) or set(journal) != {'schema', 'root', 'entries'} or journal['schema'] != 1 or journal['root'] != str(root):
        raise ValueError('Unknown initialization journal; preserve for owner review')
    entries = journal['entries']
    templates = {str(p.relative_to(source / 'templates')): p
                 for p in (source / 'templates').rglob('*') if p.is_file()}
    if not isinstance(entries, list) or not entries or len(entries) > 100 or len(entries) != len(templates):
        raise ValueError('Initialization source no longer matches journal')
    seen, files, missing = set(), [], []
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {'path', 'target', 'preserve', 'sha256'} or type(entry['preserve']) is not bool:
            raise ValueError('Unknown initialization entry')
        relative = entry['path']
        if relative not in templates or relative in seen:
            raise ValueError('Initialization source no longer matches journal')
        seen.add(relative)
        src = confined(source, 'templates/' + relative)
        expected = digest(bounded(src))
        target = '.agentharbor/template-candidates/' + relative if entry['preserve'] else relative
        if entry['sha256'] != expected or entry['target'] != target:
            raise ValueError('Initialization source changed; use the original reviewed source')
        dst = confined(root, target)
        if entry['preserve']:
            original = confined(root, relative)
            # Original user files remain authoritative even if edited since the interruption.
            files.append({'path': relative, 'sha256': digest(bounded(original)), 'action': 'preserve'})
        if dst.exists():
            actual = digest(bounded(dst))
            if actual != expected:
                raise ValueError('An initialization target changed; preserve it for owner review')
            files.append({'path': target, 'sha256': actual, 'action': 'keep'})
        else:
            for parent in dst.parents:
                if parent == root:
                    break
                if parent.exists() and not parent.is_dir():
                    raise ValueError('Initialization target parent is not a directory')
            files.append({'path': target, 'sha256': expected, 'action': 'create'})
            missing.append(target)
    snapshot = state_snapshot(root, confined)
    binding = {'root': str(root), 'journal_sha256': digest(raw), 'files': files,
               'state': snapshot, 'owner': owner, 'reason': reason}
    return {'review': digest(json.dumps(binding, sort_keys=True).encode()),
            'missing': missing, 'files': files, 'state': snapshot,
            'owner': owner, 'reason': reason, 'journal': journal,
            'note': 'Creates only missing journaled templates. Database/config and all existing files stay intact.'}


def execute(root, args, source, confined):
    import fcntl
    descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        plan = preview(root, source, confined, args.owner, args.reason)
        if args.action == 'preview-recover':
            return {k: v for k, v in plan.items() if k != 'journal'}
        if args.review != plan['review']:
            raise ValueError('Recovery preview is stale; preview again')
        for target in plan['missing']:
            entry = next(e for e in plan['journal']['entries'] if e['target'] == target)
            raw = bounded(confined(source, 'templates/' + entry['path']))
            if digest(raw) != entry['sha256']:
                raise ValueError('Recovery source changed during apply')
            dst = confined(root, target)
            write_new(dst, raw)
        finish(root, plan['journal'], args.owner, args.reason)
        return {'recovered': True, 'created': plan['missing'], 'database_reinitialized': False,
                'existing_files_overwritten': False, 'owner': args.owner}
    finally:
        os.close(descriptor)
