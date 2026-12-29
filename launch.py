"""Per-user project setup, terminal launcher and disposable storage."""
from contextlib import contextmanager
from itertools import islice
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

if os.name != 'nt':
    import fcntl
    import platform_bridge

CLIENTS = ('codex', 'claude', 'gemini', 'opencode')
CLEANUP_MODES = ('off', 'manual', 'scheduled')
MAX_PROJECTS = 100
DAY = 86400
SCRATCH_NAME = re.compile(r'task-[A-Za-z0-9][A-Za-z0-9-]{0,63}-[0-9a-f]{32}')


def user_root(setting, default):
    base = Path(os.environ.get(setting, '') or Path.home() / default)
    if not base.is_absolute():
        raise ValueError(f'{setting} must be absolute')
    return base / 'agentharbor'


@contextmanager
def private_root(path, *, create=False):
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('AgentHarbor user storage must be private and owned by the caller')
        yield fd
    finally:
        os.close(fd)


def read_private(parent, name):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(name, flags, dir_fd=parent), 'rb') as handle:
        info = os.fstat(handle.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1):
            raise ValueError('AgentHarbor user settings must be a private regular file')
        data = handle.read(131073)
        if len(data) > 131072:
            raise ValueError('AgentHarbor user settings exceed the size limit')
        return json.loads(data)


def write_private(path, data):
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, prefix='.agentharbor-', delete=False) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(data, handle, indent=2)
            handle.write('\n')
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def valid_project(key, row):
    return (platform_bridge.PROJECT_KEY.fullmatch(key) and isinstance(row, dict)
            and isinstance(row.get('path'), str) and Path(row['path']).is_absolute()
            and row.get('agent') in CLIENTS and row.get('todo') in ('local', 'hl')
            and isinstance(row.get('queue_key'), str)
            and platform_bridge.PROJECT_KEY.fullmatch(row['queue_key']))


def valid_cleanup(policy):
    return (isinstance(policy, dict) and policy.get('mode') in CLEANUP_MODES
            and all(type(policy.get(key)) is int and 1 <= policy[key] <= 365
                    for key in ('interval_days', 'retention_days')))


def profile():
    root = user_root('XDG_CONFIG_HOME', '.config')
    try:
        with private_root(root) as fd:
            settings = read_private(fd, 'launcher.json')
    except FileNotFoundError:
        return {'schema': 1, 'projects': {}, 'cleanup': {'mode': 'off', 'interval_days': 7, 'retention_days': 7}}
    if not isinstance(settings, dict) or settings.get('schema') != 1:
        raise ValueError('Invalid AgentHarbor user profile')
    projects = settings.get('projects')
    if (not isinstance(projects, dict) or len(projects) > MAX_PROJECTS
            or not all(valid_project(key, row) for key, row in projects.items())
            or not valid_cleanup(settings.get('cleanup'))):
        raise ValueError('Invalid AgentHarbor projects or cleanup settings')
    return settings


def save_profile(previous, current):
    root = user_root('XDG_CONFIG_HOME', '.config')
    with private_root(root, create=True) as fd:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if profile() != previous:
            raise ValueError('AgentHarbor settings changed while editing. Repeat the command.')
        write_private(root / 'launcher.json', current)
        os.fsync(fd)


def registration(key, path, agent, todo, queue_key=None):
    root = path.expanduser().resolve(strict=True)
    row = {'path': str(root), 'agent': agent, 'todo': todo, 'queue_key': queue_key or key}
    if not root.is_dir() or not valid_project(key, row):
        raise ValueError('Provide a project key, an existing folder and a supported agent or task source')
    return row


def with_project(projects, key, row):
    if key in projects or len(projects) >= MAX_PROJECTS:
        raise ValueError('Project key is already registered or the project limit has been reached')
    return projects | {key: row}


def shared_projects(current, agent):
    updated = current.copy()
    lines = platform_bridge.platform_output('projects').splitlines()
    if len(lines) > MAX_PROJECTS:
        raise ValueError('Shared project registry exceeds the import limit')
    for line in lines:
        match = re.fullmatch(r'([a-z0-9-]+) +(/.+?) +(readable|no-access) .+', line)
        if match is None:
            raise ValueError('Unexpected hl project registry format')
        key, path, access = match.groups()
        if access == 'readable' and key not in updated:
            if not os.access(path, os.R_OK | os.X_OK):
                continue
            row = registration(key, Path(path), agent, 'hl')
            updated = with_project(updated, key, row)
    return updated


