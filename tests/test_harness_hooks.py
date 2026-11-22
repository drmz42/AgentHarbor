import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah
import harness_hooks as hooks
import test_workspace_lifecycle as lifecycle


def decision(result):
    return None if result is None else result['hookSpecificOutput']['permissionDecision']


class CommandRuleTests(unittest.TestCase):
    def verdict(self, command):
        return decision(hooks.pre_tool_use({'tool_name': 'Bash', 'tool_input': {'command': command}}, None))

    def test_destructive_commands_are_denied(self):
        for command in ('git reset --hard HEAD~1', 'git clean -fdx', 'git push --force origin main',
                        'git push -f origin main', 'git push origin +main', 'git push --force-with-lease',
                        'git branch -D feature', 'rm -rf /', 'rm -rf ~', 'sudo rm -fr /*', 'rm -rf .',
                        'rm -rf $HOME', 'chmod -R 777 /var/www', 'mkfs.ext4 /dev/sdb1',
                        'dd if=/dev/zero of=/dev/sda', 'sqlite3 .agentharbor/state.sqlite3 "delete from tasks"',
                        'npm test && git reset --hard', 'echo ok; rm -rf ..'):
            with self.subTest(command=command):
                self.assertEqual(self.verdict(command), 'deny')

    def test_risky_commands_ask(self):
        for command in ('psql -c "DROP TABLE users"', 'sudo reboot', 'cat .env', 'printenv', 'git checkout -- .'):
            with self.subTest(command=command):
                self.assertEqual(self.verdict(command), 'ask')

    def test_ordinary_commands_pass(self):
        for command in ('git status', 'git push -u origin feature-f', 'rm -rf build dist node_modules',
                        'git clean -n', 'grep reboot logs.txt', 'python3 -m unittest', 'git branch -d merged',
                        'chmod 755 script.sh', 'git reset --soft HEAD~1', 'git push origin main'):
            with self.subTest(command=command):
                self.assertIsNone(self.verdict(command))

    def test_unrelated_tools_and_events_are_ignored(self):
        self.assertIsNone(hooks.pre_tool_use({'tool_name': 'Read', 'tool_input': {'file_path': '/etc/passwd'}}, None))
        self.assertIsNone(hooks.run(json.dumps({'hook_event_name': 'Notification'})))

    def test_secret_files_ask_for_edits(self):
        result = hooks.pre_tool_use({'tool_name': 'Write', 'tool_input': {'file_path': '/srv/app/.env'}}, None)
        self.assertEqual(decision(result), 'ask')


