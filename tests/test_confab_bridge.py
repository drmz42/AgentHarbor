"""Optional local Confab bridge: bounded, no backend or upload calls."""
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import confab_bridge


TABLE = """ID        TITLE                                               LAST ACTIVITY
--------  --------------------------------------------------  -------------
abcd1234  Fix staging deployment                              2h ago
efgh5678  Investigate memory usage                            1d ago

2 session(s) found. Use 'confab save <id>' to upload.
"""


class TestConfabBridge(unittest.TestCase):
    @mock.patch('confab_bridge.subprocess.run')
    def test_local_list_is_bounded_and_omits_private_titles(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, TABLE, '')
        result = confab_bridge.local_sessions('codex', days=3, executable='/tmp/confab')
        self.assertTrue(result['available'])
        self.assertEqual([r['id_prefix'] for r in result['sessions']], ['abcd1234', 'efgh5678'])
        self.assertFalse(any('title' in s for s in result['sessions']))
        self.assertEqual(run.call_args.args[0],
                         ['/tmp/confab', 'list', '--provider', 'codex', '-d', '3d'])
        self.assertEqual(run.call_args.kwargs['timeout'], 15)

    @mock.patch('confab_bridge.subprocess.run')
    def test_titles_are_explicit_opt_in(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, TABLE, '')
        result = confab_bridge.local_sessions('claude-code', include_titles=True, executable='/tmp/confab')
        self.assertEqual(result['sessions'][0]['title'], 'Fix staging deployment')

    @mock.patch('confab_bridge.shutil.which', return_value=None)
    def test_missing_optional_cli_is_not_an_error(self, which):
        result = confab_bridge.local_sessions('opencode')
        self.assertFalse(result['available'])
        self.assertEqual(result['sessions'], [])

    def test_rejects_invalid_arguments(self):
        with self.assertRaises(ValueError):
            confab_bridge.local_sessions('gemini')
        with self.assertRaises(ValueError):
            confab_bridge.local_sessions('codex', days=0)

    @mock.patch('confab_bridge.subprocess.run')
    def test_errors_do_not_echo_stderr(self, run):
        run.return_value = subprocess.CompletedProcess([], 1, '', 'secret=should-not-leak')
        with self.assertRaisesRegex(ValueError, 'inspect it directly') as ctx:
            confab_bridge.local_sessions('codex', executable='/tmp/confab')
        self.assertNotIn('should-not-leak', str(ctx.exception))

    @mock.patch('confab_bridge.subprocess.run', side_effect=subprocess.TimeoutExpired('confab', 15))
    def test_time_limit(self, run):
        with self.assertRaisesRegex(ValueError, 'timed out'):
            confab_bridge.local_sessions('cursor', executable='/tmp/confab')


if __name__ == '__main__':
    unittest.main()
