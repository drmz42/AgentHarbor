"""Bounded registered-artifact discovery. No deletion or recipe execution."""
from contextlib import closing
import os
import re
from pathlib import Path
import stat
import subprocess
import time

MAX_ENTRIES = 2000


def overlap(first, second):
    return first == second or first in second.parents or second in first.parents


def mount_points():
    try:
        with Path('/proc/self/mountinfo').open('rb') as handle:
            raw = handle.read(2 * 1024 * 1024 + 1)
        if not raw or len(raw) > 2 * 1024 * 1024:
            return None
        result = set()
        for line in raw.decode().splitlines():
            fields = line.split()
            if len(fields) < 7 or '-' not in fields:
                return None
            value = re.sub(r'\\([0-7]{3})', lambda match: chr(int(match[1], 8)), fields[4])
            result.add(Path(value))
        return result
    except (OSError, UnicodeError):
        return None


def measure(path, project_device, budget, base=None, mounts=None):
    result = {'bytes': 0, 'entries': 0, 'oldest_mtime': None, 'complete': True,
              'symlinks': 0, 'mount_boundaries': 0, 'sensitive_markers': 0}
    mounts = mount_points() if mounts is None else mounts
    def inspect(location, info):
        if budget['left'] <= 0 or time.monotonic() > budget['deadline']:
            result['complete'] = False
            return False
        budget['left'] -= 1; result['entries'] += 1
        name = location.name.casefold()
        if (name.startswith('.env') or name in ('.ssh', '.agentharbor', '.git')
                or name.endswith(('.key', '.pem', '.sqlite', '.sqlite3', '.db'))
                or 'backup' in name or name.startswith(('id_rsa', 'id_ed25519'))):
            result['sensitive_markers'] += 1
        if stat.S_ISLNK(info.st_mode):
            result['symlinks'] += 1
            return False
        if info.st_dev != project_device or (mounts is not None and location in mounts):
            result['mount_boundaries'] += 1
            return False
        if stat.S_ISREG(info.st_mode):
            result['bytes'] += info.st_size
            result['oldest_mtime'] = info.st_mtime if result['oldest_mtime'] is None else min(result['oldest_mtime'], info.st_mtime)
            return False
        if not stat.S_ISDIR(info.st_mode) or mounts is None:
            result['complete'] = False
            return False
        return True
    def walk(parent_fd, name, location, depth):
        info = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        if not inspect(location, info):
            return
        if depth >= 32:
            result['complete'] = False
            return
        descriptor = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
        try:
            if os.fstat(descriptor).st_ino != info.st_ino or os.fstat(descriptor).st_dev != info.st_dev:
                result['complete'] = False; return
            with os.scandir(descriptor) as entries:
                for entry in entries:
                    if budget['left'] <= 0 or time.monotonic() > budget['deadline']:
                        result['complete'] = False; break
                    try:
                        walk(descriptor, entry.name, location / entry.name, depth + 1)
                    except OSError:
                        result['complete'] = False
        finally:
            os.close(descriptor)
    anchor = base if base is not None else path.parent
    descriptor = None
    try:
        relative = path.relative_to(anchor)
        if not relative.parts or '..' in relative.parts:
            raise ValueError('Expected a confined artifact path')
        descriptor = os.open(anchor, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        for part in relative.parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
            os.close(descriptor); descriptor = child
        walk(descriptor, relative.name, path, 0)
    except (OSError, ValueError):
        result['complete'] = False
    finally:
        if descriptor is not None:
            os.close(descriptor)
    return result


def tracked(root, relative):
    try:
        result = subprocess.run(['/usr/bin/git', '-c', 'core.fsmonitor=false', '-c', 'core.untrackedCache=false', '--literal-pathspecs', '-C', str(root),
                                 'ls-files', '--error-unmatch', '--', relative],
                                env={'PATH': '/usr/bin:/bin', 'LANG': 'C', 'LC_ALL': 'C',
                                     'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_CONFIG_NOSYSTEM': '1'},
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=2)
        return 'tracked' if result.returncode == 0 else 'not-tracked' if result.returncode == 1 else 'unknown'
    except (OSError, subprocess.SubprocessError):
        return 'unknown'


def process_usage(paths, proc=Path('/proc')):
    result = {'complete': True, 'checked': 0, 'matches': {str(path): [] for path in paths}}
    if not paths:
        return result
    deadline = time.monotonic() + 2
    descriptors = 0
    try:
        with os.scandir(proc) as entries:
            for entry in entries:
                if not entry.name.isdigit():
                    continue
                if result['checked'] >= 2000 or time.monotonic() > deadline:
                    result['complete'] = False; break
                result['checked'] += 1
                process = Path(entry.path)
                locations = []
                try:
                    locations.append(Path(os.readlink(process / 'cwd').removesuffix(' (deleted)')))
                    with os.scandir(process / 'fd') as handles:
                        for index, handle in enumerate(handles):
                            if index >= 256 or descriptors >= 20000 or time.monotonic() > deadline:
                                result['complete'] = False; break
                            descriptors += 1
                            try:
                                target = os.readlink(handle.path)
                            except FileNotFoundError:
                                continue
                            if target.startswith('/'):
                                locations.append(Path(target.removesuffix(' (deleted)')))
                    for path in paths:
                        if any(location == path or path in location.parents for location in locations):
                            hits = result['matches'][str(path)]
                            if len(hits) < 20:
                                hits.append(int(entry.name))
                except FileNotFoundError:
                    if process.exists():
                        result['complete'] = False
                except OSError:
                    result['complete'] = False
    except OSError:
        result['complete'] = False
    return result


def discover(root, args, confined, database):
    with closing(database(root)) as db:
        artifacts = [dict(row) for row in db.execute('SELECT * FROM artifacts ORDER BY path LIMIT ?', (args.limit + 1,))]
        workspaces = [Path(row[0]) for row in db.execute('SELECT path FROM workspaces LIMIT 1001')]
    omitted = len(artifacts) > args.limit
    artifacts = artifacts[:args.limit]
    budget = {'left': MAX_ENTRIES, 'deadline': time.monotonic() + 3}
    records, paths = [], []
    device = root.stat().st_dev
    for artifact in artifacts:
        record = {'path': artifact['path'], 'policy': artifact['policy'], 'owner': artifact['owner'],
                  'release_when': artifact['release_when'], 'deletion_eligible': False}
        try:
            path = confined(root, artifact['path'])
            record['exists'] = path.exists()
            record['workspace_protected'] = any(overlap(path, workspace) for workspace in workspaces)
            record['workspace_coverage_complete'] = len(workspaces) <= 1000
            record['git'] = tracked(root, artifact['path'])
            if record['exists']:
                record['size'] = measure(path, device, budget, base=root)
                paths.append(path)
        except (ValueError, OSError):
            record['inspection'] = 'unsafe-or-unavailable; preserved'
        records.append(record)
    processes = process_usage(paths)
    for record in records:
        path = root / record['path']
        record['process_ids'] = processes['matches'].get(str(path), [])
        record['process_inspection_complete'] = processes['complete']
    return {'mode': 'report-only', 'artifacts': records, 'more_registered_artifacts': omitted,
            'entry_budget': MAX_ENTRIES, 'processes_checked': processes['checked'],
            'process_scope': 'visible cwd/fd metadata only; not proof of inactivity',
            'deletion_supported': False,
            'note': 'Metadata, recipes, size/age and absent process matches never prove disposability. No files or services changed.'}
