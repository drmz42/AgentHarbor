"""Bounded local metadata adapters and reviewed private registry updates."""
import copy
from datetime import datetime, timezone
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import platform
import re
import selectors
import shutil
import socket
import stat
import subprocess
import time
import uuid

LIMIT = 2000
MAX_BYTES = 4 * 1024 * 1024
FIELDS = {
    'host': {'id', 'platform', 'kernel', 'architecture', 'cpu_count', 'memory_total_mib'},
    'services': {'id', 'load', 'active', 'sub', 'unit_file_state', 'preset'},
    'timers': {'id', 'activates', 'next', 'last'},
    'mounts': {'id', 'target', 'fstype'},
    'block_devices': {'id', 'type', 'size_bytes', 'mountpoints'},
    'tools': {'id', 'path', 'version'},
    'packages': {'id', 'version'},
    'projects': {'id', 'markers'},
    'containers': {'id', 'names', 'image', 'state'},
}
FIELDS['user_services'] = FIELDS['services']
FIELDS['user_timers'] = FIELDS['timers']
MARKERS = ('.git', '.agentharbor', 'package.json', 'pyproject.toml', 'Cargo.toml', 'go.mod', 'pom.xml', 'composer.json')
SKIP_DIRS = {'.git', '.ssh', '.agentharbor', 'node_modules', 'dist', '__pycache__', '.venv', 'backups'}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


SYSTEM_PATH = '/usr/sbin:/usr/bin:/sbin:/bin'


def trusted_binary(name, search_path=SYSTEM_PATH):
    value = shutil.which(name, path=search_path)
    if not value:
        raise OSError('Metadata tool unavailable')
    path = Path(value).resolve()
    info = path.stat()
    if (info.st_uid != 0 or info.st_mode & 0o022 or not path.is_file()
            or str(path.parent) not in search_path.split(':')):
        raise OSError('Metadata tool is outside trusted system paths')
    return str(path)


def command(name, *args):
    """No shell, remote target or inherited credential environment; bounded output/time."""
    env = {'PATH': SYSTEM_PATH, 'LC_ALL': 'C',
           'SYSTEMD_PAGER': '', 'SYSTEMD_COLORS': '0',
           'DBUS_SYSTEM_BUS_ADDRESS': 'unix:path=/run/dbus/system_bus_socket'}
    if '--user' in args:
        env['XDG_RUNTIME_DIR'] = '/run/user/' + str(os.getuid())
        env['DBUS_SESSION_BUS_ADDRESS'] = 'unix:path=' + env['XDG_RUNTIME_DIR'] + '/bus'
    return read_command([trusted_binary(name), *args], env, timeout=10)


def read_command(argv, env, *, timeout, empty_result_line=None):
    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE if empty_result_line else subprocess.DEVNULL, env=env)
    output = bytearray()
    errors = bytearray()
    deadline = time.monotonic() + timeout
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ, output)
            if process.stderr is not None:
                selector.register(process.stderr, selectors.EVENT_READ, errors)
            while selector.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError('Metadata collection timed out')
                for key, _ in selector.select(remaining):
                    data = os.read(key.fd, 65536)
                    if not data:
                        selector.unregister(key.fileobj)
                        continue
                    key.data.extend(data)
                    if len(output) + len(errors) > MAX_BYTES:
                        raise ValueError('Metadata output exceeds budget')
        status = process.wait(timeout=max(0.1, deadline - time.monotonic()))
        if status == 1 and empty_result_line and not output:
            if errors.rstrip(b'\n').rsplit(b'\n', 1)[-1] == empty_result_line:
                return ''
        if status != 0:
            raise OSError('Metadata command failed')
        return output.decode('utf-8')
    finally:
        process.stdout.close()
        if process.stderr is not None:
            process.stderr.close()
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)


def section(items, status='complete', reason=None):
    items = sorted(items, key=lambda item: item['id'])
    truncated = len(items) > LIMIT
    result = {'status': 'partial' if truncated else status, 'items': items[:LIMIT]}
    if reason:
        result['reason'] = reason
    if truncated:
        result['reason'] = 'entry-budget'
    return result


