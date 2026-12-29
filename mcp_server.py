"""Local stdio MCP server exposing AgentHarbor CLI contracts as typed tools.

Every tool runs the same CLI transaction a human would, as a subprocess with a
fixed argument vector (no shell). Reviewed release, recovery, inventory apply
and Resource Guard jobs are intentionally not exposed: they stay human CLI steps.
"""
import json
from pathlib import Path
import subprocess
import sys
import os
import selectors
import time
from acceptance import LEVELS

PROTOCOLS = ('2025-06-18', '2025-03-26', '2024-11-05')
SOURCE = Path(__file__).resolve().parent
TIMEOUT = 60
MAX_INPUT = 1024 * 1024
MAX_OUTPUT = 60000
WINDOWS_TOOLS = frozenset({
    'ah_tasks_list', 'ah_task_show', 'ah_task_brief', 'ah_task_add', 'ah_task_unclaim',
    'ah_task_claim', 'ah_task_review', 'ah_task_done', 'ah_task_history',
})


def s(description):
    return {'type': 'string', 'description': description}


OWNER = s('Agent or person name recorded as owner')
LIFECYCLE = {name: s(description) for name, description in (
    ('path', 'Absolute workspace path'), ('owner', 'Recorded workspace owner'), ('reason', 'Why it is kept'),
    ('dependency', 'What it waits on'), ('release_when', 'Release condition'), ('review_on', 'Review date YYYY-MM-DD'))}

