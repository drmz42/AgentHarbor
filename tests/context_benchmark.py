"""Deterministic document-payload benchmark; no model calls or transcript reads."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah
import insights
import install

SCENARIOS = {
    'exact-task-list': [],
    'task-claim-complete': ['.agents/skills/agentharbor-tasks/SKILL.md'],
    'documentation-check': ['.agents/skills/agentharbor-docs/SKILL.md'],
}


def call(root, *args, expected=0):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = ah.main(['--project', str(root), *args])
    result = json.loads(output.getvalue())
    if code != expected:
        raise ValueError('Benchmark CLI acceptance failed: ' + args[0])
    return result


def acceptance(root, scenario):
    if scenario == 'exact-task-list':
        task = call(root, 'tasks', 'add', '--title', 'Synthetic list fixture')
        rows = call(root, 'tasks', 'list', '--limit', '1')
        if len(rows) != 1 or rows[0]['id'] != task['id']:
            raise ValueError('Task listing acceptance failed')
    elif scenario == 'task-claim-complete':
        task = call(root, 'tasks', 'add', '--title', 'Synthetic lifecycle fixture')
        call(root, 'tasks', 'claim', task['id'], '--owner', 'fixture')
        call(root, 'tasks', 'claim', task['id'], '--owner', 'other', expected=1)
        call(root, 'tasks', 'done', task['id'], '--owner', 'fixture')
        if call(root, 'tasks', 'list') or call(root, 'tasks', 'list', '--all')[0]['status'] != 'done':
            raise ValueError('Task completion acceptance failed')
    elif scenario == 'documentation-check':
        if call(root, 'docs', 'check')['ok'] is not True:
            raise ValueError('Documentation acceptance failed')
    else:
        raise ValueError('Unknown benchmark scenario')


def measure(parts):
    return {'utf8_bytes': sum(len(p.encode('utf-8')) for p in parts),
            'characters': sum(len(p) for p in parts),
            'words': sum(len(p.split()) for p in parts),
            'estimated_tokens': sum(insights.estimate(p) for p in parts)}


def payload(root, selected):
    names = sorted(name.removeprefix('templates/') for name in install.TEMPLATES)
    texts = {name: install.read(install.safe_path(root, name)).decode('utf-8').replace('\r\n', '\n')
             for name in names}
    skills = [name for name in names if name.endswith('/SKILL.md')]
    headers = {}
    for name in skills:
        match = insights.FRONTMATTER.match(texts[name])
        if not match:
            raise ValueError('Benchmark skill frontmatter missing')
        headers[name] = match.group(0)
    if any(name not in headers for name in selected) or len(set(selected)) != len(selected):
        raise ValueError('Unknown or repeated routed skill')
    # Every route pays AGENTS and every skill catalog entry; selected bodies only once.
    routed = [texts['AGENTS.md'], *headers.values(),
              *[texts[name][len(headers[name]):] for name in selected]]
    baseline = measure(list(texts.values()))
    route = measure(routed)
    if route['utf8_bytes'] > baseline['utf8_bytes']:
        raise ValueError('Routed payload exceeds declared full-document baseline')
    return {'baseline': baseline, 'routed': route,
            'baseline_files': names, 'routed_full_files': ['AGENTS.md', *selected],
            'catalog_files': skills,
            'payload_bytes_avoided': baseline['utf8_bytes'] - route['utf8_bytes'],
            'payload_reduction_percent': round(100 * (1 - route['utf8_bytes'] / baseline['utf8_bytes']), 2)}


def run():
    # Refuse extra, missing and redirected source files before creating copies.
    inputs, _ = install.payload()
    rows = []
    for scenario, selected in SCENARIOS.items():
        with tempfile.TemporaryDirectory(prefix='agentharbor-context-fixture-') as directory:
            root = Path(directory)
            ah.initialize(root)
            result = payload(root, selected)
            result['context_measure'] = insights.context(root, ah.database)['harnesses']['codex']
            if result['context_measure']['skill_count'] != len(result['catalog_files']):
                raise ValueError('Static context report and shipped skill catalog disagree')
            acceptance(root, scenario)
            rows.append({'scenario': scenario, 'scripted_cli_acceptance': True, **result})
    source = ah.SOURCE
    for name in ('install.py', 'tests/context_benchmark.py'):
        inputs[name] = (source / name).read_bytes()
    return {'schema': 1, 'scope': 'Deterministic synthetic document payload, not model performance',
            'baseline_definition': 'Explicit hypothetical full read of all shipped template documents and skill bodies once',
            'routed_definition': 'AGENTS plus every skill frontmatter; only the declared invoked skill body',
            'text_encoding': 'UTF-8, CRLF converted to LF before measuring document payloads',
            'acceptance_mode': 'Scripted real CLI assertions, not agent replays with different prompts',
            'token_estimator': 'Sum of ceil(characters/4) for each loaded part; no tokenizer',
            'observed_model_tokens': None, 'real_session_comparisons': 0,
            'source_sha256': {name: hashlib.sha256(raw).hexdigest() for name, raw in inputs.items()},
            'scenarios': rows,
            'limits': ['No model calls, costs, real transcripts or operator configuration read.',
                       'System prompts, tool schemas, plugins, output and repeated conversation turns excluded.',
                       'Payload reduction is not observed token savings or a causal agent-quality result.',
                       'An actual token benchmark needs paired comparable sessions with exact task/model/prompt/source and acceptance.']}


if __name__ == '__main__':
    print(json.dumps(run(), indent=2, sort_keys=True))
