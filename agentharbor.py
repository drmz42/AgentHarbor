#!/usr/bin/env python3
"""AgentHarbor: local coordination, documentation and bounded discovery."""
import argparse
import acceptance
import capabilities
import hashlib
from contextlib import closing
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
import resource_guard
import workspace_lifecycle
import maintenance
import project_backup
import project_doctor
import work_cycle
import launch
import workflow
if os.name == 'nt':
    import windows_pilot
else:
    import fcntl
    import host_inventory
    import inventory_schedule
    import init_recovery
    import template_upgrade
    import operator_reports

VERSION = '0.2.0-rc.5'
SOURCE = Path(__file__).resolve().parent


def output(value):
    print(json.dumps(value, ensure_ascii=os.name == 'nt', indent=2))


def git(root, *args):
    if os.name == 'nt':
        return windows_pilot.git(root, *args)
    return subprocess.check_output(['git', '-C', str(root), *args], text=True,
                                   stderr=subprocess.PIPE, timeout=30).strip()


def confined(root, relative):
    path = Path(relative)
    if path.is_absolute() or '..' in path.parts or not path.parts:
        raise ValueError('Expected a relative path inside the project')
    candidate = root / path
    if os.name == 'nt':
        windows_pilot.local_path(candidate)
    for parent in [candidate, *candidate.parents]:
        if parent == root:
            break
        if parent.is_symlink():
            raise ValueError('Symlink paths are not supported')
    if not candidate.resolve().is_relative_to(root):
        raise ValueError('Path escapes the project')
    return candidate


class ProjectConnection(sqlite3.Connection):
    """Hold the cooperative project read-lock for the database connection lifetime."""
    _project_lock = None

    def close(self):
        try:
            super().close()
        finally:
            descriptor, self._project_lock = self._project_lock, None
            if descriptor is not None:
                os.close(descriptor)

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


def database(root):
    state = root / '.agentharbor'
    if os.name == 'nt':
        return windows_pilot.database(root)
    if (state / 'windows-pilot').exists():
        raise ValueError('Isolated Windows pilot state is not a Linux project')
    if state.is_symlink() or not state.is_dir():
        raise ValueError('Run init for this project first')
    path = state / 'state.sqlite3'
    if path.is_symlink() or not path.is_file():
        raise ValueError('Missing or unsafe state database')
    descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    connection = None
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Project is busy with exclusive initialization, upgrade or restore')
        connection = sqlite3.connect(path, timeout=10, factory=ProjectConnection)
        connection._project_lock = descriptor
        descriptor = None
        connection.row_factory = sqlite3.Row
        init_recovery.require_linux_state(connection)
        return connection
    except Exception:
        if connection is not None:
            connection.close()
        if descriptor is not None:
            os.close(descriptor)
        raise


def onboarding_plan(root):
    """Bind the review to template bytes and every affected existing file."""
    if not root.is_dir():
        raise ValueError('Project directory must already exist')
    state = confined(root, '.agentharbor')
    if state.exists():
        raise ValueError('Project already has state; onboarding never resets it')
    records = []
    for src in sorted((SOURCE / 'templates').rglob('*')):
        if not src.is_file():
            continue
        relative = str(src.relative_to(SOURCE / 'templates'))
        dst = confined(root, relative)
        for parent in dst.parents:
            if parent == root:
                break
            if parent.exists() and not parent.is_dir():
                raise ValueError('Template parent is not a directory: ' + str(parent.relative_to(root)))
        existing_hash = None
        if dst.exists():
            if not dst.is_file() or dst.stat().st_size > 2 * 1024 * 1024:
                raise ValueError('Existing template destination is not a bounded regular file: ' + relative)
            existing_hash = hashlib.sha256(dst.read_bytes()).hexdigest()
        records.append({'path': relative, 'action': 'preserve' if existing_hash else 'create',
                        'existing_sha256': existing_hash,
                        'template_sha256': hashlib.sha256(src.read_bytes()).hexdigest()})
    encoded = json.dumps({'root': str(root), 'files': records}, sort_keys=True).encode()
    return {'files': records, 'review': hashlib.sha256(encoded).hexdigest(),
            'note': 'Existing files remain authoritative. Conflicting templates are private review candidates.'}


def default_config():
    return {'schema_version': 1, 'version': VERSION,
            'budgets': {'AGENTS.md': 8000, 'skill': 3000, 'doc': 12000},
            'resources': {'min_available_mib': 512, 'max_load_per_cpu': 1.0}}


def initialize(root, review=None):
    if os.name == 'nt':
        windows_pilot.local_path(root)
        if review is not None:
            raise ValueError('Windows pilot only supports fresh init')
        return _initialize(root)
    # Serialize cooperating initializers without creating a lock in projectources.
    descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return _initialize(root, review)
    finally:
        os.close(descriptor)


