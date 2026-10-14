import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah
import mcp_server


class McpServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'project'
        self.root.mkdir()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ah.main(['--project', str(self.root), 'init']), 0)

    def session(self, *messages):
        automatic = not (messages and isinstance(messages[0], dict) and messages[0].get('method') == 'initialize')
        if automatic:
            messages = ({'jsonrpc': '2.0', 'id': 'init', 'method': 'initialize',
                         'params': {'protocolVersion': '2025-06-18', 'capabilities': {},
                                    'clientInfo': {'name': 'fixture', 'version': '1'}}},
                        {'jsonrpc': '2.0', 'method': 'notifications/initialized'}, *messages)
        lines = ''.join(json.dumps(m) + '\n' if isinstance(m, dict) else m for m in messages)
        result = subprocess.run([sys.executable, str(ah.SOURCE / 'agentharbor.py'), '--project', str(self.root),
                                 'mcp', 'serve'], input=lines, text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        replies = [json.loads(line) for line in result.stdout.splitlines()]
        return replies[1:] if automatic else replies

    def test_uninitialized_tool_never_mutates_project(self):
        stream = io.StringIO(json.dumps(self.tool(1, 'ah_task_add', {'title': 'Must not exist'})) + '\n')
        output = io.StringIO()
        mcp_server.serve(self.root, stream, output)
        self.assertEqual(json.loads(output.getvalue())['error']['code'], -32002)
        self.assertEqual(ah.tasks(self.root, ah.parser().parse_args(['tasks', 'list'])), [])

    def test_malformed_parameters_preserve_server_and_next_request(self):
        replies = self.session({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': []},
                               self.tool(2, 'ah_tasks_list', []), self.tool(3, 'ah_tasks_list', {}))
        self.assertEqual(replies[0]['error']['code'], -32602)
        self.assertTrue(replies[1]['result']['isError'])
        self.assertFalse(replies[2]['result']['isError'])

    def test_oversized_message_is_drained_with_bounded_reads(self):
        class BoundedStream(io.StringIO):
            def readline(self, size=-1):
                self.assert_size(size)
                return super().readline(size)
            def assert_size(self, size):
                if not 0 < size <= mcp_server.MAX_INPUT + 1:
                    raise AssertionError('Unbounded transport read')
        output = io.StringIO()
        mcp_server.serve(self.root, BoundedStream('x' * (mcp_server.MAX_INPUT * 2) + '\n' +
                                                '{"jsonrpc":"2.0","id":2,"method":"ping"}\n'), output)
        replies = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(len(replies), 2)
        self.assertEqual(replies[0]['error']['code'], -32600)
        self.assertEqual(replies[1]['result'], {})

    def tool(self, ident, name, arguments):
        return {'jsonrpc': '2.0', 'id': ident, 'method': 'tools/call', 'params': {'name': name, 'arguments': arguments}}

    def test_handshake_and_tool_listing(self):
        replies = self.session({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                                'params': {'protocolVersion': '2025-06-18', 'capabilities': {},
                                           'clientInfo': {'name': 't', 'version': '1'}}},
                               {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
                               {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
                               {'jsonrpc': '2.0', 'id': 3, 'method': 'nope'}, 'garbage\n')
        self.assertEqual(len(replies), 4)
        self.assertEqual(replies[0]['result']['protocolVersion'], '2025-06-18')
        self.assertEqual(replies[0]['result']['serverInfo']['version'], ah.VERSION)
        names = {tool['name'] for tool in replies[1]['result']['tools']}
        self.assertIn('ah_task_review', names)
        self.assertFalse({n for n in names if 'release' in n or 'recover' in n or 'guard' in n or 'apply' in n})
        self.assertEqual(replies[2]['error']['code'], -32601)
        self.assertEqual(replies[3]['error']['code'], -32700)

    def test_full_task_cycle_through_tools(self):
        add = self.session(self.tool(1, 'ah_task_add', {'title': 'Fix bug', 'why': 'Crash', 'success': 'No crash'}))
        task_id = json.loads(add[0]['result']['content'][0]['text'])['id']
        replies = self.session(
            self.tool(1, 'ah_task_claim', {'id': task_id, 'owner': 'claude'}),
            self.tool(2, 'ah_task_review', {'id': task_id, 'owner': 'claude', 'checks': 'tests pass', 'summary': 'ok'}),
            self.tool(3, 'ah_task_done', {'id': task_id, 'owner': 'claude'}),
            self.tool(4, 'ah_task_show', {'id': task_id}),
            self.tool(5, 'ah_task_done', {'id': task_id, 'owner': 'claude'}))
        self.assertEqual([r['result']['isError'] for r in replies], [False, False, False, False, True])
        shown = json.loads(replies[3]['result']['content'][0]['text'])
        self.assertEqual((shown['status'], shown['why'], shown['reviews'][0]['checks']), ('done', 'Crash', 'tests pass'))

    def test_arguments_are_validated_before_any_process(self):
        cases = [('ah_task_claim', {'id': '--all', 'owner': 'x'}), ('ah_task_claim', {'id': 'A'}),
                 ('ah_tasks_list', {'limit': 1000}), ('ah_tasks_list', {'limit': True}),
                 ('ah_task_add', {'title': 'x', 'extra': 1}), ('ah_task_add', {'title': 7}),
                 ('ah_workspace_preflight', {'path': '/p', 'owner': 'o', 'base_ref': 'refs/heads/main', 'targets': []})]
        for name, arguments in cases:
            with self.subTest(name=name, arguments=arguments), self.assertRaises(ValueError):
                mcp_server.validate(name, arguments)
        reply = mcp_server.handle(self.root, self.tool(9, 'ah_unknown', {}))
        self.assertEqual(reply['error']['code'], -32602)
        reply = mcp_server.handle(self.root, self.tool(9, 'ah_task_claim', {'id': '-x', 'owner': 'o'}))
        self.assertTrue(reply['result']['isError'])

    def test_every_tool_maps_to_a_parsable_cli_command(self):
        samples = {'string': 'AH-0', 'integer': 5, 'boolean': True, 'array': ['src']}
        for name, (_, properties, _, build) in mcp_server.TOOLS.items():
            arguments = {key: spec['enum'][0] if 'enum' in spec else samples[spec['type']] for key, spec in properties.items()}
            with self.subTest(name=name):
                mcp_server.validate(name, arguments)
                ah.parser().parse_args(['--project', str(self.root), *build(arguments)])

    def test_tool_timeout_and_output_budget_report_uncertain_outcome(self):
        from unittest.mock import patch
        samples = [('import time;time.sleep(2)', {'TIMEOUT': 0.05}),
                   ('print("x" * 100000)', {'MAX_OUTPUT': 100})]
        for body, limits in samples:
            tools = {'fixture': ('bounded fixture', {}, [], lambda arguments: ['-c', body])}
            # Real Python subprocess; argv's project/CLI prefix is replaced only for this fixture.
            original = mcp_server.subprocess.Popen
            def launch(argv, **kwargs):
                return original([sys.executable, '-c', body], **kwargs)
            with patch.dict(mcp_server.TOOLS, tools), patch.multiple(mcp_server, **limits), \
                 patch.object(mcp_server.subprocess, 'Popen', side_effect=launch):
                result = mcp_server.call(self.root, 'fixture', {})
            self.assertTrue(result['isError'])
            self.assertTrue(json.loads(result['content'][0]['text'])['outcome_unconfirmed'])


if __name__ == '__main__':
    unittest.main()
