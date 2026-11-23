"""Secrets registry: find secret-looking files on the host and compare them with a reviewed map.

The map (JSON, paths only, never values) gives every secret file one way back after a lost host:
escrow, backup, reissue, offline, external or stale. `secrets inventory` walks the host, never opens a
file and reports paths the map does not cover and registered files that are gone. Findings carry path,
owner, mode and size only. The scan is name-based: it cannot prove that no other secret exists.
"""
import fnmatch
import json
import os
from pathlib import Path
import pwd
import re
import stat

SCHEMA = 1
RESTORE = {
    'escrow': 'an encrypted copy the operator can restore (name the backup in the note)',
    'backup': 'another verified backup already holds it',
    'reissue': 'issue a new one (certificate, login, session key, token)',
    'offline': 'the owner keeps it offline; never uploaded (wallet keys, backup bootstrap)',
    'external': 'another operator owns it',
    'stale': 'an old copy; delete after review and owner approval',
}
SECRET_NAME = re.compile(
    r'(^\.env(\..+)?$|\.env(\..+)?$|token|secret|passw(or)?d|credential|htpasswd|keypair|deploy[_-]?key|privkey'
    r'|^id_(rsa|ed25519|ecdsa|dsa)[^.]*$|_(ed25519|rsa|ecdsa)$|_key$|_deploy$|\.key$|\.pem$|\.p12$|\.pfx$|\.keystore$|\.jks$'
    r'|^rclone\.conf$|^\.netrc$|^\.pgpass$|^auth\.json$)', re.I)
NOT_SECRET_NAME = re.compile(
    r'(\.pub|\.example|\.example\..*|\.sample|\.template|\.dist|\.(sh|bash|py|pyc|js|mjs|cjs|ts|tsx|jsx|md|html|css|map|txt'
    r'|svg|png|jpg|webp|lock|toml|rs|go|kt|java|c|h|service|timer|sql|conf|ini|yml|yaml|json\.example)'
    r'|^(fullchain|chain|cert)\d*\.pem|^secrets-(map|inventory-seen)\.json)$', re.I)
ALWAYS_SECRET = {'rclone.conf', '.netrc', '.pgpass'}
SSH_PUBLIC = {'known_hosts', 'known_hosts.old', 'config', 'authorized_keys', 'authorized_keys2', 'environment'}
DEFAULT_ROOTS = ('/etc', '/root', '/srv', '/opt', '/var/lib', '/var/backups', '/var/www', '/home', '/usr/local/etc')
PRUNE_NAMES = {'node_modules', '.git', '.worktrees', '__pycache__', '.cache', '.npm', '.cargo', '.rustup', '.gradle',
               'site-packages', 'dist', 'build', '.venv', 'venv'}
PRUNE_PATHS = ('/var/lib/docker', '/var/lib/containerd', '/var/lib/snapd', '/var/lib/apt', '/var/lib/dpkg', '/etc/ssl',
               '/var/lib/ucf', '/var/lib/systemd', '/var/lib/PackageKit', '/var/lib/fwupd')
MAX_DEPTH = 7
MAX_FINDINGS = 5000


def is_secret_name(name):
    return name in ALWAYS_SECRET or (bool(SECRET_NAME.search(name)) and not NOT_SECRET_NAME.search(name))


def _pruned(path):
    return any(path == p or path.startswith(p + '/') for p in PRUNE_PATHS)


def scan(roots=DEFAULT_ROOTS, max_depth=MAX_DEPTH):
    """Secret-looking regular files under the roots and the number of directories that could not be read.
    Never opens a file and never follows links."""
    found, unreadable = [], []
    for root in roots:
        root = os.path.abspath(root)
        base_depth = root.rstrip('/').count('/')
        for current, dirs, files in os.walk(root, followlinks=False, onerror=lambda error: unreadable.append(error.filename)):
            if _pruned(current) or current.count('/') - base_depth >= max_depth:
                dirs[:] = []
                continue
            dirs[:] = sorted(d for d in dirs if d not in PRUNE_NAMES and not _pruned(os.path.join(current, d)))
            in_ssh = os.path.basename(current) == '.ssh'
            for name in sorted(files):
                if not (is_secret_name(name) or (in_ssh and name not in SSH_PUBLIC and not name.endswith('.pub'))):
                    continue
                path = os.path.join(current, name)
                try:
                    info = os.lstat(path)
                except OSError:
                    continue
                if not stat.S_ISREG(info.st_mode):
                    continue
                try:
                    owner = pwd.getpwuid(info.st_uid).pw_name
                except KeyError:
                    owner = str(info.st_uid)
                found.append({'path': path, 'owner': owner, 'mode': '%04o' % stat.S_IMODE(info.st_mode), 'bytes': info.st_size})
                if len(found) >= MAX_FINDINGS:
                    return found, len(unreadable), True
    return found, len(unreadable), False


