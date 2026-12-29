import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah

PLUGIN = ah.SOURCE / 'plugins/claude-code'


class PluginPackageTests(unittest.TestCase):
    def test_manifests_are_consistent(self):
        manifest = json.loads((PLUGIN / '.claude-plugin/plugin.json').read_text())
        market = json.loads((ah.SOURCE / '.claude-plugin/marketplace.json').read_text())
        self.assertEqual(manifest['version'], ah.VERSION)
        entry = market['plugins'][0]
        self.assertEqual((entry['name'], entry['version']), (manifest['name'], ah.VERSION))
        self.assertEqual((ah.SOURCE / entry['source']).resolve(), PLUGIN.resolve())

    def test_hooks_and_mcp_use_the_shim(self):
        hooks = json.loads((PLUGIN / 'hooks/hooks.json').read_text())['hooks']
        self.assertEqual(set(hooks), {'SessionStart', 'PreToolUse', 'PostToolUse', 'PreCompact', 'SessionEnd'})
        for groups in hooks.values():
            for group in groups:
                for hook in group['hooks']:
                    self.assertIn('${CLAUDE_PLUGIN_ROOT}/bin/agentharbor-plugin', hook['command'])
        self.assertIn('Bash', hooks['PreToolUse'][0]['matcher'])
        server = json.loads((PLUGIN / '.mcp.json').read_text())['mcpServers']['agentharbor']
        self.assertEqual(server['args'][1:], ['mcp', 'serve'])

    def test_bundled_skills_match_templates(self):
        source = ah.SOURCE / 'templates/.agents/skills'
        bundled = sorted(relative for path in (PLUGIN / 'skills').rglob('*')
                         if path.is_file()
                         for relative in [path.relative_to(PLUGIN / 'skills')]
                         if relative.parts[0].startswith('agentharbor-'))
        templates = sorted(p.relative_to(source) for p in source.rglob('*') if p.is_file())
        self.assertEqual(bundled, templates)
        for path in bundled:
            self.assertEqual((PLUGIN / 'skills' / path).read_bytes(), (source / path).read_bytes(), str(path))

    def test_astrabooster_skill_matches_third_party_reference(self):
        bundled = PLUGIN / 'skills/astra-booster'
        source = ah.SOURCE / 'third_party/AstraBooster/astra-booster'
        paths = sorted(p.relative_to(source) for p in source.rglob('*') if p.is_file() and p.suffix == '.md')
        self.assertEqual(paths, sorted(p.relative_to(bundled) for p in bundled.rglob('*.md')))
        for path in paths:
            self.assertEqual((bundled / path).read_bytes(), (source / path).read_bytes(), str(path))

    def test_commands_have_frontmatter_and_reference_existing_tools(self):
        import mcp_server
        for command in (PLUGIN / 'commands').glob('*.md'):
            text = command.read_text()
            self.assertTrue(text.startswith('---\ndescription: '), command.name)
            for tool in set(__import__('re').findall(r'`(ah_[a-z_]+)`', text)):
                self.assertIn(tool, mcp_server.TOOLS, command.name)

    def test_shim_without_runtime_never_blocks_hooks(self):
        with tempfile.TemporaryDirectory() as home:
            env = {'PATH': '/usr/bin:/bin', 'HOME': home}
            hook = subprocess.run([sys.executable, str(PLUGIN / 'bin/agentharbor-plugin'), 'hook'], input='{}',
                                  text=True, capture_output=True, env=env, timeout=20)
            self.assertEqual(hook.returncode, 0)
            serve = subprocess.run([sys.executable, str(PLUGIN / 'bin/agentharbor-plugin'), 'mcp', 'serve'],
                                   text=True, capture_output=True, env=env, timeout=20)
            self.assertEqual(serve.returncode, 1)
            self.assertIn('runtime not found', serve.stderr)

    def test_shim_runs_installed_runtime(self):
        with tempfile.TemporaryDirectory() as temp:
            prefix = Path(temp) / 'agentharbor'
            plan = json.loads(subprocess.check_output([sys.executable, str(ah.SOURCE / 'install.py'), 'preview',
                                                       '--prefix', str(prefix)], text=True, timeout=30))
            subprocess.check_output([sys.executable, str(ah.SOURCE / 'install.py'), 'apply', '--prefix', str(prefix),
                                     '--review', plan['review']], text=True, timeout=30)
            env = dict(os.environ, AGENTHARBOR_BIN=str(prefix / 'bin/agentharbor'))
            event = json.dumps({'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'cwd': temp,
                                'tool_input': {'command': 'git push --force'}})
            result = subprocess.run([sys.executable, str(PLUGIN / 'bin/agentharbor-plugin'), 'hook'], input=event,
                                    text=True, capture_output=True, env=env, timeout=20)
            self.assertEqual(json.loads(result.stdout)['hookSpecificOutput']['permissionDecision'], 'deny')


if __name__ == '__main__':
    unittest.main()
