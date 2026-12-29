"""Task-linked worktrees, transfers and commit-bound acceptance."""
from contextlib import closing, contextmanager
from datetime import date, timedelta
import hashlib
import acceptance
import json
import os
from pathlib import Path
import re
import time
from types import SimpleNamespace as Arguments

import git_checks
import launch
import work_cycle
import workspace_lifecycle as lifecycle

if os.name == 'nt':
    import windows_pilot
else:
    import fcntl

TASK_ID = re.compile(r'AH-[A-F0-9]{12}')


def task_lock(root, task_id):
    path = root / '.agentharbor/workflow-locks'
    if os.name == 'nt':
        if not TASK_ID.fullmatch(task_id):
            raise ValueError('Choose an exact AgentHarbor task ID')
        return windows_pilot.task_lock(path, task_id)
    return lock_file(path, task_id)


@contextmanager
def lock_file(path, task_id):
    if not TASK_ID.fullmatch(task_id):
        raise ValueError('Choose an exact AgentHarbor task ID')
    with launch.private_root(path, create=True) as parent:
        flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
        fd = os.open(task_id, flags, mode=0o600, dir_fd=parent)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError('Task already has an active AgentHarbor workflow') from None
            yield
        finally:
            os.close(fd)


def workspaces_for(db, task_id):
    if not work_cycle.has_table(db, 'workspace_lifecycle'):
        return []
    return [dict(row) | {'contract': contract}
            for row, contract in lifecycle.linked_workspaces(db, task_id, limit=1000)]


def workspace_for(db, task_id):
    matches = workspaces_for(db, task_id)
    if len(matches) > 1:
        raise ValueError('Multiple workspaces match this task. Select the intended one using workspace commands.')
    return matches[0] if matches else None


def review_packets(db, task_id, limit=20):
    if not work_cycle.has_table(db, 'review_packets'):
        return []
    packets = []
    for row in db.execute('SELECT * FROM review_packets WHERE task_id=? ORDER BY seq DESC LIMIT ?', (task_id, limit)):
        packet = dict(row)
        proof = packet.pop('proof', None)
        if proof is not None:
            packet['proof'] = json.loads(proof)
        packets.append(packet)
    return packets


def pending(db, task_id):
    packets = review_packets(db, task_id, 1)
    return packets[0] if packets and packets[0]['decision'] == 'pending' else None


def require_decision(db, task_id):
    if acceptance.contract(db, task_id):
        raise ValueError('This task needs workflow submit --proof and workflow accept')
    packets = review_packets(db, task_id, 1)
    enrolled = any(row['contract'].get('workflow') for row in workspaces_for(db, task_id))
    if (packets or enrolled) and (not packets or packets[0]['decision'] != 'accepted'):
        raise ValueError('Accept the latest workflow review before completing this task')


def brief(root, db, task_id):
    """A read-only routing hint from one snapshot, never a completion decision."""
    row = db.execute('SELECT id,substr(title,1,120) AS title,status,substr(owner,1,200) AS owner '
                     'FROM tasks WHERE id=?', (task_id,)).fetchone()
    if row is None:
        raise ValueError('Unknown task ID')
    result = dict(row)
    blocked = work_cycle.open_dependencies(db, task_id)
    result['blocked_by'] = blocked
    plan = acceptance.contract(db, task_id)
    if plan:
        result['acceptance'] = {'risk': plan['risk'], 'criteria': len(plan['criteria'])}
    policy = work_cycle.config(root)
    minimum = policy.get('minimum_evidence_level')
    if minimum or policy.get('require_review'):
        result['required_review'] = minimum or 'review'
    packet = None
    if work_cycle.has_table(db, 'review_packets'):
        packet = db.execute('SELECT seq,head,decision FROM review_packets WHERE task_id=? '
                            'ORDER BY seq DESC LIMIT 1', (task_id,)).fetchone()
    if packet:
        result['packet'] = dict(packet)
    held = workspaces_for(db, task_id)
    enrolled = any(item['contract'].get('workflow') for item in held)
    if row['status'] == 'done':
        route = 'completed'
    elif blocked:
        route = 'resolve-dependencies'
    elif packet and packet['decision'] == 'pending':
        route = 'review-packet'
    elif any(item['status'] in ('creating', 'needs-review') for item in held) or len(held) > 1:
        route = 'inspect-workspaces'
    elif plan or packet or enrolled:
        route = 'workflow-resume' if enrolled else 'workflow-take' if not held else 'inspect-workspaces'
    elif row['status'] == 'open':
        route = 'claim'
    else:
        review = work_cycle.current_review(db, task_id)
        if review:
            result['latest_level'] = review.get('evidence_level')
        if 'required_review' in result and not work_cycle.sufficient(review, minimum):
            route = 'record-review'
        else:
            route = 'verify-outcome'
    result['next'] = route
    return result