def load_map(path):
    """Validated map: schemaVersion 1, `secrets` entries with an absolute path and a known restore class."""
    data = json.loads(Path(path).read_text())
    if not isinstance(data, dict) or data.get('schemaVersion') != SCHEMA or not isinstance(data.get('secrets'), list):
        raise ValueError('secrets map needs schemaVersion 1 and a secrets list')
    classes = data.get('restore') or RESTORE
    if not isinstance(classes, dict) or not set(classes) <= set(RESTORE):
        raise ValueError('secrets map restore classes must be among: ' + ', '.join(RESTORE))
    seen = set()
    for entry in data['secrets']:
        where = str(entry.get('path')) if isinstance(entry, dict) else str(entry)
        if not isinstance(entry, dict) or entry.get('restore') not in classes:
            raise ValueError('secrets map entry needs a known restore class: ' + where)
        path = entry.get('path')
        if not isinstance(path, str) or not path.startswith('/') or '..' in path.split('/'):
            raise ValueError('secrets map entry path must be absolute: ' + where)
        if entry['restore'] == 'escrow' and (path.endswith('/') or any(c in path for c in '*?[')):
            raise ValueError('escrow entries name single files: ' + path)
        if path in seen:
            raise ValueError('secrets map path listed twice: ' + path)
        seen.add(path)
        for key, pattern in (('owner', r'[a-z_][a-z0-9_-]*'), ('group', r'[a-z_][a-z0-9_-]*'), ('mode', r'0[0-7]{3}')):
            if key in entry and not (isinstance(entry[key], str) and re.fullmatch(pattern, entry[key])):
                raise ValueError('secrets map entry has an invalid %s: %s' % (key, path))
        if 'required' in entry and not isinstance(entry['required'], bool):
            raise ValueError('secrets map entry required must be true or false: ' + path)
    ignore = data.get('ignore', [])
    if not isinstance(ignore, list) or not all(isinstance(p, str) and p.startswith('/') for p in ignore):
        raise ValueError('secrets map ignore must be a list of absolute globs')
    return data


def matches(path, pattern):
    """Exact path, directory prefix (pattern ends in /) or glob (* also crosses /)."""
    glob = any(c in pattern for c in '*?[')
    if pattern.endswith('/'):
        return fnmatch.fnmatchcase(path, pattern + '*') if glob else path.startswith(pattern)
    return fnmatch.fnmatchcase(path, pattern) if glob else path == pattern


def covered(path, data):
    """The first map entry that covers the path, an ignore marker, or None."""
    for entry in data['secrets']:
        if matches(path, entry['path']):
            return entry
    for pattern in data.get('ignore', []):
        if fnmatch.fnmatchcase(path, pattern):
            return {'restore': 'ignore', 'path': pattern}
    return None


def coverage(scanned, data, exists=os.path.exists):
    """Pure: unregistered secret-looking files and registered single files (not stale) that are gone."""
    unregistered = [item for item in scanned if covered(item['path'], data) is None]
    missing = sorted(entry['path'] for entry in data['secrets']
                     if entry['restore'] not in ('stale',) and not entry['path'].endswith('/')
                     and not any(c in entry['path'] for c in '*?[') and not exists(entry['path']))
    classes = {}
    for item in scanned:
        entry = covered(item['path'], data)
        name = entry['restore'] if entry else 'unregistered'
        classes[name] = classes.get(name, 0) + 1
    return {'unregistered': unregistered, 'missing': missing, 'classes': dict(sorted(classes.items()))}


def _write_private(path, text):
    path = Path(path)
    tmp = path.with_name(path.name + '.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as handle:
        handle.write(text)
    os.replace(tmp, path)


def inventory(roots=None, map_path=None, state_path=None):
    """`secrets inventory`: the scan, and with a map its coverage. With a state file, `new` lists unregistered
    paths not reported before (for a daily timer that should speak once per new file)."""
    found, unreadable, truncated = scan(tuple(roots or DEFAULT_ROOTS))
    result = {'roots': list(roots or DEFAULT_ROOTS), 'found': len(found), 'unreadable_dirs': unreadable,
              'truncated': truncated, 'values_shown': False}
    if unreadable:
        result['note'] = 'Some directories were unreadable; run as root to see every secret file.'
    if map_path is None:
        result['files'] = found
        result['ok'] = True
        return result
    report = coverage(found, load_map(map_path))
    result.update(report)
    if state_path is not None:
        state = Path(state_path)
        known = set(json.loads(state.read_text())) if state.exists() else set()
        current = {item['path'] for item in report['unregistered']}
        result['new'] = sorted(current - known)
        _write_private(state, json.dumps(sorted(known | current)) + '\n')
    result['ok'] = not report['unregistered'] and not report['missing'] and not truncated
    return result
