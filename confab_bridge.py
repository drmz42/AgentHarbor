"""On-demand local session metadata. No external CLI or transcript output."""
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import time

PROVIDERS = ('claude-code', 'codex', 'gemini', 'opencode')
DISABLE_ENV = 'AGENTHARBOR_DISABLE_SESSION_DISCOVERY'
MAX_ENTRIES = 512
MAX_FILES = 96
PREFIX_BYTES = 16 * 1024
REGISTRY_BYTES = 64 * 1024
SECONDS = 2
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
FILE_FLAGS = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
SESSION_ID = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', re.ASCII)
OPENCODE_ID = re.compile(r'ses_[A-Za-z0-9]{8,64}', re.ASCII)
MAX_OPENCODE_DB_BYTES = 256 * 1024 * 1024
SQLITE_STEPS = 200_000


@contextmanager
def directory(path):
    """Open each path component without following symlinks."""
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError('Session storage must be an absolute path')
    fd = os.open('/', DIR_FLAGS)
    try:
        for part in path.parts[1:]:
            child = os.open(part, DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def owned_file(info):
    return (stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
            and info.st_nlink == 1 and not info.st_mode & 0o022)


def prefix(fd, name, limit, since=0, *, first_line=False):
    try:
        file = os.open(name, FILE_FLAGS, dir_fd=fd)
        try:
            info = os.fstat(file)
            if not owned_file(info) or info.st_mtime < since:
                return b'', 0
            if first_line:
                with os.fdopen(file, 'rb', buffering=4096, closefd=False) as handle:
                    return handle.readline(limit), info.st_mtime
            return os.read(file, limit), info.st_mtime
        finally:
            os.close(file)
    except OSError:
        return b'', 0


def object_from_json(raw):
    try:
        value = json.loads(raw)
    except (ValueError, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}


def session_id(raw, provider, project, project_hash):
    # An incomplete record can be a concurrent append or cross the read limit.
    for line in raw.split(b'\n', 16)[:-1]:
        row = object_from_json(line)
        if provider == 'codex':
            if row.get('type') != 'session_meta':
                return None
            meta = row.get('payload')
            if isinstance(meta, dict) and meta.get('cwd') == project:
                return meta.get('id') or meta.get('session_id')
            return None
        if provider == 'gemini':
            return row.get('sessionId') if row.get('projectHash') == project_hash else None
        if row.get('type') in ('user', 'assistant') and row.get('cwd'):
            return row.get('sessionId') if row['cwd'] == project else None
    return None


def locations(provider, project, project_hash, now, days):
    home = Path.home()
    if provider == 'claude-code':
        bucket = re.sub(r'[^A-Za-z0-9-]', '-', project)
        if len(bucket) <= 255:
            yield Path(os.environ.get('CLAUDE_CONFIG_DIR') or home / '.claude') / 'projects' / bucket
    elif provider == 'codex':
        base = Path(os.environ.get('CODEX_HOME') or home / '.codex') / 'sessions'
        for delta in range(days + 2):
            date = now - timedelta(days=delta)
            yield base / date.strftime('%Y/%m/%d')
    else:
        base = Path(os.environ.get('GEMINI_CLI_HOME') or home) / '.gemini'
        yield base / 'tmp' / project_hash / 'chats'
        try:
            with directory(base) as fd:
                raw, _ = prefix(fd, 'projects.json', REGISTRY_BYTES + 1)
        except OSError:
            return
        mapping = object_from_json(raw).get('projects') if len(raw) <= REGISTRY_BYTES else None
        name = mapping.get(project) if isinstance(mapping, dict) else None
        if isinstance(name, str) and re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,199}', name):
            yield base / 'tmp' / name / 'chats'


def database_fingerprint(info):
    if not owned_file(info):
        raise PermissionError
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def pending_transactions(directory_fd, name):
    for suffix in ('-wal', '-journal'):
        try:
            marker = os.stat(name + suffix, dir_fd=directory_fd, follow_symlinks=False)
        except FileNotFoundError:
            continue
        if not owned_file(marker) or marker.st_size:
            return True
    return False