def _initialize(root, review=None):
    if not root.is_dir():
        raise ValueError('Project directory must already exist')
    files = [p for p in (SOURCE / 'templates').rglob('*') if p.is_file()]
    destinations = [(p, confined(root, str(p.relative_to(SOURCE / 'templates')))) for p in files]
    collisions = [str(dst.relative_to(root)) for _, dst in destinations if dst.exists()]
    if review is not None and onboarding_plan(root)['review'] != review:
        raise ValueError('Onboarding preview is stale; preview again')
    if (collisions and review is None) or (root / '.agentharbor').exists() or (root / '.agentharbor').is_symlink():
        raise ValueError('Init refuses existing files/state: ' + ', '.join(collisions))
    # Explicitly protect state from accidental Git publication without rewriting .gitignore.
    if (root / '.git').exists():
        if os.name == 'nt':
            windows_pilot.exclude_state(root)
        else:
            exclude = Path(git(root, 'rev-parse', '--path-format=absolute', '--git-path', 'info/exclude'))
            existing = exclude.read_text() if exclude.exists() else ''
            if '/.agentharbor/' not in existing.splitlines():
                with exclude.open('a') as handle:
                    handle.write('\n/.agentharbor/\n')
    state = root / '.agentharbor'
    state.mkdir(mode=0o700)
    config = default_config()
    (state / 'config.json').write_text(json.dumps(config, indent=2) + '\n')
    with closing(sqlite3.connect(state / 'state.sqlite3')) as db, db:
        if os.name == 'nt':
            db.execute(f'PRAGMA application_id={windows_pilot.APP_ID}')
        db.executescript('''
        PRAGMA user_version=1;
        CREATE TABLE tasks(id TEXT PRIMARY KEY,title TEXT NOT NULL,status TEXT NOT NULL,
                           owner TEXT,created INTEGER NOT NULL);
        CREATE TABLE events(seq INTEGER PRIMARY KEY,id TEXT NOT NULL,action TEXT NOT NULL,
                            owner TEXT,created INTEGER NOT NULL);
        CREATE TABLE workspaces(path TEXT PRIMARY KEY,base TEXT NOT NULL,owner TEXT NOT NULL,
                                status TEXT NOT NULL);
        CREATE TABLE artifacts(path TEXT PRIMARY KEY,policy TEXT NOT NULL,reason TEXT NOT NULL,
                               owner TEXT NOT NULL,release_when TEXT NOT NULL,recipe TEXT NOT NULL);
        ''')
    if os.name != 'nt':
        journal = init_recovery.prepare(root, SOURCE, destinations, collisions)
    for src, dst in destinations:
        if review is not None and dst.exists():
            dst = confined(root, '.agentharbor/template-candidates/' + str(src.relative_to(SOURCE / 'templates')))
        dst.parent.mkdir(parents=True, exist_ok=True)
        with dst.open('xb') as handle:
            handle.write(src.read_bytes())
    if os.name == 'nt':
        windows_pilot.finish_init(root)
    else:
        init_recovery.finish(root, journal)
    return {'initialized': str(root), 'version': VERSION, 'templates': len(files),
            'preserved': collisions, 'manual_review_required': bool(collisions)}


def tasks(root, args):
    db = database(root)
    try:
        with db:
            if args.action in ('show', 'brief'):
                db.execute('BEGIN')
                if args.action == 'brief':
                    return workflow.brief(root, db, args.id)
                return work_cycle.details(db, args.id)
            if args.action == 'search':
                return work_cycle.search_tasks(db, args.query, args.limit, args.days, args.reviews)
            if args.action in ('list', 'history'):
                if args.action == 'history':
                    rows = db.execute('SELECT * FROM events ORDER BY seq DESC LIMIT ?', (args.limit,))
                else:
                    rows = db.execute("SELECT * FROM tasks WHERE (? OR status!='done') ORDER BY created,id LIMIT ?",
                                      (args.all, args.limit))
                return [dict(row) for row in rows]
            db.execute('BEGIN IMMEDIATE')
            if args.action == 'add':
                if not args.title.strip() or len(args.title) > 500:
                    raise ValueError('Title must contain 1–500 characters')
                task_id = 'AH-' + uuid.uuid4().hex[:12].upper()
                db.execute('INSERT INTO tasks VALUES (?,?,?,?,?)',
                           (task_id, args.title.strip(), 'open', None, int(time.time())))
                work_cycle.record_intent(db, task_id, getattr(args, 'why', ''), getattr(args, 'success', ''))
                work_cycle.record_dependencies(db, task_id, getattr(args, 'depends', None) or [])
                if getattr(args, 'acceptance', None) is not None:
                    acceptance.record(db, task_id, acceptance.read(confined(root, args.acceptance)))
                owner = None
            else:
                task_id = args.id
                row = db.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
                if row is None:
                    raise ValueError('Unknown task ID')
                owner = args.owner.strip()
                if not owner:
                    raise ValueError('Owner is required')
                if args.action == 'claim':
                    work_cycle.bounded(owner, 'Owner', 200)
                    if row['status'] != 'open':
                        raise ValueError('Task is already claimed or completed')
                    held = workflow.workspaces_for(db, task_id)
                    if any(row['contract'].get('workflow') and row['status'] != 'released'
                           and row['owner'] != owner for row in held):
                        raise ValueError('The task workspace belongs to another owner')
                    blockers = work_cycle.open_dependencies(db, task_id)
                    if blockers:
                        raise ValueError('Blocked by unfinished tasks: ' + ', '.join(blockers))
                    db.execute("UPDATE tasks SET status='doing',owner=? WHERE id=?", (owner, task_id))
                elif args.action == 'release':
                    # Hand an abandoned claim back to the queue; files and workspaces are untouched.
                    if row['status'] != 'doing' or row['owner'] != owner:
                        raise ValueError('Only the recorded owner can release a claimed task')
                    held = workflow.workspaces_for(db, task_id)
                    if workflow.pending(db, task_id) or any(
                            row['contract'].get('workflow') and row['status'] != 'released' for row in held):
                        raise ValueError('Use workflow transfer to hand off a task with a held workspace')
                    reason = (args.reason or '').strip()
                    if not reason or len(reason) > 500 or '\n' in reason:
                        raise ValueError('Release needs a single-line reason up to 500 characters')
                    db.execute("UPDATE tasks SET status='open',owner=NULL WHERE id=?", (task_id,))
                else:
                    if row['status'] != 'doing' or row['owner'] != owner:
                        raise ValueError('Only the recorded owner can complete a claimed task')
                    workflow.require_decision(db, task_id)
                    work_cycle.require_review(root, db, task_id)
                    workspace_lifecycle.require_completion(root, db, task_id, git)
                    db.execute("UPDATE tasks SET status='done' WHERE id=?", (task_id,))
            db.execute('INSERT INTO events(id,action,owner,created) VALUES (?,?,?,?)',
                       (task_id, args.action, owner, int(time.time())))
            return dict(db.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone())
    finally:
        db.close()