def collect(adapter):
    try:
        return adapter()
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, http.client.HTTPException):
        return section([], 'unavailable', 'adapter-unavailable-or-invalid')


def host():
    memory = None
    for line in Path('/proc/meminfo').read_text().splitlines():
        if line.startswith('MemTotal:'):
            memory = int(line.split()[1]) // 1024
    return section([{'id': 'local-host', 'platform': platform.system(), 'kernel': platform.release(),
                     'architecture': platform.machine(), 'cpu_count': os.cpu_count(), 'memory_total_mib': memory}])


def services(manager='--system'):
    rows = {}; complete = True
    try:
        for line in command('systemctl', manager, 'list-unit-files', '--type=service', '--no-pager', '--no-legend').splitlines():
            fields = line.split()
            if fields and fields[0].endswith('.service'):
                rows[fields[0]] = {'id': fields[0], 'unit_file_state': fields[1],
                                  'preset': fields[2] if len(fields) > 2 else None}
    except (OSError, ValueError, subprocess.SubprocessError):
        complete = False
    try:
        units = json.loads(command('systemctl', manager, 'list-units', '--type=service', '--all', '--no-pager', '--output=json'))
        for item in units:
            unit = item['unit']; row = rows.setdefault(unit, {'id': unit})
            row.update({key: item.get(key) for key in ('load', 'active', 'sub')})
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        complete = False
    return section(list(rows.values()), 'complete' if complete else 'partial' if rows else 'unavailable')


def timers(manager='--system'):
    items = json.loads(command('systemctl', manager, 'list-timers', '--all', '--no-pager', '--output=json'))
    return section([{'id': item['unit'], 'activates': item.get('activates'),
                     'next': item.get('next'), 'last': item.get('last')} for item in items])


def mounts():
    data = json.loads(command('findmnt', '--json', '--list', '--output', 'ID,TARGET,FSTYPE'))
    return section([{'id': 'mount:' + str(item['id']), 'target': item['target'], 'fstype': item.get('fstype')}
                    for item in data['filesystems']])


def blocks():
    data = json.loads(command('lsblk', '--json', '--bytes', '--output', 'NAME,TYPE,SIZE,MOUNTPOINTS'))
    rows = []
    def walk(items, depth=0):
        if depth > 8:
            raise ValueError('Device nesting exceeds budget')
        for item in items:
            rows.append({'id': item['name'], 'type': item['type'], 'size_bytes': int(item['size']),
                         'mountpoints': [p for p in item.get('mountpoints', []) if p is not None]})
            if item.get('children'):
                walk(item['children'], depth + 1)
    walk(data['blockdevices'])
    # The same mapper device may appear under multiple physical parents.
    return section(list({row['id']: row for row in rows}.values()))


def tools():
    rows = []
    for name in ('git', 'python3', 'node', 'npm', 'docker', 'systemctl', 'bash', 'nginx', 'psql', 'make', 'gcc', 'go', 'rustc'):
        path = shutil.which(name)
        if not path:
            continue
        version = None
        try:
            if Path(path).resolve() == Path(trusted_binary(name)):
                text = command(name, '--version')
                version = text.splitlines()[0][:200] if text.splitlines() else None
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        rows.append({'id': name, 'path': path, 'version': version})
    return section(rows)


def packages():
    if shutil.which('dpkg-query', path='/usr/bin:/bin'):
        text = command('dpkg-query', '-W', '-f=${binary:Package}\t${Version}\t${db:Status-Status}\n')
        return section([{'id': name, 'version': version} for name, version, status in
                        (line.split('\t', 2) for line in text.splitlines() if line) if status == 'installed'])
    elif shutil.which('rpm', path='/usr/bin:/bin'):
        text = command('rpm', '-qa', '--queryformat', '%{NAME}\t%{VERSION}-%{RELEASE}\n')
    else:
        return section([], 'unavailable', 'package-manager-unavailable')
    return section([{'id': name, 'version': version} for name, version in
                    (line.split('\t', 1) for line in text.splitlines() if line)])


