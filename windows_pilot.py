"""Limited Windows pilot for trusted, disposable local directories only.

No Linux storage migration, toolkit installation, ACL promises or guard emulation.
SQLite serializes writers. The init marker is written last, and every workflow
operation holds a non-blocking Windows byte lock for the lifetime of the action.
"""
from contextlib import contextmanager
import os
from pathlib import Path
import sqlite3
import stat
import subprocess

APP_ID = 0x41485731
COMMANDS = {
    'init': {None},
    'docs': {'check'},
    'mcp': {'serve'},
    'tasks': {'add', 'list', 'show', 'brief', 'search', 'claim', 'release', 'done', 'history'},
    'cycle': {'show', 'review'},
    'workflow': {'take', 'resume', 'draft', 'check-proof', 'submit', 'transfer', 'return', 'accept', 'status'},
    'workspace': {'create', 'list', 'status', 'ready', 'retain', 'finish-check'},
}


def local_path(path):
    if (not path.is_absolute() or len(path.drive) != 2 or '..' in path.parts
            or any(':' in part or part.endswith((' ', '.')) for part in path.parts[1:])):
        raise ValueError('Windows pilot requires a canonical local drive path')
    for item in (*reversed(path.parents), path):
        try:
            info = item.lstat()
        except FileNotFoundError:
            break
        if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError('Windows pilot refuses reparse points and junctions')
        if not stat.S_ISDIR(info.st_mode) and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
            raise ValueError('Windows pilot refuses special files and hard links')
    return path


def check_command(args):
    if (getattr(args, 'action', None) not in COMMANDS.get(args.command, ())
            or getattr(args, 'agent', None)):
        raise ValueError('Unavailable in Windows pilot. Use Linux for full AgentHarbor.')
    if args.project is None:
        raise ValueError('Windows pilot needs --project with an absolute disposable path')
    root = local_path(args.project)
    if not root.is_dir() or root == root.parent:
        raise ValueError('Select an existing disposable project directory')
    local_path(root / '.agentharbor')
    repository = local_path(root / '.git')
    if not repository.exists() and any((parent / '.git').exists() for parent in root.parents):
        raise ValueError('Refusing an unversioned directory nested in a Git repository')
    changes_git = (args.command in ('workspace', 'workflow')
                   and args.action not in ('status', 'list'))
    if (repository.exists() or changes_git) and (
            not repository.is_dir() or local_path(repository / 'commondir').exists()):
        raise ValueError('Windows pilot needs a standalone Git repository for worktrees')
    if getattr(args, 'path', None):
        target = local_path(Path(args.path))
        if target.is_relative_to(root) or root.is_relative_to(target):
            raise ValueError('Windows pilot workspaces must be outside the project')
    if args.command != 'init':
        check_state(root)


def git(root, *args):
    directory = local_path(root / '.git')
    if not directory.exists():
        raise ValueError('Missing local Git directory or worktree link')
    # Do not let a surrounding application redirect the disposable repository.
    redirect = {'GIT_DIR', 'GIT_WORK_TREE', 'GIT_COMMON_DIR', 'GIT_INDEX_FILE',
                'GIT_OBJECT_DIRECTORY', 'GIT_ALTERNATE_OBJECT_DIRECTORIES'}
    env = {k: v for k, v in os.environ.items() if k.upper() not in redirect}
    return subprocess.check_output(
        ['git', '-c', 'core.fsmonitor=false', '-C', str(root),
         '--git-dir=' + str(directory), '--work-tree=' + str(root), *args],
        encoding='utf-8', stderr=subprocess.PIPE, timeout=30, env=env).strip()


def exclude_state(root):
    directory = local_path(root / '.git')
    if not directory.is_dir() or Path(git(root, 'rev-parse', '--show-toplevel')) != root:
        raise ValueError('Initialize a standalone disposable repository only')
    exclude = local_path(directory / 'info/exclude')
    if Path(git(root, 'rev-parse', '--path-format=absolute', '--git-path', 'info/exclude')) != exclude:
        raise ValueError('Unexpected Git exclude path')
    if not exclude.exists() or b'/.agentharbor/' not in exclude.read_bytes().splitlines():
        with exclude.open('ab') as handle:
            handle.write(b'\n/.agentharbor/\n')


def finish_init(root):
    state = root / '.agentharbor'
    with (state / 'windows-pilot').open('xb') as marker:
        marker.write(str(root.resolve()).encode('utf-8'))


def check_state(root):
    state = root / '.agentharbor'
    marker = local_path(state / 'windows-pilot')
    if (not marker.is_file() or marker.stat().st_size > 4096
            or marker.read_bytes() != str(root.resolve()).encode('utf-8')):
        raise ValueError('Use a fresh, completed Windows pilot. Existing or interrupted state is preserved.')
    for name in ('config.json', 'state.sqlite3'):
        if not local_path(state / name).is_file():
            raise ValueError('Missing pilot state')
    for suffix in ('-journal', '-wal', '-shm'):
        local_path(state / ('state.sqlite3' + suffix))
    return state / 'state.sqlite3'


def database(root):
    path = check_state(root)
    db = sqlite3.connect(path.as_uri() + '?mode=rw', uri=True, timeout=10)
    try:
        if (db.execute('PRAGMA application_id').fetchone()[0] != APP_ID
                or db.execute('PRAGMA user_version').fetchone()[0] != 1):
            raise ValueError('Not a supported Windows pilot database')
        db.row_factory = sqlite3.Row
        return db
    except Exception:
        db.close()
        raise


@contextmanager
def task_lock(directory, task_id):
    import msvcrt
    local_path(directory).mkdir(exist_ok=True)
    path = local_path(directory / task_id)
    with path.open('a+b') as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise ValueError('Task already has an active AgentHarbor workflow') from None
        try:
            yield
        finally:
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