# name: (description, properties, required, argv builder)
TOOLS = {
    'ah_doctor': ('Bounded read-only local resource, Git and project-state findings.', {}, [], lambda a: ['doctor']),
    'ah_tasks_list': ('List tasks (open/doing by default).',
                      {'limit': {'type': 'integer', 'minimum': 1, 'maximum': 100}, 'all': {'type': 'boolean'}}, [],
                      lambda a: ['tasks', 'list', '--limit', str(a.get('limit', 20))] + (['--all'] if a.get('all') else [])),
    'ah_task_brief': ('Compact task routing, blocking IDs and latest review state. No proof or review text.',
                      {'id': s('Task ID')}, ['id'], lambda a: ['tasks', 'brief', a['id']]),
    'ah_task_show': ('Show one task with intent (why/success) and review evidence.', {'id': s('Task ID')}, ['id'],
                     lambda a: ['cycle', 'show', a['id']]),
    'ah_task_add': ('Add a task. State why it matters and how success is checked.',
                    {'title': s('Short task title'), 'why': s('Why this task exists'),
                     'success': s('Observable success criterion'),
                     'depends': {'type': 'array', 'items': {'type': 'string'}, 'minItems': 1, 'maxItems': 20}},
                    ['title'],
                    lambda a: ['tasks', 'add', '--title', a['title'], '--why', a.get('why', ''),
                               '--success', a.get('success', '')]
                    + [x for d in a.get('depends', []) for x in ('--depends', d)]),
    'ah_task_unclaim': ('Give a claimed task back to the queue when you stop working on it; files are untouched.',
                        {'id': s('Task ID'), 'owner': OWNER, 'reason': s('Why it is released')},
                        ['id', 'owner', 'reason'],
                        lambda a: ['tasks', 'release', a['id'], '--owner', a['owner'], '--reason', a['reason']]),
    'ah_task_claim': ('Claim an open task before working on it.', {'id': s('Task ID'), 'owner': OWNER}, ['id', 'owner'],
                      lambda a: ['tasks', 'claim', a['id'], '--owner', a['owner']]),
    'ah_task_review': ('Record review evidence (checks run, self or peer review) before done.',
                       {'id': s('Task ID'), 'owner': OWNER, 'checks': s('Checks run and their result'),
                        'summary': s('What changed and residual risk'), 'reviewer': s('Reviewer; default self'),
                        'evidence_level': dict(s('Observed level. Pair with evidence_environment.'), enum=list(LEVELS)),
                        'evidence_environment': dict(s('Test environment. Pair with evidence_level.'), maxLength=100)},
                       ['id', 'owner', 'checks', 'summary'],
                       lambda a: ['cycle', 'review', a['id'], '--owner', a['owner'], '--checks', a['checks'],
                                  '--summary', a['summary'], '--reviewer', a.get('reviewer', 'self')]
                       + (['--evidence-level', a['evidence_level'], '--evidence-environment', a['evidence_environment']]
                          if 'evidence_level' in a else [])),
    'ah_task_done': ('Complete a claimed task after its acceptance checks passed.',
                     {'id': s('Task ID'), 'owner': OWNER}, ['id', 'owner'],
                     lambda a: ['tasks', 'done', a['id'], '--owner', a['owner']]),
    'ah_task_history': ('Recent task events.', {'limit': {'type': 'integer', 'minimum': 1, 'maximum': 100}}, [],
                        lambda a: ['tasks', 'history', '--limit', str(a.get('limit', 20))]),
    'ah_spec_create': ('Create docs/agentharbor/specs/ID.md from the spec template for a large or risky task.',
                       {'id': s('Task ID'), 'owner': OWNER}, ['id', 'owner'],
                       lambda a: ['cycle', 'spec', a['id'], '--owner', a['owner']]),
    'ah_incident_open': ('Open an incident review file from the template.', {'title': s('Incident title'), 'owner': OWNER},
                         ['title', 'owner'], lambda a: ['cycle', 'incident-open', '--title', a['title'], '--owner', a['owner']]),
    'ah_incident_close': ('Close a filled incident; needs a follow-up task ID or a decisions.md entry naming it.',
                          {'path': s('Incident path relative to the project'), 'owner': OWNER,
                           'follow_up': s('Follow-up task ID (optional if decisions.md names the incident)')},
                          ['path', 'owner'],
                          lambda a: ['cycle', 'incident-close', '--path', a['path'], '--owner', a['owner']]
                          + (['--follow-up', a['follow_up']] if a.get('follow_up') else [])),
    'ah_workspace_list': ('List recorded workspaces.', {}, [], lambda a: ['workspace', 'list']),
    'ah_workspace_create': ('Create a locked isolated Git worktree for this agent.',
                            {'path': s('New absolute path'), 'owner': OWNER, 'base': s('Base ref; default HEAD'),
                             'purpose': s('Concrete deliverable, 20..500 characters'), 'task': s('Optional task ID claimed by this owner')},
                            ['path', 'owner', 'purpose'],
                            lambda a: ['workspace', 'create', '--path', a['path'], '--owner', a['owner'],
                                       '--base', a.get('base', 'HEAD'), '--purpose', a['purpose'], '--task', a.get('task', '')]),
    'ah_workspace_finish_check': ('Check recorded session disposition, artifact classification and preservation without releasing locks.',
                                  {'path': s('Workspace path'), 'owner': OWNER}, ['path', 'owner'],
                                  lambda a: ['workspace', 'finish-check', '--path', a['path'], '--owner', a['owner']]),
    'ah_workspace_audit': ('Read-only bounded purpose/task/lock/retention review; never deletes or runs recipes.',
                           {'limit': {'type': 'integer', 'minimum': 1, 'maximum': 100}}, [],
                           lambda a: ['workspace', 'audit', '--limit', str(a.get('limit', 20))]),
    'ah_workspace_annotate': ('Owner records missing purpose/task metadata; cannot replace task identity.',
        {'path': s('Workspace path'), 'owner': OWNER, 'purpose': s('Concrete deliverable'), 'task': s('Optional owned claimed task')},
        ['path', 'owner', 'purpose'], lambda a: ['workspace', 'annotate', '--path', a['path'], '--owner', a['owner'],
            '--purpose', a['purpose'], '--task', a.get('task', '')]),
    'ah_workspace_register_artifact': ('Record workspace output custody. Retain needs dependency/release/review; recipes never execute.',
        {'path': s('Workspace path'), 'owner': OWNER, 'artifact': s('Relative artifact path'),
         'policy': {'type': 'string', 'enum': ['retain', 'reproducible']}, 'reason': s('Concrete preservation/reproduction reason'),
         'dependency': s('Exact dependency'), 'release_when': s('Release condition'), 'review_on': s('Review date'),
         'recipe': s('Metadata only; never executed')}, ['path', 'owner', 'artifact', 'policy', 'reason'],
        lambda a: ['workspace', 'register-artifact', '--path', a['path'], '--owner', a['owner'], '--artifact', a['artifact'],
            '--policy', a['policy'], '--reason', a['reason'], '--dependency', a.get('dependency', ''),
            '--release-when', a.get('release_when', ''), '--review-on', a.get('review_on', ''), '--recipe', a.get('recipe', '')]),
    'ah_workspace_status': ('Workspace lifecycle and reserved scopes.', {'path': s('Absolute workspace path')}, ['path'],
                            lambda a: ['workspace', 'status', '--path', a['path']]),
    'ah_workspace_preflight': ('Reserve edit paths in a workspace before editing; overlaps fail atomically.',
                               {'path': s('Absolute workspace path'), 'owner': OWNER,
                                'base_ref': s('refs/heads/NAME or refs/remotes/...'),
                                'targets': {'type': 'array', 'items': {'type': 'string'}, 'minItems': 1, 'maxItems': 20}},
                               ['path', 'owner', 'base_ref', 'targets'],
                               lambda a: ['workspace', 'preflight', '--path', a['path'], '--owner', a['owner'],
                                          '--base-ref', a['base_ref']] + [x for t in a['targets'] for x in ('--target', t)]),
    'ah_workspace_retain': ('Keep work with an owner contract; completed work needs an explicit retaining ref.',
                            LIFECYCLE | {'completed': {'type': 'boolean'}, 'retain_ref': s('Explicit local retaining ref')}, list(LIFECYCLE),
                            lambda a: lifecycle('retain', a) + (['--completed'] if a.get('completed') else [])
                            + (['--retain-ref', a['retain_ref']] if a.get('retain_ref') else [])),
    'ah_workspace_ready': ('Mark a clean workspace ready for reviewed release.',
                           LIFECYCLE | {'retain_ref': s('Explicit local retaining ref for linked-task completion')}, list(LIFECYCLE),
                           lambda a: lifecycle('ready', a) + (['--retain-ref', a['retain_ref']] if a.get('retain_ref') else [])),
    'ah_handoff_write': ('Write a handoff packet for the next session.',
                         {'owner': OWNER, 'summary': s('Done and verified so far'), 'next': s('First next action'),
                          'task': s('Task ID'), 'blockers': s('Blockers'), 'path': s('Workspace path for Git facts')},
                         ['owner', 'summary', 'next'],
                         lambda a: ['handoff', 'write', '--owner', a['owner'], '--summary', a['summary'],
                                    '--next', a['next'], '--task', a.get('task', ''), '--blockers', a.get('blockers', '')]
                         + (['--path', a['path']] if a.get('path') else [])),
    'ah_handoff_latest': ('Read the latest handoff packet.', {}, [], lambda a: ['handoff', 'latest']),
    'ah_docs_check': ('Check instruction/skill budgets and local links.', {}, [], lambda a: ['docs', 'check']),
    'ah_resources': ('Advisory memory/load snapshot against project thresholds.', {}, [], lambda a: ['resources']),
    'ah_agents': ('Who is working: agent processes, claimed tasks, open workspaces and their reserved scopes.',
                  {}, [], lambda a: ['agents']),
    'ah_secrets_scan': ('Scan staged changes or project paths for credential patterns; values are never shown.',
                        {'staged': {'type': 'boolean'},
                         'paths': {'type': 'array', 'items': {'type': 'string'}, 'minItems': 1, 'maxItems': 20}}, [],
                        lambda a: ['secrets', 'scan'] + (['--staged'] if a.get('staged') else [])
                        + [x for p in a.get('paths', []) for x in ('--path', p)]),
    'ah_host_audit': ('Read-only host hardening advice: SSH, firewall, open ports, security updates, swap.',
                      {}, [], lambda a: ['audit', 'host']),
    'ah_updates': ('Read-only count of pending OS package and security updates.', {}, [], lambda a: ['updates']),
    'ah_gate_check': ('Single-shot HTTP status gate, e.g. before/after a deploy. Items: URL or URL=STATUS.',
                      {'urls': {'type': 'array', 'items': {'type': 'string'}, 'minItems': 1, 'maxItems': 20}},
                      ['urls'], lambda a: ['gate'] + [x for u in a['urls'] for x in ('--url', u)]),
    'ah_context_measure': ('Estimated always-on instruction/skill tokens plus measured session usage medians.',
                           {}, [], lambda a: ['context', 'measure']),
    'ah_usage_report': ('Token usage recorded from harness sessions, per claimed task.',
                        {'days': {'type': 'integer', 'minimum': 1, 'maximum': 365}}, [],
                        lambda a: ['usage', 'report', '--days', str(a.get('days', 7))]),
}