class ProjectHookTests(unittest.TestCase):
    setUp = lifecycle.WorkspaceLifecycleTests.setUp
    git = lifecycle.WorkspaceLifecycleTests.git
    call = lifecycle.WorkspaceLifecycleTests.call
    record = lifecycle.WorkspaceLifecycleTests.record

    def cli(self, *args):
        output = subprocess.check_output([sys.executable, str(ah.SOURCE / 'agentharbor.py'), '--project',
                                          str(self.root), *args], text=True, timeout=20)
        return json.loads(output)

    def hook(self, event):
        event.setdefault('cwd', str(self.path))
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop('AGENTHARBOR_PROJECT', None)
            return hooks.run(json.dumps(event))

    def edit(self, file_path):
        return decision(self.hook({'hook_event_name': 'PreToolUse', 'tool_name': 'Edit',
                                   'tool_input': {'file_path': str(file_path)}}))

    def preflight(self, *targets):
        args = ['preflight', '--path', str(self.path), '--owner', 'agent', '--base-ref', 'refs/heads/main']
        for target in targets:
            args += ['--target', target]
        self.assertEqual(self.call(*args)[0], 0)

    def test_project_found_from_worktree(self):
        self.assertEqual(hooks.project_root(str(self.path)), self.root.resolve())

    def test_edits_outside_reserved_scope_are_denied(self):
        self.assertIsNone(self.edit(self.path / 'anything.txt'))
        self.preflight('src', 'source.txt')
        self.assertIsNone(self.edit(self.path / 'source.txt'))
        self.assertIsNone(self.edit(self.path / 'src/deep/file.py'))
        self.assertEqual(self.edit(self.path / 'src-other/file.py'), 'deny')
        self.assertEqual(self.edit(self.path / 'other.txt'), 'deny')

    def test_relative_edit_paths_obey_reserved_scopes(self):
        self.preflight('source.txt')
        self.assertIsNone(self.edit('source.txt'))
        self.assertEqual(self.edit('other.txt'), 'deny')
        self.assertEqual(self.edit('../project/.agentharbor/state.sqlite3'), 'deny')

    def test_state_and_ready_workspace_edits_are_denied(self):
        self.assertEqual(self.edit(self.root / '.agentharbor/state.sqlite3'), 'deny')
        self.assertEqual(self.record()[0], 0)
        self.assertEqual(self.edit(self.path / 'source.txt'), 'deny')

    def test_project_policy_adds_protected_actions(self):
        (self.root / '.agentharbor/policy.json').write_text(json.dumps({'protected': [
            {'pattern': r'\bdeploy-prod\b', 'decision': 'deny', 'reason': 'Production needs approval'},
            {'pattern': 'x' * 400, 'decision': 'deny'}, {'pattern': 'ignored', 'decision': 'allow'}]}))
        result = self.hook({'hook_event_name': 'PreToolUse', 'tool_name': 'Bash',
                            'tool_input': {'command': './deploy-prod v2'}})
        self.assertEqual(decision(result), 'deny')
        self.assertIn('Production needs approval', result['hookSpecificOutput']['permissionDecisionReason'])
        (self.root / '.agentharbor/policy.json').write_text('{bad json')
        result = self.hook({'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'ls'}})
        self.assertEqual(decision(result), 'ask')
        result = self.hook({'hook_event_name': 'PreToolUse', 'tool_name': 'Bash',
                            'tool_input': {'command': 'git reset --hard'}})
        self.assertEqual(decision(result), 'deny')

    def test_session_start_context_and_automatic_handoff(self):
        task_id = self.cli('tasks', 'add', '--title', 'Fix login')['id']
        self.cli('tasks', 'claim', task_id, '--owner', 'agent')
        (self.path / 'source.txt').write_text('Changed\n')
        self.assertIsNone(self.hook({'hook_event_name': 'PreCompact', 'session_id': 'abc-123'}))
        packets = list((self.root / '.agentharbor/handoffs').glob('*.json'))
        self.assertEqual(len(packets), 1)
        packet = json.loads(packets[0].read_text())
        self.assertEqual(packet['git']['changed'], ['source.txt'])
        self.assertEqual(packet['doing'][0]['id'], task_id)
        context = self.hook({'hook_event_name': 'SessionStart'})['hookSpecificOutput']['additionalContext']
        self.assertIn(task_id, context)
        self.assertNotIn('Latest handoff', context)
        self.assertNotIn(packet['summary'], context)
        packets[0].write_bytes(b'invalid handoff')
        self.assertIn(task_id, self.hook({'hook_event_name': 'SessionStart'})
                      ['hookSpecificOutput']['additionalContext'])
        self.assertLessEqual(len(context), hooks.MAX_CONTEXT)

    def test_cli_entry_fails_open_on_garbage(self):
        result = subprocess.run([sys.executable, str(ah.SOURCE / 'agentharbor.py'), 'hook'], input='not json',
                                text=True, capture_output=True, timeout=20)
        self.assertEqual((result.returncode, result.stdout), (0, ''))
        event = json.dumps({'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'cwd': str(self.path),
                            'tool_input': {'command': 'git clean -fd'}})
        result = subprocess.run([sys.executable, str(ah.SOURCE / 'agentharbor.py'), 'hook'], input=event,
                                text=True, capture_output=True, timeout=20)
        self.assertEqual(json.loads(result.stdout)['hookSpecificOutput']['permissionDecision'], 'deny')

if __name__ == '__main__':
    unittest.main()