def projects(args):
    settings = profile()
    current = settings['projects']
    if args.action == 'list':
        return current
    if args.action == 'add':
        row = registration(args.key, args.path, args.agent, args.todo, args.queue_key)
        updated = with_project(current, args.key, row)
    elif args.action == 'import-hl':
        updated = shared_projects(current, args.agent)
    else:
        if args.key not in current:
            raise ValueError('Unknown project key')
        updated = current.copy()
        del updated[args.key]
    save_profile(settings, settings | {'projects': updated})
    return updated


def prompt(label, default=''):
    return input(f'{label}{f" [{default}]" if default else ""} > ').strip() or default


def setup():
    settings = profile()
    current = settings['projects']
    print('AgentHarbor setup')
    try:
        platform_bridge.trusted_binary('hl', platform_bridge.HL_PATH)
    except OSError:
        pass
    else:
        if prompt('Import readable projects from hl (y/N)').lower() == 'y':
            shared_agent = prompt('Agent for imported projects (' + '/'.join(CLIENTS) + ')', CLIENTS[0])
            current = shared_projects(current, shared_agent)
    key = prompt('Project key to add or update (blank skips registration)')
    if key:
        existing = current.get(key, {})
        path = Path(prompt('Existing project directory', existing.get('path', str(Path.cwd()))))
        agent = prompt('Agent (' + '/'.join(CLIENTS) + ')', existing.get('agent', CLIENTS[0]))
        todo = prompt('Task source (local/hl)', existing.get('todo', 'local'))
        queue_key = prompt('Shared TODO project key', existing.get('queue_key', key)) if todo == 'hl' else key
        row = registration(key, path, agent, todo, queue_key)
        current = current | {key: row} if key in current else with_project(current, key, row)
    cleanup = settings['cleanup'].copy()
    cleanup['mode'] = prompt('Disposable scratch cleanup (off/manual/scheduled)', cleanup['mode'])
    if cleanup['mode'] in ('manual', 'scheduled'):
        cleanup['retention_days'] = int(prompt('Idle days before a scratch file expires', cleanup['retention_days']))
    if cleanup['mode'] == 'scheduled':
        cleanup['interval_days'] = int(prompt('Days between scheduled passes', cleanup['interval_days']))
    if not valid_cleanup(cleanup):
        raise ValueError('Choose a supported cleanup mode and intervals from 1 to 365 days')
    updated = settings | {'projects': current, 'cleanup': cleanup}
    save_profile(settings, updated)
    print('Settings saved. Use agentharbor start to open the project menu.')
    return 0


def allocate(task):
    root = user_root('XDG_STATE_HOME', '.local/state')
    with private_root(root, create=True) as fd:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        scratch_root = root / 'scratch'
        with private_root(scratch_root, create=True):
            return platform_bridge.scratch(scratch_root, task)


def expired(item, cutoff):
    return (stat.S_ISREG(item.st_mode) and item.st_nlink == 1 and item.st_uid == os.getuid()
            and not item.st_mode & 0o077 and max(item.st_atime, item.st_mtime, item.st_ctime) <= cutoff)