def task_state(db, task_id, owner):
    return lifecycle.task_link(db, task_id, owner)


def worktree_path(root, task_id):
    if os.name == 'nt':
        return root.parent / task_id
    store = launch.user_root('XDG_STATE_HOME', '.local/state').resolve()
    project = hashlib.sha256(os.fsencode(root)).hexdigest()
    with launch.private_root(store, create=True), launch.private_root(store / 'worktrees', create=True):
        parent = store / 'worktrees' / project
        with launch.private_root(parent, create=True):
            return parent / task_id


def open_workspace(args, db, path=None):
    row = workspace_for(db, args.id)
    if row is None or row['owner'] != args.owner:
        raise ValueError('The task has no workspace held by this owner')
    if row['status'] not in ('active', 'retain', 'ready'):
        raise ValueError('Recover the recorded workspace before continuing')
    target = Path(row['path'])
    if path is not None and target != path:
        raise ValueError('This task is already linked to a different workspace')
    return row, target


def take(root, args, db, api):
    task = work_cycle.details(db, args.id)
    existing = workspace_for(db, args.id)
    requested = Path(args.path).absolute() if args.path else None
    target = None
    purpose = None
    if existing is None and args.action == 'take':
        if task['status'] != 'open':
            task_state(db, args.id, args.owner)
        target = requested or worktree_path(root, args.id)
        if target != target.resolve() or target.exists() or not target.parent.is_dir():
            raise ValueError('Choose a fresh canonical workspace path with an existing parent')
        if args.base.startswith('-'):
            raise ValueError('Invalid base ref')
        api.git(root, 'rev-parse', '--verify', args.base + '^{commit}')
        text = f'Complete task {args.id}: {task["title"]}'
        purpose = lifecycle.purpose(args.purpose or ' '.join(text.split())[:500])
    if task['status'] == 'open' and args.action == 'take':
        api.tasks(root, Arguments(action='claim', id=args.id, owner=args.owner))
    task_state(db, args.id, args.owner)
    if pending(db, args.id):
        raise ValueError('The submitted candidate is waiting for review')
    if target is not None:
        api.workspace(root, Arguments(action='create', path=str(target), owner=args.owner,
                                      purpose=purpose, base=args.base, task=args.id, workflow=True))
    row, target = open_workspace(args, db, requested)
    if row['status'] in ('retain', 'ready'):
        api.workspace(root, Arguments(action='resume', path=str(target), owner=args.owner,
                                      reason='Continue the task in its recorded worktree'))
    head = lifecycle.verified_worktree(root, target, api.git)
    with db:
        db.execute('BEGIN IMMEDIATE')
        task_state(db, args.id, args.owner)
        row, target = open_workspace(args, db, target)
        if not row['contract'].get('workflow'):
            lifecycle.save(db, str(target), row['contract'] | {'workflow': True})
    result = {'task': args.id, 'workspace': str(target), 'head': head, 'owner': args.owner}
    if args.agent:
        result['exit_code'] = launch.run_client({'path': str(target), 'agent': args.agent},
                                                task=(str(root), args.id, args.owner))
        result['start_head'] = head
        result['head'] = lifecycle.verified_worktree(root, target, api.git)
    return result


def retain_source(root, task_id, head, git):
    ref = 'refs/heads/agentharbor/' + task_id
    old = git(root, 'for-each-ref', '--format=%(objectname)', ref)
    if old and git(root, 'merge-base', old, head) != old:
        raise ValueError('The retained task branch diverged. Review and reconcile its history.')
    if old != head:
        git(root, 'update-ref', ref, head, old or ('0' * len(head)))
    return ref


def candidate(root, args, db, api):
    task_state(db, args.id, args.owner)
    if pending(db, args.id):
        raise ValueError('A review is already pending for this task')
    row, target = open_workspace(args, db)
    head = lifecycle.verified_worktree(root, target, api.git)
    git_checks.visible_index(target)
    if api.git(target, '-c', 'core.fsmonitor=false', 'status', '--porcelain=v1', '--untracked-files=all',
               '--ignore-submodules=none'):
        raise ValueError('Commit the workspace changes before submitting')
    if lifecycle.unknown_outputs(target, row['contract'], api.git):
        raise ValueError('Register the ignored workspace outputs before submitting')
    return target, head