def lifecycle(action, a):
    return ['workspace', action, '--path', a['path'], '--owner', a['owner'], '--reason', a['reason'],
            '--dependency', a['dependency'], '--release-when', a['release_when'], '--review-on', a['review_on']]


def validate(name, arguments):
    _, properties, required, _ = TOOLS[name]
    if not isinstance(arguments, dict):
        raise ValueError('Arguments must be an object')
    for key in required:
        if key not in arguments:
            raise ValueError('Missing argument: ' + key)
    if name == 'ah_task_review' and ('evidence_level' in arguments) != ('evidence_environment' in arguments):
        raise ValueError('Supply evidence_level and evidence_environment together')
    for key, value in arguments.items():
        spec = properties.get(key)
        if spec is None:
            raise ValueError('Unknown argument')
        kind = spec['type']
        if 'enum' in spec and value not in spec['enum']:
            raise ValueError('Invalid choice: ' + key)
        if kind == 'string' and (not isinstance(value, str) or len(value) > spec.get('maxLength', 4000)
                                 or '\x00' in value or (key == 'evidence_environment' and not value.strip())):
            raise ValueError('Invalid string: ' + key)
        if kind == 'integer' and (not isinstance(value, int) or isinstance(value, bool)
                                  or not spec['minimum'] <= value <= spec['maximum']):
            raise ValueError('Invalid integer: ' + key)
        if kind == 'boolean' and not isinstance(value, bool):
            raise ValueError('Invalid boolean: ' + key)
        if kind == 'array' and (not isinstance(value, list) or not 1 <= len(value) <= 20
                                or not all(isinstance(v, str) and v and len(v) <= 500 and '\x00' not in v for v in value)):
            raise ValueError('Invalid list: ' + key)
    # Positional values must never be parsed as options.
    for key in ('id',):
        if key in arguments and arguments[key].startswith('-'):
            raise ValueError('Invalid ' + key)