def projects(roots):
    if not roots:
        return section([], 'unavailable', 'no-project-roots-configured')
    rows = {}; visited = 0; partial = False
    for root_value in roots:
        root = Path(root_value).absolute()
        if root.is_symlink() or root in (Path('/'), Path('/proc'), Path('/sys'), Path('/dev'), Path('/run'), Path('/etc')):
            partial = True; continue
        stack = [(root, 0)]
        while stack:
            path, depth = stack.pop(); visited += 1
            if visited > LIMIT:
                return section(list(rows.values()), 'partial', 'directory-budget')
            try:
                if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
                    partial = True; continue
                markers = [name for name in MARKERS if (path / name).exists() and not (path / name).is_symlink()]
                if markers:
                    rows[str(path)] = {'id': str(path), 'markers': markers}
                    continue
                if depth < 2:
                    with os.scandir(path) as entries:
                        for entry in entries:
                            visited += 1
                            if visited > LIMIT:
                                return section(list(rows.values()), 'partial', 'directory-entry-budget')
                            if entry.name.startswith('.') or entry.name in SKIP_DIRS:
                                continue
                            if entry.is_dir(follow_symlinks=False):
                                stack.append((Path(entry.path), depth + 1))
                else:
                    partial = True
            except OSError:
                partial = True
    return section(list(rows.values()), 'partial' if partial else 'complete')


