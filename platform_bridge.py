"""Opt-in access to the installed hl and operator-managed disposable storage."""
import json
import os
import re
import subprocess
import uuid

from confab_bridge import directory
from host_inventory import SYSTEM_PATH, read_command, trusted_binary

HL_PATH = '/usr/local/bin:/usr/local/sbin:' + SYSTEM_PATH
PROJECT_KEY = re.compile(r'[a-z0-9][a-z0-9-]{0,63}')
TASK_LABEL = re.compile(r'[A-Za-z0-9][A-Za-z0-9-]{0,63}')
QUEUE_FIELDS = ('id', 'short', 'title', 'area', 'project', 'rec', 'priority', 'box')


def platform_output(*args, empty_result_line=None):
    try:
        return read_command([trusted_binary('hl', HL_PATH), *args],
                            {'PATH': HL_PATH, 'LC_ALL': 'C.UTF-8'}, timeout=30,
                            empty_result_line=empty_result_line)
    except (OSError, ValueError, subprocess.SubprocessError):
        raise ValueError('hl report unavailable or exceeded its collection budget') from None


def queue(project, limit):
    if not PROJECT_KEY.fullmatch(project):
        raise ValueError('Invalid platform project key')
    output = platform_output('todo', 'list', str(limit), '--project', project, '--box-safe', '--json',
                             empty_result_line=b'No matching open TODO tasks.')
    lines = output.rstrip('\n').split('\n') if output else []
    if len(lines) > limit:
        raise ValueError('Unexpected hl todo result count')
    tasks = []
    for line in lines:
        row = json.loads(line)
        if (not isinstance(row, dict) or row.get('project') != project
                or not all(field in row and (row[field] is None or isinstance(row[field], str))
                           for field in QUEUE_FIELDS)
                or not all(isinstance(row[field], str) and row[field] for field in ('id', 'short', 'title'))):
            raise ValueError('Unexpected hl todo row or project')
        tasks.append({field: row[field] for field in QUEUE_FIELDS})
    return {'source': 'hl todo', 'project': project, 'selection': 'box-safe', 'tasks': tasks}


def scratch(root, task, *, as_directory=False):
    if not TASK_LABEL.fullmatch(task):
        raise ValueError('Invalid scratch task label')
    if not root.is_absolute() or root.is_symlink():
        raise ValueError('Scratch root must be an existing absolute directory')
    root = root.resolve(strict=True)
    with directory(root) as descriptor:
        info = os.fstat(descriptor)
        if info.st_uid != os.getuid() or info.st_mode & 0o002:
            raise ValueError('Scratch root must be owned by the caller and not world-writable')
        name = f'task-{task}-{uuid.uuid4().hex}'
        if as_directory:
            os.mkdir(name, mode=0o700, dir_fd=descriptor)
        else:
            file = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=descriptor)
            os.close(file)
    return {'task': task, 'path': str(root / name), 'retention': 'host-managed',
            'kind': 'directory' if as_directory else 'file'}


def todo_action(args):
    if not TASK_LABEL.fullmatch(args.id):
        raise ValueError('Use an exact shared TODO task ID')
    command = ['todo', args.operation, args.id]
    if args.operation in ('claim', 'release'):
        if not re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,31}', args.owner or ''):
            raise ValueError('The shared TODO action requires a valid --owner')
        command.extend(('--by', args.owner))
    else:
        if not isinstance(args.note, str) or not args.note.strip() or len(args.note) > 1000:
            raise ValueError('The shared TODO action requires a note up to 1000 characters')
        command.extend(('--note', args.note))
    return {'source': 'hl todo', 'operation': args.operation, 'task': args.id,
            'result': platform_output(*command).strip()}


def submit_review(args):
    if not TASK_LABEL.fullmatch(args.id):
        raise ValueError('Use an exact shared TODO task ID')
    fields = ('title', 'summary', 'accept')
    if any(not getattr(args, key).strip() or len(getattr(args, key)) > 2000 for key in fields):
        raise ValueError('Provide bounded title, summary and acceptance instructions')
    command = ['review', 'add', args.id]
    for key in fields:
        command.extend(('--' + key, getattr(args, key)))
    return {'source': 'hl review', 'task': args.id, 'result': platform_output(*command).strip()}


def execute(args):
    if args.action == 'todo':
        return todo_action(args)
    if args.action == 'review':
        return submit_review(args)
    if args.action == 'queue':
        return queue(args.project_key, args.limit)
    if args.action == 'scratch':
        return scratch(args.root, args.task, as_directory=args.directory)
    command = ('disk', '--json') if args.action == 'disk' else ('cleanup', 'status', '--json')
    report = json.loads(platform_output(*command))
    if not isinstance(report, dict):
        raise ValueError('Unexpected hl report format')
    return report
