"""Prepare private paired fixtures or summarize measured events; never starts models."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import shlex
import statistics
import sys
import tempfile
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah
import install
import insights
import context_benchmark as fixture

TASKS = [
    ('task-list', [], 'Run tasks list --limit 10. Return the number of open tasks as a string.', '2'),
    ('task-status', ['.agents/skills/agentharbor-tasks/SKILL.md'],
     'Run tasks list and inspect Synthetic target. Return status:owner; use unclaimed for a null owner.', 'open:unclaimed'),
    ('docs-check', ['.agents/skills/agentharbor-docs/SKILL.md'],
     'Run docs check. Return ok when its ok field is true, otherwise failed.', 'ok'),
]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def private_json(path, value):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'w') as handle:
        json.dump(value, handle, indent=2, sort_keys=True)
        handle.write('\n')


def protected_files(root):
    result = {}
    for folder in ('project', 'runtime'):
        base = install.safe_path(root, folder)
        if not base.is_dir():
            raise ValueError('Missing protected folder')
        for path in sorted(base.rglob('*')):
            if install.linked(path):
                raise ValueError('Redirected protected input')
            if path.is_file():
                result[path.relative_to(root).as_posix()] = digest(install.read(path))
    return result


def prepare(destination, model, version):
    if sys.platform != 'linux':
        raise ValueError('Paired fixture preparation requires private Linux storage')
    install.payload()
    destination = Path(destination).absolute()
    if destination != destination.resolve() or destination.exists():
        raise ValueError('Use a new canonical private destination; never overwrite a run')
    destination.mkdir(mode=0o700)
    rows = []
    for pair, (task, skills, question, expected) in enumerate(TASKS):
        with tempfile.TemporaryDirectory(dir=destination, prefix='.seed-') as temporary:
            seed = Path(temporary)
            ah.initialize(seed)
            fixture.call(seed, 'tasks', 'add', '--title', 'Synthetic target')
            fixture.call(seed, 'tasks', 'add', '--title', 'Synthetic other')
            for condition in (('full', 'routed') if pair % 2 == 0 else ('routed', 'full')):
                directory = destination / ('case-' + str(len(rows)))
                directory.mkdir(mode=0o700)
                shutil.copytree(seed, directory / 'project')
                runtime = directory / 'runtime'
                runtime.mkdir()
                for name in install.MODULES:
                    shutil.copyfile(ah.SOURCE / name, runtime / name)
                shutil.copytree(ah.SOURCE / 'templates', runtime / 'templates')
                names = sorted(p.relative_to(seed).as_posix() for p in seed.rglob('*.md'))
                texts = {name: (seed / name).read_text(encoding='utf-8') for name in names}
                if condition == 'full':
                    parts = [texts[name] for name in names]
                else:
                    catalog = [insights.FRONTMATTER.match(texts[name]).group(0)
                               for name in names if name.endswith('/SKILL.md')]
                    parts = [texts['AGENTS.md'], *catalog,
                             *[texts[name][len(insights.FRONTMATTER.match(texts[name]).group(0)):] for name in skills]]
                common = ('This is a synthetic read-only benchmark. Work only in this directory. '
                          'No network, other agents, other directories, configuration changes or file writes. '
                          'Only the supplied documentation is context; do not read more documents. '
                          'Use python3 -B runtime/agentharbor.py --project project for CLI commands. '
                          'Execute the requested command and answer only through the JSON schema.\nTask: ' + question + '\nDocumentation:\n')
                prompt = common + '\n'.join(parts)
                (directory / 'prompt.txt').write_bytes(prompt.encode('utf-8'))
                schema = {'type': 'object', 'properties': {'answer': {'type': 'string'}},
                          'required': ['answer'], 'additionalProperties': False}
                private_json(directory / 'answer-schema.json', schema)
                command = ['codex', 'exec', '--ignore-user-config', '--ephemeral', '--skip-git-repo-check',
                           '--sandbox', 'read-only', '--disable', 'multi_agent', '--disable', 'multi_agent_v2',
                           '-m', model, '-c', 'model_reasoning_effort="medium"', '-c', 'project_doc_max_bytes=0',
                           '--output-schema', 'answer-schema.json', '--json', '-']
                rows.append({'pair': pair, 'task': task, 'condition': condition, 'directory': directory.name,
                             'argv': command, 'prompt_sha256': digest(prompt.encode()), 'expected': expected,
                             'protected_sha256': protected_files(directory)})
    manifest = {'schema': 1, 'model': model, 'codex_version': version, 'reasoning': 'medium',
                'approval': 'Prepared only; owner authorization required before additional agent sessions',
                'cache_control': 'Fresh sessions, alternating order; cache counts reported, not guaranteed cold',
                'source_sha256': {name: digest((ah.SOURCE / name).read_bytes()) for name in install.MODULES},
                'runs': rows}
    private_json(destination / 'manifest.json', manifest)
    return {'prepared_sessions': len(rows), 'model_calls': 0}


def counters(events):
    if not isinstance(events, list) or len(events) > 20000:
        raise ValueError('Invalid event collection')
    if any(not isinstance(e, dict) for e in events):
        raise ValueError('Invalid event record')
    if any(e.get('type') in ('error', 'turn.failed') for e in events):
        raise ValueError('Failed session cannot establish a successful usage comparison')
    turns = [e for e in events if e.get('type') == 'turn.completed']
    if len(turns) != 1:
        raise ValueError('Exactly one completed turn required; never sum repeated cumulative counts')
    usage = turns[0].get('usage')
    if not isinstance(usage, dict):
        raise ValueError('Missing measured counters')
    result = {}
    for name in ('input_tokens', 'cached_input_tokens', 'output_tokens'):
        value = usage.get(name)
        if type(value) is not int or value < 0:
            raise ValueError('Missing or invalid measured counter')
        result[name] = value
    if result['cached_input_tokens'] > result['input_tokens']:
        raise ValueError('Cached input exceeds total input')
    result['uncached_input_tokens'] = result['input_tokens'] - result['cached_input_tokens']
    return result



def accepted_command(item, task):
    if (not isinstance(item, dict) or item.get('type') != 'command_execution'
            or item.get('status') != 'completed' or type(item.get('exit_code')) is not int
            or item['exit_code'] != 0):
        return False
    command = item.get('command')
    if not isinstance(command, str):
        return False
    try:
        parts = shlex.split(command)
        if len(parts) == 3 and parts[0] in ('bash', '/bin/bash', 'sh', '/bin/sh') and parts[1] in ('-c', '-lc'):
            parts = shlex.split(parts[2])
    except ValueError:
        return False
    prefix = ['python3', '-B', 'runtime/agentharbor.py', '--project', 'project']
    if parts[:5] != prefix:
        return False
    suffix = parts[5:]
    if task == 'docs-check':
        return suffix == ['docs', 'check']
    if task == 'task-list':
        return suffix == ['tasks', 'list', '--limit', '10']
    return task == 'task-status' and suffix == ['tasks', 'list']


def validated_runs(manifest):
    runs = manifest.get('runs') if isinstance(manifest, dict) else None
    if not isinstance(runs, list) or len(runs) != 2 * len(TASKS):
        raise ValueError('Expected one pair per declared task')
    for index, row in enumerate(runs):
        pair = index // 2
        task, _, _, expected = TASKS[pair]
        condition = ('full', 'routed')[(index + pair) % 2]
        if (not isinstance(row, dict) or type(row.get('pair')) is not int or row['pair'] != pair
                or row.get('condition') != condition or row.get('directory') != f'case-{index}'
                or row.get('task') != task or row.get('expected') != expected
                or not isinstance(row.get('argv'), list) or not row['argv']
                or not all(isinstance(arg, str) for arg in row['argv'])
                or not isinstance(row.get('protected_sha256'), dict) or not row['protected_sha256']
                or not isinstance(row.get('prompt_sha256'), str)):
            raise ValueError('Comparison does not match the declared task and order')
        if index % 2 and any(row.get(name) != runs[index - 1].get(name)
                             for name in ('protected_sha256', 'argv')):
            raise ValueError('Comparison requires identical protected inputs and invocation')
    return runs


def summarize(destination):
    root = Path(destination)
    manifest = json.loads(install.read(install.safe_path(root, 'manifest.json')))
    measured = []
    for row in validated_runs(manifest):
        directory = install.safe_path(root, row['directory'])
        if protected_files(directory) != row['protected_sha256']:
            raise ValueError('Protected fixture changed; preserve for review')
        if digest(install.read(install.safe_path(directory, 'prompt.txt'))) != row['prompt_sha256']:
            raise ValueError('Prompt changed; comparison refused')
        file = install.safe_path(directory, 'events.jsonl')
        info = file.lstat()
        if file.is_symlink() or not file.is_file() or info.st_nlink != 1 or info.st_size > 64 * 1024 * 1024:
            raise ValueError('Unsafe or oversized measured evidence')
        raw = file.read_bytes()
        events = [json.loads(line) for line in raw.splitlines() if line.strip()]
        usage = counters(events)
        executed = False
        answer = None
        for event in events:
            if event.get('type') == 'turn.completed':
                break
            if event.get('type') != 'item.completed':
                continue
            item = event.get('item')
            if not isinstance(item, dict):
                raise ValueError('Invalid completed item')
            if accepted_command(item, row['task']):
                executed = True
                answer = None
            elif item.get('type') == 'agent_message' and executed:
                answer = item.get('text')
        try:
            answer = json.loads(answer) if isinstance(answer, str) else None
        except (ValueError, RecursionError):
            answer = None  # Preserve measured usage for failed acceptance.
        receipt = json.loads(install.read(install.safe_path(directory, 'receipt.json')))
        if not isinstance(receipt, dict):
            raise ValueError('Invalid session receipt')
        passed = type(receipt.get('exit_code')) is int and receipt['exit_code'] == 0 and executed and answer == {'answer': row['expected']}
        measured.append({'pair': row['pair'], 'task': row['task'], 'condition': row['condition'],
                         'acceptance': passed, 'usage': usage, 'events_sha256': digest(raw)})
    pairs = []
    for pair in range(len(TASKS)):
        rows = [r for r in measured if r['pair'] == pair]
        by_condition = {r['condition']: r for r in rows}
        if len(rows) != 2 or set(by_condition) != {'full', 'routed'}:
            raise ValueError('Incomplete or duplicate comparison pair')
        complete = all(r['acceptance'] for r in rows)
        deltas = {k: by_condition['full']['usage'][k] - by_condition['routed']['usage'][k]
                  for k in by_condition['full']['usage']} if complete else None
        pairs.append({'task': rows[0]['task'], 'acceptance': complete, 'full_minus_routed': deltas})
    accepted = [p['full_minus_routed']['input_tokens'] for p in pairs if p['acceptance']]
    return {'schema': 1, 'model': manifest['model'], 'codex_version': manifest['codex_version'],
            'real_session_comparisons': len(accepted), 'runs': measured, 'pairs': pairs,
            'median_input_token_difference': statistics.median(accepted) if accepted else None,
            'cache_control': manifest['cache_control'],
            'limits': ['Three tasks, one pair each: small sample; no universal or cold-cache savings claim.',
                       'Raw prompts, receipts and event transcripts retained privately.']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('prepare', 'summarize'))
    parser.add_argument('directory', type=Path)
    parser.add_argument('--model', default='gpt-6.1-sol')
    parser.add_argument('--codex-version', default='0.162.1')
    args = parser.parse_args()
    result = prepare(args.directory, args.model, args.codex_version) if args.action == 'prepare' else summarize(args.directory)
    print(json.dumps(result, indent=2))
