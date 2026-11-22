"""Privacy, resource and CLI contracts using disposable session fixtures."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import confab_bridge as bridge

IDS = [f'00000000-0000-0000-0000-{n:012x}' for n in range(1, 8)]


class TestConfabBridge(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.project = self.home / 'app-a'
        self.project.mkdir()
        self.other = self.home / 'app_a'
        self.other.mkdir()
        self.claude = self.home / '.claude/projects' / bridge.re.sub(r'[^A-Za-z0-9-]', '-', str(self.project))
        self.codex = self.home / '.codex/sessions' / datetime.now(timezone.utc).strftime('%Y/%m/%d')
        self.digest = hashlib.sha256(os.fsencode(self.project)).hexdigest()
        self.gemini = self.home / '.gemini/tmp/app-a/chats'
        self.opencode = self.home / '.local/share/opencode/opencode.db'
        env = {'HOME': str(self.home), 'PATH': '/usr/bin:/bin', 'PYTHONDONTWRITEBYTECODE': '1'}
        patch = mock.patch.dict(os.environ, env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def put(self, directory, name, *records):
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / name
        with path.open('wb') as handle:
            for record in records:
                handle.write((json.dumps(record).encode() if isinstance(record, dict) else record) + b'\n')
        return path

    def codex_record(self, i, cwd=None):
        return {'type': 'session_meta', 'payload': {'id': IDS[i],
                'cwd': str(cwd or self.project), 'instructions': 'private-prompt'}}

    def identities(self, provider, **opts):
        return [row['id'] for row in bridge.local_sessions(self.project, provider, **opts)['sessions']]

    def test_claude_bucket_collision_is_checked_against_exact_cwd(self):
        self.put(self.claude, 'ours.jsonl', {'type': 'queue-operation'},
                 {'type': 'user', 'cwd': str(self.project), 'sessionId': IDS[0], 'message': 'private-prompt'})
        self.put(self.claude, 'theirs.jsonl',
                 {'type': 'user', 'cwd': str(self.other), 'sessionId': IDS[1]})
        result = bridge.local_sessions(self.project, 'claude-code')
        self.assertEqual(self.identities('claude-code'), [IDS[0]])
        self.assertEqual(set(result['sessions'][0]), {'id', 'modified_at'})
        self.assertNotIn('private-prompt', json.dumps(result))

    def test_codex_recency_exact_scope_order_and_limit(self):
        stale = self.put(self.codex, 'rollout-stale.jsonl', self.codex_record(0))
        os.utime(stale, (time.time() - 9 * 86400,) * 2)
        older = self.put(self.codex, 'rollout-older.jsonl', self.codex_record(1))
        os.utime(older, (time.time() - 60,) * 2)
        self.put(self.codex, 'rollout-new.jsonl', self.codex_record(2))
        self.put(self.codex, 'rollout-other.jsonl', self.codex_record(3, self.other))
        self.put(self.codex, 'rollout-nested.jsonl', self.codex_record(4, self.project / 'nested'))
        self.assertEqual(self.identities('codex'), [IDS[2], IDS[1]])
        self.assertTrue(bridge.local_sessions(self.project, 'codex', limit=1)['more_matches'])

    def test_gemini_registry_requires_matching_hash_and_deduplicates(self):
        registry = self.home / '.gemini/projects.json'
        registry.parent.mkdir()
        registry.write_text(json.dumps({'projects': {str(self.project): 'app-a'}}))
        matches = {'sessionId': IDS[1], 'projectHash': self.digest, 'summary': 'private-prompt'}
        self.put(self.gemini, 'session-one.jsonl', matches)
        self.put(self.gemini, 'session-foreign.jsonl', {'sessionId': IDS[2], 'projectHash': 'foreign'})
        self.put(self.home / f'.gemini/tmp/{self.digest}/chats', 'session-two.jsonl', matches)
        self.assertEqual(self.identities('gemini'), [IDS[1]])

    def test_bounded_and_damaged_inputs_with_special_files(self):
        self.put(self.codex, 'rollout-invalid.jsonl', b'bad\xffjson')
        self.put(self.codex, 'rollout-array.jsonl', b'[]')
        self.put(self.codex, 'rollout-deep.jsonl', b'[' * 3000 + b']' * 3000)
        self.put(self.codex, 'rollout-long-header.jsonl', b'x' * (bridge.PREFIX_BYTES + 1), self.codex_record(0))
        good = self.put(self.codex, 'rollout-big.jsonl', self.codex_record(1))
        with good.open('ab') as handle:
            handle.truncate(32 * 1024 * 1024)
        fifo = self.codex / 'rollout-fifo.jsonl'
        os.mkfifo(fifo)
        outer = self.put(self.home, 'external.jsonl', self.codex_record(2))
        os.link(outer, self.codex / 'rollout-hard.jsonl')
        (self.codex / 'rollout-link.jsonl').symlink_to(outer)
        world = self.put(self.codex, 'rollout-world.jsonl', self.codex_record(3))
        world.chmod(0o666)
        self.assertEqual(self.identities('codex'), [IDS[1]])
        with mock.patch.object(bridge, 'MAX_ENTRIES', 1):
            self.assertTrue(bridge.local_sessions(self.project, 'codex')['scan_limited'])
        with mock.patch.object(bridge, 'MAX_FILES', 1):
            self.assertTrue(bridge.local_sessions(self.project, 'codex')['scan_limited'])
        with mock.patch.object(bridge, 'SECONDS', 0):
            self.assertTrue(bridge.local_sessions(self.project, 'codex')['scan_limited'])

    def test_symlinked_storage_and_disabled_mode_do_not_read(self):
        self.put(self.codex, 'rollout-one.jsonl', self.codex_record(0))
        alias = self.home / 'alias'
        alias.symlink_to(self.home / '.codex', target_is_directory=True)
        with mock.patch.dict(os.environ, {'CODEX_HOME': str(alias)}):
            self.assertEqual(self.identities('codex'), [])
        with mock.patch.dict(os.environ, {bridge.DISABLE_ENV: '1'}), mock.patch.object(bridge, 'locations') as locations:
            self.assertFalse(bridge.local_sessions(self.project, 'codex')['enabled'])
            locations.assert_not_called()

    def test_partial_append_and_concurrent_searches(self):
        path = self.put(self.codex, 'rollout-tail.jsonl')
        path.write_bytes(json.dumps(self.codex_record(0)).encode())
        self.assertEqual(self.identities('codex'), [])
        with path.open('ab') as handle:
            handle.write(b'\n{"type":')
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(self.identities, ['codex'] * 12)), [[IDS[0]]] * 12)
        self.assertTrue(path.read_bytes().endswith(b'{"type":'))

    def test_real_cli_works_without_confab_and_without_project_state(self):
        fake = self.home / 'confab'
        fake.write_text('#!/bin/sh\nexit 99\n')
        fake.chmod(0o700)
        env = os.environ.copy()
        env['PATH'] = str(self.home)
        completed = subprocess.run([sys.executable, '-B', str(Path(bridge.__file__).with_name('agentharbor.py')),
                                    '--project', str(self.project), 'confab', 'local', '--provider', 'codex'],
                                   env=env, capture_output=True, check=True, timeout=5)
        self.assertEqual(json.loads(completed.stdout)['sessions'], [])
        self.assertFalse((self.project / '.agentharbor').exists())

    def open_opencode(self):
        self.opencode.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.opencode)
        self.addCleanup(db.close)
        return db

    def test_opencode_prefers_v2_and_returns_only_exact_recent_metadata(self):
        db = self.open_opencode()
        now = int(time.time() * 1000) - 1000
        db.execute('CREATE TABLE session (id TEXT, directory TEXT, time_updated INTEGER)')
        db.execute('CREATE TABLE session_v2 (id TEXT, directory TEXT COLLATE NOCASE, time_updated INTEGER, title TEXT)')
        db.execute('INSERT INTO session VALUES (?, ?, ?)', ('ses_legacy123', str(self.project), now))
        cases = (
            ('ses_current123', self.project, now),
            ('ses_previous123', self.project, now - 5000),
            ('ses_outdated123', self.project, now - 8 * 86400 * 1000),
            ('ses_foreign123', self.other, now),
            ('ses_casefold123', self.project.with_name('APP-A'), now),
            ('ses_nested123', self.project / 'nested', now),
            ('ses_future123', self.project, now + 60000),
            ('ses_\x1bprivate', self.project, now),
            ('ses_broken123', self.project, 'bad-date'),
        )
        db.executemany('INSERT INTO session_v2 VALUES (?, ?, ?, ?)',
                       [(identity, str(directory), updated, 'private title') for identity, directory, updated in cases])
        db.commit()
        db.close()
        before = self.opencode.read_bytes()
        result = bridge.local_sessions(self.project, 'opencode', limit=1)
        self.assertEqual(result['storage_status'], 'ok')
        self.assertEqual([s['id'] for s in result['sessions']], ['ses_current123'])
        self.assertTrue(result['more_matches'])
        self.assertNotIn('private title', json.dumps(result))
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(self.identities, ['opencode'] * 8)),
                             [['ses_current123', 'ses_previous123']] * 8)
        self.assertEqual(list(self.opencode.parent.iterdir()), [self.opencode])
        self.assertEqual(self.opencode.read_bytes(), before)

    def test_opencode_refuses_pending_wal_without_touching_sidecars(self):
        db = self.open_opencode()
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('CREATE TABLE session (id TEXT, directory TEXT, time_updated INTEGER)')
        db.execute('INSERT INTO session VALUES (?, ?, ?)',
                   ('ses_valid123', str(self.project), int(time.time() * 1000) - 1000))
        db.commit()
        before = {p.name: p.read_bytes() for p in self.opencode.parent.iterdir()}
        result = bridge.local_sessions(self.project, 'opencode')
        self.assertEqual(result['storage_status'], 'database_busy')
        self.assertEqual(result['sessions'], [])
        self.assertEqual({p.name: p.read_bytes() for p in self.opencode.parent.iterdir()}, before)
        db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        self.assertEqual(self.identities('opencode'), ['ses_valid123'])

    def test_opencode_bounds_storage_and_reports_unsupported_schema(self):
        self.assertEqual(bridge.local_sessions(self.project, 'opencode')['storage_status'], 'storage_missing')
        db = self.open_opencode()
        db.execute('CREATE TABLE other (id TEXT)')
        db.close()
        self.assertEqual(bridge.local_sessions(self.project, 'opencode')['storage_status'], 'unsupported_schema')
        with mock.patch.object(bridge, 'MAX_OPENCODE_DB_BYTES', 1):
            result = bridge.local_sessions(self.project, 'opencode')
            self.assertEqual(result['storage_status'], 'database_too_large')
            self.assertTrue(result['scan_limited'])
        with mock.patch.object(bridge, 'SECONDS', 0):
            self.assertEqual(bridge.local_sessions(self.project, 'opencode')['storage_status'], 'scan_limit')
        link = self.home / 'alias.db'
        link.symlink_to(self.opencode)
        with mock.patch.dict(os.environ, {'OPENCODE_DB': str(link)}):
            self.assertEqual(bridge.local_sessions(self.project, 'opencode')['storage_status'], 'storage_unavailable')
        with mock.patch.dict(os.environ, {bridge.DISABLE_ENV: '1'}), mock.patch.object(bridge, 'opencode_sessions') as scan:
            self.assertFalse(bridge.local_sessions(self.project, 'opencode')['enabled'])
            scan.assert_not_called()

    def test_opencode_stops_expensive_query(self):
        db = self.open_opencode()
        db.execute('CREATE TABLE session (id TEXT, directory TEXT, time_updated INTEGER)')
        db.executemany('INSERT INTO session VALUES (?, ?, ?)',
                       [(f'ses_fixture{n}', str(self.other), int(time.time() * 1000)) for n in range(1000)])
        db.commit()
        with mock.patch.object(bridge, 'SQLITE_STEPS', 1000):
            result = bridge.local_sessions(self.project, 'opencode')
        self.assertEqual(result['storage_status'], 'scan_limit')
        self.assertEqual(result['sessions'], [])


if __name__ == '__main__':
    unittest.main()
