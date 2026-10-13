import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import host_watch as watch
import resource_guard as guard

CALM = {'memory_available_mib': 4000, 'memory_total_mib': 8000, 'swap_used_percent': 0.0, 'load_per_cpu': 0.2,
        'disk_free_mib': 50000, 'psi_memory_some_avg60': 0.0, 'psi_cpu_some_avg60': 5.0}


class HostWatchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name) / 'guard'
        guard.initialize(self.state)

    def sample(self, now, **changes):
        with patch('host_watch.largest_processes', return_value=[{'pid': 1, 'name': 'x', 'user': 'u', 'rss_mib': 1}]):
            return watch.sample_once(self.state, now=now, metrics=CALM | changes)

    def test_hold_needs_consecutive_pressure_and_clears_after_calm(self):
        self.assertFalse(self.sample(1000, memory_available_mib=100)['hold'])
        state = self.sample(1300, memory_available_mib=100, psi_memory_some_avg60=50.0)
        self.assertEqual((state['hold'], state['transition'], state['reasons']), (True, 'hold', ['memory-low', 'memory-pressure']))
        self.assertEqual(watch.hold_reason(self.state, now=1400), 'host-pressure-hold')
        self.assertTrue(self.sample(1600)['hold'])
        cleared = self.sample(1900)
        self.assertEqual((cleared['hold'], cleared['transition']), (False, 'clear'))
        self.assertIsNone(watch.hold_reason(self.state, now=1950))
        self.assertEqual(len((self.state / 'watch-log.jsonl').read_text().splitlines()), 4)
        self.assertEqual((self.state / 'watch-state.json').stat().st_mode & 0o777, 0o600)

    def test_every_threshold_and_missing_psi(self):
        cases = {'swap_used_percent': (95.0, 'swap-high'), 'load_per_cpu': (3.0, 'load-high'),
                 'disk_free_mib': (10, 'disk-low'), 'psi_cpu_some_avg60': (95.0, 'cpu-pressure')}
        for key, (value, reason) in cases.items():
            with self.subTest(key=key):
                self.assertEqual(watch.breaches(watch.DEFAULT_WATCH, CALM | {key: value}), [reason])
        self.assertEqual(watch.breaches(watch.DEFAULT_WATCH, CALM | {'psi_cpu_some_avg60': None}), [])

    def test_stale_or_broken_state_never_blocks(self):
        self.sample(1000, memory_available_mib=1); self.sample(1300, memory_available_mib=1)
        self.assertEqual(watch.hold_reason(self.state, now=1300 + 15 * 60), 'host-pressure-hold')
        self.assertIsNone(watch.hold_reason(self.state, now=1300 + 15 * 60 + 1))
        (self.state / 'watch-state.json').write_text('{broken')
        self.assertIsNone(watch.hold_reason(self.state))

    def test_guard_admission_defers_new_jobs_during_hold(self):
        db, policy = guard.connect(self.state)
        try:
            with db:
                db.execute("INSERT INTO jobs(id,unit,state,cpu_percent,memory_mib,pid,identity,created,reason) "
                           "VALUES ('j','u','queued',10,64,?,?,0,'')", (os.getpid(), guard.process_identity(os.getpid())))
            metrics = {'effective_cpus': 4.0, 'memory_total_mib': 8000, 'memory_available_mib': 6000, 'load_1m': 0.1}
            request = {'cpu_percent': 10, 'memory_mib': 64}
            self.assertEqual(guard.admit(db, policy, 'j', metrics, request, 'host-pressure-hold'), 'host-pressure-hold')
            self.assertEqual(db.execute("SELECT state,reason FROM jobs").fetchone()[:], ('queued', 'host-pressure-hold'))
            self.assertIsNone(guard.admit(db, policy, 'j', metrics, request))
        finally:
            db.close()

    def test_policy_validation_and_notification_on_transition(self):
        (self.state / 'watch.json').write_text(json.dumps({'max_load_per_cpu': -1}))
        with self.assertRaises(ValueError):
            watch.policy(self.state)
        (self.state / 'watch.json').write_text(json.dumps({'trigger_samples': 1, 'notify_project': '/p', 'unknown': 1}))
        with patch('notify.send', return_value={'sent': True}) as sent:
            state = self.sample(1000, disk_free_mib=1)
        self.assertTrue(state['notified'])
        self.assertEqual(sent.call_args[0][1], 'pressure')
        self.assertIn('disk-low', sent.call_args[0][2])

    def test_schedule_units_are_reviewed_files_only(self):
        preview = watch.schedule(self.state, 10)
        self.assertFalse(preview['activated'])
        with self.assertRaises(ValueError):
            watch.schedule(self.state, 10, review='0' * 64)
        with self.assertRaises(ValueError):
            watch.schedule(self.state, 1)
        written = watch.schedule(self.state, 10, review=preview['review'])
        names = sorted(p.name for p in Path(written['directory']).iterdir())
        self.assertEqual(len(names), 2)
        timer = next(n for n in names if n.endswith('.timer'))
        self.assertIn('OnUnitActiveSec=10min', (Path(written['directory']) / timer).read_text())


if __name__ == '__main__':
    unittest.main()