def enabled(name):
    return isinstance(name, str) and name in TOOLS and (os.name != 'nt' or name in WINDOWS_TOOLS)


def read_output(stream, deadline):
    if os.name == 'nt':
        # Windows select() cannot watch subprocess pipes. Only task CLI commands
        # run here. A fixed-size read avoids unbounded communicate() buffering.
        import threading
        result = []
        def consume():
            try:
                result.append(stream.read(MAX_OUTPUT + 1))
            except OSError:
                pass
        reader = threading.Thread(target=consume, daemon=True)
        reader.start()
        reader.join(max(0, deadline - time.monotonic()))
        if not result:
            raise TimeoutError('No confirmed tool result; inspect state before retry')
        if len(result[0]) > MAX_OUTPUT:
            raise ValueError('Tool output exceeded budget; inspect state before retry')
        return result[0]
    output = bytearray()
    with selectors.DefaultSelector() as selector:
        selector.register(stream, selectors.EVENT_READ)
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('Tool outcome unconfirmed after timeout; inspect state before retry')
            for key, _ in selector.select(min(remaining, 0.2)):
                data = os.read(key.fileobj.fileno(), 8192)
                if not data:
                    selector.unregister(key.fileobj); continue
                output.extend(data)
                if len(output) > MAX_OUTPUT:
                    raise ValueError('Tool output exceeded budget; inspect state before retry')
    return output


def call(project, name, arguments):
    if not enabled(name):
        raise ValueError('Tool unavailable on this platform')
    validate(name, arguments)
    argv = [sys.executable, '-B', str(SOURCE / 'agentharbor.py'), '--project', str(project), *TOOLS[name][3](arguments)]
    process = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    deadline = time.monotonic() + TIMEOUT
    try:
        output = read_output(process.stdout, deadline)
        code = process.wait(timeout=max(0.1, deadline - time.monotonic()))
        text = output.decode().strip() or json.dumps({'error': 'no output', 'exit_code': code})
        return {'content': [{'type': 'text', 'text': text}], 'isError': code != 0}
    except (OSError, subprocess.TimeoutExpired, ValueError):
        error = {'error': 'Tool timeout, output limit or I/O error. Inspect state before retry.',
                 'outcome_unconfirmed': True}
        return {'content': [{'type': 'text', 'text': json.dumps(error)}], 'isError': True}
    finally:
        if process.poll() is None:
            process.kill(); process.wait(timeout=5)
        process.stdout.close()


def describe():
    return [{'name': name, 'description': description,
             'inputSchema': {'type': 'object', 'properties': properties, 'required': required,
                             'additionalProperties': False}}
            for name, (description, properties, required, _) in TOOLS.items() if enabled(name)]