def opencode_sessions(project, since, now, limit, deadline):
    base = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share') / 'opencode'
    configured = os.environ.get('OPENCODE_DB') or 'opencode.db'
    if configured == ':memory:':
        return {}, 'storage_missing'
    path = base / configured
    steps_left = SQLITE_STEPS

    def interrupted():
        nonlocal steps_left
        steps_left -= 1000
        return steps_left <= 0 or time.monotonic() >= deadline

    try:
        with directory(path.parent) as fd:
            # Anchor SQLite's path at a securely opened directory. A private user
            # directory prevents another account replacing the file before connect.
            parent = os.fstat(fd)
            if parent.st_uid != os.getuid() or parent.st_mode & 0o022:
                return {}, 'storage_unavailable'
            with os.fdopen(os.open(path.name, FILE_FLAGS, dir_fd=fd), 'rb') as handle:
                before = database_fingerprint(os.fstat(handle.fileno()))
                if before[2] > MAX_OPENCODE_DB_BYTES:
                    return {}, 'database_too_large'
                if pending_transactions(fd, path.name):
                    return {}, 'database_busy'
                if time.monotonic() >= deadline:
                    return {}, 'scan_limit'
                # immutable bypasses locking and sidecar creation. Discard
                # the result if the file changed or a transaction appeared.
                uri = f'file:/proc/self/fd/{handle.fileno()}?mode=ro&immutable=1'
                with closing(sqlite3.connect(uri, uri=True, timeout=0)) as db:
                    db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1024 * 1024)
                    db.set_progress_handler(interrupted, 1000)
                    db.execute('PRAGMA trusted_schema=OFF')
                    db.execute('PRAGMA cache_size=-1024')
                    db.execute('PRAGMA temp_store=MEMORY')
                    table = db.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' "
                        "AND name IN ('session_v2', 'session') ORDER BY name DESC LIMIT 1"
                    ).fetchone()
                    if not table:
                        return {}, 'unsupported_schema'
                    rows = db.execute(
                        f"SELECT id, time_updated FROM {table[0]} "
                        "WHERE directory COLLATE BINARY = ? AND typeof(time_updated) = 'integer' "
                        "AND time_updated BETWEEN ? AND ? AND typeof(id) = 'text' "
                        "AND length(id) BETWEEN 12 AND 68 "
                        "AND id GLOB 'ses_*' AND substr(id, 5) NOT GLOB '*[^A-Za-z0-9]*' "
                        "ORDER BY time_updated DESC, id LIMIT ?",
                        (project, int(since * 1000), int(now * 1000), limit + 1),
                    ).fetchall()
                after = os.stat(path.name, dir_fd=fd, follow_symlinks=False)
                if pending_transactions(fd, path.name) or before != database_fingerprint(after):
                    return {}, 'database_busy'
    except FileNotFoundError:
        return {}, 'storage_missing'
    except (OSError, ValueError):
        return {}, 'storage_unavailable'
    except sqlite3.Error as exc:
        if getattr(exc, 'sqlite_errorcode', None) == sqlite3.SQLITE_INTERRUPT:
            return {}, 'scan_limit'
        return {}, 'storage_unavailable'
    return {identity: updated / 1000 for identity, updated in rows if OPENCODE_ID.fullmatch(identity)}, 'ok'


def result_for(provider, days, limit, sessions, scan_limited, storage_status=None):
    recent = sorted(sessions.items(), key=lambda pair: (-pair[1], pair[0]))
    result = {'enabled': True, 'provider': provider, 'days': days,
              'scan_limited': scan_limited, 'more_matches': len(recent) > limit,
              'sessions': [{'id': session, 'modified_at': datetime.fromtimestamp(
                  modified, timezone.utc).isoformat(timespec='seconds')}
                  for session, modified in recent[:limit]]}
    if storage_status is not None:
        result['storage_status'] = storage_status
    return result


def local_sessions(root, provider, days=7, limit=10):
    if provider not in PROVIDERS or not 1 <= days <= 30 or not 1 <= limit <= 20:
        raise ValueError('Expected a supported provider, 1–30 days and 1–20 results')
    if os.environ.get(DISABLE_ENV) == '1':
        return {'enabled': False, 'provider': provider, 'sessions': []}
    if not root.is_dir() or root == Path('/'):
        raise ValueError('Choose an existing project directory')
    project = str(root)
    now = datetime.now(timezone.utc)
    since = now.timestamp() - days * 86400
    deadline = time.monotonic() + SECONDS
    if provider == 'opencode':
        sessions, status = opencode_sessions(project, since, now.timestamp(), limit, deadline)
        return result_for(provider, days, limit, sessions,
                          status in ('scan_limit', 'database_too_large'), status)
    project_hash = hashlib.sha256(os.fsencode(project)).hexdigest()
    entries_left, files_left = MAX_ENTRIES, MAX_FILES
    sessions = {}
    for path in dict.fromkeys(locations(provider, project, project_hash, now, days)):
        if not entries_left or not files_left or time.monotonic() >= deadline:
            break
        try:
            with directory(path) as fd, os.scandir(fd) as entries:
                candidates = []
                for entry in entries:
                    if not entries_left or time.monotonic() >= deadline:
                        break
                    entries_left -= 1
                    name = entry.name
                    if not name.endswith('.jsonl') or (
                            provider != 'claude-code' and not name.startswith(
                                'rollout-' if provider == 'codex' else 'session-')):
                        continue
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if stat.S_ISREG(info.st_mode) and info.st_mtime >= since:
                        candidates.append((info.st_mtime, name))
                for _, name in sorted(candidates, reverse=True):
                    if not files_left or time.monotonic() >= deadline:
                        break
                    files_left -= 1
                    raw, modified = prefix(fd, name, PREFIX_BYTES, since, first_line=provider == 'codex')
                    identity = session_id(raw, provider, project, project_hash)
                    if isinstance(identity, str) and SESSION_ID.fullmatch(identity):
                        sessions[identity] = max(sessions.get(identity, 0), modified)
        except OSError:
            continue
    return result_for(provider, days, limit, sessions,
                      not entries_left or not files_left or time.monotonic() >= deadline)
