from pathlib import Path
import tempfile
import unittest
import context_benchmark as benchmark
import agentharbor as ah


class ContextBenchmarkTests(unittest.TestCase):
    def test_repeated_real_cli_benchmark_is_identical_and_never_claims_model_savings(self):
        first = benchmark.run()
        self.assertEqual(first, benchmark.run())
        self.assertIsNone(first['observed_model_tokens'])
        self.assertEqual(first['real_session_comparisons'], 0)
        self.assertEqual(len(first['scenarios']), 3)
        for row in first['scenarios']:
            self.assertTrue(row['scripted_cli_acceptance'])
            self.assertGreater(row['payload_bytes_avoided'], 0)
            self.assertEqual(row['baseline']['utf8_bytes'] - row['routed']['utf8_bytes'], row['payload_bytes_avoided'])
            self.assertEqual(len(row['catalog_files']), 7)
            self.assertEqual(row['context_measure']['skill_count'], 7)
            self.assertEqual(len(row['baseline_files']), 17)
            self.assertEqual(set(row['catalog_files']), {name for name in row['baseline_files']
                                                        if name.endswith('/SKILL.md')})
            self.assertFalse(any('\\' in name for name in first['source_sha256']))
            self.assertTrue(all('templates/' + name in first['source_sha256'] for name in row['baseline_files']))
        self.assertEqual(first['scenarios'][0]['routed_full_files'], ['AGENTS.md'])

    def test_missing_linked_or_unknown_route_refuses_partial_measurement(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ah.initialize(root)
            with self.assertRaises(ValueError):
                benchmark.payload(root, ['missing/SKILL.md'])
            path = root / 'AGENTS.md'
            path.rename(root / 'original.md')
            with self.assertRaises(ValueError):
                benchmark.payload(root, [])
            path.symlink_to(root / 'original.md')
            with self.assertRaises(ValueError):
                benchmark.payload(root, [])

    def test_wrong_cli_acceptance_and_duplicate_skill_refuse(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ah.initialize(root)
            with self.assertRaises(ValueError):
                benchmark.acceptance(root, 'unknown')
            name = '.agents/skills/agentharbor-tasks/SKILL.md'
            with self.assertRaises(ValueError):
                benchmark.payload(root, [name, name])
            with self.assertRaises(ValueError):
                benchmark.call(root, 'tasks', 'claim', 'missing', '--owner', 'fixture')