def handle(project, message):
    if (message.get('jsonrpc') != '2.0' or not isinstance(message.get('method'), str)
            or ('id' in message and (not isinstance(message['id'], (str, int)) or isinstance(message['id'], bool)))):
        return {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32600, 'message': 'Invalid request'}}
    method, ident = message.get('method'), message.get('id')
    if ident is None:
        return None  # notification
    params = message.get('params', {})
    if not isinstance(params, dict):
        return {'jsonrpc': '2.0', 'id': ident, 'error': {'code': -32602, 'message': 'Invalid parameters'}}
    if method == 'initialize':
        requested = params.get('protocolVersion')
        result = {'protocolVersion': requested if requested in PROTOCOLS else PROTOCOLS[0],
                  'capabilities': {'tools': {'listChanged': False}},
                  'serverInfo': {'name': 'agentharbor', 'version': version()},
                  'instructions': ('Windows pilot. Claim a task, record observed evidence, then complete. '
                                   'Use workflow CLI for structured acceptance.' if os.name == 'nt' else
                                   'Coordinate through AgentHarbor: claim a task, reserve edit scope, '
                                   'record review evidence, then complete. Write a handoff before stopping.')}
    elif method == 'ping':
        result = {}
    elif method == 'tools/list':
        result = {'tools': describe()}
    elif method == 'tools/call':
        name = params.get('name')
        if not enabled(name):
            return {'jsonrpc': '2.0', 'id': ident, 'error': {'code': -32602, 'message': 'Unknown tool'}}
        try:
            result = call(project, name, params.get('arguments', {}))
        except (OSError, ValueError) as exc:
            result = {'content': [{'type': 'text', 'text': json.dumps({'error': str(exc)})}], 'isError': True}
    else:
        return {'jsonrpc': '2.0', 'id': ident, 'error': {'code': -32601, 'message': 'Method not found'}}
    return {'jsonrpc': '2.0', 'id': ident, 'result': result}


def version():
    import agentharbor
    return agentharbor.VERSION


def unique_fields(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError('Duplicate JSON field')
    return value


def serve(project, stdin=sys.stdin, stdout=sys.stdout):
    phase = 'new'
    while True:
        line = stdin.readline(MAX_INPUT + 1)
        if not line:
            break
        if len(line) > MAX_INPUT:
            while line and not line.endswith(b'\n' if isinstance(line, bytes) else '\n'):
                line = stdin.readline(MAX_INPUT + 1)
            reply = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32600, 'message': 'Message too large'}}
        else:
            try:
                text = line.decode('utf-8') if isinstance(line, bytes) else line
                message = json.loads(text, object_pairs_hook=unique_fields)
                # Reject unpaired UTF-16 surrogates before argv construction.
                json.dumps(message, ensure_ascii=False, allow_nan=False).encode('utf-8')
                if (isinstance(message, dict) and phase != 'ready'
                        and message.get('method') not in ('initialize', 'ping', 'notifications/initialized')
                        and isinstance(message.get('id'), (str, int))):
                    reply = {'jsonrpc': '2.0', 'id': message.get('id'), 'error': {'code': -32002, 'message': 'Initialization required'}}
                else:
                    reply = handle(project, message) if isinstance(message, dict) else {
                        'jsonrpc': '2.0', 'id': None, 'error': {'code': -32600, 'message': 'Invalid request'}}
                if isinstance(message, dict) and message.get('jsonrpc') == '2.0':
                    method = message.get('method')
                    if method == 'initialize' and reply and 'result' in reply:
                        if phase != 'new':
                            reply = {'jsonrpc': '2.0', 'id': message['id'], 'error': {'code': -32600, 'message': 'Already initialized'}}
                        else:
                            phase = 'initializing'
                    elif (method == 'notifications/initialized' and 'id' not in message and phase == 'initializing'
                          and isinstance(message.get('params', {}), dict)):
                        phase = 'ready'
                    elif phase != 'ready' and method != 'ping' and reply and 'result' in reply:
                        reply = {'jsonrpc': '2.0', 'id': message.get('id'), 'error': {'code': -32002, 'message': 'Initialization required'}}
            except (ValueError, RecursionError):
                reply = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'Parse error'}}
        if reply is not None:
            stdout.write(json.dumps(reply) + '\n')
            stdout.flush()
    return 0