def prepare(root, args, db, api):
    with db:
        db.execute('BEGIN')
        plan = acceptance.contract(db, args.id)
        if not plan:
            raise ValueError('Choose a task with structured acceptance')
        environment = work_cycle.bounded(args.environment, 'Evidence environment', 100)
        _, head = candidate(root, args, db, api)
        if args.action == 'draft':
            return acceptance.draft(plan, args.id, head, environment)
        proof = acceptance.read(api.confined(root, args.proof))
        level = acceptance.checked_level(plan, proof, args.id, head, environment)
        work_cycle.check_evidence_level(root, level)
        return {'task': args.id, 'head': head, 'environment': environment,
                'level': level, 'criteria': len(plan['criteria']), 'submitted': False}


def submit(root, args, db, api):
    target, head = candidate(root, args, db, api)
    summary = work_cycle.bounded(args.summary, 'Summary')
    checks = work_cycle.bounded(args.checks, 'Checks')
    environment = work_cycle.bounded(args.environment, 'Evidence environment', 100)
    plan = acceptance.contract(db, args.id)
    proof = None
    if getattr(args, 'proof', None) is not None:
        if not plan:
            raise ValueError('Only tasks created with --acceptance take --proof')
        proof = acceptance.read(api.confined(root, args.proof))
    acceptance.verify(plan, proof, args.id, head, args.level, environment)
    retaining = args.retain_ref or retain_source(root, args.id, head, api.git)
    lifecycle.retaining(root, head, retaining, api.git)
    api.workspace(root, Arguments(action='retain', path=str(target), owner=args.owner,
                                  reason='Submitted for task acceptance', dependency=args.id,
                                  release_when='Accepted source remains available in the retaining ref',
                                  review_on=(date.today() + timedelta(days=14)).isoformat(),
                                  retain_ref=retaining, completed=True))
    with db:
        db.execute('BEGIN IMMEDIATE')
        task_state(db, args.id, args.owner)
        if lifecycle.verified_worktree(root, target, api.git) != head:
            raise ValueError('Workspace HEAD changed during submission')
        db.execute("""CREATE TABLE IF NOT EXISTS review_packets (
                    seq INTEGER PRIMARY KEY, task_id TEXT NOT NULL, owner TEXT NOT NULL,
                    head TEXT NOT NULL, retaining_ref TEXT NOT NULL, summary TEXT NOT NULL,
                    checks TEXT NOT NULL, evidence_level TEXT NOT NULL, environment TEXT NOT NULL,
                    decision TEXT NOT NULL, reviewer TEXT, feedback TEXT, created INTEGER NOT NULL)""")
        if pending(db, args.id):
            raise ValueError('Another review was submitted concurrently')
        if plan and 'proof' not in {r['name'] for r in db.execute('PRAGMA table_info(review_packets)')}:
            db.execute('ALTER TABLE review_packets ADD COLUMN proof TEXT')
        created = db.execute("""INSERT INTO review_packets(task_id,owner,head,retaining_ref,summary,checks,
                    evidence_level,environment,decision,created) VALUES (?,?,?,?,?,?,?,?,'pending',?)""",
                   (args.id, args.owner, head, retaining, summary, checks, args.level, environment, int(time.time())))
        if plan:
            db.execute('UPDATE review_packets SET proof=? WHERE seq=?', (json.dumps(proof), created.lastrowid))
        db.execute('INSERT INTO events(id,action,owner,created) VALUES (?,?,?,?)',
                   (args.id, 'submit', args.owner, int(time.time())))
        return review_packets(db, args.id, 1)[0]


def decide(root, args, db, api):
    reviewer = work_cycle.bounded(args.reviewer, 'Reviewer', 200)
    feedback = work_cycle.bounded(args.feedback, 'Feedback')
    with db:
        db.execute('BEGIN IMMEDIATE')
        packet = pending(db, args.id)
        if not packet or packet['seq'] != args.packet:
            raise ValueError('Choose the exact currently pending review packet')
        task_state(db, args.id, packet['owner'])
        if args.action == 'accept':
            plan = acceptance.contract(db, args.id)
            acceptance.verify(plan, packet.get('proof'), args.id, packet['head'],
                              packet['evidence_level'], packet['environment'])
            previous = ()
            if plan and work_cycle.has_table(db, 'workflow_handoffs'):
                previous = (row[0] for row in db.execute(
                    'SELECT previous_owner FROM workflow_handoffs WHERE task_id=?', (args.id,)))
            acceptance.reviewer_allowed(plan, reviewer, packet['owner'], previous)
            row, target = open_workspace(Arguments(id=args.id, owner=packet['owner']), db)
            if lifecycle.verified_worktree(root, target, api.git) != packet['head']:
                raise ValueError('Workspace HEAD changed after submission')
            if row['contract'].get('completion_ref') != packet['retaining_ref']:
                raise ValueError('Retention changed after submission')
            lifecycle.require_completion(root, db, args.id, api.git)
            work_cycle.check_evidence_level(root, packet['evidence_level'])
            work_cycle.store_review(db, args.id, packet['owner'], reviewer, packet['checks'],
                                    packet['summary'], packet['evidence_level'], packet['environment'])
            work_cycle.require_review(root, db, args.id)
            db.execute("UPDATE tasks SET status='done' WHERE id=?", (args.id,))
            db.execute('INSERT INTO events(id,action,owner,created) VALUES (?,?,?,?)',
                       (args.id, 'done', packet['owner'], int(time.time())))
        decision = 'accepted' if args.action == 'accept' else 'returned'
        db.execute('UPDATE review_packets SET decision=?,reviewer=?,feedback=? WHERE seq=?',
                   (decision, reviewer, feedback, packet['seq']))
        db.execute('INSERT INTO events(id,action,owner,created) VALUES (?,?,?,?)',
                   (args.id, decision, reviewer, int(time.time())))
        return review_packets(db, args.id, 1)[0]


