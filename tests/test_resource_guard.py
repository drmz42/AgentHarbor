import concurrent.futures
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah
import resource_guard as guard


BOOT_ID = '01234567-89ab-4cde-8fab-0123456789ab'


def fixture_process(base, pid):
    proc = base / 'proc'
    (proc / str(pid)).mkdir(parents=True)
    (proc / 'sys/kernel/random').mkdir(parents=True)
    (proc / 'sys/kernel/random/boot_id').write_text(BOOT_ID + '\n')
    # Fields 3..22: state, eighteen numeric fields, then starttime.
    (proc / str(pid) / 'stat').write_text(
        f'{pid} (worker (nested) ) name) S ' + '0 ' * 18 + '12345 0 0\n')
    (proc / 'self').mkdir()
    (proc / 'self/stat').write_text(
        f'{os.getpid()} (fixture) S ' + '0 ' * 18 + '12345 0 0\n')
    return proc


class ProcessIdentityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.pid = 4321
        self.proc = fixture_process(Path(temp.name), self.pid)
        self.stat = self.proc / str(self.pid) / 'stat'
        self.boot = self.proc / 'sys/kernel/random/boot_id'

    def test_valid_identity_handles_spaces_and_parentheses_in_comm(self):
        self.assertEqual(guard.process_identity(self.pid, self.proc), BOOT_ID + ':12345')

    def test_malformed_stat_is_unknown(self):
        valid = self.stat.read_text()
        for text in ('', '4321 missing parentheses', valid.replace('4321 (', '4322 ('),
                     valid.replace(') S ', ') invalid '), valid.replace('12345', '-1'),
                     valid.replace('12345', '1.5'), valid.replace('12345', 'bad'),
                     valid.replace('0 ', 'bad ', 1), '4321 (worker) S 0 0'):
            with self.subTest(stat=text):
                self.stat.write_text(text)
                with self.assertRaises(ValueError):
                    guard.process_identity(self.pid, self.proc)

    def test_missing_or_invalid_boot_is_unknown_even_when_pid_is_absent(self):
        self.boot.unlink()
        for absent in (False, True):
            with self.subTest(absent=absent):
                if absent:
                    self.stat.unlink()
                with self.assertRaises(ValueError):
                    guard.process_identity(self.pid, self.proc)
        for boot in ('', 'unknown', 'x' * 36):
            self.boot.write_text(boot)
            with self.assertRaises(ValueError):
                guard.process_identity(self.pid, self.proc)

    def test_missing_stat_with_existing_pid_is_unknown(self):
        self.stat.unlink()
        with self.assertRaises(ValueError):
            guard.process_identity(self.pid, self.proc)

    def test_absent_pid_with_readable_procfs_proves_absence(self):
        self.stat.unlink()
        self.stat.parent.rmdir()
        with self.assertRaises(FileNotFoundError):
            guard.process_identity(self.pid, self.proc)

    def test_absent_pid_with_unreadable_procfs_is_unknown(self):
        self.stat.unlink()
        self.stat.parent.rmdir()
        (self.proc / 'self/stat').unlink()
        with self.assertRaises(ValueError):
            guard.process_identity(self.pid, self.proc)

    def test_absence_probe_permission_errors_are_unknown(self):
        self.stat.unlink()
        read_text, stat = Path.read_text, Path.stat
        def hidden_self(path, *args, **kwargs):
            if path == self.proc / 'self/stat':
                raise PermissionError('fixture self stat hidden')
            return read_text(path, *args, **kwargs)
        def hidden_pid(path, *args, **kwargs):
            if path == self.stat.parent:
                raise PermissionError('fixture PID directory hidden')
            return stat(path, *args, **kwargs)
        for method, probe in (('read_text', hidden_self), ('stat', hidden_pid)):
            with self.subTest(probe=method), patch.object(Path, method, probe):
                with self.assertRaises((OSError, ValueError)) as caught:
                    guard.process_identity(self.pid, self.proc)
                self.assertNotIsInstance(caught.exception, FileNotFoundError)

    def test_invalid_pids_are_rejected(self):
        for pid in (0, -1, True, '4321', '../self'):
            with self.subTest(pid=pid), self.assertRaises(ValueError):
                guard.process_identity(pid, self.proc)


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.proc = fixture_process(self.base, os.getpid())
        process_identity = guard.process_identity
        identity_patch = patch.object(guard, 'process_identity',
                                      side_effect=lambda pid: process_identity(pid, self.proc))
        identity_patch.start()
        self.addCleanup(identity_patch.stop)
        self.state = self.base / 'guard'
        guard.initialize(self.state)
        self.policy = dict(guard.DEFAULT_POLICY)
        self.metrics = {'effective_cpus': 2, 'memory_total_mib': 4096,
                        'memory_available_mib': 2048, 'load_1m': 0.1}
        self.request = {'cpu_percent': 50, 'memory_mib': 256, 'pids': 128, 'runtime_seconds': 30}

    def ticket(self, db, job_id='a', state='queued'):
        with db:
            db.execute('INSERT INTO jobs(id,unit,state,cpu_percent,memory_mib,pid,identity,created,reason) VALUES (?,?,?,?,?,?,?,?,?)',
                       (job_id, 'agentharbor-' + 'a'*32 + '.service', state, 50, 256, os.getpid(),
                        guard.process_identity(os.getpid()), 0, ''))

    def args(self, *options):
        return ah.parser().parse_args(['--project', str(self.base), 'guard', '--state-dir', str(self.state),
                                      'run', *options, '--', sys.executable, '-c', 'print("fixture")'])

    def fixture_cgroup(self):
        proc = self.base / 'proc'; mount = self.base / 'cgroup'
        (proc / 'self').mkdir(parents=True, exist_ok=True)
        (proc / 'self/cgroup').write_text('0::/tenant/job\n')
        (proc / 'meminfo').write_text('MemTotal: 4194304 kB\nMemAvailable: 3145728 kB\n')
        leaf = mount / 'tenant/job'; leaf.mkdir(parents=True)
        for path in (leaf, leaf.parent):
            (path / 'cpu.max').write_text('50000 100000\n')
            (path / 'memory.max').write_text(str(512 * 1048576))
            (path / 'memory.current').write_text(str(400 * 1048576))
        (leaf / 'memory.swap.max').write_text('0')
        (leaf / 'pids.max').write_text('128')
        return proc, mount, leaf

    def test_policy_validation_rejects_nonfinite_and_invalid(self):
        for change in ({'max_jobs': 0}, {'reserve_memory_mib': -1}, {'cpu_budget_percent': 101},
                       {'max_load_per_cpu': float('nan')}, {'max_jobs': True}):
            with self.assertRaises(ValueError):
                guard.validate_policy(self.policy | change)

    def test_reserve_and_aggregate_memory_budget(self):
        self.assertIsNone(guard.decision(self.policy, self.metrics, [], self.request))
        self.assertEqual(guard.decision(self.policy, self.metrics | {'memory_available_mib': 700}, [], self.request), 'memory-headroom')
        self.assertEqual(guard.decision(self.policy, self.metrics | {'memory_total_mib': 900}, [self.request], self.request), 'memory-budget')

    def test_cpu_budget_parallel_limit_and_pressure(self):
        self.assertEqual(guard.decision(self.policy, self.metrics, [self.request]*2, self.request), 'parallel-limit')
        self.assertEqual(guard.decision(self.policy, self.metrics | {'load_1m': 5}, [], self.request), 'load-pressure')
        self.assertEqual(guard.decision(self.policy, self.metrics | {'effective_cpus': 0.5}, [], self.request), 'cpu-budget')
        self.assertEqual(guard.decision(self.policy, {}, [], self.request), 'metrics-unavailable')

    def test_ancestor_cgroup_limits_reduce_host_capacity(self):
        proc, mount, _ = self.fixture_cgroup()
        with patch.object(guard.os, 'sched_getaffinity', return_value={0, 1, 2, 3}), \
             patch.object(guard.os, 'getloadavg', return_value=(0, 0, 0)):
            result = guard.sample(proc, mount)
        self.assertEqual(result['effective_cpus'], 0.5)
        self.assertEqual(result['memory_total_mib'], 512)
        self.assertEqual(result['memory_available_mib'], 112)

    def test_level_without_enabled_controller_imposes_no_limit(self):
        # systemd user service: app.slice exposes no cpu interface; ancestor limits still apply.
        proc, mount, leaf = self.fixture_cgroup()
        (proc / 'self/cgroup').write_text('0::/tenant/app.slice/unit.service\n')
        unit = mount / 'tenant/app.slice/unit.service'; unit.mkdir(parents=True)
        for path in (unit, unit.parent):
            (path / 'cgroup.controllers').write_text('memory pids\n')
            (path / 'memory.max').write_text('max\n')
            (path / 'memory.current').write_text('0\n')
        (leaf.parent / 'cgroup.controllers').write_text('cpu memory pids\n')
        # Kernel supplies subtree-control files for these inactive levels.
        (unit.parent / 'cgroup.subtree_control').write_text('memory pids\n')
        (leaf.parent / 'cgroup.subtree_control').write_text('memory pids\n')
        with patch.object(guard.os, 'sched_getaffinity', return_value={0, 1, 2, 3}), \
             patch.object(guard.os, 'getloadavg', return_value=(0, 0, 0)):
            result = guard.sample(proc, mount)
            self.assertEqual((result['effective_cpus'], result['memory_total_mib'], result['memory_available_mib']),
                             (0.5, 512, 112))
            (unit / 'cgroup.controllers').write_text('cpu memory pids\n')
            with self.assertRaises((FileNotFoundError, ValueError)):  # advertised controller without its file still refuses
                guard.sample(proc, mount)
            (unit / 'cgroup.controllers').write_text('memory pids\n')
            (unit / 'memory.max').write_text(str(256 * 1048576))
            self.assertEqual(guard.sample(proc, mount)['memory_total_mib'], 256)
            (unit / 'memory.current').unlink()
            with self.assertRaises(FileNotFoundError):
                guard.sample(proc, mount)

    def inactive_leaf(self):
        proc, mount, leaf = self.fixture_cgroup()
        (leaf / 'cpu.max').unlink()
        (leaf / 'memory.max').unlink()
        (leaf / 'cgroup.controllers').write_text('pids io')
        (leaf.parent / 'cgroup.subtree_control').write_text('pids io')
        return proc, mount, leaf

    def test_proven_inactive_leaf_keeps_all_ancestor_limits(self):
        proc, mount, leaf = self.inactive_leaf()
        with patch.object(guard.os, 'sched_getaffinity', return_value={0, 1, 2, 3}), \
             patch.object(guard.os, 'getloadavg', return_value=(0, 0, 0)):
            result = guard.sample(proc, mount)
        self.assertEqual(result['effective_cpus'], 0.5)
        self.assertEqual(result['memory_total_mib'], 512)
        self.assertEqual(result['memory_available_mib'], 112)
        # Admission sampling does not relax the gate inside an actual payload.
        with self.assertRaises(OSError): guard.verified_limits(50, 512, 128, proc, mount)

    def test_missing_enabled_controller_is_not_treated_as_unlimited(self):
        proc, mount, leaf = self.inactive_leaf()
        for file in (leaf.parent / 'cgroup.subtree_control', leaf / 'cgroup.controllers'):
            original = file.read_text(); file.write_text('cpu memory')
            with self.assertRaises(ValueError): guard.sample(proc, mount)
            file.write_text(original)

    def test_missing_controller_proof_preserves_refusal(self):
        proc, mount, leaf = self.inactive_leaf()
        (leaf / 'cgroup.controllers').unlink()
        with self.assertRaises(OSError): guard.sample(proc, mount)

    def test_permission_error_never_becomes_inactive_controller(self):
        proc, mount, leaf = self.fixture_cgroup()
        original = Path.read_text
        def read(path, *args, **kwargs):
            if path == leaf / 'cpu.max': raise PermissionError('fixture')
            return original(path, *args, **kwargs)
        with patch.object(Path, 'read_text', read), self.assertRaises(OSError):
            guard.sample(proc, mount)

    def test_inactive_intermediate_group_still_reads_root_namespace_bounds(self):
        proc, mount, leaf = self.inactive_leaf()
        (leaf.parent / 'cpu.max').unlink()
        (leaf.parent / 'memory.max').unlink()
        (leaf.parent / 'cgroup.controllers').write_text('pids io')
        (mount / 'cgroup.subtree_control').write_text('pids io')
        (mount / 'cpu.max').write_text('25000 100000')
        (mount / 'memory.max').write_text(str(256 * 1048576))
        (mount / 'memory.current').write_text(str(100 * 1048576))
        with patch.object(guard.os, 'sched_getaffinity', return_value={0, 1, 2, 3}):
            result = guard.sample(proc, mount)
        self.assertEqual(result['effective_cpus'], 0.25)
        self.assertEqual(result['memory_total_mib'], 256)
        self.assertEqual(result['memory_available_mib'], 156)

    def test_payload_gate_refuses_missing_or_weaker_limits(self):
        proc, mount, leaf = self.fixture_cgroup()
        guard.verified_limits(50, 512, 128, proc, mount)
        for name, bad in [('cpu.max', 'max 100000'), ('memory.max', 'max'),
                          ('memory.swap.max', '1'), ('pids.max', '129')]:
            original = (leaf / name).read_text()
            (leaf / name).write_text(bad)
            with self.assertRaises(ValueError):
                guard.verified_limits(50, 512, 128, proc, mount)
            (leaf / name).write_text(original)
        (leaf / 'cpu.max').unlink()
        with self.assertRaises(OSError):
            guard.verified_limits(50, 512, 128, proc, mount)

    def test_private_state_and_symlink_protection(self):
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o700)
        self.state.chmod(0o755)
        with self.assertRaises(ValueError):
            guard.connect(self.state)
        self.state.chmod(0o700)
        link = self.base / 'alias'; link.symlink_to(self.state)
        with self.assertRaises(ValueError):
            guard.connect(link)

    def test_command_requests_limits_and_preserves_literal_arguments(self):
        command = guard.launch_command(self.base, 'agentharbor-fixture.service', self.request,
                                       ['program', '$LITERAL', 'two words'])
        for value in ('--user', '--wait', '--expand-environment=no', '--property=CPUQuota=50%',
                      '--property=MemoryMax=256M', '--property=MemorySwapMax=0',
                      '--property=TasksMax=128', '--property=RuntimeMaxSec=30', '--gate'):
            self.assertIn(value, command)
        self.assertEqual(command[-3:], ['program', '$LITERAL', 'two words'])

    def test_missing_backend_never_launches_command_or_queues(self):
        with patch.object(guard, 'backend_check', side_effect=ValueError('unsupported')), \
             patch.object(guard.subprocess, 'run') as launch:
            with self.assertRaises(ValueError):
                guard.run(self.base, self.state, self.args())
            launch.assert_not_called()
        db, _ = guard.connect(self.state)
        with closing(db):
            self.assertEqual(db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0], 0)

    def test_pressure_timeout_does_not_start_payload(self):
        with patch.object(guard, 'backend_check'), patch.object(guard, 'sample', return_value={}), \
             patch.object(guard.subprocess, 'run') as launch:
            result = guard.run(self.base, self.state, self.args())
            self.assertEqual(result['state'], 'cancelled')
            self.assertEqual(result['reason'], 'metrics-unavailable')
            launch.assert_not_called()

    def test_fixture_backend_completion_and_unknown_outcome(self):
        for finished in (True, False):
            with patch.object(guard, 'backend_check'), patch.object(guard, 'sample', return_value=self.metrics), \
                 patch.object(guard, 'unit_finished', return_value=finished), \
                 patch.object(guard.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)):
                result = guard.run(self.base, self.state, self.args())
            self.assertEqual(result['state'], 'finished' if finished else 'needs-review')
            self.assertEqual(result['exit_code'], 0 if finished else 75)

    def test_interrupted_launch_preserves_reservation(self):
        with patch.object(guard, 'backend_check'), patch.object(guard, 'sample', return_value=self.metrics), \
             patch.object(guard.subprocess, 'run', side_effect=OSError('fixture launch interrupted')):
            with self.assertRaises(OSError):
                guard.run(self.base, self.state, self.args())
        db, _ = guard.connect(self.state)
        with closing(db):
            self.assertEqual(db.execute('SELECT state FROM jobs').fetchone()[0], 'needs-review')

    def test_concurrent_admission_is_serialized_and_fifo(self):
        db, _ = guard.connect(self.state)
        with closing(db):
            self.ticket(db, 'first'); self.ticket(db, 'second')
        script = '''import sys,json,resource_guard as g
from contextlib import closing
from pathlib import Path
process_identity = g.process_identity
g.process_identity = lambda pid: process_identity(pid, Path(sys.argv[5]))
db,p=g.connect(sys.argv[1]);p['max_jobs']=1
with closing(db):
 print(json.dumps(g.admit(db,p,sys.argv[2],json.loads(sys.argv[3]),json.loads(sys.argv[4]))))
'''
        def attempt(job):
            return subprocess.check_output([sys.executable, '-c', script, str(self.state), job,
                                             json.dumps(self.metrics), json.dumps(self.request), str(self.proc)],
                                            cwd=ah.SOURCE, text=True, timeout=10).strip()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, ['first', 'second']))
        self.assertEqual(results[0], 'null')
        self.assertIn(results[1], ('"parallel-limit"', '"queue-order"'))
        db, _ = guard.connect(self.state)
        with closing(db):
            self.assertEqual(db.execute("SELECT COUNT(*) FROM jobs WHERE state='launching'").fetchone()[0], 1)

    def test_dead_waiters_cancel_but_held_launches_survive(self):
        db, _ = guard.connect(self.state)
        with closing(db), db:
            self.ticket(db, 'waiting'); self.ticket(db, 'held', state='launching')
            with patch.object(guard, 'process_identity', side_effect=FileNotFoundError):
                guard.reap_waiters(db)
            self.assertEqual(db.execute("SELECT state FROM jobs WHERE id='waiting'").fetchone()[0], 'cancelled')
            self.assertEqual(db.execute("SELECT state FROM jobs WHERE id='held'").fetchone()[0], 'launching')

    def test_reconcile_cannot_release_a_live_runner(self):
        db, _ = guard.connect(self.state)
        with closing(db):
            self.ticket(db, 'live', state='launching')
        args = ah.parser().parse_args(['guard', '--state-dir', str(self.state), 'reconcile', 'live'])
        with patch.object(guard, 'unit_finished', return_value=True) as check:
            with self.assertRaises(ValueError):
                guard.execute(self.base, args)
            check.assert_not_called()

    def test_unknown_identity_never_cancels_waiter_or_releases_hold(self):
        job_id = 'b' * 32
        db, policy = guard.connect(self.state)
        with closing(db):
            self.ticket(db, 'waiting')
            self.ticket(db, job_id, state='needs-review')
            with db:
                db.execute(
                    "UPDATE jobs SET unit=?,dispatch_state='reserved-v1' WHERE id=?",
                    ('agentharbor-' + job_id + '.service', job_id))
            args = ah.parser().parse_args(['guard', '--state-dir', str(self.state), 'reconcile', job_id])
            stat = self.proc / str(os.getpid()) / 'stat'
            boot = self.proc / 'sys/kernel/random/boot_id'
            original_stat = stat.read_text()
            for case in ('missing-boot', 'malformed-boot', 'malformed-stat', 'missing-stat',
                         'unreadable-stat', 'missing-procfs'):
                with self.subTest(case=case):
                    boot.write_text(BOOT_ID)
                    stat.parent.mkdir(exist_ok=True)
                    stat.write_text(original_stat)
                    if case == 'missing-boot':
                        boot.unlink()
                    elif case == 'malformed-boot':
                        boot.write_text('unknown')
                    elif case == 'malformed-stat':
                        stat.write_text('malformed')
                    elif case == 'missing-stat':
                        stat.unlink()
                    elif case == 'missing-procfs':
                        stat.unlink()
                        stat.parent.rmdir()
                        (self.proc / 'self/stat').unlink()
                    else:
                        stat.unlink()
                        stat.mkdir()
                    with patch.object(guard, 'unit_finished', return_value=True) as finished, \
                         patch.object(guard.subprocess, 'run') as systemd:
                        with db:
                            guard.reap_waiters(db)
                        self.assertEqual(db.execute(
                            "SELECT state FROM jobs WHERE id='waiting'").fetchone()[0], 'queued')
                        plan = guard.never_dispatched_plan(self.state, db, policy, job_id)
                        self.assertFalse(plan['eligible'])
                        self.assertNotIn('review', plan)
                        recover_args = ah.parser().parse_args(['guard', '--state-dir', str(self.state),
                            'recover', job_id, '--review', '0' * 64])
                        with self.assertRaises(ValueError):
                            guard.recover_never_dispatched(self.state, db, policy, recover_args)
                        with self.assertRaises(ValueError):
                            guard.execute(self.base, args)
                        finished.assert_not_called()
                        systemd.assert_not_called()
                        self.assertEqual(db.execute('SELECT state FROM jobs WHERE id=?',
                                                   (job_id,)).fetchone()[0], 'needs-review')
                    if case == 'unreadable-stat':
                        stat.rmdir()

    def test_invalid_recorded_or_current_identity_preserves_database_without_unit_probes(self):
        job_id = 'd' * 32
        db, policy = guard.connect(self.state)
        with closing(db):
            self.ticket(db, 'waiting')
            self.ticket(db, job_id, state='needs-review')
            with db:
                db.execute("UPDATE jobs SET unit=?,dispatch_state='reserved-v1' WHERE id=?",
                           ('agentharbor-' + job_id + '.service', job_id))
            original = BOOT_ID + ':12345'
            malformed = ('unknown', '', 'boot:12345', BOOT_ID + ':-1',
                         BOOT_ID + ':bad', original + '\n')
            cases = [(recorded, FileNotFoundError()) for recorded in malformed]
            cases += [(original, current) for current in (*malformed, None, 123)]
            for recorded, current in cases:
                with self.subTest(recorded=recorded, current=current):
                    with db:
                        db.execute('UPDATE jobs SET identity=?', (recorded,))
                    before = (self.state / 'queue.sqlite3').read_bytes()
                    outcome = ({'side_effect': current} if isinstance(current, Exception)
                               else {'return_value': current})
                    with patch.object(guard, 'process_identity', **outcome), \
                         patch.object(guard, 'unit_finished') as finished, \
                         patch.object(guard.subprocess, 'run') as systemd:
                        with db:
                            guard.reap_waiters(db)
                        plan = guard.never_dispatched_plan(self.state, db, policy, job_id)
                        self.assertFalse(plan['eligible'])
                        self.assertNotIn('review', plan)
                        for action in ('recover', 'reconcile'):
                            command = ['guard', '--state-dir', str(self.state), action, job_id]
                            if action == 'recover':
                                command += ['--review', '0' * 64]
                            with self.assertRaises(ValueError):
                                guard.execute(self.base, ah.parser().parse_args(command))
                        finished.assert_not_called()
                        systemd.assert_not_called()
                    self.assertEqual(before, (self.state / 'queue.sqlite3').read_bytes())
                    self.assertEqual(db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0], 2)

    def test_runner_death_requires_absence_or_valid_identity_mismatch(self):
        original = BOOT_ID + ':12345'
        self.assertFalse(guard.runner_gone(os.getpid(), original))
        self.assertTrue(guard.runner_gone(os.getpid(), BOOT_ID + ':54321'))
        self.assertTrue(guard.runner_gone(os.getpid(), 'ffffffff-ffff-ffff-ffff-ffffffffffff:12345'))
        for identity in ('unknown', '', None):
            with self.subTest(identity=identity):
                self.assertFalse(guard.runner_gone(os.getpid(), identity))
        (self.proc / str(os.getpid()) / 'stat').unlink()
        self.assertFalse(guard.runner_gone(os.getpid(), original))
        (self.proc / str(os.getpid())).rmdir()
        self.assertTrue(guard.runner_gone(os.getpid(), original))
        for identity in ('unknown', '', None, 123):
            with self.subTest(absent_pid_identity=identity):
                self.assertFalse(guard.runner_gone(os.getpid(), identity))
        (self.proc / 'sys/kernel/random/boot_id').unlink()
        self.assertFalse(guard.runner_gone(os.getpid(), original))

    def test_proved_death_allows_only_reviewed_hold_release(self):
        db, policy = guard.connect(self.state)
        with closing(db):
            stat = self.proc / str(os.getpid()) / 'stat'
            original_stat = stat.read_text()
            for marker, proof in (('a', 'reused-pid'), ('b', 'reused-boot'), ('c', 'absent-pid')):
                with self.subTest(proof=proof):
                    stat.parent.mkdir(exist_ok=True)
                    stat.write_text(original_stat)
                    (self.proc / 'sys/kernel/random/boot_id').write_text(BOOT_ID)
                    job_id = marker * 32
                    self.ticket(db, job_id, state='needs-review')
                    self.ticket(db, marker)
                    with db:
                        db.execute(
                            "UPDATE jobs SET unit=?,dispatch_state='reserved-v1' WHERE id=?",
                            ('agentharbor-' + job_id + '.service', job_id))
                    if proof == 'reused-pid':
                        stat.write_text(original_stat.replace('12345', '54321'))
                    elif proof == 'reused-boot':
                        (self.proc / 'sys/kernel/random/boot_id').write_text(
                            'ffffffff-ffff-ffff-ffff-ffffffffffff')
                    else:
                        stat.unlink()
                        stat.parent.rmdir()
                    with db:
                        guard.reap_waiters(db)
                    self.assertEqual(db.execute('SELECT state FROM jobs WHERE id=?',
                                               (marker,)).fetchone()[0], 'cancelled')
                    self.assertEqual(db.execute('SELECT state FROM jobs WHERE id=?',
                                               (job_id,)).fetchone()[0], 'needs-review')
                    response = subprocess.CompletedProcess([], 4,
                        'LoadState=not-found\nActiveState=inactive\n', '')
                    with patch.object(guard.subprocess, 'run', return_value=response):
                        plan = guard.never_dispatched_plan(self.state, db, policy, job_id)
                        self.assertTrue(plan['eligible'])
                        args = ah.parser().parse_args(['guard', '--state-dir', str(self.state),
                            'recover', job_id, '--review', plan['review']])
                        result = guard.recover_never_dispatched(self.state, db, policy, args)
                    self.assertEqual(result['state'], 'cancelled')
                    self.assertFalse(result['signals_sent'])
                    self.assertFalse(result['unit_changed'])

    def test_proved_death_reconcile_still_requires_loaded_finished_unit(self):
        job_id = 'e' * 32
        db, _ = guard.connect(self.state)
        with closing(db):
            self.ticket(db, job_id, state='needs-review')
            with db:
                db.execute('UPDATE jobs SET unit=? WHERE id=?',
                           ('agentharbor-' + job_id + '.service', job_id))
        args = ah.parser().parse_args(['guard', '--state-dir', str(self.state), 'reconcile', job_id])
        for proof in ({'side_effect': FileNotFoundError()}, {'return_value': BOOT_ID + ':54321'}):
            for load, active in (('not-found', 'inactive'), ('loaded', 'active')):
                response = subprocess.CompletedProcess([], 0,
                    f'LoadState={load}\nActiveState={active}\n', '')
                before = (self.state / 'queue.sqlite3').read_bytes()
                with self.subTest(proof=proof, load=load, active=active), \
                     patch.object(guard, 'process_identity', **proof), \
                     patch.object(guard.subprocess, 'run', return_value=response):
                    with self.assertRaises(ValueError):
                        guard.execute(self.base, args)
                self.assertEqual(before, (self.state / 'queue.sqlite3').read_bytes())
        response = subprocess.CompletedProcess([], 0, 'LoadState=loaded\nActiveState=inactive\n', '')
        with patch.object(guard, 'process_identity', return_value=BOOT_ID + ':54321'), \
             patch.object(guard.subprocess, 'run', return_value=response):
            result = guard.execute(self.base, args)
        self.assertEqual(result['state'], 'finished')
        self.assertFalse(result['signals_sent'])
        db, _ = guard.connect(self.state)
        with closing(db):
            self.assertEqual(db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0], 1)

    def test_collected_unknown_unit_is_not_reconciled_as_safe(self):
        response = subprocess.CompletedProcess([], 0, 'LoadState=not-found\nActiveState=inactive\n', '')
        with patch.object(guard.subprocess, 'run', return_value=response):
            self.assertTrue(guard.unit_finished('unit', allow_missing=True))
            self.assertFalse(guard.unit_finished('unit', allow_missing=False))

    def test_zero_limit_is_rejected_instead_of_using_default(self):
        with patch.object(guard, 'backend_check'):
            with self.assertRaises(ValueError):
                guard.run(self.base, self.state, self.args('--memory-mib', '0'))


if __name__ == '__main__':
    unittest.main()
