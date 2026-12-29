"""Optional, task-bound outcome contracts. Evidence is declared, never executed."""
import json

LEVELS = ('changed', 'build-checked', 'behavior-checked', 'flow-checked', 'effect-confirmed')
RISK_FLOOR = {'low': 0, 'medium': 2, 'high': 3, 'restricted': 3}
MAX_BYTES = 16384


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('Duplicate fields in acceptance JSON')
    return result


def read(path):
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError('Expected a regular acceptance file up to 16 KiB')
    with path.open('rb') as stream:
        raw = stream.read(MAX_BYTES + 1)
    try:
        if len(raw) <= MAX_BYTES:
            data = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=_unique)
            json.dumps(data, ensure_ascii=False).encode('utf-8')
            return data
    except (UnicodeError, ValueError, RecursionError):
        pass
    raise ValueError('Invalid or oversized UTF-8 acceptance JSON (check duplicate keys)')


def fields(value, required, optional=()):
    if (not isinstance(value, dict) or set(required) - value.keys()
            or value.keys() - set(required) - set(optional)):
        raise ValueError('Check acceptance fields. Expected ' + ', '.join(required))


def text(value, name):
    if not isinstance(value, str) or not value.strip() or len(value) > 800 or '\0' in value:
        raise ValueError('Expected 1–800 characters for ' + name)
    return value


def rank(level):
    if level not in LEVELS:
        raise ValueError('Invalid acceptance level')
    return LEVELS.index(level)


def validate(plan):
    fields(plan, ('action', 'destination', 'boundary', 'risk', 'criteria'))
    for key in ('action', 'destination', 'boundary'):
        text(plan[key], key)
    risk = text(plan['risk'], 'risk')
    if risk not in RISK_FLOOR:
        raise ValueError('Choose low, medium, high or restricted risk')
    criteria = plan['criteria']
    if not isinstance(criteria, list) or not 3 <= len(criteria) <= 6:
        raise ValueError('Provide 3–6 acceptance criteria')
    names = set()
    for criterion in criteria:
        fields(criterion, ('id', 'expected', 'check', 'minimum'))
        key = text(criterion['id'], 'criterion ID')
        if len(key) > 32 or not key.isascii() or not key.isidentifier() or key in names:
            raise ValueError('Use unique short ASCII identifiers for acceptance criteria')
        names.add(key)
        text(criterion['expected'], 'expected result')
        text(criterion['check'], 'check')
        rank(criterion['minimum'])
    if max(rank(c['minimum']) for c in criteria) < RISK_FLOOR[risk]:
        raise ValueError('Plan a stronger check for this risk')
    return plan


def record(db, task, plan):
    validate(plan)
    db.execute('CREATE TABLE IF NOT EXISTS acceptance_contracts(id TEXT PRIMARY KEY, plan TEXT NOT NULL)')
    db.execute('INSERT INTO acceptance_contracts VALUES (?,?)', (task, json.dumps(plan)))


def contract(db, task):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='acceptance_contracts'").fetchone():
        row = db.execute('SELECT plan FROM acceptance_contracts WHERE id=?', (task,)).fetchone()
        if row:
            return validate(json.loads(row[0]))


def draft(plan, task, head, environment):
    """Prepare identifiers and required fields without asserting any observations."""
    result = {'task': task, 'head': head, 'environment': environment, 'results': {}}
    if plan['risk'] != 'low':
        result['negative'] = ''
    if plan['risk'] == 'restricted':
        result['authorization'] = ''
    for criterion in plan['criteria']:
        row = {'level': criterion['minimum'], 'observed': '', 'passed': False}
        if row['level'] == 'effect-confirmed':
            row.update(marker='', readback='')
        result['results'][criterion['id']] = row
    return result


def verify(plan, proof, task, head, level, environment):
    """Validate a complete packet both before retention and at decision time."""
    if plan is None:
        if proof is not None:
            raise ValueError('Only tasks created with --acceptance take --proof')
        return
    if level != checked_level(plan, proof, task, head, environment):
        raise ValueError('Set --level to the weakest observed criterion in this packet')


def checked_level(plan, proof, task, head, environment):
    required = ['task', 'head', 'environment', 'results']
    if plan['risk'] != 'low':
        required.append('negative')
    if plan['risk'] == 'restricted':
        required.append('authorization')
    fields(proof, required, ('negative',))
    if (proof['task'], proof['head'], proof['environment']) != (task, head, environment):
        raise ValueError('Proof must name this task, exact worktree HEAD and environment')
    for key in ('negative', 'authorization'):
        if key in proof:
            text(proof[key], key)
    results = proof['results']
    fields(results, [item['id'] for item in plan['criteria']])
    observed = []
    for item in plan['criteria']:
        result = results[item['id']]
        fields(result, ('level', 'observed', 'passed'), ('marker', 'readback'))
        text(result['observed'], 'observation')
        actual = rank(result['level'])
        if result['passed'] is not True or actual < rank(item['minimum']):
            raise ValueError('Missing passing evidence at the planned level for ' + item['id'])
        if result['level'] == 'effect-confirmed':
            marker = text(result.get('marker'), 'test marker')
            if marker not in text(result.get('readback'), 'independent read-back'):
                raise ValueError('The destination read-back must contain the test marker')
        elif 'marker' in result or 'readback' in result:
            raise ValueError('Marker and readback are specific to effect-confirmed')
        observed.append(actual)
    return LEVELS[min(observed)]


def reviewer_allowed(plan, reviewer, owner, prior_owners=()):
    if plan and plan['risk'] in ('high', 'restricted'):
        name = reviewer.strip().casefold()
        if name in ('self', owner.strip().casefold()) or any(
                name == previous.strip().casefold() for previous in prior_owners):
            raise ValueError('Use a reviewer who has not held this workflow for high or restricted risk')
