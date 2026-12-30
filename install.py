#!/usr/bin/env python3
"""Install AgentHarbor on Linux into an explicit, dedicated user-owned directory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import capabilities

SOURCE = Path(__file__).resolve().parent
MAX_FILE = 2 * 1024 * 1024
MAX_FILES = 200
MODULES = ('agentharbor.py', 'acceptance.py', 'capabilities.py', 'git_checks.py', 'windows_pilot.py', 'resource_guard.py', 'host_inventory.py', 'workspace_lifecycle.py', 'web_panel.py', 'web_ui.html', 'maintenance.py', 'project_backup.py', 'project_doctor.py', 'init_recovery.py', 'template_upgrade.py', 'inventory_schedule.py', 'work_cycle.py', 'harness_hooks.py', 'mcp_server.py', 'secret_guard.py', 'secret_registry.py', 'operator_reports.py', 'notify.py', 'insights.py', 'confab_bridge.py', 'platform_bridge.py', 'launch.py', 'workflow.py', 'jobs.py', 'cleanup_guard.py', 'host_watch.py', 'checkpoint_restore.py', 'waste_sessions.py', 'LICENSE')
UNINSTALL_JOURNAL = '.agentharbor-uninstall.json'
REQUIRED_LEGACY_MODULES = ('agentharbor.py', 'resource_guard.py', 'host_inventory.py', 'LICENSE')
LEGACY_WASTE = 'token_waste.py'
# New installations ship only reviewed inputs. A source folder can contain
# editor backups or private notes, which must never become managed payload.
TEMPLATES = frozenset({
    'templates/AGENTS.md',
    'templates/docs/agentharbor/incidents/TEMPLATE.md',
    *(f'templates/docs/agentharbor/{name}.md' for name in
      ('artifacts', 'decisions', 'deploy', 'handoff', 'inventory', 'project-map', 'services', 'spec-template')),
    *(f'templates/.agents/skills/agentharbor-{name}/SKILL.md' for name in
      ('cycle', 'docs', 'inventory', 'maintenance', 'resources', 'tasks', 'workspaces')),
})


def require_linux():
    if sys.platform != 'linux':
        raise ValueError('The installer requires Linux. On Windows use the limited source pilot in README.md.')


def linked(path):
    if os.name != 'nt':
        return path.is_symlink()
    try:
        return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    except FileNotFoundError:
        return False


def digest(data):
    return hashlib.sha256(data).hexdigest()


def safe_path(root, name):
    relative = Path(name)
    if (relative.anchor or '..' in relative.parts or not relative.parts
            or '\\' in name or ':' in name or relative.as_posix() != name):
        raise ValueError('Unsafe managed path')
    path = root / relative
    for item in (path, *path.parents):
        if linked(item):
            raise ValueError('Symlink paths are refused')
        if item == root.parent:
            break
    return path


def read(path):
    if not path.is_file() or path.stat().st_size > MAX_FILE:
        raise ValueError('Missing, oversized or non-file installation input')
    return path.read_bytes()


# The first file identifies the component in a verified release.
OPTIONS = capabilities.install_options()


def selection(value):
    if value == 'all':
        return list(OPTIONS)
    if value == 'core':
        return []
    names = {part.strip() for part in value.split(',')}
    if names - OPTIONS.keys():
        raise ValueError('Choose core, all or a comma-separated list of ' + ', '.join(OPTIONS))
    return [name for name in OPTIONS if name in names]


def installed_modules(manifest, release):
    return [name for name, (files, _, _) in OPTIONS.items()
            if f'releases/{release}/{files[0]}' in manifest['files']
            or (name == 'waste' and f'releases/{release}/{LEGACY_WASTE}' in manifest['files'])]


def update_modules(manifest):
    # Releases before the component picker shipped the full product.
    active = manifest['active']
    if f'releases/{active}/launch.py' not in manifest['files']:
        return list(OPTIONS)
    return installed_modules(manifest, active)


def selected_payload(modules):
    files, version = payload()
    for name, (members, _, _) in OPTIONS.items():
        if name not in modules:
            for member in members:
                files.pop(member, None)
    return files, version


def payload():
    result = {name: read(safe_path(SOURCE, name)) for name in MODULES}
    if not safe_path(SOURCE, 'templates').is_dir():
        raise ValueError('Source templates are missing')
    for path in (SOURCE / 'templates').rglob('*'):
        if linked(path):
            raise ValueError('Source template symlinks are refused')
        if path.is_dir():
            continue
        name = path.relative_to(SOURCE).as_posix()
        if name not in TEMPLATES or not path.is_file():
            raise ValueError('Unmanaged or special source template. Inspect a clean source copy before installing.')
        result[name] = read(safe_path(SOURCE, name))
    if TEMPLATES - result.keys():
        raise ValueError('Source template set is incomplete')
    if len(result) > MAX_FILES:
        raise ValueError('Too many installation files')
    return result, runtime_version(result['agentharbor.py'])


def runtime_version(contents):
    match = re.search(rb"^VERSION = '([^'\r\n]+)'\r?$", contents, re.M)
    if match is None:
        raise ValueError('Missing source version')
    return match[1].decode('ascii')


def release_id(files):
    return digest(json.dumps({name: digest(data) for name, data in files.items()}, sort_keys=True).encode())


def launcher():
    return b'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
root = Path(__file__).resolve().parent.parent
manifest = json.loads((root / 'manifest.json').read_text())
release = manifest['active']
if len(release) != 64 or any(c not in '0123456789abcdef' for c in release):
    raise SystemExit('Invalid AgentHarbor installation manifest')
os.execv(sys.executable, [sys.executable, '-B', str(root / 'releases' / release / 'agentharbor.py'), *sys.argv[1:]])
'''


def load(prefix, manifest_raw=None, allow_missing=False):
    if manifest_raw is None and safe_path(prefix, UNINSTALL_JOURNAL).exists():
        raise ValueError('Uninstall journal exists; use reviewed recover-uninstall')
    raw = read(safe_path(prefix, 'manifest.json')) if manifest_raw is None else manifest_raw
    manifest = json.loads(raw)
    if (not isinstance(manifest, dict) or manifest.get('schema') != 1
            or not isinstance(manifest.get('version'), str)
            or not isinstance(manifest.get('files'), dict)
            or not 1 <= len(manifest['files']) <= MAX_FILES * 20
            or not re.fullmatch('[0-9a-f]{64}', manifest.get('active', ''))):
        raise ValueError('Unsupported installation manifest')
    releases = {}
    for name, expected in manifest['files'].items():
        if Path(name).as_posix() != name:
            raise ValueError('Manifest paths must use canonical relative spelling')
        if not isinstance(expected, str) or not re.fullmatch('[0-9a-f]{64}', expected):
            raise ValueError('Invalid managed checksum')
        if name != 'bin/agentharbor':
            parts = Path(name).parts
            if len(parts) < 3 or parts[0] != 'releases' or not re.fullmatch('[0-9a-f]{64}', parts[1]):
                raise ValueError('Manifest contains an unsupported managed path')
            leaf = '/'.join(parts[2:])
            if leaf not in MODULES and leaf != LEGACY_WASTE and not (leaf.startswith('templates/') and leaf.endswith('.md')):
                raise ValueError('Manifest contains an unsupported payload file')
            releases.setdefault(parts[1], {})[leaf] = expected
        managed = safe_path(prefix, name)
        if allow_missing and not managed.exists():
            continue
        if digest(read(managed)) != expected:
            raise ValueError('Managed file was changed; preserve it and repair manually: ' + name)
    if manifest['files'].get('bin/agentharbor') != digest(launcher()):
        raise ValueError('Unrecognized launcher')
    for identity, files in releases.items():
        if not set(REQUIRED_LEGACY_MODULES).issubset(files) or digest(json.dumps(files, sort_keys=True).encode()) != identity:
            raise ValueError('Release contents do not match their identity')
    if manifest['active'] not in releases:
        raise ValueError('Active release is missing')
    executable = safe_path(prefix, 'bin/agentharbor')
    if (not allow_missing or executable.exists()) and not os.access(executable, os.X_OK):
        raise ValueError('Launcher is not executable')
    return manifest, digest(raw)


def normalize(prefix):
    require_linux()
    prefix = Path(os.path.abspath(prefix.expanduser()))
    for part in (prefix, *prefix.parents):
        if part.is_symlink():
            raise ValueError('Installation prefix symlinks are refused')
    if prefix == SOURCE or prefix in SOURCE.parents or SOURCE in prefix.parents:
        raise ValueError('Installation must be separate from its source checkout')
    if not prefix.parent.exists() and missing_parents(prefix):
        return prefix  # created by apply inside the user's home; see missing_parents
    if not prefix.parent.is_dir() or prefix.parent.stat().st_uid != os.getuid():
        raise ValueError('Prefix parent must exist and belong to the current user')
    if prefix.exists() and (not prefix.is_dir() or prefix.stat().st_uid != os.getuid()):
        raise ValueError('Prefix must be a user-owned directory')
    return prefix


def missing_parents(prefix):
    """Missing parent directories a fresh account lacks (e.g. ~/.local/share), only inside its home."""
    home = Path(os.path.abspath(Path.home()))
    if home not in prefix.parents:
        return []
    missing, cursor = [], prefix.parent
    while not cursor.exists():
        missing.append(cursor)
        cursor = cursor.parent
    if cursor.is_symlink() or not cursor.is_dir() or cursor.stat().st_uid != os.getuid() or \
            (cursor != home and home not in cursor.parents):
        return []
    return list(reversed(missing))


def verify_orphan(prefix, identity, files):
    release = safe_path(prefix, 'releases/' + identity)
    if not release.is_dir():
        raise ValueError('Recovery requires an existing unregistered release')
    expected_dirs = {str(parent) for name in files for parent in Path(name).parents if str(parent) != '.'}
    pending, seen, visited = [release], set(), 0
    while pending:
        directory = pending.pop()
        info = directory.stat()
        if info.st_uid != os.getuid() or info.st_mode & (0o077 if directory == release else 0o022):
            raise ValueError('Orphan directories must be user-owned and not writable by others')
        with os.scandir(directory) as entries:
            for entry in entries:
                visited += 1
                if visited > MAX_FILES * 4:
                    raise ValueError('Recovery tree exceeds budget')
                name = str(Path(entry.path).relative_to(release))
                if entry.is_symlink():
                    raise ValueError('Orphan release symlinks are refused')
                if entry.is_dir(follow_symlinks=False):
                    if name not in expected_dirs:
                        raise ValueError('Unknown directory in orphan release; preserve for review')
                    pending.append(Path(entry.path))
                else:
                    if name not in files or not entry.is_file(follow_symlinks=False):
                        raise ValueError('Unknown or special file in orphan release; preserve for review')
                    info = entry.stat(follow_symlinks=False)
                    if info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_nlink != 1:
                        raise ValueError('Orphan files must be private user-owned ordinary copies')
                    if read(Path(entry.path)) != files[name]:
                        raise ValueError('Orphan content differs from reviewed source; preserve for review')
                    seen.add(name)
    if seen != set(files):
        raise ValueError('Orphan release is incomplete; preserve for review')


def uninstall_recovery(prefix):
    """Verify the durable original manifest and every surviving owned file."""
    path = safe_path(prefix, UNINSTALL_JOURNAL)
    info = path.lstat()
    if (not path.is_file() or info.st_uid != os.getuid() or info.st_mode & 0o077
            or info.st_nlink != 1 or prefix.stat().st_mode & 0o077):
        raise ValueError('Uninstall recovery requires private user-owned journal and prefix')
    raw = read(path)
    record = json.loads(raw)
    if (not isinstance(record, dict) or record.get('schema') != 1
            or record.get('operation') != 'uninstall' or record.get('prefix') != str(prefix)
            or not isinstance(record.get('manifest_raw'), str)):
        raise ValueError('Unsupported uninstall recovery journal')
    original = record['manifest_raw'].encode('utf-8')
    if digest(original) != record.get('manifest_sha256'):
        raise ValueError('Uninstall recovery manifest checksum changed')
    manifest, _ = load(prefix, manifest_raw=original, allow_missing=True)
    current = safe_path(prefix, 'manifest.json')
    if current.exists() and read(current) != original:
        raise ValueError('Installation manifest changed during uninstall; preserve for review')
    remaining = sorted(name for name in manifest['files'] if safe_path(prefix, name).exists())
    state = {'journal_sha256': digest(raw), 'remaining': remaining,
             'manifest_present': current.exists()}
    return manifest, state


def remove_owned(prefix, manifest):
    """Delete only freshly checksum-verified entries in the recorded manifest."""
    directories = set()
    for name, expected in manifest['files'].items():
        path = safe_path(prefix, name)
        directories.update(p for p in path.parents if p != prefix and prefix in p.parents)
        if not path.exists():
            continue  # only journal-backed recovery accepts absent entries
        if digest(read(path)) != expected:
            raise ValueError('Owned file changed during uninstall; preserve for recovery review')
        path.unlink()
        sync_directory(path.parent)
    current = safe_path(prefix, 'manifest.json')
    if current.exists():
        # The recovery verifier requires the exact original manifest before removal.
        uninstall_recovery(prefix)
        current.unlink()
        sync_directory(prefix)
    for directory in sorted(directories, key=lambda p: len(p.parts), reverse=True):
        if directory.exists():
            try:
                directory.rmdir()
            except OSError:
                pass  # unknown files always survive
    sync_directory(prefix)
    safe_path(prefix, UNINSTALL_JOURNAL).unlink()  # last durable recovery authority
    sync_directory(prefix)
    try:
        prefix.rmdir()
    except OSError:
        pass
    sync_directory(prefix.parent)
    return {'uninstalled': str(prefix), 'remaining_directory': prefix.exists(),
            'project_data': 'untouched', 'recovery_complete': True}


def plan(prefix, operation, release=None, modules=None):
    if modules is not None and operation not in ('install', 'update', 'recover-update'):
        raise ValueError('Select modules only for install, update or recover-update')
    if (operation == 'rollback') != (release is not None):
        raise ValueError('Supply --release only for a reviewed rollback')
    prefix = normalize(prefix)
    if operation == 'install':
        if prefix.exists():
            raise ValueError('Install requires an absent dedicated directory; use update for an installation')
        baseline, manifest = None, None
    elif operation == 'recover-uninstall':
        manifest, recovery = uninstall_recovery(prefix)
        baseline = recovery['journal_sha256']
    else:
        manifest, baseline = load(prefix)
    if operation == 'uninstall' and prefix.stat().st_mode & 0o077:
        raise ValueError('Uninstall requires a private installation prefix')
    if operation == 'rollback':
        if not re.fullmatch('[0-9a-f]{64}', release) or release == manifest['active']:
            raise ValueError('Choose a different retained release by its exact identity')
        runtime = f'releases/{release}/agentharbor.py'
        if runtime not in manifest['files']:
            raise ValueError('Release is not registered in this installation')
        contents = read(safe_path(prefix, runtime))
        if digest(contents) != manifest['files'][runtime]:
            raise ValueError('Retained release changed during review')
        version, identity = runtime_version(contents), release
        count = sum(name.startswith(f'releases/{release}/') for name in manifest['files'])
    elif operation in ('uninstall', 'recover-uninstall'):
        version, identity, count = None, None, len(manifest['files'])
    else:
        if modules is None:
            modules = update_modules(manifest) if manifest else list(OPTIONS)
        else:
            modules = selection(modules)
        files, version = selected_payload(modules)
        identity, count = release_id(files), len(files) + 1
    if operation == 'recover-update':
        if any(name.startswith('releases/' + identity + '/') for name in manifest['files']):
            raise ValueError('Release is already registered; use normal update')
        verify_orphan(prefix, identity, files)
        if len(manifest['files']) + len(files) > MAX_FILES * 20:
            raise ValueError('Retained-release file budget reached')
    result = {'prefix': str(prefix), 'operation': operation, 'baseline': baseline,
              'release': identity, 'version': version,
              'previous_release': manifest['active'] if manifest else None,
              'managed_files': count,
              'project_data': 'untouched', 'old_releases': 'retained until uninstall'}
    if operation == 'rollback':
        modules = installed_modules(manifest, release)
    if modules is not None:
        result['modules'] = modules
    if operation == 'recover-uninstall':
        result['recovery'] = recovery
    result['review'] = digest(json.dumps(result, sort_keys=True).encode())
    created = [str(path) for path in missing_parents(prefix)]
    if created:
        result['creates_parent_directories'] = created  # private 0700, inside the home directory
    return result


def write_file(path, data, mode=0o600):
    missing, parent = [], path.parent
    while not parent.exists():
        if parent.is_symlink():
            raise ValueError('Symlink parent refused')
        missing.append(parent); parent = parent.parent
    for directory in reversed(missing):
        directory.mkdir(mode=0o700)
    with path.open('xb') as handle:
        os.chmod(path, mode)
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def sync_directory(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def sync_tree(root):
    for path in sorted((p for p in root.rglob('*') if p.is_dir()),
                       key=lambda p: len(p.parts), reverse=True):
        sync_directory(path)
    sync_directory(root)


def atomic_manifest(prefix, manifest):
    with tempfile.NamedTemporaryFile(dir=prefix, prefix='.manifest-', delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(json.dumps(manifest, sort_keys=True, indent=2).encode() + b'\n')
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(temporary, prefix / 'manifest.json')
        finally:
            if temporary.exists():
                temporary.unlink()
    sync_directory(prefix)


def apply(prefix, operation, review, release=None, modules=None):
    prefix = normalize(prefix)
    import fcntl
    parents = missing_parents(prefix) if operation == 'install' else []
    if parents:
        if plan(prefix, operation, release, modules)['review'] != review:
            raise ValueError('Stale installation review; preview again')
        for directory in parents:
            directory.mkdir(mode=0o700)
    descriptor = os.open(prefix.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        proposed = plan(prefix, operation, release, modules)
        if proposed['review'] != review:
            raise ValueError('Stale installation review; preview again')
        if operation in ('uninstall', 'recover-uninstall'):
            if operation == 'uninstall':
                manifest, baseline = load(prefix)
                if prefix.stat().st_mode & 0o077:
                    raise ValueError('Uninstall requires a private installation prefix')
                original = read(safe_path(prefix, 'manifest.json'))
                journal = {'schema': 1, 'operation': 'uninstall', 'prefix': str(prefix),
                           'manifest_raw': original.decode('utf-8'), 'manifest_sha256': baseline}
                write_file(safe_path(prefix, UNINSTALL_JOURNAL),
                           json.dumps(journal, sort_keys=True).encode() + b'\n')
                sync_directory(prefix)  # record authority before any owned-file removal
            manifest, _ = uninstall_recovery(prefix)
            return remove_owned(prefix, manifest)
        if operation == 'rollback':
            manifest, baseline = load(prefix)
            if baseline != proposed['baseline']:
                raise ValueError('Installation changed during rollback; preview again')
            manifest.update(active=release, version=proposed['version'])
            atomic_manifest(prefix, manifest)
            return {'release': release, 'version': proposed['version'], 'project_data': 'untouched'}
        files, version = selected_payload(proposed["modules"])
        identity = release_id(files)
        if identity != proposed['release']:
            raise ValueError('Source changed during installation; preview again')
        if operation == 'install':
            with tempfile.TemporaryDirectory(dir=prefix.parent, prefix='.agentharbor-install-') as temporary:
                stage = Path(temporary) / 'installation'
                stage.mkdir(mode=0o700)
                owned = {}
                for name, data in files.items():
                    relative = 'releases/' + identity + '/' + name
                    write_file(stage / relative, data)
                    owned[relative] = digest(data)
                write_file(stage / 'bin/agentharbor', launcher(), 0o700)
                owned['bin/agentharbor'] = digest(launcher())
                atomic_manifest(stage, {'schema': 1, 'active': identity, 'version': version, 'files': owned})
                sync_tree(stage)
                if prefix.exists():
                    raise ValueError('Prefix appeared during installation')
                os.rename(stage, prefix)
                sync_directory(prefix.parent)
        else:
            manifest, _ = load(prefix)
            new_names = {'releases/' + identity + '/' + name for name in files}
            if len(set(manifest['files']) | new_names) > MAX_FILES * 20:
                raise ValueError('Retained-release file budget reached; inspect the installation before updating')
            release = safe_path(prefix, 'releases/' + identity)
            if not release.exists():
                with tempfile.TemporaryDirectory(dir=prefix, prefix='.agentharbor-update-') as temporary:
                    stage = Path(temporary) / 'release'
                    stage.mkdir(mode=0o700)
                    for name, data in files.items():
                        write_file(stage / name, data)
                    sync_tree(stage)
                    safe_path(prefix, 'releases').mkdir(mode=0o700, exist_ok=True)
                    os.rename(stage, release)
                    sync_directory(prefix / 'releases')
            else:
                # An unregistered release after an interrupted update is preserved for review.
                if not any(name.startswith('releases/' + identity + '/') for name in manifest['files']):
                    if operation != 'recover-update':
                        raise ValueError('Unregistered release exists; use reviewed recover-update')
                    verify_orphan(prefix, identity, files)
            for name, data in files.items():
                manifest['files']['releases/' + identity + '/' + name] = digest(data)
            manifest.update(active=identity, version=version)
            atomic_manifest(prefix, manifest)
        return {'installed': str(prefix), 'version': version, 'release': identity,
                'launcher': str(prefix / 'bin/agentharbor'), 'project_data': 'untouched'}
    finally:
        os.close(descriptor)


def wizard(prefix, operation, language):
    ru = language == 'ru'
    if operation not in ('install', 'update'):
        raise ValueError('Wizard supports install or update')
    prefix = normalize(prefix)
    chosen = []
    preset = 'custom'
    if operation == 'update':
        manifest, _ = load(prefix)
        chosen = update_modules(manifest)
    print('База · проекты, запуск агентов, задачи, Git, приёмка, резервные копии и диагностика'
          if ru else 'Core · projects, agent launcher, tasks, Git, review, backups and diagnostics')
    print('Для запуска клиентов нужен их CLI. Очистка и службы включаются отдельно.'
          if ru else 'Agent clients require their own CLI. Cleanup and services are opt-in.')
    print('Пресеты: p → Beginner / Team / Custom. Выбор можно изменить до применения.'
          if ru else 'Presets: p → Beginner / Team / Custom. You can edit the selection before applying.')
    names = list(OPTIONS)
    valid_numbers = {str(i) for i in range(1, len(names) + 1)}
    while True:
        for number, (name, (_, en_label, ru_label)) in enumerate(OPTIONS.items(), 1):
            mark = 'x' if name in chosen else ' '
            print(f'  [{mark}] {number}  {name:<6} {ru_label if ru else en_label}')
        response = input('Номера через пробел, a — всё, 0 — база, Enter — далее, q — выход > '
                         if ru else 'Toggle numbers, a = all, 0 = core, Enter = review, q = quit > ').strip().lower()
        if not response:
            break
        if response == 'q':
            return
        if response in ('p', 'preset', 'presets'):
            preset_options = {
                '1': ('beginner', ['web']),
                '2': ('team', ['web', 'jobs', 'mcp']),
                '3': ('custom', chosen),
            }
            print('  1. Beginner — core + local web panel' if not ru else '  1. Beginner — база + локальная веб-панель')
            print('  2. Team — web + jobs + MCP' if not ru else '  2. Team — web + jobs + MCP')
            print('  3. Custom — choose modules yourself' if not ru else '  3. Custom — выбрать модули вручную')
            selected_preset = input('Preset [1/2/3] > ' if not ru else 'Пресет [1/2/3] > ').strip()
            if selected_preset not in preset_options:
                print('Choose 1, 2 or 3.' if not ru else 'Выберите 1, 2 или 3.')
                continue
            preset, preset_modules = preset_options[selected_preset]
            chosen = list(preset_modules)
            continue
        if response in ('0', 'a'):
            chosen = names.copy() if response == 'a' else []
            continue
        numbers = response.replace(',', ' ').split()
        if not numbers or any(n not in valid_numbers for n in numbers):
            print('Выберите номера из списка.' if ru else 'Choose numbers from the list.')
            continue
        for number in sorted(set(numbers)):
            name = names[int(number) - 1]
            if name in chosen:
                chosen.remove(name)
            else:
                chosen.append(name)
    modules = ','.join(chosen) or 'core'
    proposed = plan(prefix, operation, modules=modules)
    print('AgentHarbor', proposed['version'], operation, json.dumps(str(prefix), ensure_ascii=False))
    print(('Пресет ' if ru else 'Preset ') + preset)
    print('База' if ru else 'Core', *proposed['modules'], sep=' + ')
    print(proposed['managed_files'], 'файлов' if ru else 'files')
    if operation == 'update':
        print('Предыдущая сборка сохранится для отката.' if ru else 'Previous release retained for rollback.')
    if input('Применить? [д/N] ' if ru else 'Apply? [y/N] ').strip().lower() in ('да', 'д', 'y', 'yes'):
        apply(prefix, operation, proposed['review'], modules=modules)
        import shlex
        print('Далее' if ru else 'Next', shlex.join([str(prefix / 'bin/agentharbor'), 'setup']))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('wizard', 'preview', 'apply', 'status'))
    parser.add_argument('--prefix', type=Path)
    parser.add_argument('--lang', choices=('en', 'ru'), default='en')
    parser.add_argument('--modules', help='core, all or comma-separated ' + ', '.join(OPTIONS))
    parser.add_argument('--operation', choices=('install', 'update', 'uninstall', 'recover-update', 'recover-uninstall',
                                                'rollback'), default='install')
    parser.add_argument('--review')
    parser.add_argument('--release')
    args = parser.parse_args(argv)
    try:
        if sys.version_info < (3, 11):
            raise ValueError('Python 3.11+ is required')
        require_linux()
        if args.action == 'wizard':
            if args.modules is not None or args.release or args.review:
                raise ValueError('Choose components and confirm inside the wizard')
            home = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share')
            wizard(args.prefix or home / 'agentharbor', args.operation, args.lang)
            return 0
        if args.prefix is None:
            parser.error('--prefix is required')
        if args.action == 'status':
            if args.modules is not None:
                raise ValueError('Status reads the active release')
            manifest, _ = load(normalize(args.prefix))
            result = {'version': manifest['version'], 'release': manifest['active'], 'integrity': 'verified',
                      'modules': installed_modules(manifest, manifest['active'])}
        elif args.action == 'preview':
            result = plan(args.prefix, args.operation, args.release, args.modules)
        else:
            if not args.review:
                raise ValueError('Apply requires the review token from preview')
            result = apply(args.prefix, args.operation, args.review, args.release, args.modules)
        print(json.dumps(result, indent=2))
        return 0
    except EOFError:
        return 130
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'error': str(exc) if isinstance(exc, ValueError) else type(exc).__name__}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
