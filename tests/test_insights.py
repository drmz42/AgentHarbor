import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah
import harness_hooks
import insights


class InsightTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / 'project'
        self.root.mkdir()
        self.assertEqual(self.call('init')[0], 0)

    def call(self, *args):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            status = ah.main(['--project', str(self.root), *args])
        return status, json.loads(stream.getvalue())

    def test_context_is_estimated_per_harness_with_imports(self):
        (self.root / 'CLAUDE.md').write_text('@AGENTS.md\n\n' + 'c' * 400)
        status, result = self.call('context', 'measure')
        self.assertEqual(status, 0)
        agents = len((self.root / 'AGENTS.md').read_text())
        claude = result['harnesses']['claude-code']['instructions'][0]
        self.assertEqual(claude['imports'], ['AGENTS.md'])
        self.assertGreaterEqual(claude['always_estimate'], (agents + 400) // 4)
        codex = result['harnesses']['codex']
        self.assertGreater(codex['skill_count'], 5)
        self.assertGreater(codex['skills_on_invoke_estimate'], codex['always_on_estimate'] - (agents + 3) // 4)
        self.assertNotIn('gemini', result['harnesses'])
        self.assertIsNone(result['measured'])

    def test_measured_usage_links_sessions_to_completed_tasks(self):
        task = self.call('tasks', 'add', '--title', 'T')[1]['id']
        self.call('tasks', 'claim', task, '--owner', 'a')
        transcript = self.base / 't.jsonl'
        transcript.write_text(json.dumps({'message': {'id': 'm', 'usage': {
            'input_tokens': 100, 'output_tokens': 50, 'cache_read_input_tokens': 900}}}) + '\n')
        harness_hooks.run(json.dumps({'hook_event_name': 'SessionEnd', 'session_id': 's', 'cwd': str(self.root),
                                      'transcript_path': str(transcript)}))
        self.call('tasks', 'done', task, '--owner', 'a')
        measured = self.call('context', 'measure')[1]['measured']
        self.assertEqual(measured['sessions'], 1)
        self.assertEqual(measured['median_context_tokens_per_session'], 1000)
        self.assertEqual(measured['cache_read_share'], 0.9)
        self.assertEqual(measured['median_uncached_tokens_per_completed_task'], 150)

    def codex_rollout(self, directory, session, cwd, cached=300):
        directory.mkdir(parents=True, exist_ok=True)
        lines = [{'type': 'session_meta', 'payload': {'id': session, 'cwd': str(cwd)}},
                 {'type': 'turn_context', 'payload': {'model': 'gpt-x'}},
                 {'type': 'event_msg', 'payload': {'type': 'token_count', 'info': {'total_token_usage': {
                     'input_tokens': 100, 'cached_input_tokens': 0, 'output_tokens': 1}}}},
                 {'type': 'event_msg', 'payload': {'type': 'token_count', 'info': {'total_token_usage': {
                     'input_tokens': 1000, 'cached_input_tokens': cached, 'output_tokens': 40}}}}]
        (directory / ('rollout-%s.jsonl' % session)).write_text('\n'.join(map(json.dumps, lines)) + '\nbroken{\n')

    def test_codex_import_keeps_only_project_sessions_and_is_idempotent(self):
        sessions = self.base / 'codex-sessions'
        self.codex_rollout(sessions / '2026/10/13', 'a1', self.root / 'src')
        self.codex_rollout(sessions / '2026/10/13', 'b2', self.base / 'elsewhere')
        (sessions / 'empty.jsonl').write_text('{}\n')
        for _ in range(2):
            status, result = self.call('usage', 'import-codex', '--sessions-dir', str(sessions))
            self.assertEqual((status, result['imported_sessions'], result['skipped_files']), (0, 1, 2))
        report = self.call('usage', 'report')[1]
        self.assertEqual(report['sessions'], 1)
        self.assertEqual(report['tokens'], {'input': 700, 'output': 40, 'cache_write': 0, 'cache_read': 300})
        self.assertEqual(self.call('usage', 'import-codex', '--sessions-dir', str(self.base / 'none'))[0], 1)

    def test_gemini_import_matches_project_and_dedupes_streamed_messages(self):
        gemini = self.base / 'gemini'
        chats = gemini / 'tmp/proj/chats'; chats.mkdir(parents=True)
        (gemini / 'tmp/other/chats').mkdir(parents=True)
        (gemini / 'projects.json').write_text(json.dumps({'projects': {str(self.root): 'proj',
                                                                       str(self.base / 'x'): 'other'}}))
        tokens = {'input': 1000, 'output': 10, 'cached': 400, 'thoughts': 5}
        lines = [{'sessionId': 'g1', 'kind': 'main'}, {'id': 'm1', 'type': 'gemini', 'model': 'gemini-x', 'tokens': tokens},
                 {'id': 'm1', 'type': 'gemini', 'model': 'gemini-x', 'tokens': tokens},
                 {'id': 'm2', 'type': 'gemini', 'model': 'gemini-x', 'tokens': {'input': 100, 'output': 1}}, 'bad{']
        (chats / 'session-1.jsonl').write_text('\n'.join(l if isinstance(l, str) else json.dumps(l) for l in lines) + '\n')
        (gemini / 'tmp/other/chats/session-2.jsonl').write_text(json.dumps({'sessionId': 'g2'}) + '\n')
        for _ in range(2):
            status, result = self.call('usage', 'import-gemini', '--gemini-dir', str(gemini))
            self.assertEqual((status, result['imported_sessions'], result['matched_projects']), (0, 1, 1))
        report = self.call('usage', 'report')[1]
        self.assertEqual(report['tokens'], {'input': 700, 'output': 16, 'cache_write': 0, 'cache_read': 400})
        self.assertEqual(self.call('usage', 'import-gemini', '--gemini-dir', str(self.base / 'none'))[0], 1)

    def test_update_check_compares_installed_release_with_source(self):
        source = self.base / 'source'
        import install
        source.mkdir()
        for name in ('install.py', *install.MODULES):
            shutil.copyfile(ah.SOURCE / name, source / name)
        shutil.copytree(ah.SOURCE / 'templates', source / 'templates')
        prefix = self.base / 'runtime'
        preview = json.loads(subprocess.check_output([sys.executable, str(source / 'install.py'), 'preview',
                                                      '--prefix', str(prefix)], text=True, timeout=30))
        subprocess.check_output([sys.executable, str(source / 'install.py'), 'apply', '--prefix', str(prefix),
                                 '--review', preview['review']], text=True, timeout=30)
        status, same = self.call('update', 'check', '--source', str(source), '--prefix', str(prefix))
        self.assertEqual((status, same['update_available']), (0, False))
        skill = source / 'templates/.agents/skills/agentharbor-tasks/SKILL.md'
        skill.write_text(skill.read_text() + '\nChanged.\n')
        status, newer = self.call('update', 'check', '--source', str(source), '--prefix', str(prefix))
        self.assertEqual((status, newer['update_available']), (0, True))
        self.assertIn('--review', newer['next_command'])
        manifest = json.loads((prefix / 'manifest.json').read_text())
        self.assertEqual(manifest['active'], newer['installed_release'])
        self.assertEqual(self.call('update', 'check', '--source', str(self.base))[0], 1)


if __name__ == '__main__':
    unittest.main()
