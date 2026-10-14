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
    return {str(p.relative_to(root)): digest(p.read_bytes())
            for folder in ('project', 'runtime') for p in sorted((root / folder).rglob('*')) if p.is_file()}


def prepare(destination, model, version):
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
                names = sorted(str(p.relative_to(seed)) for p in seed.rglob('*.md'))
                texts = {name: (seed / name).read_text() for name in names}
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
                (directory / 'prompt.txt').write_text(prompt)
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
    if item.get('type') != 'command_execution' or item.get('status') != 'completed' or item.get('exit_code') != 0:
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
    return suffix == ['tasks', 'list'] or suffix == ['tasks', 'list', '--limit', '10']


def summarize(destination):
    root = Path(destination)
    manifest = json.loads((root / 'manifest.json').read_text())
    measured = []
    for row in manifest['runs']:
        directory = root / row['directory']
        if protected_files(directory) != row['protected_sha256']:
            raise ValueError('Protected fixture changed; preserve for review')
        if digest((directory / 'prompt.txt').read_bytes()) != row['prompt_sha256']:
            raise ValueError('Prompt changed; comparison refused')
        file = directory / 'events.jsonl'
        info = file.lstat()
        if file.is_symlink() or not file.is_file() or info.st_nlink != 1 or info.st_size > 64 * 1024 * 1024:
            raise ValueError('Unsafe or oversized measured evidence')
        events = [json.loads(line) for line in file.read_text().splitlines() if line.strip()]
        usage = counters(events)
        messages = [e['item']['text'] for e in events if e.get('type') == 'item.completed'
                    and e.get('item', {}).get('type') == 'agent_message']
        answer = json.loads(messages[-1]) if messages else None
        receipt = json.loads((directory / 'receipt.json').read_text())
        executed = any(accepted_command(e.get('item', {}), row['task']) for e in events if e.get('type') == 'item.completed')
        passed = type(receipt.get('exit_code')) is int and receipt['exit_code'] == 0 and executed and answer == {'answer': row['expected']}
        measured.append({'pair': row['pair'], 'task': row['task'], 'condition': row['condition'],
                         'acceptance': passed, 'usage': usage, 'events_sha256': digest(file.read_bytes())})
    pairs = []
    for pair in range(3):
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