def workspace(root, args):
    if args.action == 'audit':
        return workspace_lifecycle.review_report(root, args, git, database)
    if args.action not in ('create', 'list'):
        return workspace_lifecycle.execute(root, args, git, database)
    db = database(root)
    try:
        if args.action == 'list':
            return [dict(row) for row in db.execute('SELECT * FROM workspaces ORDER BY path LIMIT 100')]
        if not args.owner.strip():
            raise ValueError('Owner is required')
        deliverable = workspace_lifecycle.purpose(args.purpose)
        if args.base.startswith('-'):
            raise ValueError('Invalid base ref')
        target = Path(args.path).absolute()
        if target != target.resolve():
            raise ValueError('Workspace path must use its canonical absolute spelling')
        if target.exists() or target.is_symlink() or not target.parent.is_dir():
            raise ValueError('Workspace must be a new path in an existing parent directory')
        base = git(root, 'rev-parse', '--verify', args.base + '^{commit}')
        with db:
            db.execute('BEGIN IMMEDIATE')
            task_id = workspace_lifecycle.task_link(db, args.task, args.owner)
            exclusive = getattr(args, 'workflow', False)
            workspace_lifecycle.check_task_link(db, task_id, target, exclusive=exclusive)
            db.execute('INSERT INTO workspaces VALUES (?,?,?,?)', (str(target), base, args.owner, 'creating'))
            intent = workspace_lifecycle.creation_intent(args.owner, base, deliverable, task_id)
            workspace_lifecycle.save(db, str(target), intent | {'workflow': True} if exclusive else intent)
        try:
            git(root, 'worktree', 'add', '--detach', '--lock', '--reason', 'agentharbor-active', str(target), base)
        except Exception:
            with db:
                db.execute("UPDATE workspaces SET status='needs-review' WHERE path=?", (str(target),))
            raise
        with db:
            intent = workspace_lifecycle.metadata(db, str(target))
            workspace_lifecycle.save(db, str(target), intent | {'state': 'active'})
            db.execute("UPDATE workspaces SET status='active' WHERE path=?", (str(target),))
        return {'path': str(target), 'base': base, 'owner': args.owner, 'purpose': deliverable, 'task_id': task_id, 'locked': True}
    finally:
        db.close()


def artifacts(root, args):
    db = database(root)
    try:
        if args.command == 'cleanup' or args.action == 'list':
            rows = [dict(row) for row in db.execute('SELECT * FROM artifacts ORDER BY path LIMIT 100')]
            for row in rows:
                row['retention'] = workspace_lifecycle.artifact_metadata(db, row['path'])
            return {'artifacts': rows, 'mode': 'report-only', 'deletion_supported': False,
                    'note': 'Registration is not proof that a path is safe to remove.'}
        confined(root, args.path)
        if not args.reason.strip() or not args.owner.strip():
            raise ValueError('Reason and owner must be nonempty')
        if args.policy == 'retain' and not args.release_when.strip():
            raise ValueError('Retained artifacts require a release condition')
        if args.policy == 'reproducible' and not args.recipe.strip():
            raise ValueError('Reproducible artifacts require a recipe; it is never executed')
        fields = workspace_lifecycle.retention_fields(args) if args.policy == 'retain' else {}
        with db:
            db.execute('BEGIN IMMEDIATE')
            task_id = workspace_lifecycle.task_link(db, args.task, args.owner)
            db.execute('INSERT INTO artifacts VALUES (?,?,?,?,?,?)',
                       (args.path, args.policy, args.reason, args.owner, args.release_when, args.recipe))
            workspace_lifecycle.save_artifact_metadata(db, args.path, fields | {'task_id': task_id, 'owner': args.owner})
        return {'registered': args.path, 'policy': args.policy}
    finally:
        db.close()


def documentation(root):
    config_path = confined(root, '.agentharbor/config.json')
    config = json.loads(config_path.read_text())
    expected = {root / p.relative_to(SOURCE / 'templates')
                for p in (SOURCE / 'templates').rglob('*.md')}
    paths = sorted(expected | set((root / 'docs/agentharbor').glob('*.md')) |
                   set((root / '.agents/skills').glob('agentharbor-*/SKILL.md')))
    if len(paths) > 100:
        raise ValueError('Documentation scan exceeds 100 files; split the project scope')
    results, failures = [], []
    for path in paths:
        relative = str(path.relative_to(root))
        confined(root, relative)
        if not path.is_file() or path.stat().st_size > 2 * 1024 * 1024:
            issue = 'missing-file' if not path.is_file() else 'file-too-large'
            results.append({'path': relative, 'issues': [issue]})
            failures.append(issue)
            continue
        text = path.read_text(encoding='utf-8')
        kind = 'AGENTS.md' if relative == 'AGENTS.md' else 'skill' if path.name == 'SKILL.md' else 'doc'
        budget = config['budgets'][kind]
        issues = []
        if len(text) > budget:
            issues.append('character-budget-exceeded')
        for target in re.findall(r'\]\(([^)]+)\)', text):
            target = target.split('#')[0]
            if target and not re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:', target):
                destination = (path.parent / target).resolve()
                if not destination.is_relative_to(root) or not destination.is_file():
                    issues.append('invalid-local-link:' + target)
        if kind == 'skill' and not re.match(r'\A---\nname: [a-z0-9-]+\ndescription: .+\n---\n', text):
            issues.append('invalid-skill-frontmatter')
        record = {'path': relative, 'characters': len(text), 'bytes': len(text.encode()),
                  'words': len(text.split()), 'budget': budget, 'issues': issues}
        results.append(record)
        failures.extend(issues)
    return {'files': results, 'ok': not failures, 'tokens': 'not measured',
            'freshness': 'Links and sizes checked; factual accuracy needs evidence and review.'}


