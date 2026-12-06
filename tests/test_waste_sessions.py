"""Only disposable synthetic transcripts; no operator session access."""
import json
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import waste_sessions as ws

NOW = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
STAMP = '2026-12-05T10:00:00Z'
CANARY = 'CANARY_NOT_A_VALUE_7f3a'


def claude(inp=100, out=10, cached=0, write=0, **extra):
    row = dict(type='assistant', sessionId='abcdef01-1234', timestamp=STAMP,
               message=dict(model='claude-sonnet-4-5', content=CANARY,
                            usage=dict(input_tokens=inp, output_tokens=out,
                                       cache_read_input_tokens=cached,
                                       cache_creation_input_tokens=write)))
    row.update(extra)
    return row


def token(inp, out=0, cached=0, last=None, stamp=STAMP):
    info = dict(total_token_usage=dict(input_tokens=inp, output_tokens=out,
                                      cached_input_tokens=cached))
    if last is not None:
        info['last_token_usage'] = dict(input_tokens=last)
    return dict(type='event_msg', timestamp=stamp, payload=dict(type='token_count', info=info))


class WasteSessionsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cl = self.root / 'claude'
        self.cx = self.root / 'codex'
        self.cl.mkdir()
        self.cx.mkdir()

    def write(self, root, name, rows):
        path = root / name
        path.write_text('\n'.join(json.dumps(r) for r in rows) + '\n', encoding='utf-8')
        return path

    def report(self, **kw):
        return ws.sessions(self.cl, self.cx, now=NOW, **kw)

    def codex(self, rows, identity='12345678-aaaa', name='rollout.jsonl'):
        return self.write(self.cx, name, [
            dict(type='session_meta', payload=dict(id=identity, cwd='/private/' + CANARY)),
            dict(type='turn_context', payload=dict(model='gpt-5-codex')),
            *rows])

    def test_ranking_cache_accounting_and_allowlist_privacy(self):
        self.write(self.cl, 'private-project.jsonl', [claude(cached=900, write=50)])
        self.codex([token(1000, 100, 900)])
        rows = self.report(top=1)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['tool'], 'codex')
        self.assertEqual(rows[0]['total_uncached_output_tokens'], 200)
        all_rows = self.report()
        self.assertEqual(all_rows[1]['peak_context'], 1050)
        self.assertEqual(all_rows[1]['total_uncached_output_tokens'], 160)
        self.assertEqual(set(rows[0]), {'id', 'tool', 'model', 'calls', 'peak_context',
                         'compactions', 'total_uncached_output_tokens', 'first_timestamp', 'last_timestamp'})
        output = json.dumps(all_rows)
        for private in (CANARY, '/private/', str(self.root), 'private-project', 'content', 'cwd'):
            self.assertNotIn(private, output)

    def test_codex_dedup_reset_context_and_reasoning_not_added(self):
        self.codex([token(1000, 10, 500, last=1000), token(1000, 10, 500, last=1000),
                    token(1200, 30, 600, last=200), token(100, 5, 50, last=100)])
        row = self.report()[0]
        self.assertEqual(row['calls'], 3)
        self.assertEqual(row['total_uncached_output_tokens'], 510 + 120 + 55)
        self.assertEqual(row['peak_context'], 1000)
        self.assertEqual(row['compactions'], 1)  # exactly 50% does not qualify

    def test_explicit_and_fallback_compactions(self):
        self.write(self.cl, 'one.jsonl', [claude(1000),
            dict(sessionId='abcdef01-1234', timestamp=STAMP, subtype='compact_boundary'),
            claude(100), claude(1000), claude(400),
            claude(50, isCompactSummary=True), claude(20)])
        row = self.report()[0]
        self.assertEqual(row['compactions'], 3)
        self.assertEqual(row['calls'], 5)

    def test_codex_explicit_compactions(self):
        self.codex([token(1000, last=1000),
                    dict(type='compacted', timestamp=STAMP, payload={'text': CANARY}),
                    token(1100, last=100), token(1200, last=20)])
        self.assertEqual(self.report()[0]['compactions'], 2)

    def test_window_uses_event_time_and_differences_old_snapshot(self):
        self.codex([token(1000, 100, stamp='2026-11-01T10:00:00Z'),
                    token(1100, 120, stamp='2026-12-05T11:00:00+01:00'),
                    token(2000, 200, stamp='2026-12-06T10:00:00Z')])
        self.write(self.cl, 'one.jsonl', [claude(timestamp='2026-11-28T12:00:00Z'),
            claude(timestamp='2026-11-28T11:59:59Z'), claude(timestamp=None),
            claude(timestamp='2026-12-05T12:00:00Z'), claude(timestamp='bad')])
        rows = {r['tool']: r for r in self.report()}
        self.assertEqual(rows['codex']['total_uncached_output_tokens'], 120)
        self.assertEqual(rows['codex']['first_timestamp'], STAMP)
        self.assertEqual(rows['claude']['calls'], 2)
        self.assertEqual(rows['claude']['first_timestamp'], '2026-11-28T12:00:00Z')
        self.assertEqual(rows['claude']['last_timestamp'], '2026-12-05T12:00:00Z')

    def test_sidechains_and_duplicate_assistant_messages(self):
        msg = claude()
        msg['message']['id'] = 'message-one'
        self.write(self.cl, 'one.jsonl', [msg, msg, claude(100000, isSidechain=True)])
        self.assertEqual(self.report()[0]['calls'], 1)

    def test_bad_lines_shapes_and_usage_are_tolerated(self):
        path = self.write(self.cl, 'one.jsonl', [None, [], 5, {},
            claude(message=[]), claude(message={'usage': []}),
            claude(inp='private', out=-2, cached=True, write=1.5),
            claude(sessionId={'text': CANARY})])
        with path.open('ab') as handle:
            handle.write(b'not json\n\xff\n{"timestamp":\n')
        self.codex([dict(payload={'type': 'token_count', 'info': []}), token(100)])
        rows = self.report()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[-1]['total_uncached_output_tokens'], 0)

    def test_sanitize_id_and_model(self):
        row = claude(sessionId='/private/' + CANARY)
        row['message']['model'] = '/private/' + CANARY
        self.write(self.cl, 'one.jsonl', [row])
        result = self.report()[0]
        self.assertRegex(result['id'], r'^[a-f0-9]{8}$')
        self.assertEqual(result['model'], 'unknown')
        self.assertNotIn(CANARY, json.dumps(result))

    def test_file_size_count_and_symlink_bounds(self):
        self.write(self.cl, 'a.jsonl', [claude()])
        self.write(self.cl, 'b.jsonl', [claude(sessionId='bbbbbbbb')])
        with patch.object(ws, 'MAX_SESSION_FILES', 1):
            self.assertEqual(len(self.report(top=1)), 1)
        with patch.object(ws, 'MAX_SESSION_BYTES', 8):
            self.assertEqual(self.report(), [])
        (self.cx / 'link.jsonl').symlink_to(self.cl / 'a.jsonl')
        (self.cx / 'nested').symlink_to(self.cl, target_is_directory=True)
        self.assertEqual(ws.sessions(self.cx, self.root / 'absent', now=NOW), [])
        self.assertEqual(ws.sessions(self.cx / 'nested', self.root / 'absent', now=NOW), [])

    def test_missing_roots_and_validation(self):
        self.assertEqual(ws.sessions(self.root / 'absent', self.root / 'missing', now=NOW), [])
        for kw in ({'days': 0}, {'days': float('nan')}, {'top': 0}, {'top': True}):
            with self.assertRaises(ValueError):
                self.report(**kw)

    def test_duplicate_rollout_files_do_not_double_count(self):
        self.codex([token(100, 10), token(200, 20)])
        self.codex([token(100, 10), token(200, 20)], name='second.jsonl')
        self.assertEqual(self.report()[0]['calls'], 2)
        self.assertEqual(self.report()[0]['total_uncached_output_tokens'], 220)

    def test_fractional_timestamps_compare_as_instants(self):
        self.write(self.cl, 'one.jsonl', [claude(timestamp='2026-12-05T10:00:00.5Z'),
                                        claude(timestamp=STAMP)])
        row = self.report()[0]
        self.assertEqual(row['first_timestamp'], STAMP)
        self.assertEqual(row['last_timestamp'], '2026-12-05T10:00:00.500000Z')

    def test_invalid_times_do_not_change_accounting_or_compaction_state(self):
        self.codex([token(100, 10, last=100),
                    token(1000, 100, last=1000, stamp='invalid'),
                    token(200, 20, last=100)])
        self.write(self.cl, 'one.jsonl', [claude(100),
            claude(1000, timestamp=None), claude(100)])
        rows = {r['tool']: r for r in self.report()}
        self.assertEqual(rows['codex']['total_uncached_output_tokens'], 220)
        for row in rows.values():
            self.assertEqual(row['calls'], 2)
            self.assertEqual(row['compactions'], 0)

    def test_codex_session_metadata_resets_model(self):
        self.codex([token(100),
                    dict(type='session_meta', payload=dict(id='bbbbbbbb')),
                    token(200)])
        rows = {r['id']: r for r in self.report()}
        self.assertEqual(rows['12345678']['model'], 'gpt-5-codex')
        self.assertEqual(rows['bbbbbbbb']['model'], 'unknown')

    def test_deterministic_tie_order(self):
        self.write(self.cl, 'two.jsonl', [claude(sessionId='bbbbbbbb'), claude(sessionId='aaaaaaaa')])
        self.assertEqual([r['id'] for r in self.report()], ['aaaaaaaa', 'bbbbbbbb'])


if __name__ == '__main__':
    unittest.main()
