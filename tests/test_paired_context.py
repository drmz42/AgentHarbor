import json
import sys
from pathlib import Path
import tempfile
import unittest
import paired_context as paired


class PairedContextTests(unittest.TestCase):
    @staticmethod
    def synthetic_inputs(root):
        # Pure grading fixture for hosts where no private session can be prepared.
        root.mkdir()
        runs = []
        for index in range(2 * len(paired.TASKS)):
            pair = index // 2
            task, _, _, expected = paired.TASKS[pair]
            path = root / f'case-{index}'
            path.mkdir()
            for name in ('project', 'runtime'):
                (path / name).mkdir()
                (path / name / 'AGENTS.md').write_bytes(b'fixture')
            (path / 'prompt.txt').write_bytes(b'synthetic')
            runs.append({'pair': pair, 'directory': path.name, 'condition': ('full', 'routed')[(index + pair) % 2],
                         'expected': expected, 'task': task, 'protected_sha256': paired.protected_files(path),
                         'prompt_sha256': paired.digest(b'synthetic'), 'argv': ['synthetic']})
        (root / 'manifest.json').write_text(json.dumps({'runs': runs, 'model': 'fixture',
            'codex_version': 'fixture', 'cache_control': 'synthetic'}))

    def test_matching_command_needs_exact_task_and_integer_exit_code(self):
        cmd = 'python3 -B runtime/agentharbor.py --project project tasks list'
        item = {'type': 'command_execution', 'status': 'completed', 'exit_code': 0, 'command': cmd}
        self.assertTrue(paired.accepted_command(item, 'task-status'))
        self.assertFalse(paired.accepted_command(item, 'task-list'))
        self.assertFalse(paired.accepted_command(item, 'unknown'))
        for value in (False, 0.0, '0', None):
            self.assertFalse(paired.accepted_command(item | {'exit_code': value}, 'task-status'))

    def test_invalid_pair_metadata_prevents_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'synthetic'
            self.synthetic_inputs(root)
            for field, value in [('pair', False), ('task', 'docs-check'), ('directory', '../other'),
                                 ('expected', 'wrong'), ('condition', 'full'), ('argv', ['other']),
                                 ('protected_sha256', {})]:
                manifest = json.loads((root / 'manifest.json').read_text())
                manifest['runs'][1][field] = value
                with self.subTest(field=field), self.assertRaises(ValueError):
                    paired.validated_runs(manifest)

    def test_usage_is_actual_one_turn_and_cached_is_a_subset(self):
        events = [{'type': 'turn.completed', 'usage': {'input_tokens': 100, 'cached_input_tokens': 70, 'output_tokens': 8}}]
        self.assertEqual(paired.counters(events)['uncached_input_tokens'], 30)
        for value in ([], events + events, [{'type': 'turn.failed'}] + events,
                      [{'type': 'turn.completed', 'usage': {}}],
                      [{'type': 'turn.completed', 'usage': {'input_tokens': True, 'cached_input_tokens': 0, 'output_tokens': 1}}],
                      [{'type': 'turn.completed', 'usage': {'input_tokens': 1, 'cached_input_tokens': 2, 'output_tokens': 1}}]):
            with self.assertRaises(ValueError): paired.counters(value)

    def test_preparation_never_calls_a_model_and_pairs_same_database(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'prepared'
            if sys.platform != 'linux':
                with self.assertRaisesRegex(ValueError, 'Linux'):
                    paired.prepare(root, 'fixture-model', 'fixture-version')
                self.assertFalse(root.exists())
                return
            self.assertEqual(paired.prepare(root, 'fixture-model', 'fixture-version')['model_calls'], 0)
            manifest = json.loads((root / 'manifest.json').read_text())
            self.assertEqual(len(manifest['runs']), 6)
            for pair in range(3):
                runs = [r for r in manifest['runs'] if r['pair'] == pair]
                self.assertEqual(runs[0]['protected_sha256'], runs[1]['protected_sha256'])
                self.assertIn('read-only', runs[0]['argv'])
                self.assertIn('--ignore-user-config', runs[0]['argv'])
            with self.assertRaises(ValueError): paired.prepare(root, 'fixture-model', 'fixture-version')
            with self.assertRaises(FileNotFoundError): paired.summarize(root)


    def test_measured_aggregate_requires_command_acceptance_and_preserved_fixtures(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'prepared'
            if sys.platform == 'linux':
                paired.prepare(root, 'fixture-model', 'fixture-version')
            else:
                self.synthetic_inputs(root)
            manifest = json.loads((root / 'manifest.json').read_text())
            for row in manifest['runs']:
                directory = root / row['directory']
                suffix = {'docs-check': 'docs check', 'task-list': 'tasks list --limit 10', 'task-status': 'tasks list'}
                command = 'python3 -B runtime/agentharbor.py --project project ' + suffix[row['task']]
                events = [{'type': 'item.completed', 'item': {'type': 'command_execution', 'status': 'completed', 'exit_code': 0, 'command': command}},
                          {'type': 'item.completed', 'item': {'type': 'agent_message', 'text': json.dumps({'answer': row['expected']})}},
                          {'type': 'turn.completed', 'usage': {'input_tokens': 200 if row['condition'] == 'full' else 100,
                                                              'cached_input_tokens': 20, 'output_tokens': 5}}]
                (directory / 'events.jsonl').write_text('\n'.join(map(json.dumps, events)))
                (directory / 'receipt.json').write_text(json.dumps({'exit_code': 0}))
            self.assertEqual(paired.summarize(root)['median_input_token_difference'], 100)
            self.assertEqual(paired.summarize(root)['real_session_comparisons'], 3)
            directory = root / manifest['runs'][0]['directory']
            events = [json.loads(line) for line in (directory / 'events.jsonl').read_text().splitlines()]
            for order in ([1, 0, 2], [2, 0, 1]):
                (directory / 'events.jsonl').write_text('\n'.join(json.dumps(events[i]) for i in order))
                self.assertIsNone(paired.summarize(root)['pairs'][0]['full_minus_routed'])
            original = events[1]['item']['text']
            events[1]['item']['text'] = 'not a structured result'
            (directory / 'events.jsonl').write_text('\n'.join(map(json.dumps, events)))
            failed = paired.summarize(root)
            self.assertFalse(failed['runs'][0]['acceptance'])
            self.assertEqual(failed['runs'][0]['usage']['input_tokens'], 200)
            self.assertIsNone(failed['pairs'][0]['full_minus_routed'])
            events[1]['item']['text'] = original
            events[0]['item']['command'] = 'cat private-file && ' + events[0]['item']['command']
            (directory / 'events.jsonl').write_text('\n'.join(map(json.dumps, events)))
            result = paired.summarize(root)
            self.assertEqual(result['real_session_comparisons'], 2)
            self.assertIsNone(result['pairs'][0]['full_minus_routed'])
            (directory / 'project/AGENTS.md').write_text('Changed owner authority')
            with self.assertRaises(ValueError): paired.summarize(root)