def remove_expired(parent, name, original, cutoff):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        item_fd = os.open(name, flags, dir_fd=parent)
    except FileNotFoundError:
        return False
    try:
        fcntl.flock(item_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        info = os.fstat(item_fd)
        current = os.stat(name, dir_fd=parent, follow_symlinks=False)
        if os.path.samestat(original, current) and os.path.samestat(info, current) and expired(current, cutoff):
            os.unlink(name, dir_fd=parent)
            return True
        return False
    except (BlockingIOError, FileNotFoundError):
        return False
    finally:
        os.close(item_fd)


def maintenance(action, policy):
    action_allowed = {'manual': ('preview', 'run'), 'scheduled': ('preview', 'run', 'tick')}
    result = {'mode': policy['mode'], 'candidates': 0, 'removed': 0, 'limited': False}
    if action not in action_allowed.get(policy['mode'], ()):
        return result | {'status': 'disabled'}
    root = user_root('XDG_STATE_HOME', '.local/state')
    try:
        with private_root(root) as root_fd, private_root(root / 'scratch') as scratch_fd:
            fcntl.flock(root_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            now = time.time()
            marker = root / 'last-maintenance.json'
            try:
                last = read_private(root_fd, marker.name)
            except FileNotFoundError:
                last = 0
            if type(last) not in (int, float) or not 0 <= last <= now:
                raise ValueError('Invalid AgentHarbor maintenance timestamp')
            if action == 'tick' and now < last + policy['interval_days'] * DAY:
                return result | {'status': 'not-due'}
            cutoff = now - policy['retention_days'] * DAY
            with os.scandir(scratch_fd) as scan:
                entries = list(islice(scan, 10001))
            if len(entries) > 10000:
                raise ValueError('Managed scratch exceeds its scan limit')
            for entry in entries:
                if SCRATCH_NAME.fullmatch(entry.name):
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except FileNotFoundError:
                        continue
                    if expired(info, cutoff):
                        result['candidates'] += 1
                        if action != 'preview' and result['removed'] < 100:
                            result['removed'] += int(remove_expired(scratch_fd, entry.name, info, cutoff))
            result['limited'] = result['removed'] >= 100
            if result['removed']:
                os.fsync(scratch_fd)
            if action != 'preview' and not result['limited']:
                write_private(marker, now)
                os.fsync(root_fd)
    except FileNotFoundError:
        pass
    return result | {'status': 'preview' if action == 'preview' else 'complete'}


def run_client(project, override=None, *, task=None):
    name = override or project['agent']
    executable = shutil.which(name)
    if executable is None:
        raise ValueError(f'{name} is unavailable. Install it or choose another agent.')
    root = Path(project['path'])
    if root.resolve(strict=True) != root or not root.is_dir():
        raise ValueError('Registered project directory changed. Review its path.')
    command = [str(Path(executable).absolute())]
    if task:
        env = os.environ | {'AGENTHARBOR_PROJECT': task[0], 'AGENTHARBOR_TASK': task[1],
                            'AGENTHARBOR_OWNER': task[2]}
        result = subprocess.run(command, cwd=root, env=env)
    else:
        result = subprocess.run(command, cwd=root)
    return result.returncode if result.returncode >= 0 else 128 - result.returncode


def choose(options, label):
    for index, option in enumerate(options, start=1):
        print(f'  {index}. {option}')
    selected = prompt(label, '0')
    if not selected.isdecimal() or len(selected) > 3 or int(selected) > len(options):
        raise ValueError('Choose one of the displayed numbers')
    value = int(selected)
    return options[value - 1] if value else None


def task_menu(project, cli, preview):
    root = project['path']
    if project['todo'] == 'hl':
        shared_task_menu(project, cli)
        return
    local = ['--project', root]
    directory = Path(root)
    if directory.resolve(strict=True) != directory:
        raise ValueError('Registered project directory changed. Review its path.')
    state = directory / '.agentharbor'
    if not state.exists() and not state.is_symlink():
        plan = preview(directory)
        print('Review project files / Проверьте файлы проекта', root)
        for entry in plan['files']:
            print(entry['action'], entry['path'])
        print('Create private task storage. Existing instructions are preserved.')
        print('Будут созданы хранилище задач и шаблоны. Ваши инструкции сохранятся.')
        if prompt('Initialize project / Подготовить проект (y/N)').lower() not in ('y', 'да'):
            return
        if cli([*local, 'onboard', 'apply', '--review', plan['review']]):
            return
    if cli([*local, 'tasks', 'list']):
        return
    action = choose(['Add task / Создать задачу', 'Show task', 'Take and launch', 'Resume and launch', 'Transfer',
                     'Task storage', 'Submit', 'Accept', 'Return'], 'Task action')
    if action is None:
        return
    if action == 'Add task / Создать задачу':
        title = prompt('Task title / Название задачи')
        if title and not cli([*local, 'tasks', 'add', '--title', title]):
            cli([*local, 'tasks', 'list'])
        return
    task = prompt('Task ID')
    route = {
        'Show task': 'status', 'Take and launch': 'take', 'Resume and launch': 'resume',
        'Transfer': 'transfer', 'Task storage': 'storage', 'Submit': 'submit',
        'Accept': 'accept', 'Return': 'return',
    }[action]
    command = [*local, 'workflow', route, task]
    if route in ('take', 'resume', 'transfer', 'storage', 'submit'):
        command.extend(('--owner', prompt('Task owner')))
    if route in ('take', 'resume'):
        command.extend(('--agent', project['agent']))
    if route == 'transfer':
        command.extend(('--to', prompt('Next owner'), '--summary', prompt('Handoff summary')))
    if route == 'storage':
        command.append('--scratch')
    if route == 'submit':
        command.extend(('--summary', prompt('Summary'), '--checks', prompt('Checks'),
                        '--level', prompt('Evidence level', 'behavior-checked'),
                        '--environment', prompt('Evidence environment', 'local')))
    if route in ('accept', 'return'):
        command.extend(('--packet', prompt('Packet sequence'), '--reviewer', prompt('Reviewer'),
                        '--feedback', prompt('Feedback')))
    cli(command)


def shared_task_menu(project, cli):
    if cli(['platform', 'queue', '--project-key', project['queue_key']]):
        return
    action = choose(['Claim', 'Release', 'Progress', 'Complete', 'Submit for review'], 'Shared task action')
    if action is None:
        return
    task = prompt('Shared TODO ID')
    if action == 'Submit for review':
        command = ['platform', 'review', task, '--title', prompt('Title'),
                   '--summary', prompt('Summary'), '--accept', prompt('Acceptance steps')]
    else:
        command = ['platform', 'todo', action.lower(), task]
        if action in ('Claim', 'Release'):
            command.extend(('--owner', prompt('Shared account label')))
        else:
            command.extend(('--note', prompt('Note')))
    if prompt('Apply to shared TODO (y/N)').lower() == 'y':
        cli(command)


def interactive(args, cli, preview):
    if args.command == 'setup':
        if not sys.stdin.isatty():
            raise ValueError('Setup needs a terminal. Use projects add for scripted registration.')
        return setup()
    settings = profile()
    registered = settings['projects']
    if args.project_key:
        if args.project_key not in registered:
            raise ValueError('Unknown project key')
        if settings['cleanup']['mode'] == 'scheduled':
            report_maintenance(settings['cleanup'])
        return run_client(registered[args.project_key], args.agent)
    if args.agent:
        raise ValueError('--agent requires --project-key')
    if not sys.stdin.isatty():
        raise ValueError('Use start --project-key KEY for a noninteractive launch')
    if not registered and setup() == 0:
        settings = profile()
        registered = settings['projects']
    if settings['cleanup']['mode'] == 'scheduled':
        report_maintenance(settings['cleanup'])
    while True:
        print('\nAgentHarbor projects (0 to exit)')
        key = choose([*sorted(registered), 'Settings'], 'Project')
        if key is None:
            return 0
        if key == 'Settings':
            setup()
            settings = profile()
            registered = settings['projects']
            continue
        project = registered[key]
        root = project['path']
        actions = (f'Launch {project["agent"]}', 'Tasks / Задачи', 'Workspaces', 'Latest handoff',
                   'Project health', 'Scratch cleanup preview', 'Disk usage')
        if project['todo'] == 'hl':
            actions += ('Host cleanup status',)
        print(f'\n{key}  {root} (0 to return)')
        action = choose(actions, 'Action')
        if action == actions[0]:
            return run_client(project)
        if action == 'Tasks / Задачи':
            task_menu(project, cli, preview)
        if action == 'Workspaces':
            cli(['--project', root, 'workspace', 'list'])
        if action == 'Latest handoff':
            cli(['--project', root, 'handoff', 'latest'])
        if action == 'Disk usage':
            if project['todo'] == 'hl':
                cli(['platform', 'disk'])
            else:
                total, used, free = shutil.disk_usage(root)
                print(json.dumps({'total_bytes': total, 'used_bytes': used, 'free_bytes': free}, indent=2))
        if action == 'Host cleanup status':
            cli(['platform', 'cleanup-status'])
        if action == 'Project health':
            cli(['--project', root, 'health'])
        if action == 'Scratch cleanup preview':
            print(json.dumps(maintenance('preview', settings['cleanup']), indent=2))


def report_maintenance(policy):
    try:
        report = maintenance('tick', policy)
    except (OSError, ValueError) as exc:
        print(f'AgentHarbor scheduled scratch cleanup: {exc}', file=sys.stderr)
    else:
        if report['removed']:
            print(f'AgentHarbor removed {report["removed"]} expired scratch files.', file=sys.stderr)