class LocalDocker(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect('/var/run/docker.sock')


def containers():
    connection = LocalDocker('localhost', timeout=5)
    try:
        def request(path):
            connection.request('GET', path)
            response = connection.getresponse()
            if response.status != 200:
                raise OSError('Local Docker API unavailable')
            data = response.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise ValueError('Container response exceeds budget')
            return json.loads(data)
        version = request('/version').get('ApiVersion', '')
        if not isinstance(version, str) or not re.fullmatch(r'\d+\.\d+', version):
            raise ValueError('Invalid local Docker API version')
        items = request('/v' + version + '/containers/json?all=true')
        return section([{'id': item['Id'], 'names': item.get('Names', [])[:20],
                         'image': item.get('Image'), 'state': item.get('State')} for item in items])
    finally:
        connection.close()


def scan(roots=(), include_containers=False):
    adapters = {'host': host, 'services': services, 'timers': timers, 'mounts': mounts,
                'block_devices': blocks, 'tools': tools, 'packages': packages,
                'projects': lambda: projects(roots),
                'user_services': lambda: services('--user'), 'user_timers': lambda: timers('--user')}
    report = {'schema_version': 1, 'collected_at': datetime.now(timezone.utc).isoformat(),
              'scope': 'local allowlisted metadata; no remote discovery or recursive file-content reads',
              'sections': {name: collect(adapter) for name, adapter in adapters.items()}}
    report['sections']['containers'] = collect(containers) if include_containers else section([], 'unavailable', 'not-requested')
    try:
        boot_scope = hashlib.sha256(Path('/proc/sys/kernel/random/boot_id').read_bytes()).hexdigest()
        namespace_scope = hashlib.sha256(os.readlink('/proc/self/ns/mnt').encode()).hexdigest()
    except OSError:
        boot_scope = None
        namespace_scope = None
    for name, value in report['sections'].items():
        context = {'local_boot': boot_scope, 'mount_namespace': namespace_scope, 'section': name}
        if name == 'projects':
            context['roots'] = sorted(str(Path(root).absolute()) for root in roots)
            context['max_depth'] = 2
        if name == 'tools':
            context['path_digest'] = hashlib.sha256(os.environ.get('PATH', '').encode()).hexdigest()
        if name.startswith('user_'):
            context['uid'] = os.getuid()
        value['scope_id'] = digest(context) if boot_scope else None
    report['snapshot_id'] = digest(report)
    if len(json.dumps(report).encode()) > MAX_BYTES:
        raise ValueError('Global inventory snapshot exceeds budget')
    validate_snapshot(report)
    return report


def validate_snapshot(report):
    if (not isinstance(report, dict)
            or set(report) != {'schema_version', 'collected_at', 'scope', 'sections', 'snapshot_id'}
            or not isinstance(report.get('sections'), dict)
            or report.get('schema_version') != 1 or set(report.get('sections', {})) != set(FIELDS)):
        raise ValueError('Unsupported inventory snapshot schema')
    if not isinstance(report['collected_at'], str) or not isinstance(report['scope'], str):
        raise ValueError('Invalid snapshot timestamp or scope')
    date = datetime.fromisoformat(report['collected_at'])
    if date.tzinfo is None:
        raise ValueError('Snapshot observation timestamp needs a timezone')
    plain = copy.deepcopy(report); snapshot_id = plain.pop('snapshot_id', None)
    if digest(plain) != snapshot_id:
        raise ValueError('Snapshot content does not match its identity')
    for name, value in report['sections'].items():
        if (not isinstance(value, dict) or set(value) - {'status', 'items', 'reason', 'scope_id'}
                or value.get('status') not in ('complete', 'partial', 'unavailable')
                or not isinstance(value.get('items'), list) or len(value['items']) > LIMIT):
            raise ValueError('Invalid section status or budget')
        if value.get('scope_id') is not None and (not isinstance(value['scope_id'], str) or len(value['scope_id']) != 64):
            raise ValueError('Invalid observation scope identity')
        seen = set()
        for row in value['items']:
            if (not isinstance(row, dict) or set(row) - FIELDS[name] or not isinstance(row.get('id'), str)
                    or not 1 <= len(row['id']) <= 2048 or row['id'] in seen):
                raise ValueError('Invalid, unexpected or duplicate inventory fields')
            for key, field in row.items():
                if field is None:
                    continue
                if key in ('markers', 'mountpoints', 'names'):
                    if not isinstance(field, list) or len(field) > 100 or any(not isinstance(v, str) or len(v) > 2048 for v in field):
                        raise ValueError('Invalid inventory list value')
                    if key == 'markers' and set(field) - set(MARKERS):
                        raise ValueError('Unknown project marker')
                elif key in ('cpu_count', 'memory_total_mib', 'size_bytes', 'next', 'last'):
                    if isinstance(field, bool) or not isinstance(field, int) or field < 0:
                        raise ValueError('Invalid numeric inventory field')
                elif not isinstance(field, str) or len(field) > 2048:
                    raise ValueError('Invalid inventory string value')
            seen.add(row['id'])
    return report


def store(root, create=False):
    base = root / '.agentharbor'
    if base.is_symlink() or not base.is_dir() or base.stat().st_uid != os.getuid() or base.stat().st_mode & 0o077:
        raise ValueError('Initialize a private project before saving or updating inventory')
    directory = base / 'inventory'
    if directory.is_symlink():
        raise ValueError('Unsafe inventory directory')
    if create:
        directory.mkdir(mode=0o700, exist_ok=True)
    if directory.exists() and (not directory.is_dir() or directory.stat().st_uid != os.getuid() or directory.stat().st_mode & 0o077):
        raise ValueError('Inventory directory must be private and owned by this user')
    return directory


def atomic(path, value):
    if path.is_symlink():
        raise ValueError('Refusing symlink write')
    payload = json.dumps(value, indent=2, ensure_ascii=False) + '\n'
    if len(payload.encode()) > MAX_BYTES:
        raise ValueError('Private inventory artifact exceeds size budget; previous state preserved')
    temporary = path.parent / ('.' + path.name + '-' + uuid.uuid4().hex)
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as handle:
            handle.write(payload)
            handle.flush(); os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def read_json(path):
    if path.suffix != '.json' or path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError('Missing, oversized or unsafe JSON input')
    return json.loads(path.read_text())


def baseline(directory):
    path = directory / 'registry.json'
    if not path.exists() and not path.is_symlink():
        return {'schema_version': 1, 'sections': {}}, 'missing'
    value = read_json(path)
    if not isinstance(value, dict) or value.get('schema_version') != 1 or not isinstance(value.get('sections'), dict):
        raise ValueError('Unsupported inventory registry')
    return value, digest(value)


def plan(report, registry):
    validate_snapshot(report)
    proposed = copy.deepcopy(registry); changes = []; preserved = []
    for name, observed in report['sections'].items():
        if observed['status'] == 'unavailable':
            preserved.append(name); continue
        records = proposed['sections'].setdefault(name, {})
        scope = observed.get('scope_id')
        old_scope = proposed.setdefault('scopes', {}).get(name)
        same_scope = scope is not None and old_scope == scope
        proposed['scopes'][name] = scope
        ids = {item['id'] for item in observed['items']}
        for item in observed['items']:
            old = records.get(item['id']); annotations = old.get('annotations', {}) if old else {}
            if old is None or old.get('facts') != item or old.get('missing'):
                changes.append({'section': name, 'id': item['id'], 'action': 'add' if old is None else 'restore' if old.get('missing') else 'update',
                                'before': old.get('facts') if old else None, 'after': item})
            record = copy.deepcopy(old) if old else {'annotations': annotations}
            record.update({'facts': item, 'missing': False, 'observed_at': report['collected_at']})
            records[item['id']] = record
        if observed['status'] == 'complete' and same_scope:
            for id, record in records.items():
                if id not in ids and not record.get('missing'):
                    record['missing'] = True
                    changes.append({'section': name, 'id': id, 'action': 'mark-missing',
                                    'before': record.get('facts'), 'after': None})
        else:
            preserved.append(name)
    proposed['last_snapshot_id'] = report['snapshot_id']
    proposed['last_observed_at'] = report['collected_at']
    return proposed, changes, preserved


def preview(root, report):
    directory = store(root); current, base_id = baseline(directory)
    proposed, changes, preserved = plan(report, current)
    review = digest({'snapshot_id': report['snapshot_id'], 'baseline': base_id, 'proposed': proposed})
    return {'review_token': review, 'snapshot_id': report['snapshot_id'], 'baseline': base_id,
            'changes': changes, 'preserved_sections': preserved, 'deletions': 0,
            'note': 'Token binds the reviewed update; it is not independent authorization.'}


def apply(root, report, review):
    directory = store(root, create=True)
    fd = os.open(directory / '.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        checked = preview(root, report)
        if checked['review_token'] != review:
            raise ValueError('Registry or snapshot changed since preview; review again')
        current, _ = baseline(directory)
        proposed, changes, _ = plan(report, current)
        atomic(directory / 'registry.json', proposed)
        return {'applied': True, 'snapshot_id': report['snapshot_id'], 'changes': len(changes), 'deletions': 0}
    finally:
        os.close(fd)


def observation(value):
    if (not isinstance(value, dict) or set(value) != {'kind', 'snapshot'}
            or value['kind'] != 'agentharbor-observation-cache-v1'):
        raise ValueError('Unknown observation cache; preserved')
    return validate_snapshot(value['snapshot'])


def observe(root, report):
    validate_snapshot(report)
    directory = store(root, create=True)
    target = directory / 'observation.json'
    fd = os.open(directory / '.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        if target.exists() or target.is_symlink():
            info = target.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_uid != os.getuid() or info.st_mode & 0o077):
                raise ValueError('Unsafe observation cache; preserved')
            observation(read_json(target))
        atomic(target, {'kind': 'agentharbor-observation-cache-v1', 'snapshot': report})
        return {'observation': str(target), 'snapshot_id': report['snapshot_id'],
                'registry_updated': False, 'retained_observations': 1}
    finally:
        os.close(fd)


def drift(root, limit=20, notify_changes=False):
    """Compare the latest scheduled observation with the reviewed registry; never updates it."""
    directory = store(root)
    cache = directory / 'observation.json'
    if not cache.is_file() or cache.is_symlink():
        return {'observation': None, 'drift': None,
                'note': 'No observation yet; run inventory observe or the reviewed inventory timer.'}
    report = observation(read_json(cache))
    current, base_id = baseline(directory)
    _, changes, preserved = plan(report, current)
    counts = {}
    for change in changes:
        key = change['section'] + ':' + change['action']
        counts[key] = counts.get(key, 0) + 1
    collected = datetime.fromisoformat(report['collected_at'])
    fingerprint = digest({'baseline': base_id, 'changes': [(c['section'], c['id'], c['action']) for c in changes]})
    result = {'observation': report['snapshot_id'], 'observed_at': report['collected_at'],
              'observation_age_minutes': int((datetime.now(timezone.utc) - collected).total_seconds() // 60),
              'registry_baseline': base_id, 'drift': bool(changes), 'counts': counts,
              'changes': [{k: c[k] for k in ('section', 'id', 'action')} for c in changes[:limit]],
              'changes_omitted': max(0, len(changes) - limit), 'partial_sections': preserved,
              'next': 'inventory preview --snapshot ' + str(cache) + ' then apply its token after review' if changes else None}
    marker = directory / 'drift-notified.json'
    if notify_changes and changes:
        previous = read_json(marker).get('fingerprint') if marker.is_file() and not marker.is_symlink() else None
        if previous != fingerprint:
            import notify
            text = 'Host inventory drift: %d change(s) vs reviewed registry (%s).' % (
                len(changes), ', '.join('%s %d' % item for item in sorted(counts.items())[:6]))
            try:
                result['notified'] = notify.send(root, 'drift', text)['sent']
            except (OSError, ValueError):
                result['notified'] = False
            if result['notified']:
                atomic(marker, {'fingerprint': fingerprint, 'at': report['collected_at']})
    return result


def execute(root, args):
    if args.action == 'drift':
        return drift(root, args.limit, getattr(args, 'notify', False))
    if args.action in ('scan', 'observe'):
        result = scan(args.project_root or [root], args.containers)
        if args.action == 'observe':
            if args.save:
                raise ValueError('observe uses one replaceable cache; use scan --save for retention')
            return observe(root, result)
        if args.save:
            directory = store(root, create=True)
            target = directory / ('snapshot-' + result['snapshot_id'] + '.json')
            if target.exists():
                raise ValueError('Snapshot already exists')
            atomic(target, result)
            return {'snapshot': str(target), 'snapshot_id': result['snapshot_id'],
                    'sections': {k: {'status': v['status'], 'count': len(v['items'])} for k, v in result['sections'].items()}}
        if args.full:
            return result
        return {'snapshot_id': result['snapshot_id'], 'collected_at': result['collected_at'],
                'sections': {k: {'status': v['status'], 'count': len(v['items']), 'reason': v.get('reason')}
                             for k, v in result['sections'].items()},
                'note': 'Use --save for a private reviewable snapshot or --full for raw metadata.'}
    if args.action == 'status':
        current, _ = baseline(store(root))
        if args.full:
            return current
        return {'last_snapshot_id': current.get('last_snapshot_id'), 'last_observed_at': current.get('last_observed_at'),
                'sections': {name: {'records': len(rows), 'missing': sum(bool(row.get('missing')) for row in rows.values())}
                             for name, rows in current['sections'].items()}}
    if args.snapshot is None:
        raise ValueError('Snapshot path is required')
    value = read_json(args.snapshot)
    report = observation(value) if isinstance(value, dict) and 'kind' in value else validate_snapshot(value)
    if args.action == 'apply':
        return apply(root, report, args.review)
    result = preview(root, report)
    result['total_changes'] = len(result['changes'])
    result['changes_omitted'] = 0 if args.full else max(0, len(result['changes']) - args.limit)
    if not args.full:
        result['changes'] = result['changes'][:args.limit]
        result['note'] += ' View is bounded; --full shows the entire update covered by this token.'
    return result
