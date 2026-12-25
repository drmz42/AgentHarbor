import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import platform_bridge


class PlatformBridgeTests(unittest.TestCase):
    @patch.object(platform_bridge, 'platform_output')
    def test_queue_is_project_scoped_and_preserves_unicode(self, output):
        row = dict(id='TASK-1', short='AH1', title='Проверка\u2028очереди', area='tools',
                   project='example', rec=None, priority='P2', box='ok')
        output.return_value = json.dumps(row | {'internal': 'omit'}, ensure_ascii=False) + '\n'
        self.assertEqual(platform_bridge.queue('example', 1)['tasks'], [row])
        output.assert_called_once_with('todo', 'list', '1', '--project', 'example', '--box-safe', '--json',
                                       empty_result_line=b'No matching open TODO tasks.')
        with self.assertRaisesRegex(ValueError, 'row or project'):
            platform_bridge.queue('another-project', 1)
        with self.assertRaisesRegex(ValueError, 'project key'):
            platform_bridge.queue('--all', 1)

    def test_empty_queue_is_distinct_from_command_failure(self):
        line = b'No matching open TODO tasks.'
        code = 'import sys; sys.stderr.write("warning\\nNo matching open TODO tasks.\\n"); sys.exit(1)'
        self.assertEqual(platform_bridge.read_command([sys.executable, '-c', code], {}, timeout=5,
                                                      empty_result_line=line), '')
        with self.assertRaises(OSError):
            platform_bridge.read_command([sys.executable, '-c', 'raise SystemExit(1)'], {}, timeout=5,
                                         empty_result_line=line)

    def test_scratch_allocates_private_files_and_directories_and_refuses_links(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            first = Path(platform_bridge.scratch(root, 'keep-AH1')['path'])
            second = Path(platform_bridge.scratch(root, 'AH1')['path'])
            self.assertEqual(first.parent, second.parent)
            self.assertNotEqual(first, second)
            self.assertTrue(first.is_file())
            self.assertTrue(first.name.startswith('task-keep-AH1-'))
            self.assertEqual(first.stat().st_mode & 0o777, 0o600)
            scratch_dir = Path(platform_bridge.scratch(root, 'AH1', as_directory=True)['path'])
            self.assertEqual(scratch_dir.stat().st_mode & 0o777, 0o700)
            link = root / 'linked'
            link.symlink_to(scratch_dir)
            with self.assertRaises(ValueError):
                platform_bridge.scratch(link, 'AH1')
            with self.assertRaises(ValueError):
                platform_bridge.scratch(root, '../AH1')
            self.assertEqual(first.read_bytes(), b'')