def transfer(root, args, db, api):
    next_owner = work_cycle.bounded(args.to, 'Next owner', 200)
    if next_owner == args.owner:
        raise ValueError('Select a different owner for the handoff')
    summary = work_cycle.bounded(args.summary, 'Handoff summary')
    with db:
        db.execute('BEGIN IMMEDIATE')
        task_state(db, args.id, args.owner)
        if pending(db, args.id):
            raise ValueError('Resolve the pending review before transferring its task')
        row, target = open_workspace(args, db)
        head = lifecycle.verified_worktree(root, target, api.git)
        contract = row['contract'] | {'owner': next_owner}
        if contract.get('artifacts'):
            contract['artifacts'] = {path: item | {'owner': next_owner}
                                     for path, item in contract['artifacts'].items()}
        lifecycle.save(db, str(target), contract)
        db.execute('UPDATE tasks SET owner=? WHERE id=?', (next_owner, args.id))
        db.execute('UPDATE workspaces SET owner=? WHERE path=?', (next_owner, str(target)))
        if work_cycle.has_table(db, 'workspace_edit_scopes'):
            db.execute('UPDATE workspace_edit_scopes SET owner=? WHERE workspace=?', (next_owner, str(target)))
        db.execute('INSERT INTO events(id,action,owner,created) VALUES (?,?,?,?)',
                   (args.id, 'transfer', next_owner, int(time.time())))
        db.execute("""CREATE TABLE IF NOT EXISTS workflow_handoffs
                   (seq INTEGER PRIMARY KEY, task_id TEXT NOT NULL, previous_owner TEXT NOT NULL,
                    next_owner TEXT NOT NULL, head TEXT NOT NULL, summary TEXT NOT NULL, created INTEGER NOT NULL)""")
        db.execute('INSERT INTO workflow_handoffs(task_id,previous_owner,next_owner,head,summary,created) VALUES(?,?,?,?,?,?)',
                   (args.id, args.owner, next_owner, head, summary, int(time.time())))
    return {'task': args.id, 'owner': next_owner, 'workspace': str(target), 'head': head}


def execute(root, args, api):
    with closing(api.database(root)) as db:
        if args.action == 'status':
            db.execute('BEGIN')
            task = work_cycle.details(db, args.id)
            handoffs = ([dict(row) for row in db.execute(
                'SELECT * FROM workflow_handoffs WHERE task_id=? ORDER BY seq DESC LIMIT 20', (args.id,))]
                if work_cycle.has_table(db, 'workflow_handoffs') else [])
            return {'task': task, 'workspace': workspace_for(db, args.id), 'review_packets': review_packets(db, args.id),
                    'handoffs': handoffs}
        if hasattr(args, 'owner'):
            args.owner = work_cycle.bounded(args.owner, 'Owner', 200)
        with task_lock(root, args.id):
            if args.action == 'storage':
                task_state(db, args.id, args.owner)
                parent = root / '.agentharbor/workflow-evidence'
                with launch.private_root(parent, create=True), launch.private_root(parent / args.id, create=True):
                    return {'evidence': str(parent / args.id), 'retention': 'explicit',
                            'scratch': launch.allocate(args.id) if args.scratch else None}
            if args.action in ('take', 'resume'):
                return take(root, args, db, api)
            if args.action in ('draft', 'check-proof'):
                return prepare(root, args, db, api)
            if args.action == 'submit':
                return submit(root, args, db, api)
            if args.action == 'transfer':
                return transfer(root, args, db, api)
            return decide(root, args, db, api)
