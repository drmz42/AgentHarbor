"""On-demand local session metadata. No external CLI or transcript output."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time

PROVIDERS = ('claude-code', 'codex', 'gemini')
DISABLE_ENV = 'AGENTHARBOR_DISABLE_SESSION_DISCOVERY'
MAX_ENTRIES = 512
MAX_FILES = 96
PREFIX_BYTES = 16 * 1024
REGISTRY_BYTES = 64 * 1024
SECONDS = 2
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
FILE_FLAGS = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
SESSION_ID = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', re.ASCII)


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


def prefix(fd, name, limit, since=0):
    try:
        file = os.open(name, FILE_FLAGS, dir_fd=fd)
        try:
            info = os.fstat(file)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_nlink != 1 or info.st_mode & 0o022 or info.st_mtime < since):
                return b'', 0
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


def local_sessions(root, provider, days=7, limit=10):
    if provider not in PROVIDERS or not 1 <= days <= 30 or not 1 <= limit <= 20:
        raise ValueError('Expected a supported provider, 1–30 days and 1–20 results')
    if os.environ.get(DISABLE_ENV) == '1':
        return {'enabled': False, 'provider': provider, 'sessions': []}
    if not root.is_dir() or root == Path('/'):
        raise ValueError('Choose an existing project directory')
    project = str(root)
    project_hash = hashlib.sha256(os.fsencode(project)).hexdigest()
    now = datetime.now(timezone.utc)
    since = now.timestamp() - days * 86400
    deadline = time.monotonic() + SECONDS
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
                    raw, modified = prefix(fd, name, PREFIX_BYTES, since)
                    identity = session_id(raw, provider, project, project_hash)
                    if isinstance(identity, str) and SESSION_ID.fullmatch(identity):
                        sessions[identity] = max(sessions.get(identity, 0), modified)
        except OSError:
            continue
    recent = sorted(sessions.items(), key=lambda pair: (-pair[1], pair[0]))
    return {'enabled': True, 'provider': provider, 'days': days,
            'scan_limited': not entries_left or not files_left or time.monotonic() >= deadline,
            'more_matches': len(recent) > limit,
            'sessions': [{'id': session, 'modified_at': datetime.fromtimestamp(
                modified, timezone.utc).isoformat(timespec='seconds')}
                for session, modified in recent[:limit]]}