def inventory():
    result = {'scope': 'local read-only metadata', 'cpu_count': os.cpu_count(),
              'platform': sys.platform, 'services': [], 'unknown': []}
    if sys.platform != 'linux':
        result['unknown'].append('Linux /proc metrics and systemd are unavailable')
        return result
    try:
        values = {}
        for line in Path('/proc/meminfo').read_text().splitlines():
            key, value = line.split(':', 1)
            if key in ('MemTotal', 'MemAvailable', 'SwapTotal', 'SwapFree'):
                values[key] = int(value.strip().split()[0]) // 1024
        result['memory_mib'] = values
        result['load_1m'] = os.getloadavg()[0]
        disk = shutil.disk_usage('/')
        result['root_disk_mib'] = {'total': disk.total // 1048576, 'free': disk.free // 1048576}
    except (OSError, ValueError) as exc:
        result['unknown'].append(type(exc).__name__ + ': metrics unavailable')
    if shutil.which('systemctl'):
        try:
            # No unit contents, command lines, logs, process environments or remote probes.
            text = subprocess.check_output(['systemctl', 'list-units', '--type=service', '--all',
                                            '--no-pager', '--no-legend', '--plain'],
                                           text=True, stderr=subprocess.PIPE, timeout=10)
            lines = text.splitlines()
            for line in lines[:200]:
                fields = line.split()
                if len(fields) >= 4:
                    result['services'].append(dict(zip(('unit', 'load', 'active', 'sub'), fields[:4])))
            result['services_truncated'] = len(lines) > 200
        except (OSError, subprocess.SubprocessError):
            result['unknown'].append('systemd inventory unavailable')
    else:
        result['unknown'].append('systemctl not installed')
    return result


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--version', action='version', version=VERSION)
    p.add_argument('--project', type=Path)
    commands = p.add_subparsers(dest='command', required=True)
    commands.add_parser('setup', help='Set up projects, agent and scratch retention')
    start = commands.add_parser('start', help='Open the project launcher')
    start.add_argument('--project-key', help='Launch a registered project directly')
    start.add_argument('--agent', choices=launch.CLIENTS)
    registry = commands.add_parser('projects').add_subparsers(dest='action', required=True)
    registry.add_parser('list')
    add_project = registry.add_parser('add')
    add_project.add_argument('key')
    add_project.add_argument('--path', type=Path, required=True)
    add_project.add_argument('--agent', choices=launch.CLIENTS, default=launch.CLIENTS[0])
    add_project.add_argument('--todo', choices=('local', 'hl'), default='local')
    add_project.add_argument('--queue-key')
    registry.add_parser('remove').add_argument('key')
    import_projects = registry.add_parser('import-hl')
    import_projects.add_argument('--agent', choices=launch.CLIENTS, default=launch.CLIENTS[0])
    maintenance_actions = commands.add_parser('maintenance').add_subparsers(dest='action', required=True)
    for action in ('preview', 'run', 'tick'):
        maintenance_actions.add_parser(action)
    maintenance_actions.add_parser('scratch').add_argument('--task', required=True)
    if (SOURCE / 'jobs.py').is_file():
        job_commands = commands.add_parser('jobs').add_subparsers(dest='action', required=True)
        for action in ('preview', 'run'):
            job = job_commands.add_parser(action)
            job.add_argument('--plan', type=Path, required=True)
            job.add_argument('--budget-seconds', type=int, default=3600)
        job_commands.add_parser('report')
    commands.add_parser('init')
    onboarding = commands.add_parser('onboard').add_subparsers(dest='action', required=True)
    onboarding.add_parser('preview')
    onboarding.add_parser('apply').add_argument('--review', required=True)
    for action in ('preview-recover', 'recover'):
        recovery = onboarding.add_parser(action)
        recovery.add_argument('--owner', required=True)
        recovery.add_argument('--reason', required=True)
        if action == 'recover':
            recovery.add_argument('--review', required=True)
    upgrade = commands.add_parser('upgrade').add_subparsers(dest='action', required=True)
    for action in ('preview', 'apply', 'preview-recover', 'recover'):
        q = upgrade.add_parser(action)
        if action in ('preview-recover', 'recover'):
            q.add_argument('id')
        q.add_argument('--owner', required=True)
        q.add_argument('--reason', required=True)
        if action in ('apply', 'recover'):
            q.add_argument('--review', required=True)
    commands.add_parser('doctor')
    capability = commands.add_parser('capabilities', help='Show capability availability and requirements')
    capability.add_argument('action', choices=('list', 'show'), nargs='?', default='list')
    capability.add_argument('id', nargs='?')
    health = commands.add_parser('health')
    health.add_argument('--verify-backup', action='store_true')
    backups = commands.add_parser('backup').add_subparsers(dest='action', required=True)
    backups.add_parser('list')
    backups.add_parser('verify').add_argument('id')
    backups.add_parser('restore-test').add_argument('id')
    for action in ('preview-restore', 'restore'):
        item = backups.add_parser(action)
        item.add_argument('id'); item.add_argument('--owner', required=True)
        if action == 'restore':
            item.add_argument('--review', required=True)
    checkpoint = backups.add_parser('create')
    for name in ('owner', 'reason', 'release-when', 'review-on'):
        checkpoint.add_argument('--' + name, required=True)
    if os.name != 'nt' and (SOURCE / 'waste_sessions.py').is_file():
        waste = commands.add_parser('waste').add_subparsers(dest='action', required=True)
        sessions = waste.add_parser('sessions')
        sessions.add_argument('--days', type=int, choices=range(1, 366), default=7)
        from insights import MAX_SESSION_FILES
        sessions.add_argument('--top', type=int, choices=range(1, MAX_SESSION_FILES + 1), default=10)
        sessions.add_argument('--claude-dir', type=Path)
        sessions.add_argument('--codex-dir', '--sessions-dir', dest='codex_dir', type=Path)
        sessions.add_argument('--all-projects', action='store_true',
                              help='Include all local sessions across projects (CLI only)')
        sessions.add_argument('--json', action='store_true', help='JSON output (also the default)')
    if (SOURCE / 'web_panel.py').is_file():
        import web_panel
        web = commands.add_parser('web').add_subparsers(dest='action', required=True)
        web.add_parser('init')
        serve = web.add_parser('serve')
        if (SOURCE / 'waste_sessions.py').is_file():
            serve.add_argument('--project-sessions', action='store_true',
                               help='Enable local session reports for this project')
        serve.add_argument('--port', type=web_panel.port_number, default=8765)
    inventory_command = commands.add_parser('inventory')
    inventory_command.add_argument('action', choices=('scan', 'observe', 'preview', 'apply', 'status', 'drift'), nargs='?', default='scan')
    inventory_command.add_argument('--notify', action='store_true', help='drift: send one opt-in notification per new drift')
    inventory_command.add_argument('--project-root', action='append', default=[], type=Path)
    inventory_command.add_argument('--containers', action='store_true')
    inventory_command.add_argument('--save', action='store_true')
    inventory_command.add_argument('--snapshot', type=Path)
    inventory_command.add_argument('--review')
    inventory_command.add_argument('--full', action='store_true')
    inventory_command.add_argument('--limit', type=int, choices=range(1, 101), default=20)
    schedule = commands.add_parser('inventory-schedule')
    schedule.add_argument('action', choices=('preview', 'apply'))
    schedule.add_argument('--minutes', type=int, choices=range(5, 1441), default=60)
    schedule.add_argument('--review')
    schedule.add_argument('--guard-state-dir', type=Path)
    commands.add_parser('resources')
    platform = commands.add_parser('platform', help='Use an installed hl and allocate disposable scratch')
    platform_actions = platform.add_subparsers(dest='action', required=True)
    queue = platform_actions.add_parser('queue', help='Read the project box-safe hl todo queue')
    queue.add_argument('--project-key', required=True)
    queue.add_argument('--limit', type=int, choices=range(1, 101), default=20)
    shared_task = platform_actions.add_parser('todo')
    shared_task.add_argument('operation', choices=('claim', 'release', 'progress', 'complete'))
    shared_task.add_argument('id')
    shared_task.add_argument('--owner')
    shared_task.add_argument('--note')
    shared_review = platform_actions.add_parser('review')
    shared_review.add_argument('id')
    for field in ('title', 'summary', 'accept'):
        shared_review.add_argument('--' + field, required=True)
    platform_actions.add_parser('disk')
    platform_actions.add_parser('cleanup-status')
    scratch = platform_actions.add_parser('scratch')
    scratch.add_argument('--root', type=Path, required=True, help='Existing operator-managed scratch root')
    scratch.add_argument('--task', required=True, help='Task ID used to label the allocation')
    scratch.add_argument('--directory', action='store_true', help='Use a root with directory retention')
    guard = commands.add_parser('guard')
    guard.add_argument('--state-dir', type=Path)
    actions = guard.add_subparsers(dest='action', required=True)
    for action in ('init', 'status'):
        actions.add_parser(action)
    reconcile = actions.add_parser('reconcile'); reconcile.add_argument('id')
    for action in ('preview-recover', 'recover'):
        recovery = actions.add_parser(action); recovery.add_argument('id')
        if action == 'recover':
            recovery.add_argument('--review', required=True)
    run = actions.add_parser('run')
    for name in ('cpu-percent', 'memory-mib', 'pids', 'runtime-seconds'):
        run.add_argument('--' + name, type=int)
    run.add_argument('--wait-seconds', type=int, default=0)
    run.add_argument('job_command', nargs=argparse.REMAINDER)
    docs = commands.add_parser('docs').add_subparsers(dest='action', required=True)
    docs.add_parser('check')
    t = commands.add_parser('tasks').add_subparsers(dest='action', required=True)
    add = t.add_parser('add'); add.add_argument('--title', required=True)
    add.add_argument('--why', default=''); add.add_argument('--success', default='')
    for action in ('list', 'history'):
        q = t.add_parser(action); q.add_argument('--limit', type=int, choices=range(1, 101), default=20)
        q.add_argument('--all', action='store_true')
    search = t.add_parser('search')
    search.add_argument('query')
    search.add_argument('--limit', type=int, choices=range(1, 11), default=5)
    search.add_argument('--days', type=int, choices=range(1, 366))
    search.add_argument('--reviews', action='store_true')
    show = t.add_parser('show'); show.add_argument('id')
    t.add_parser('brief', help='Compact task status and next check').add_argument('id')
    for action in ('claim', 'done', 'release'):
        q = t.add_parser(action); q.add_argument('id'); q.add_argument('--owner', required=True)
        if action == 'release':
            q.add_argument('--reason', required=True)
    add.add_argument('--depends', action='append', metavar='TASK_ID')
    add.add_argument('--acceptance', metavar='PLAN.json', help='Require a structured workflow review')
    flow = commands.add_parser('workflow').add_subparsers(dest='action', required=True)
    flow.add_parser('status').add_argument('id')
    storage = flow.add_parser('storage')
    storage.add_argument('id')
    storage.add_argument('--owner', required=True)
    storage.add_argument('--scratch', action='store_true')
    for action in ('take', 'resume'):
        operate = flow.add_parser(action)
        operate.add_argument('id')
        operate.add_argument('--owner', required=True)
        operate.add_argument('--agent', choices=launch.CLIENTS)
        operate.add_argument('--path', type=Path)
        if action == 'take':
            operate.add_argument('--purpose')
            operate.add_argument('--base', default='HEAD')
    transfer = flow.add_parser('transfer')
    transfer.add_argument('id')
    for field in ('owner', 'to', 'summary'):
        transfer.add_argument('--' + field, required=True)
    for action in ('draft', 'check-proof'):
        evidence = flow.add_parser(action, help='Prepare or check strict evidence without submitting it')
        evidence.add_argument('id')
        evidence.add_argument('--owner', required=True)
        evidence.add_argument('--environment', required=True)
        if action == 'check-proof':
            evidence.add_argument('--proof', metavar='PROOF.json', required=True)
    submit = flow.add_parser('submit')
    submit.add_argument('id')
    for field in ('owner', 'summary', 'checks', 'environment'):
        submit.add_argument('--' + field, required=True)
    submit.add_argument('--level', choices=work_cycle.EVIDENCE_LEVELS, required=True)
    submit.add_argument('--retain-ref')
    submit.add_argument('--proof', metavar='PROOF.json', help='Per-criterion results for --acceptance')
    for action in ('accept', 'return'):
        review_packet = flow.add_parser(action)
        review_packet.add_argument('id')
        review_packet.add_argument('--packet', required=True, type=int)
        review_packet.add_argument('--reviewer', required=True)
        review_packet.add_argument('--feedback', required=True)
    w = commands.add_parser('workspace').add_subparsers(dest='action', required=True)
    w.add_parser('list')
    audit = w.add_parser('audit')
    audit.add_argument('--limit', type=int, choices=range(1, 101), default=20)
    audit.add_argument('--save', action='store_true')
    for action in ('annotate', 'finish-check', 'register-artifact', 'resolve-artifact'):
        operation = w.add_parser(action)
        operation.add_argument('--path', required=True)
        operation.add_argument('--owner', required=True)
        if action == 'annotate':
            operation.add_argument('--purpose', required=True)
            operation.add_argument('--task', default='')
        if action in ('register-artifact', 'resolve-artifact'):
            operation.add_argument('--artifact', required=True)
            operation.add_argument('--reason', required=True)
        if action == 'register-artifact':
            operation.add_argument('--policy', choices=('retain', 'reproducible'), required=True)
            operation.add_argument('--kind', choices=('source', 'evidence', 'recovery', 'generated'))
            for field in ('dependency', 'release-when', 'review-on', 'recipe'):
                operation.add_argument('--' + field, default='')
    status = w.add_parser('status'); status.add_argument('--path', required=True)
    scopes = w.add_parser('claims'); scopes.add_argument('--path', required=True)
    preflight = w.add_parser('preflight')
    for name in ('path', 'owner', 'base-ref'):
        preflight.add_argument('--' + name, required=True)
    preflight.add_argument('--target', action='append', required=True)
    resume = w.add_parser('resume')
    for name in ('path', 'owner', 'reason'):
        resume.add_argument('--' + name, required=True)
    for action in ('retain', 'ready'):
        lifecycle = w.add_parser(action)
        for name in ('path', 'owner', 'reason', 'dependency', 'release-when', 'review-on'):
            lifecycle.add_argument('--' + name, required=True)
        lifecycle.add_argument('--retain-ref', default='')
        if action == 'retain':
            lifecycle.add_argument('--completed', action='store_true')
    for action in ('preview-recover-lock', 'recover-lock', 'preview-recover-create', 'recover-create'):
        recovery = w.add_parser(action)
        for name in ('path', 'owner', 'reason', 'dependency', 'release-when', 'review-on'):
            recovery.add_argument('--' + name, required=True)
        if action in ('recover-lock', 'recover-create'):
            recovery.add_argument('--review', required=True)
    for action in ('preview-release', 'release'):
        lifecycle = w.add_parser(action)
        for name in ('path', 'owner', 'retain-ref'):
            lifecycle.add_argument('--' + name, required=True)
        if action == 'release':
            lifecycle.add_argument('--review', required=True)
    create = w.add_parser('create')
    create.add_argument('--path', required=True); create.add_argument('--owner', required=True)
    create.add_argument('--base', default='HEAD')
    create.add_argument('--purpose', default='')
    create.add_argument('--task', default='')
    a = commands.add_parser('artifacts').add_subparsers(dest='action', required=True)
    a.add_parser('list')
    register = a.add_parser('register')
    register.add_argument('--path', required=True)
    register.add_argument('--policy', choices=('retain', 'reproducible'), required=True)
    for name in ('reason', 'owner'):
        register.add_argument('--' + name, required=True)
    register.add_argument('--release-when', default=''); register.add_argument('--recipe', default='')
    for name in ('review-on', 'dependency', 'task'):
        register.add_argument('--' + name, default='')
    cleanup = commands.add_parser('cleanup').add_subparsers(dest='action', required=True)
    cleanup.add_parser('preview')
    discovery = cleanup.add_parser('discover')
    discovery.add_argument('--limit', type=int, choices=range(1, 101), default=20)
    cleanup.add_parser('trash')
    for action in ('preview-delete', 'delete'):
        item = cleanup.add_parser(action)
        item.add_argument('--path', required=True); item.add_argument('--owner', required=True)
        if action == 'delete':
            item.add_argument('--review', required=True)
    for action in ('restore', 'preview-purge', 'purge'):
        item = cleanup.add_parser(action)
        item.add_argument('--id', type=int, required=True); item.add_argument('--owner', required=True)
        if action in ('preview-purge', 'purge'):
            item.add_argument('--recovery-copy', type=Path)
        if action == 'purge':
            item.add_argument('--review', required=True)
    c = commands.add_parser('cycle').add_subparsers(dest='action', required=True)
    c.add_parser('show').add_argument('id')
    c.add_parser('incidents')
    review = c.add_parser('review'); review.add_argument('id')
    for name in ('owner', 'checks', 'summary'):
        review.add_argument('--' + name, required=True)
    review.add_argument('--reviewer', default='self')
    review.add_argument('--evidence-level', choices=work_cycle.EVIDENCE_LEVELS)
    review.add_argument('--evidence-environment')
    spec = c.add_parser('spec'); spec.add_argument('id'); spec.add_argument('--owner', required=True)
    incident = c.add_parser('incident-open')
    incident.add_argument('--title', required=True); incident.add_argument('--owner', required=True)
    close = c.add_parser('incident-close')
    close.add_argument('--path', required=True); close.add_argument('--owner', required=True)
    close.add_argument('--follow-up', default='')
    h = commands.add_parser('handoff').add_subparsers(dest='action', required=True)
    latest = h.add_parser('latest')
    latest.add_argument('--task')
    latest.add_argument('--days', type=int, choices=range(1, 366))
    latest.add_argument('--head', help='Only return a note recorded at this full Git commit ID')
    note = h.add_parser('write')
    for name in ('owner', 'summary', 'next'):
        note.add_argument('--' + name, required=True)
    for name in ('task', 'blockers', 'path'):
        note.add_argument('--' + name, default='')
    if (SOURCE / 'mcp_server.py').is_file():
        commands.add_parser('hook').add_argument('event', nargs='?', default='')
        commands.add_parser('mcp').add_subparsers(dest='action', required=True).add_parser('serve')
    secrets = commands.add_parser('secrets').add_subparsers(dest='action', required=True)
    scan = secrets.add_parser('scan'); scan.add_argument('--staged', action='store_true')
    scan.add_argument('--path', action='append')
    registry = secrets.add_parser('inventory')
    registry.add_argument('--root', action='append', help='directory to walk (repeatable; default: common host roots)')
    registry.add_argument('--map', type=Path, help='reviewed secrets map (JSON, paths only)')
    registry.add_argument('--state', type=Path, help='private file remembering reported paths (needs --map)')
    commands.add_parser('githooks').add_subparsers(dest='action', required=True).add_parser('install')
    githook = commands.add_parser('githook')
    githook.add_argument('kind', choices=('pre-commit', 'pre-push'))
    githook.add_argument('git_args', nargs=argparse.REMAINDER)  # remote name/URL passed by Git; unused
    commands.add_parser('agents')
    commands.add_parser('audit').add_subparsers(dest='action', required=True).add_parser('host')
    commands.add_parser('updates')
    watch = commands.add_parser('watch')
    watch.add_argument('--state-dir', type=Path)
    watch_actions = watch.add_subparsers(dest='action', required=True)
    watch_actions.add_parser('sample'); watch_actions.add_parser('status')
    watch_actions.add_parser('schedule-preview').add_argument('--minutes', type=int, default=5)
    apply_watch = watch_actions.add_parser('schedule-apply')
    apply_watch.add_argument('--minutes', type=int, default=5); apply_watch.add_argument('--review', required=True)
    gate = commands.add_parser('gate'); gate.add_argument('--url', action='append', required=True)
    usage = commands.add_parser('usage').add_subparsers(dest='action', required=True)
    usage.add_parser('report').add_argument('--days', type=int, choices=range(1, 366), default=7)
    codex_import = usage.add_parser('import-codex')
    codex_import.add_argument('--sessions-dir', type=Path, default=Path.home() / '.codex/sessions')
    codex_import.add_argument('--days', type=int, choices=range(1, 366), default=30)
    gemini_import = usage.add_parser('import-gemini')
    gemini_import.add_argument('--gemini-dir', type=Path, default=Path.home() / '.gemini')
    gemini_import.add_argument('--days', type=int, choices=range(1, 366), default=30)
    confab = commands.add_parser('confab').add_subparsers(dest='action', required=True)
    local = confab.add_parser('local')
    local.add_argument('--provider', choices=('claude-code', 'codex', 'gemini', 'opencode'), required=True)
    local.add_argument('--days', type=int, choices=range(1, 31), default=7)
    local.add_argument('--limit', type=int, choices=range(1, 21), default=10)
    commands.add_parser('context').add_subparsers(dest='action', required=True).add_parser('measure')
    upgrade = commands.add_parser('update').add_subparsers(dest='action', required=True).add_parser('check')
    upgrade.add_argument('--source', type=Path, required=True)
    upgrade.add_argument('--prefix', type=Path)
    upgrade.add_argument('--fetch', action='store_true')
    n = commands.add_parser('notify').add_subparsers(dest='action', required=True)
    for action in ('status', 'disable'):
        n.add_parser(action)
    n.add_parser('test').add_argument('--message', default='')
    configure = n.add_parser('setup')
    configure.add_argument('--format', choices=('json', 'slack', 'discord', 'telegram'), required=True)
    configure.add_argument('--chat-id', default='')
    configure.add_argument('--event', action='append', choices=('incident', 'pressure', 'drift', 'manual'))
    return p


def project_health(root, verify_backup):
    from types import SimpleNamespace
    backup_status = {'latest': None, 'verified': None}
    try:
        parent = project_backup.directory(root, confined)
        backups = project_backup.execute(root, SimpleNamespace(action='list'), confined, database)
        records = [parent / row['id'] for row in backups['checkpoints'] if not row['symlink']]
        if records:
            latest = max(records, key=lambda path: path.lstat().st_mtime)
            backup_status['latest'] = {'id': latest.name, 'age_seconds': max(0, int(time.time() - latest.lstat().st_mtime))}
            if verify_backup:
                project_backup.verify(latest)
                backup_status['verified'] = True
        backup_status['listing_complete'] = backups['listing_complete']
    except (OSError, ValueError, sqlite3.Error, KeyError, TypeError):
        backup_status['verified'] = False
    usage = shutil.disk_usage(root)
    job_report = {'installed': False}
    if (SOURCE / 'jobs.py').is_file():
        import jobs
        job_report = jobs.execute(root, SimpleNamespace(action='report'))
    return {'project': project_doctor.diagnose(root, VERSION), 'backup': backup_status,
            'disk': {'total_bytes': usage.total, 'used_bytes': usage.used, 'free_bytes': usage.free},
            'jobs': job_report,
            'scratch': launch.maintenance('preview', launch.profile()['cleanup'])}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv and sys.stdin.isatty():
        argv = ['start']
    args = parser().parse_args(argv)
    if os.name == 'nt':
        try:
            windows_pilot.check_command(args)
        except (ValueError, OSError) as exc:
            output({'error': str(exc) if isinstance(exc, ValueError) else type(exc).__name__, 'command': args.command})
            return 1
    if args.command == 'hook':
        import harness_hooks  # reads hook JSON from stdin; always exits 0
        return harness_hooks.main()
    root = (args.project or Path.cwd()).resolve()
    if os.name != 'nt' and (root / '.agentharbor/windows-pilot').exists():
        output({'error': 'Windows pilot projects cannot be used with the Linux runtime', 'command': args.command})
        return 1
    if args.command == 'githook':
        import secret_guard  # Git hook protocol: stderr messages and exit status only
        try:
            return secret_guard.githook(root, args.kind, '' if args.kind == 'pre-commit' else sys.stdin.read(1048576))
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            print('AgentHarbor githook failed closed: ' + type(exc).__name__, file=sys.stderr)
            return 1
    if args.command == 'mcp':
        import mcp_server
        if os.name != 'nt' and not (root / '.agentharbor').is_dir():
            import harness_hooks
            root = harness_hooks.project_root(str(root)) or root
        return mcp_server.serve(root, getattr(sys.stdin, 'buffer', sys.stdin), sys.stdout)
    try:
        if args.command in ('setup', 'start'):
            try:
                return launch.interactive(args, main, onboarding_plan)
            except EOFError:
                return 0
            except KeyboardInterrupt:
                return 130
        if args.command == 'projects':
            result = launch.projects(args)
        elif args.command == 'maintenance':
            if args.action == 'scratch':
                result = launch.allocate(args.task)
            else:
                result = launch.maintenance(args.action, launch.profile()['cleanup'])
        elif args.command == 'health':
            result = project_health(root, args.verify_backup)
        elif args.command == 'jobs':
            import jobs
            if not args.project:
                raise ValueError('Select the job project with --project')
            if args.action in ('preview', 'run') and not 1 <= args.budget_seconds <= 28800:
                raise ValueError('Job budget must be between 1 and 28800 seconds')
            result = jobs.execute(root, args)
            if args.action == 'run':
                output(result)
                return int(any(item['status'] not in ('passed', 'reused') for item in result['jobs']))
        elif args.command == 'waste' and args.action == 'sessions':
            import waste_sessions
            try:
                result = waste_sessions.sessions(args.claude_dir, args.codex_dir, args.days, args.top,
                                                  project=None if args.all_projects else str(root))
            except (ValueError, OSError, OverflowError):
                raise ValueError('Session report unavailable; inspect local inputs') from None
        elif args.command == 'platform':
            import platform_bridge
            result = platform_bridge.execute(args)
        elif args.command == 'capabilities':
            result = capabilities.catalog(root if args.project else None)
            if args.action == 'show':
                if not args.id:
                    raise ValueError('capabilities show requires a capability ID')
                matches = [item for item in result['capabilities'] if item['id'] == args.id]
                if not matches:
                    raise ValueError('Unknown capability: ' + args.id)
                result = matches[0]
        elif args.command == 'init':
            result = initialize(root)
        elif args.command == 'onboard':
            if args.action in ('preview-recover', 'recover'):
                result = init_recovery.execute(root, args, SOURCE, confined)
            else:
                result = onboarding_plan(root) if args.action == 'preview' else initialize(root, args.review)
        elif args.command == 'upgrade':
            result = template_upgrade.execute(root, args, SOURCE, confined, default_config())
        elif args.command == 'backup' and args.action in ('restore-test', 'preview-restore', 'restore'):
            import checkpoint_restore
            result = checkpoint_restore.execute(root, args, confined, database)
        elif args.command == 'backup':
            result = project_backup.execute(root, args, confined, database)
        elif args.command == 'web':
            import web_panel
            result = web_panel.execute(root, args, confined, database, tasks)
        elif args.command == 'guard':
            result = resource_guard.execute(root, args)
        elif args.command == 'tasks':
            result = tasks(root, args)
        elif args.command == 'workflow':
            if args.project is None:
                raise ValueError('Select the workflow coordinator with --project')
            result = workflow.execute(root, args, sys.modules[__name__])
            if 'exit_code' in result:
                output(result)
                return result['exit_code']
        elif args.command == 'workspace':
            result = workspace(root, args)
        elif args.command == 'cleanup' and args.action not in ('preview', 'discover'):
            import cleanup_guard
            result = cleanup_guard.execute(root, args, confined, database)
        elif args.command == 'cleanup' and args.action == 'discover':
            result = maintenance.discover(root, args, confined, database)
        elif args.command in ('artifacts', 'cleanup'):
            result = artifacts(root, args)
        elif args.command == 'cycle':
            result = work_cycle.execute(root, args, database, confined)
            if args.action == 'incident-open':
                import notify
                try:
                    result['notified'] = notify.send(root, 'incident', 'Incident opened: %s (%s)'
                                                     % (args.title.strip()[:200], result['created']))['sent']
                except (ValueError, OSError):
                    result['notified'] = False
        elif args.command == 'handoff':
            result = work_cycle.handoff(root, args, database)
        elif args.command == 'docs':
            result = documentation(root)
        elif args.command == 'secrets' and args.action == 'inventory':
            import secret_registry
            if args.state is not None and args.map is None:
                raise ValueError('--state needs --map')
            result = secret_registry.inventory(args.root, args.map, args.state)
        elif args.command in ('secrets', 'githooks'):
            import secret_guard
            result = secret_guard.execute(root, args)
        elif args.command == 'agents':
            result = operator_reports.agents(root, database)
        elif args.command == 'audit':
            result = operator_reports.host_audit()
        elif args.command == 'watch':
            import host_watch
            result = host_watch.execute(args)
        elif args.command == 'updates':
            result = operator_reports.updates()
        elif args.command == 'gate':
            result = operator_reports.gate(args.url)
        elif args.command == 'usage' and args.action == 'import-gemini':
            import insights
            database(root).close()
            result = insights.import_gemini(root, args.gemini_dir, args.days)
        elif args.command == 'usage' and args.action == 'import-codex':
            import insights
            database(root).close()
            result = insights.import_codex(root, args.sessions_dir, args.days)
        elif args.command == 'usage':
            result = operator_reports.usage_report(root, database, args.days)
        elif args.command == 'confab':
            import confab_bridge
            result = confab_bridge.local_sessions(root, args.provider, args.days, args.limit)
        elif args.command == 'context':
            import insights
            result = insights.context(root, database)
        elif args.command == 'update':
            import insights
            result = insights.update_check(args.source, args.prefix, args.fetch)
        elif args.command == 'notify':
            import notify
            result = notify.execute(root, args)
        elif args.command == 'inventory':
            result = host_inventory.execute(root, args)
        elif args.command == 'inventory-schedule':
            result = inventory_schedule.execute(root, args)
        elif args.command == 'resources':
            config = json.loads(confined(root, '.agentharbor/config.json').read_text())
            metrics = inventory()
            available = metrics.get('memory_mib', {}).get('MemAvailable')
            load = metrics.get('load_1m')
            cpus = metrics.get('cpu_count')
            policy = config['resources']
            allowed = (available is not None and load is not None and cpus is not None
                       and available >= policy['min_available_mib']
                       and load / cpus <= policy['max_load_per_cpu'])
            result = {'metrics': metrics, 'policy': policy, 'new_job_recommended': allowed,
                      'enforcement': False, 'note': 'Advisory host metrics; not cgroup-aware admission control.'}
        else:
            result = project_doctor.diagnose(root, VERSION)
        output(result)
        if args.command == 'guard' and args.action == 'run':
            return result['exit_code'] if 0 <= result['exit_code'] <= 255 else 1
        return 1 if args.command in ('docs', 'secrets', 'gate') and not result['ok'] else 0
    except (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError, KeyError, TypeError) as exc:
        # Never dump command output: it may contain private repository configuration.
        output({'error': str(exc) if isinstance(exc, ValueError) else type(exc).__name__, 'command': args.command})
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
