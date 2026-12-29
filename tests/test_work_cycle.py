import contextlib
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah


class WorkCycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'project'
        self.root.mkdir()
        self.assertEqual(self.call('init')[0], 0)

    def call(self, *args):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            status = ah.main(['--project', str(self.root), *args])
        return status, json.loads(stream.getvalue())

    def claimed(self, **intent):
        extra = [x for key, value in intent.items() for x in ('--' + key, value)]
        task = self.call('tasks', 'add', '--title', 'Ship feature', *extra)[1]
        self.assertEqual(self.call('tasks', 'claim', task['id'], '--owner', 'a')[0], 0)
        return task['id']

    def review(self, task_id, owner='a'):
        return self.call('cycle', 'review', task_id, '--owner', owner, '--checks', 'unit 12/12 pass',
                         '--summary', 'Adds feature; low risk')

    def test_intent_is_stored_without_schema_change(self):
        task_id = self.claimed(why='Users lose work', success='Resume restores files')
        status, shown = self.call('cycle', 'show', task_id)
        self.assertEqual(status, 0)
        self.assertEqual((shown['why'], shown['success']), ('Users lose work', 'Resume restores files'))
        with contextlib.closing(sqlite3.connect(self.root / '.agentharbor/state.sqlite3')) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 1)
            self.assertEqual(len(db.execute('PRAGMA table_info(tasks)').fetchall()), 5)

    def test_task_without_intent_stays_compatible(self):
        task_id = self.claimed()
        self.assertEqual(self.call('cycle', 'show', task_id)[1]['why'], '')
        self.assertEqual(self.call('tasks', 'done', task_id, '--owner', 'a')[0], 0)

    def test_review_requires_recorded_owner_and_gates_done_when_configured(self):
        config = self.root / '.agentharbor/config.json'
        config.write_text(json.dumps(json.loads(config.read_text()) | {'cycle': {'require_review': True}}))
        task_id = self.claimed()
        self.assertEqual(self.call('tasks', 'done', task_id, '--owner', 'a')[0], 1)
        self.assertEqual(self.review(task_id, owner='b')[0], 1)
        self.assertEqual(self.review(task_id)[0], 0)
        self.assertEqual(self.call('tasks', 'done', task_id, '--owner', 'a')[0], 0)
        actions = [event['action'] for event in self.call('tasks', 'history')[1]]
        self.assertEqual(actions[:3], ['done', 'review', 'claim'])
        self.assertEqual(self.call('cycle', 'show', task_id)[1]['reviews'][0]['checks'], 'unit 12/12 pass')

    def test_evidence_level_gates_completion_and_preserves_legacy_reviews(self):
        task_id = self.claimed()
        self.assertEqual(self.review(task_id)[0], 0)
        old_review = self.call('tasks', 'show', task_id)[1]['reviews'][0]
        config = self.root / '.agentharbor/config.json'
        config.write_text(json.dumps(json.loads(config.read_text()) |
                                     {'cycle': {'minimum_evidence_level': 'flow-checked'}}))
        self.assertEqual(self.call('tasks', 'done', task_id, '--owner', 'a')[0], 1)
        arguments = ('cycle', 'review', task_id, '--owner', 'a', '--checks', 'Read-back',
                     '--summary', 'Verified project outcome', '--evidence-level')
        self.assertEqual(self.call(*arguments, 'behavior-checked')[0], 1)
        self.assertEqual(self.call(*arguments, 'behavior-checked', '--evidence-environment', 'local')[0], 0)
        self.assertEqual(self.call('tasks', 'done', task_id, '--owner', 'a')[0], 1)
        result = self.call(*arguments, 'effect-confirmed', '--evidence-environment', 'local fixture')[1]
        self.assertEqual(result['reviews'][0]['evidence_environment'], 'local fixture')
        self.assertEqual(result['reviews'][0]['evidence_level'], 'effect-confirmed')
        self.assertEqual(result['reviews'][-1], old_review)
        self.assertEqual(self.call('tasks', 'done', task_id, '--owner', 'a')[0], 0)

    def test_spec_created_once_from_template(self):
        task_id = self.claimed()
        status, result = self.call('cycle', 'spec', task_id, '--owner', 'a')
        self.assertEqual(status, 0)
        text = (self.root / result['created']).read_text()
        self.assertIn('# Spec: Ship feature', text)
        self.assertIn(task_id, text)
        self.assertEqual(self.call('cycle', 'spec', task_id, '--owner', 'a')[0], 1)
        self.assertEqual((self.root / result['created']).read_text(), text)

    def test_spec_rejects_another_owner_before_creating_files(self):
        task_id = self.claimed()
        self.assertEqual(self.call('cycle', 'spec', task_id, '--owner', 'b')[0], 1)
        self.assertFalse((self.root / 'docs/agentharbor/specs' / (task_id + '.md')).exists())

    def test_incident_closes_only_when_filled_and_linked(self):
        status, opened = self.call('cycle', 'incident-open', '--title', 'Disk full during build', '--owner', 'a')
        self.assertEqual(status, 0)
        path = opened['created']
        self.assertEqual(self.call('cycle', 'incident-close', '--path', path, '--owner', 'a')[0], 1)
        incident = self.root / path
        text = incident.read_text()
        for section in ('Impact', 'Timeline', 'Root cause', 'Detection', 'Fix', 'Prevention'):
            text = text.replace('## %s\n\nnot recorded.' % section, '## %s\n\nFilled %s.' % (section, section))
        incident.write_text(text)
        self.assertEqual(self.call('cycle', 'incident-close', '--path', path, '--owner', 'a')[0], 1)
        self.assertEqual(self.call('cycle', 'incident-close', '--path', path, '--owner', 'a',
                                   '--follow-up', 'AH-MISSING')[0], 1)
        follow = self.call('tasks', 'add', '--title', 'Add disk alert')[1]['id']
        status, closed = self.call('cycle', 'incident-close', '--path', path, '--owner', 'a', '--follow-up', follow)
        self.assertEqual((status, closed['follow_up']), (0, follow))
        self.assertIn('Status: closed', incident.read_text())
        self.assertEqual(self.call('cycle', 'incidents')[1][0]['status'], 'closed')
        self.assertEqual(self.call('cycle', 'incident-close', '--path', path, '--owner', 'a', '--follow-up', follow)[0], 1)

    def test_incident_can_close_through_decision_entry(self):
        path = self.call('cycle', 'incident-open', '--title', 'Lost lock', '--owner', 'a')[1]['created']
        incident = self.root / path
        incident.write_text(incident.read_text().replace('not recorded.', 'Known.'))
        decisions = self.root / 'docs/agentharbor/decisions.md'
        decisions.write_text(decisions.read_text() + '\n- Accept risk; see %s\n' % Path(path).name)
        self.assertEqual(self.call('cycle', 'incident-close', '--path', path, '--owner', 'a')[1]['follow_up'],
                         'decisions.md')

    def test_handoff_write_and_latest_are_private(self):
        status, written = self.call('handoff', 'write', '--owner', 'a', '--summary', 'Half done', '--next', 'Run tests')
        self.assertEqual(status, 0)
        packet = self.root / written['written']
        self.assertEqual(packet.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.call('handoff', 'latest')[1]['next'], 'Run tests')

    def test_git_facts_refuse_to_look_clean_when_git_is_unavailable(self):
        import work_cycle
        with patch.object(work_cycle.host_inventory, 'command', side_effect=OSError('git unavailable')):
            facts = work_cycle.git_facts(self.root)
        self.assertEqual(facts['status'], 'unknown')
        self.assertFalse(facts['complete'])
        self.assertEqual(facts['changed'], [])
        self.assertNotEqual(facts['status'], 'ok')

    def test_review_search_is_literal_time_filtered_and_project_local(self):
        target = self.claimed()
        self.assertEqual(self.call('tasks', 'search', 'unit', '--reviews')[1]['tasks'], [])
        for _ in range(2):
            self.assertEqual(self.review(target)[0], 0)
        result = self.call('tasks', 'search', 'UNIT 12/12', '--reviews', '--days', '7')[1]
        self.assertEqual([task['id'] for task in result['tasks']], [target])
        self.assertIn('matched_at', result['tasks'][0])
        self.assertNotIn('checks', result['tasks'][0])
        self.assertNotIn('summary', result['tasks'][0])
        self.assertEqual(self.call('tasks', 'search', '%', '--reviews')[1]['tasks'], [])
        other = self.root.with_name('other')
        other.mkdir()
        self.root, original = other, self.root
        try:
            self.assertEqual(self.call('init')[0], 0)
            self.assertEqual(self.call('tasks', 'search', 'UNIT 12/12', '--reviews')[1]['tasks'], [])
        finally:
            self.root = original
        with contextlib.closing(ah.database(self.root)) as db, db:
            db.execute('UPDATE task_reviews SET created=?', (int(time.time()) - 8 * 86400,))
            db.execute('UPDATE tasks SET created=?', (int(time.time()) - 8 * 86400,))
        self.assertEqual(self.call('tasks', 'search', 'unit', '--reviews', '--days', '7')[1]['tasks'], [])
        self.assertEqual(self.call('tasks', 'search', 'ship feature', '--days', '7')[1]['tasks'], [])

    def test_compact_handoff_can_require_recency_and_matching_git_head(self):
        import work_cycle
        target = self.claimed()
        head = 'a' * 40
        now = datetime.now(timezone.utc)
        for owner, created, commit in (('stale', now - timedelta(days=8), head),
                                       ('current', now, head), ('drifted', now, 'b' * 40)):
            work_cycle.write_handoff(self.root, {'kind': 'manual', 'owner': owner, 'task': target,
                'summary': owner, 'created': created.isoformat(timespec='seconds'), 'git': {'head': commit}})
        status, note = self.call('handoff', 'latest', '--task', target, '--days', '7', '--head', head)
        self.assertEqual((status, note['summary'], note['recorded_head']), (0, 'current', head))
        self.assertEqual(self.call('handoff', 'latest', '--task', target, '--days', '7', '--head', 'c' * 40)[1],
                         {'handoff': None})
        self.assertEqual(self.call('handoff', 'latest', '--task', target, '--head', 'invalid')[0], 1)
        self.assertEqual(self.call('handoff', 'latest', '--days', '7')[0], 1)

    def test_reuse_existing_task_and_select_only_its_compact_handoff(self):
        old = self.call('tasks', 'add', '--title', 'Fehler Straße 100%')[1]['id']
        self.call('tasks', 'claim', old, '--owner', 'claude')
        self.call('tasks', 'done', old, '--owner', 'claude')
        self.call('tasks', 'add', '--title', 'Unrelated follow-up')
        matches = self.call('tasks', 'search', 'STRASSE 100%')[1]['tasks']
        self.assertEqual(matches, [{'id': old, 'title': 'Fehler Straße 100%', 'status': 'done'}])
        with contextlib.closing(sqlite3.connect(self.root / '.agentharbor/state.sqlite3')) as db:
            db.executemany("INSERT INTO tasks VALUES (?, ?, 'open', NULL, 0)",
                           [(f'AH-FIXTURE-{n}', 'Another item') for n in range(198)])
            db.commit()
        self.assertEqual(self.call('tasks', 'search', '100%')[1]['tasks'][0]['id'], old)
        self.call('tasks', 'add', '--title', 'Outside recent window')
        self.assertEqual(self.call('tasks', 'search', '100%')[1]['tasks'], [])

        self.call('handoff', 'write', '--task', old, '--owner', 'claude',
                  '--summary', 'x' * 900, '--next', 'Verify fix')
        self.call('handoff', 'write', '--task', 'AH-UNRELATED', '--owner', 'other',
                  '--summary', 'Unrelated investigation', '--next', 'Later')
        selected = self.call('handoff', 'latest', '--task', old)[1]
        self.assertEqual((selected['task'], selected['summary'], selected['next']),
                         (old, 'x' * 600, 'Verify fix'))
        self.assertNotIn('git', selected)
        self.assertNotIn('Unrelated', json.dumps(selected))
        self.assertEqual(self.call('handoff', 'latest', '--task', 'AH-NONE')[1], {'handoff': None})
        self.assertEqual(self.call('handoff', 'latest')[1]['next'], 'Later')

    def test_distinct_owners_with_same_slug_preserve_both_handoffs(self):
        paths = []
        for owner in ('A B', 'A-B'):
            paths.append(self.call('handoff', 'write', '--owner', owner, '--summary', owner, '--next', 'Continue')[1]['written'])
        self.assertNotEqual(paths[0], paths[1])
        self.assertEqual([json.loads((self.root / path).read_bytes())['owner'] for path in paths], ['A B', 'A-B'])

    def test_dependencies_block_claim_until_done(self):
        first = self.call('tasks', 'add', '--title', 'Schema')[1]['id']
        second = self.call('tasks', 'add', '--title', 'API', '--depends', first)[1]['id']
        self.assertEqual(self.call('tasks', 'add', '--title', 'x', '--depends', 'AH-NOPE')[0], 1)
        self.assertEqual(len(self.call('tasks', 'list')[1]), 2)
        status, blocked = self.call('tasks', 'claim', second, '--owner', 'a')
        self.assertEqual(status, 1)
        self.assertIn(first, blocked['error'])
        shown = self.call('cycle', 'show', second)[1]
        self.assertEqual((shown['depends_on'], shown['blocked']), ([{'id': first, 'status': 'open'}], True))
        self.call('tasks', 'claim', first, '--owner', 'a')
        self.call('tasks', 'done', first, '--owner', 'a')
        self.assertEqual(self.call('tasks', 'claim', second, '--owner', 'b')[0], 0)
        self.assertFalse(self.call('cycle', 'show', second)[1]['blocked'])

    def test_release_returns_claim_to_queue_for_owner_only(self):
        task_id = self.claimed()
        self.assertEqual(self.call('tasks', 'release', task_id, '--owner', 'b', '--reason', 'r')[0], 1)
        self.assertEqual(self.call('tasks', 'release', task_id, '--owner', 'a', '--reason', ' ')[0], 1)
        status, task = self.call('tasks', 'release', task_id, '--owner', 'a', '--reason', 'Out of context budget')
        self.assertEqual((status, task['status'], task['owner']), (0, 'open', None))
        self.assertEqual(self.call('tasks', 'history')[1][0]['action'], 'release')
        self.assertEqual(self.call('tasks', 'claim', task_id, '--owner', 'b')[0], 0)
        self.assertEqual(self.call('tasks', 'release', task_id, '--owner', 'b', '--reason', 'r')[0], 0)

    def test_bounded_text_is_enforced(self):
        task_id = self.claimed()
        self.assertEqual(self.call('cycle', 'review', task_id, '--owner', 'a', '--checks', 'x' * 2001,
                                   '--summary', 's')[0], 1)
        self.assertEqual(self.call('tasks', 'add', '--title', 't', '--why', 'w' * 2001)[0], 1)
        self.assertEqual(len(self.call('tasks', 'list', '--all')[1]), 1)

    def test_invalid_configuration_does_not_bypass_done_review(self):
        task_id = self.claimed()
        (self.root / '.agentharbor/config.json').write_text('{broken')
        self.assertEqual(self.call('tasks', 'done', task_id, '--owner', 'a')[0], 1)
        self.assertEqual(self.call('cycle', 'show', task_id)[1]['status'], 'doing')

    def test_incident_owner_is_required_for_closure(self):
        path = self.call('cycle', 'incident-open', '--title', 'Owner check', '--owner', 'a')[1]['created']
        incident = self.root / path
        incident.write_text(incident.read_text().replace('not recorded.', 'Known.'))
        follow = self.call('tasks', 'add', '--title', 'Follow up')[1]['id']
        before = incident.read_bytes()
        self.assertEqual(self.call('cycle', 'incident-close', '--path', path, '--owner', 'b', '--follow-up', follow)[0], 1)
        self.assertEqual(incident.read_bytes(), before)

    def test_handoff_unknown_file_and_symlink_are_preserved(self):
        import work_cycle
        packet = {'kind': 'manual', 'owner': 'a', 'summary': 'Known'}
        relative = work_cycle.write_handoff(self.root, packet)
        target = self.root / relative
        target.write_text('{}')
        with self.assertRaises(ValueError): work_cycle.write_handoff(self.root, packet)
        self.assertEqual(target.read_text(), '{}')
        outside = self.root / 'unique';outside.write_text('Keep')
        target.unlink();target.symlink_to(outside)
        with self.assertRaises(ValueError): work_cycle.write_handoff(self.root, packet)
        self.assertEqual(outside.read_text(), 'Keep')

    def test_handoff_failed_replace_and_oversize_preserve_previous(self):
        import work_cycle
        from unittest.mock import patch
        packet = {'kind': 'manual', 'owner': 'a', 'summary': 'Known'}
        target = self.root / work_cycle.write_handoff(self.root, packet)
        before = target.read_bytes()
        with patch.object(work_cycle.os, 'replace', side_effect=OSError('injected')):
            with self.assertRaises(OSError): work_cycle.write_handoff(self.root, packet | {'summary': 'New'})
        with self.assertRaises(ValueError): work_cycle.write_handoff(self.root, packet | {'summary': 'x' * 20001})
        self.assertEqual(target.read_bytes(), before)
        self.assertEqual(list(target.parent.glob('.handoff-*')), [])

    def test_symlinked_template_and_oversized_latest_are_refused(self):
        task_id = self.claimed()
        template = self.root / 'docs/agentharbor/spec-template.md'
        template.unlink();template.symlink_to(self.root / '.agentharbor/config.json')
        self.assertEqual(self.call('cycle', 'spec', task_id, '--owner', 'a')[0], 1)
        written = self.call('handoff', 'write', '--owner', 'a', '--summary', 'Known', '--next', 'Continue')[1]
        (self.root / written['written']).write_text('x' * 20001)
        self.assertEqual(self.call('handoff', 'latest')[0], 1)


if __name__ == '__main__':
    unittest.main()
