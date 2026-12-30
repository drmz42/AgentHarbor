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


RUNNER_IDENTITY = '01234567-89ab-4cde-8fab-0123456789ab:12345'


class GuardRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.state = self.root / 'guard'
        guard.initialize(self.state)
        self.identity = 'a'*32
        self.unit = 'agentharbor-'+self.identity+'.service'
        self.absent = subprocess.CompletedProcess([],0,'LoadState=not-found\nActiveState=inactive\n','')

    def hold(self, phase='reserved-v1', state='needs-review'):
        db, _ = guard.connect(self.state)
        with closing(db), db:
            db.execute("INSERT INTO jobs(id,unit,state,cpu_percent,memory_mib,pid,identity,created,reason,dispatch_state) VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (self.identity,self.unit,state,50,256,2147483647,RUNNER_IDENTITY,0,'fixture',phase))

    def args(self, action, review=None):
        command=['guard','--state-dir',str(self.state),action,self.identity]
        if review is not None: command += ['--review',review]
        return ah.parser().parse_args(command)

    def call(self, action, review=None):
        with patch.object(guard,'process_identity',side_effect=FileNotFoundError), \
                patch.object(guard.subprocess,'run',return_value=self.absent):
            return guard.execute(self.root,self.args(action,review))

    def row(self):
        db,_=guard.connect(self.state)
        with closing(db): return dict(db.execute('SELECT * FROM jobs WHERE id=?',(self.identity,)).fetchone())

    def test_readonly_preview_and_exact_review_release_only_never_dispatched_hold(self):
        self.hold()
        before=(self.state/'queue.sqlite3').read_bytes()
        plan=self.call('preview-recover')
        self.assertTrue(plan['eligible'])
        self.assertEqual(before,(self.state/'queue.sqlite3').read_bytes())
        result=self.call('recover',plan['review'])
        self.assertEqual(result['state'],'cancelled')
        self.assertFalse(result['signals_sent']);self.assertFalse(result['unit_changed'])
        self.assertEqual(self.row()['reason'],'reviewed-never-dispatched')
        self.assertFalse(self.call('preview-recover')['eligible'])

    def test_wrong_or_stale_review_preserves_hold(self):
        self.hold()
        plan=self.call('preview-recover')
        with self.assertRaises(ValueError):self.call('recover','0'*64)
        db,_=guard.connect(self.state)
        with closing(db),db:db.execute("UPDATE jobs SET reason='changed' WHERE id=?",(self.identity,))
        before=(self.state/'queue.sqlite3').read_bytes()
        with self.assertRaises(ValueError):self.call('recover',plan['review'])
        self.assertEqual(before,(self.state/'queue.sqlite3').read_bytes())
        self.assertEqual(self.row()['state'],'needs-review')

    def test_live_and_uninspectable_runners_preserve_without_systemd_probe(self):
        self.hold()
        for value in (RUNNER_IDENTITY,PermissionError('hidden')):
            with self.subTest(value=type(value).__name__), patch.object(guard,'process_identity',
                    **({'side_effect':value} if isinstance(value,Exception) else {'return_value':value})), \
                    patch.object(guard.subprocess,'run') as probe:
                plan=guard.execute(self.root,self.args('preview-recover'))
                self.assertFalse(plan['eligible']);self.assertNotIn('review',plan)
                probe.assert_not_called()

    def test_dispatching_unknown_and_other_states_never_release(self):
        self.hold()
        for phase,state in [('dispatching','needs-review'),('unknown','launching'),('reserved-v1','running'),
                            ('queued-v1','queued'),('reserved-v1','finished')]:
            db,_=guard.connect(self.state)
            with closing(db),db:db.execute('UPDATE jobs SET dispatch_state=?,state=? WHERE id=?',(phase,state,self.identity))
            self.assertFalse(self.call('preview-recover')['eligible'])
            with self.assertRaises(ValueError):self.call('recover','0'*64)
            self.assertEqual(self.row()['state'],state)

    def test_loaded_active_failed_or_ambiguous_units_preserve(self):
        self.hold()
        for code,output in [(0,'LoadState=loaded\nActiveState=active\n'),
                            (0,'LoadState=loaded\nActiveState=failed\n'),
                            (1,'LoadState=not-found\nActiveState=inactive\n'),
                            (0,'LoadState=not-found\n'),(0,'')]:
            with patch.object(guard,'process_identity',side_effect=FileNotFoundError), \
                 patch.object(guard.subprocess,'run',return_value=subprocess.CompletedProcess([],code,output,'')):
                self.assertFalse(guard.execute(self.root,self.args('preview-recover'))['eligible'])
        self.assertEqual(self.row()['state'],'needs-review')

    def test_manager_timeout_preserves_and_invalid_unit_is_never_probed(self):
        self.hold()
        with patch.object(guard,'process_identity',side_effect=FileNotFoundError), \
             patch.object(guard.subprocess,'run',side_effect=subprocess.TimeoutExpired('systemctl',5)):
            self.assertFalse(guard.execute(self.root,self.args('preview-recover'))['eligible'])
        db,_=guard.connect(self.state)
        with closing(db),db:db.execute("UPDATE jobs SET unit='foreign.service' WHERE id=?",(self.identity,))
        with patch.object(guard.subprocess,'run') as probe:
            self.assertFalse(guard.execute(self.root,self.args('preview-recover'))['eligible'])
            probe.assert_not_called()

    def test_proof_is_rechecked_under_write_transaction(self):
        self.hold()
        review=self.call('preview-recover')['review']
        active=subprocess.CompletedProcess([],0,'LoadState=loaded\nActiveState=active\n','')
        with patch.object(guard,'process_identity',side_effect=FileNotFoundError), \
             patch.object(guard.subprocess,'run',return_value=active),self.assertRaises(ValueError):
            guard.execute(self.root,self.args('recover',review))
        self.assertEqual(self.row()['state'],'needs-review')

    def test_identity_proof_is_rechecked_before_apply_without_unit_probe(self):
        self.hold()
        review = self.call('preview-recover')['review']
        before = (self.state / 'queue.sqlite3').read_bytes()
        for current in (RUNNER_IDENTITY, 'unknown', None, PermissionError('hidden')):
            outcome = ({'side_effect': current} if isinstance(current, Exception)
                       else {'return_value': current})
            with self.subTest(current=current), patch.object(guard, 'process_identity', **outcome), \
                 patch.object(guard.subprocess, 'run') as probe:
                with self.assertRaises(ValueError):
                    guard.execute(self.root, self.args('recover', review))
                probe.assert_not_called()
            self.assertEqual(before, (self.state / 'queue.sqlite3').read_bytes())
        self.assertEqual(self.row()['state'], 'needs-review')

    def test_legacy_queue_upgrade_is_mutation_only_and_never_adopts_old_holds(self):
        db,_=guard.connect(self.state)
        with closing(db),db:db.execute('ALTER TABLE jobs DROP COLUMN dispatch_state')
        db,_=guard.connect(self.state)
        with closing(db),db:
            db.execute("INSERT INTO jobs(id,unit,state,cpu_percent,memory_mib,pid,identity,created,reason) VALUES (?,?,?,?,?,?,?,?,?)",
                (self.identity,self.unit,'needs-review',50,256,2147483647,'old',0,'old'))
        before=(self.state/'queue.sqlite3').read_bytes()
        self.assertFalse(self.call('preview-recover')['eligible'])
        self.assertEqual(before,(self.state/'queue.sqlite3').read_bytes())
        db,_=guard.connect(self.state)
        with closing(db),db:guard.ensure_dispatch_journal(db)
        self.assertEqual(self.row()['dispatch_state'],'unknown')
        self.assertFalse(self.call('preview-recover')['eligible'])

    def test_launch_boundary_is_committed_before_subprocess_dispatch(self):
        args=ah.parser().parse_args(['guard','--state-dir',str(self.state),'run','--',sys.executable,'-c','pass'])
        observed=[]
        def dispatch(*args,**kwargs):
            db,_=guard.connect(self.state)
            with closing(db):observed.append(db.execute('SELECT dispatch_state FROM jobs ORDER BY seq DESC LIMIT 1').fetchone()[0])
            raise KeyboardInterrupt('Injected after-boundary interruption')
        with patch.object(guard, 'process_identity', return_value=RUNNER_IDENTITY), \
             patch.object(guard,'backend_check'),patch.object(guard,'sample',return_value={}), \
             patch.object(guard,'admit',side_effect=lambda db,*a,**kw:self.reserve(db)), \
             patch.object(guard.subprocess,'run',side_effect=dispatch),self.assertRaises(KeyboardInterrupt):
            guard.run(self.root,self.state,args)
        self.assertEqual(observed,['dispatching'])
        db,_=guard.connect(self.state)
        with closing(db):row=dict(db.execute('SELECT * FROM jobs').fetchone())
        self.identity=row['id']
        self.assertFalse(self.call('preview-recover')['eligible'])

    def reserve(self,db):
        with db:db.execute("UPDATE jobs SET state='launching',dispatch_state='reserved-v1'")
        return None

    def test_interruption_before_boundary_keeps_a_recoverable_journal(self):
        args=ah.parser().parse_args(['guard','--state-dir',str(self.state),'run','--',sys.executable,'-c','pass'])
        with patch.object(guard, 'process_identity', return_value=RUNNER_IDENTITY), \
             patch.object(guard,'backend_check'),patch.object(guard,'sample',return_value={}), \
             patch.object(guard,'admit',side_effect=lambda db,*a,**kw:self.reserve(db)), \
             patch.object(guard,'mark_dispatch',side_effect=KeyboardInterrupt('Injected before boundary')), \
             patch.object(guard.subprocess,'run') as launch,self.assertRaises(KeyboardInterrupt):
            guard.run(self.root,self.state,args)
        launch.assert_not_called()
        db,_=guard.connect(self.state)
        with closing(db):row=dict(db.execute('SELECT * FROM jobs').fetchone())
        self.identity=row['id'];self.unit=row['unit']
        self.assertEqual((row['state'],row['dispatch_state']),('needs-review','reserved-v1'))
        self.assertTrue(self.call('preview-recover')['eligible'])


if __name__ == '__main__':unittest.main()
