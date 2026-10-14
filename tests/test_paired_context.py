import json
from pathlib import Path
import tempfile
import unittest
import paired_context as paired


class PairedContextTests(unittest.TestCase):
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
            paired.prepare(root, 'fixture-model', 'fixture-version')
            manifest = json.loads((root / 'manifest.json').read_text())
            for row in manifest['runs']:
                directory = root / row['directory']
                command = 'python3 -B runtime/agentharbor.py --project project ' + ('docs check' if row['task'] == 'docs-check' else 'tasks list')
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
            events[0]['item']['command'] = 'cat private-file && ' + events[0]['item']['command']
            (directory / 'events.jsonl').write_text('\n'.join(map(json.dumps, events)))
            result = paired.summarize(root)
            self.assertEqual(result['real_session_comparisons'], 2)
            self.assertIsNone(result['pairs'][0]['full_minus_routed'])
            (directory / 'project/AGENTS.md').write_text('Changed owner authority')
            with self.assertRaises(ValueError): paired.summarize(root)
