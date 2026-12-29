"""Work cycle: task intent, specs, review evidence, incidents and handoff packets.

Work-cycle metadata is additive and keeps the core schema at v1.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import time
import tempfile
import stat
import hashlib
import acceptance

if os.name != 'nt':
    import host_inventory

TEXT_LIMIT = 2000
SLUG = re.compile(r'[^a-z0-9]+')
GIT_HEAD = re.compile(r'[0-9a-f]{40}(?:[0-9a-f]{24})?')
TASK_SEARCH_ROWS = 200
EVIDENCE_LEVELS = acceptance.LEVELS
INCIDENT_SECTIONS = ('Impact', 'Timeline', 'Root cause', 'Detection', 'Fix', 'Prevention')


def bounded(value, name, limit=TEXT_LIMIT, required=True):
    value = (value or '').strip()
    if required and not value:
        raise ValueError(name + ' must be nonempty')
    if len(value) > limit:
        raise ValueError(name + ' exceeds %d characters' % limit)
    return value


def tables(db):
    db.execute('CREATE TABLE IF NOT EXISTS task_details(id TEXT PRIMARY KEY,why TEXT NOT NULL,success TEXT NOT NULL)')
    db.execute('''CREATE TABLE IF NOT EXISTS task_reviews(seq INTEGER PRIMARY KEY,id TEXT NOT NULL,owner TEXT NOT NULL,
                  reviewer TEXT NOT NULL,checks TEXT NOT NULL,summary TEXT NOT NULL,created INTEGER NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS incidents(path TEXT PRIMARY KEY,title TEXT NOT NULL,owner TEXT NOT NULL,
                  status TEXT NOT NULL,follow_up TEXT NOT NULL,created INTEGER NOT NULL,closed INTEGER)''')


def has_table(db, name):
    return db.execute('SELECT 1 FROM sqlite_master WHERE name=?', (name,)).fetchone() is not None


def search_tasks(db, query, limit, days, reviews):
    query = bounded(query, 'Search term', 80).casefold()
    since = int(time.time()) - days * 86400 if days else 0
    if reviews:
        rows = db.execute(
            'SELECT t.id,t.title,t.status,r.created,r.summary,r.checks '
            'FROM (SELECT id,created,summary,checks,seq FROM task_reviews ORDER BY seq DESC LIMIT ?) r '
            'JOIN tasks t ON t.id=r.id WHERE r.created>=? ORDER BY r.seq DESC',
            (TASK_SEARCH_ROWS, since),
        ) if has_table(db, 'task_reviews') else ()
        fields = ('summary', 'checks')
    else:
        rows = db.execute(
            'SELECT id,title,status,created FROM tasks ORDER BY rowid DESC LIMIT ?', (TASK_SEARCH_ROWS,),
        )
        fields = ('title',)
    matches = {}
    for row in rows:
        if row['created'] < since or row['id'] in matches:
            continue
        if any(query in row[field][:TEXT_LIMIT].casefold() for field in fields):
            match = {'id': row['id'], 'title': row['title'][:120], 'status': row['status']}
            if reviews or days:
                match['matched_at'] = row['created']
            matches[row['id']] = match
            if len(matches) == limit:
                break
    budget_field = 'recent_review_budget' if reviews else 'recent_task_budget'
    return {'tasks': list(matches.values()), budget_field: TASK_SEARCH_ROWS}


def config(root):
    value = json.loads(project_file(root, '.agentharbor/config.json').read_text())
    if not isinstance(value, dict) or not isinstance(value.get('cycle', {}), dict):
        raise ValueError('Invalid work-cycle configuration; review before continuing')
    policy = value.get('cycle', {})
    if not isinstance(policy.get('require_review', False), bool):
        raise ValueError('Invalid require_review in work-cycle configuration')
    if 'minimum_evidence_level' in policy and policy['minimum_evidence_level'] not in EVIDENCE_LEVELS:
        raise ValueError('Invalid minimum evidence level in work-cycle configuration')
    return policy


def project_file(root, relative, limit=20000):
    from agentharbor import confined
    path = confined(root, relative)
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError('Missing or oversized work-cycle input')
    return path


def record_intent(db, task_id, why, success):
    """Called inside the task-add transaction; empty intent stores nothing."""
    why = bounded(why, 'Why', required=False)
    success = bounded(success, 'Success', required=False)
    if why or success:
        tables(db)
        db.execute('INSERT INTO task_details VALUES (?,?,?)', (task_id, why, success))


def record_dependencies(db, task_id, depends):
    """Dependencies may only name existing tasks, so the graph stays acyclic by construction."""
    depends = sorted(set(depends))
    if len(depends) > 20:
        raise ValueError('At most 20 dependencies per task')
    if not depends:
        return
    db.execute('CREATE TABLE IF NOT EXISTS task_dependencies(id TEXT NOT NULL,depends_on TEXT NOT NULL,'
               'PRIMARY KEY(id,depends_on))')
    for other in depends:
        if db.execute('SELECT 1 FROM tasks WHERE id=?', (other,)).fetchone() is None:
            raise ValueError('Unknown dependency: ' + other)
        db.execute('INSERT INTO task_dependencies VALUES (?,?)', (task_id, other))


def dependencies(db, task_id):
    if not has_table(db, 'task_dependencies'):
        return []
    return [dict(r) for r in db.execute(
        'SELECT d.depends_on AS id, t.status FROM task_dependencies d JOIN tasks t ON t.id=d.depends_on '
        'WHERE d.id=? ORDER BY d.depends_on', (task_id,))]


def open_dependencies(db, task_id):
    return [d['id'] for d in dependencies(db, task_id) if d['status'] != 'done']


def current_review(db, task_id):
    # Event order distinguishes a release and reclaim even within the same second.
    if not has_table(db, 'task_reviews'):
        return None
    last = db.execute("SELECT action,owner FROM events WHERE id=? AND action IN "
                      "('claim','transfer','release','review') ORDER BY seq DESC LIMIT 1", (task_id,)).fetchone()
    if last and last['action'] == 'review':
        row = db.execute('SELECT r.* FROM task_reviews r JOIN tasks t ON t.id=r.id '
                         "WHERE r.id=? AND t.owner=? AND t.status='doing' ORDER BY r.seq DESC LIMIT 1",
                         (task_id, last['owner'])).fetchone()
        if row and row['owner'] == last['owner']:
            return dict(row)
    return None


def evidence_columns(db):
    return {row['name'] for row in db.execute('PRAGMA table_info(task_reviews)')}


def check_evidence_level(root, level):
    minimum = config(root).get('minimum_evidence_level')
    if minimum is not None:
        if minimum not in EVIDENCE_LEVELS:
            raise ValueError('Invalid minimum evidence level in work-cycle configuration')
        if level not in EVIDENCE_LEVELS[EVIDENCE_LEVELS.index(minimum):]:
            raise ValueError(f'The submitted candidate needs {minimum} or stronger evidence')


def sufficient(review, minimum):
    if not review or minimum is None:
        return bool(review)
    return (review.get('evidence_level') in EVIDENCE_LEVELS[EVIDENCE_LEVELS.index(minimum):]
            and bool((review.get('evidence_environment') or '').strip()))


def require_review(root, db, task_id):
    policy = config(root)
    minimum = policy.get('minimum_evidence_level')
    if minimum is not None or policy.get('require_review'):
        review = current_review(db, task_id)
        if not review:
            raise ValueError('Record review evidence for the current claim first: cycle review ID --owner OWNER --checks TEXT --summary TEXT')
        if not sufficient(review, minimum):
            raise ValueError(f'Record {minimum} or stronger review evidence before completing this task')


def task_reviews(db, task_id):
    columns = evidence_columns(db)
    if not columns:
        return []
    fields = 'reviewer,checks,summary,created'
    if 'evidence_level' in columns:
        fields += ',evidence_level,evidence_environment'
    rows = db.execute(f'SELECT {fields} FROM task_reviews WHERE id=? ORDER BY seq DESC LIMIT 10', (task_id,))
    return [{key: value for key, value in dict(row).items() if value is not None} for row in rows]


def details(db, task_id):
    row = db.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
    if row is None:
        raise ValueError('Unknown task ID')
    result = dict(row)
    intent = has_table(db, 'task_details') and db.execute(
        'SELECT why,success FROM task_details WHERE id=?', (task_id,)).fetchone()
    result.update(dict(intent) if intent else {'why': '', 'success': ''})
    result['depends_on'] = dependencies(db, task_id)
    result['blocked'] = any(d['status'] != 'done' for d in result['depends_on'])
    result['reviews'] = task_reviews(db, task_id)
    plan = acceptance.contract(db, task_id)
    if plan:
        result['acceptance'] = plan
    return result


def slug(text):
    return SLUG.sub('-', text.lower()).strip('-')[:60] or 'incident'


def write_new(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x') as handle:
        handle.write(text)


def store_review(db, task_id, owner, reviewer, checks, summary, level, environment):
    tables(db)
    columns = ['id', 'owner', 'reviewer', 'checks', 'summary', 'created']
    values = [task_id, owner, reviewer, bounded(checks, 'Checks'),
              bounded(summary, 'Summary'), int(time.time())]
    if level is not None or environment is not None:
        if level not in EVIDENCE_LEVELS:
            raise ValueError('Provide a valid evidence level with its environment')
        environment = bounded(environment, 'Evidence environment', 100)
        if 'evidence_level' not in evidence_columns(db):
            db.execute('ALTER TABLE task_reviews ADD COLUMN evidence_level TEXT')
            db.execute('ALTER TABLE task_reviews ADD COLUMN evidence_environment TEXT')
        columns.extend(('evidence_level', 'evidence_environment'))
        values.extend((level, environment))
    placeholders = ','.join('?' for _ in values)
    db.execute(f"INSERT INTO task_reviews({','.join(columns)}) VALUES ({placeholders})", values)
    db.execute('INSERT INTO events(id,action,owner,created) VALUES (?,?,?,?)',
               (task_id, 'review', owner, int(time.time())))


def execute(root, args, database, confined):
    db = database(root)
    try:
        if args.action == 'show':
            return details(db, args.id)
        if args.action == 'incidents':
            if not has_table(db, 'incidents'):
                return []
            return [dict(r) for r in db.execute('SELECT * FROM incidents ORDER BY created DESC LIMIT 100')]
        owner = bounded(args.owner, 'Owner', 200)
        with db:
            db.execute('BEGIN IMMEDIATE')
            tables(db)
            if args.action == 'review':
                task = db.execute('SELECT * FROM tasks WHERE id=?', (args.id,)).fetchone()
                if task is None:
                    raise ValueError('Unknown task ID')
                if task['status'] != 'doing' or task['owner'] != owner:
                    raise ValueError('Only the recorded owner can record review evidence for a claimed task')
                reviewer = bounded(args.reviewer or 'self', 'Reviewer', 200)
                store_review(db, args.id, owner, reviewer, args.checks, args.summary,
                             getattr(args, 'evidence_level', None), getattr(args, 'evidence_environment', None))
                return details(db, args.id)
            if args.action == 'spec':
                task = details(db, args.id)
                if task['status'] != 'doing' or task['owner'] != owner:
                    raise ValueError('Only the recorded owner can create a spec for a claimed task')
                relative = 'docs/agentharbor/specs/%s.md' % args.id
                template = confined(root, 'docs/agentharbor/spec-template.md')
                if template.exists():
                    project_file(root, 'docs/agentharbor/spec-template.md')
                body = template.read_text() if template.is_file() else '# Spec\n'
                body = body.replace('TITLE', task['title']).replace('TASK_ID', args.id)
                write_new(confined(root, relative), body)
                return {'created': relative, 'task': args.id, 'owner': owner}
            if args.action == 'incident-open':
                title = bounded(args.title, 'Title', 200)
                day = datetime.now(timezone.utc).strftime('%Y-%m-%d')
                relative = 'docs/agentharbor/incidents/%s-%s.md' % (day, slug(title))
                template = confined(root, 'docs/agentharbor/incidents/TEMPLATE.md')
                if template.exists():
                    project_file(root, 'docs/agentharbor/incidents/TEMPLATE.md')
                body = template.read_text() if template.is_file() else '# TITLE\n\nStatus: open\n'
                write_new(confined(root, relative), body.replace('TITLE', title))
                db.execute('INSERT INTO incidents VALUES (?,?,?,?,?,?,NULL)',
                           (relative, title, owner, 'open', '', int(time.time())))
                return {'created': relative, 'status': 'open'}
            # incident-close: the loop back to intent is mandatory.
            row = db.execute('SELECT * FROM incidents WHERE path=?', (args.path,)).fetchone()
            if row is None or row['status'] != 'open':
                raise ValueError('Unknown or already closed incident')
            if row['owner'] != owner:
                raise ValueError('Only the recorded owner can close an incident')
            path = project_file(root, args.path)
            text = path.read_text()
            missing = [s for s in INCIDENT_SECTIONS
                       if not re.search(r'^## %s\n+(?!(?:not recorded|TODO)\.?\s*$)\S' % re.escape(s), text, re.M | re.I)]
            if missing:
                raise ValueError('Fill incident sections first: ' + ', '.join(missing))
            if args.follow_up:
                if db.execute('SELECT 1 FROM tasks WHERE id=?', (args.follow_up,)).fetchone() is None:
                    raise ValueError('Follow-up task does not exist')
                follow_up = args.follow_up
            else:
                decisions = project_file(root, 'docs/agentharbor/decisions.md')
                if not decisions.is_file() or Path(args.path).name not in decisions.read_text():
                    raise ValueError('Close with --follow-up TASK_ID or a decisions.md entry naming the incident file')
                follow_up = 'decisions.md'
            path.write_text(re.sub(r'^Status: open$', 'Status: closed', text, count=1, flags=re.M))
            db.execute("UPDATE incidents SET status='closed',follow_up=?,closed=? WHERE path=?",
                       (follow_up, int(time.time()), args.path))
            return {'closed': args.path, 'follow_up': follow_up}
    finally:
        db.close()


def git_facts(path):
    if os.name == 'nt':
        raise ValueError('Private handoff packets require Linux')
    failures = []
    def run(*args):
        try:
            return host_inventory.command('git', '-c', 'core.fsmonitor=false', '-c',
                                          'core.untrackedCache=false', '-C', str(path), *args)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            failures.append(type(error).__name__)
            return None
    # Porcelain lines start with a status column that may be a space; never strip them.
    raw_status = run('status', '--porcelain=v1', '--untracked-files=normal')
    raw_head = run('rev-parse', 'HEAD')
    raw_branch = run('rev-parse', '--abbrev-ref', 'HEAD')
    if failures or None in (raw_status, raw_head, raw_branch):
        return {'status': 'unknown', 'complete': False, 'error': 'Git state could not be read',
                'head': '', 'branch': '', 'changed': [], 'changed_truncated': False}
    status = [line for line in raw_status.splitlines() if line]
    return {'status': 'ok', 'complete': True, 'head': raw_head.strip(),
            'branch': raw_branch.strip(), 'changed': [line[3:] for line in status[:50]],
            'changed_truncated': len(status) > 50}


def write_handoff(root, packet):
    """Private packet under .agentharbor/handoffs; one file per session/owner key."""
    from agentharbor import confined
    directory = confined(root, '.agentharbor/handoffs')
    directory.mkdir(mode=0o700, exist_ok=True)
    info = directory.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError('Handoff directory must be private and user-owned')
    identity = packet.get('session') or packet.get('owner') or 'manual'
    key = slug(identity)[:28] + '-' + hashlib.sha256(identity.encode()).hexdigest()[:12]
    target = directory / (key + '.json')
    if not target.exists() and not target.is_symlink():
        for index, _ in enumerate(directory.iterdir()):
            if index >= 999:
                raise ValueError('Handoff directory is full; owner-reviewed retention needed')
    if target.exists() or target.is_symlink():
        existing = read_packet(target)
        if existing.get('kind') not in ('manual', 'automatic'):
            raise ValueError('Unknown handoff file; preserved')
    payload = json.dumps(packet, ensure_ascii=False, indent=2) + '\n'
    if len(payload.encode()) > 20000:
        raise ValueError('Handoff exceeds 20000-byte budget')
    fd, name = tempfile.mkstemp(prefix='.handoff-', dir=directory)
    temporary = Path(name)
    try:
        with os.fdopen(fd, 'w') as handle:
            handle.write(payload); handle.flush(); os.fsync(handle.fileno())
        os.replace(temporary, target)
    finally:
        if temporary.exists(): temporary.unlink()
    return str(target.relative_to(root))


def handoff_head(packet):
    facts = packet.get('git')
    head = facts.get('head') if isinstance(facts, dict) else None
    return head if isinstance(head, str) and GIT_HEAD.fullmatch(head) else None


def handoff_time(packet):
    created = packet.get('created')
    if isinstance(created, str) and len(created) <= 40:
        try:
            parsed = datetime.fromisoformat(created)
            if parsed.tzinfo is not None:
                return parsed.timestamp()
        except (ValueError, OverflowError):
            pass
    return 0


def latest_handoff(root, task=None, *, since=None, head=None):
    from agentharbor import confined
    directory = confined(root, '.agentharbor/handoffs')
    if not directory.exists():
        return None
    if not directory.is_dir() or directory.stat().st_uid != os.getuid() or directory.stat().st_mode & 0o077:
        raise ValueError('Unsafe handoff directory')
    latest = None
    latest_key = None
    for index, path in enumerate(directory.iterdir()):
        if index >= 1000:
            raise ValueError('Handoff directory exceeds entry budget')
        if path.suffix != '.json':
            continue
        try:
            packet, modified = packet_with_mtime(path)
        except FileNotFoundError:
            continue  # An owner may have retired the packet during lookup.
        if task is not None and packet.get('task') != task:
            continue
        if since is not None and handoff_time(packet) < since:
            continue
        if head is not None and handoff_head(packet) != head:
            continue
        key = (modified, path.name)
        if latest_key is None or key > latest_key:
            latest, latest_key = packet, key
    return latest


def packet_with_mtime(path):
    if path.is_symlink():
        raise ValueError('Unsafe or oversized handoff file; preserved')
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as handle:
        info = os.fstat(handle.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1 or info.st_size > 20000):
            raise ValueError('Unsafe or oversized handoff file; preserved')
        raw = handle.read(20001)
    if len(raw) > 20000:
        raise ValueError('Unsafe or oversized handoff file; preserved')
    try:
        value = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError('Invalid handoff packet') from None
    if not isinstance(value, dict):
        raise ValueError('Invalid handoff packet')
    return value, info.st_mtime_ns


def read_packet(path):
    return packet_with_mtime(path)[0]


def handoff(root, args, database):
    if args.action == 'latest':
        if args.task is None:
            if args.days or args.head is not None:
                raise ValueError('Handoff time and Git filters require --task')
            return latest_handoff(root) or {'handoff': None}
        task = bounded(args.task, 'Task ID', 100)
        if args.head is not None and not GIT_HEAD.fullmatch(args.head):
            raise ValueError('Expected a full Git commit ID')
        since = time.time() - args.days * 86400 if args.days else None
        packet = latest_handoff(root, task, since=since, head=args.head)
        if not packet:
            return {'handoff': None}
        lengths = {'created': 40, 'summary': 600, 'next': 300, 'blockers': 200}
        result = {field: value[:limit] for field, limit in lengths.items()
                  if isinstance(value := packet.get(field), str)}
        result['recorded_head'] = handoff_head(packet)
        return {'task': task, **result}
    packet = {'kind': 'manual', 'created': datetime.now(timezone.utc).isoformat(timespec='seconds'),
              'owner': bounded(args.owner, 'Owner', 200), 'task': bounded(args.task, 'Task', 100, False),
              'summary': bounded(args.summary, 'Summary'), 'next': bounded(args.next, 'Next action'),
              'blockers': bounded(args.blockers, 'Blockers', required=False),
              'git': git_facts(Path(args.path).resolve() if args.path else root)}
    database(root).close()
    return {'written': write_handoff(root, packet), 'packet': packet}
