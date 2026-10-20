import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import agentharbor


class ExplicitTaskProjectTests(unittest.TestCase):
    def test_implicit_mutations_refuse_and_explicit_project_keeps_two_boards_separate(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            projects = [root / 'first', root / 'second']
            for project in projects:
                project.mkdir()
                agentharbor.initialize(project)

            def command(cwd, *args):
                result = subprocess.run([sys.executable, '-B', str(agentharbor.SOURCE / 'agentharbor.py'), *args],
                                        cwd=cwd, text=True, capture_output=True, timeout=15)
                return result.returncode, json.loads(result.stdout)

            def snapshots():
                return {(project.name, name): (project / '.agentharbor' / name).read_bytes()
                        for project in projects for name in ('state.sqlite3', 'config.json')}

            before = snapshots()
            for args in [('add', '--title', 'Wrong implicit task'),
                         ('claim', 'AH-MISSING', '--owner', 'test'),
                         ('done', 'AH-MISSING', '--owner', 'test'),
                         ('release', 'AH-MISSING', '--owner', 'test', '--reason', 'Wrong project')]:
                code, response = command(projects[0], 'tasks', *args)
                self.assertEqual(code, 1, response)
                self.assertIn('explicit --project', response['error'])
                self.assertEqual(before, snapshots())

            code, task = command(projects[0], '--project', str(projects[1]), 'tasks', 'add', '--title', 'Second project only')
            self.assertEqual(code, 0, task)
            self.assertEqual(command(projects[0], '--project', str(projects[0]), 'tasks', 'list')[1], [])
            self.assertEqual(command(projects[0], '--project', str(projects[1]), 'tasks', 'show', task['id'])[1]['title'], 'Second project only')
            self.assertEqual((projects[0] / '.agentharbor/state.sqlite3').read_bytes(), before[('first', 'state.sqlite3')])
