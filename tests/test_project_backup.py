from contextlib import closing
from datetime import date,timedelta
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import agentharbor as ah
import project_backup as b


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);ah.initialize(self.root)
        args=ah.parser().parse_args(['tasks','add','--title','Preserve task'])
        self.task=ah.tasks(self.root,args)
        (self.root/'.agentharbor/web-token').write_text('not collected')
        (self.root/'.agentharbor/web-token').chmod(0o600)

    def create(self):
        args=ah.parser().parse_args(['backup','create','--owner','fixture','--reason','Before upgrade',
                                    '--release-when','Owner approves after recovery review',
                                    '--review-on',(date.today()+timedelta(days=7)).isoformat()])
        return b.execute(self.root,args,ah.confined,ah.database)

    def test_private_checkpoint_reopens_exact_task_and_excludes_external_token_files(self):
        result=self.create();path=Path(result['created'])
        self.assertTrue(result['verified']);self.assertTrue(result['active_restore_supported']);self.assertTrue(result['active_restore_requires_separate_review'])
        self.assertEqual({p.name for p in path.iterdir()},{'state.sqlite3','config.json','receipt.json'})
        self.assertEqual(path.stat().st_mode&0o777,0o700)
        for p in path.iterdir():self.assertEqual(p.stat().st_mode&0o777,0o600)
        with closing(sqlite3.connect(path/'state.sqlite3')) as db:
            self.assertEqual(db.execute('SELECT title FROM tasks WHERE id=?',(self.task['id'],)).fetchone()[0],'Preserve task')
        self.assertTrue(b.verify(path)['isolated_reopen'])

    def test_later_live_changes_do_not_modify_checkpoint(self):
        result=self.create();path=Path(result['created'])
        original=(path/'state.sqlite3').read_bytes()
        args=ah.parser().parse_args(['tasks','add','--title','Later task']);ah.tasks(self.root,args)
        self.assertEqual((path/'state.sqlite3').read_bytes(),original)
        self.assertEqual(b.verify(path)['rows']['tasks'],1)

    def test_checkpoint_reopens_exact_artifact_retention_metadata(self):
        ah.tasks(self.root, ah.parser().parse_args(['tasks', 'claim', self.task['id'], '--owner', 'fixture']))
        ah.artifacts(self.root, ah.parser().parse_args(['artifacts', 'register', '--path', 'proof', '--policy', 'retain',
            '--owner', 'fixture', '--reason', 'Original artifact needs retained custody proof', '--dependency', 'Fixture review',
            '--release-when', 'Owner accepts original evidence', '--review-on', date.today().isoformat(), '--task', self.task['id']]))
        source=self.root/'.agentharbor/state.sqlite3';inode=source.stat().st_ino
        with closing(sqlite3.connect(source)) as db:
            expected=db.execute('SELECT contract FROM artifact_lifecycle WHERE path=?',('proof',)).fetchone()[0]
        path=Path(self.create()['created'])
        self.assertTrue(b.verify(path)['isolated_reopen'])
        with closing(sqlite3.connect(path/'state.sqlite3')) as db:
            self.assertEqual(db.execute('SELECT contract FROM artifact_lifecycle WHERE path=?',('proof',)).fetchone()[0],expected)
        self.assertEqual(source.stat().st_ino,inode)

    def test_checkpoint_preserves_work_cycle_intent_reviews_and_incidents(self):
        args=ah.parser().parse_args(['tasks','add','--title','Cycle task','--why','Preserve intent','--success','Reopens'])
        task=ah.tasks(self.root,args)
        ah.tasks(self.root,ah.parser().parse_args(['tasks','claim',task['id'],'--owner','fixture']))
        import work_cycle
        for command in (['cycle','review',task['id'],'--owner','fixture','--checks','passed','--summary','reviewed'],
                        ['cycle','incident-open','--title','Test incident','--owner','fixture']):
            work_cycle.execute(self.root,ah.parser().parse_args(command),ah.database,ah.confined)
        result=self.create();path=Path(result['created'])
        verified=b.verify(path)
        self.assertEqual({table:verified['rows'][table] for table in ('task_details','task_reviews','incidents')},
                         {'task_details':1,'task_reviews':1,'incidents':1})
        with closing(sqlite3.connect(path/'state.sqlite3')) as db:
            self.assertEqual(db.execute('SELECT why FROM task_details WHERE id=?',(task['id'],)).fetchone()[0],'Preserve intent')

    def test_tampering_symlinks_and_unknown_files_refused_without_source_mutation(self):
        result=self.create();path=Path(result['created'])
        state=(self.root/'.agentharbor/state.sqlite3').read_bytes()
        config=path/'config.json';config.write_text('{}')
        with self.assertRaises(ValueError):b.verify(path)
        config.unlink();config.symlink_to(self.root/'.agentharbor/config.json')
        with self.assertRaises(ValueError):b.verify(path)
        self.assertEqual((self.root/'.agentharbor/state.sqlite3').read_bytes(),state)

    def test_config_change_during_capture_refuses_partial_checkpoint(self):
        real=b.config_bytes;calls=0
        def changed(*args):
            nonlocal calls
            calls+=1
            return real(*args)+(b' ' if calls>1 else b'')
        with patch.object(b,'config_bytes',side_effect=changed):
            with self.assertRaises(ValueError):self.create()
        self.assertEqual(list((self.root/'.agentharbor/backups').iterdir()),[])
        self.assertTrue((self.root/'.agentharbor/state.sqlite3').is_file())

    def test_unsupported_schema_and_oversized_database_preserved(self):
        state=self.root/'.agentharbor/state.sqlite3'
        with closing(sqlite3.connect(state)) as db,db:db.execute('PRAGMA user_version=2')
        with self.assertRaises(ValueError):self.create()
        with closing(sqlite3.connect(state)) as db,db:db.execute('PRAGMA user_version=1')
        with patch.object(b,'MAX_DATABASE',1):
            with self.assertRaises(ValueError):self.create()
        self.assertTrue(state.is_file())

    def test_listing_and_bad_checkpoint_ids_are_bounded(self):
        result=self.create()
        args=ah.parser().parse_args(['backup','list'])
        listed=b.execute(self.root,args,ah.confined,ah.database)
        self.assertEqual(listed['checkpoints'][0]['id'],Path(result['created']).name)
        args=ah.parser().parse_args(['backup','verify','../outside'])
        with self.assertRaises(ValueError):b.execute(self.root,args,ah.confined,ah.database)

    def test_checkpoint_preserves_dependency_edges_and_active_state(self):
        args=ah.parser().parse_args(['tasks','add','--title','Blocked child',
                                    '--depends',self.task['id']])
        child=ah.tasks(self.root,args)
        state=self.root/'.agentharbor/state.sqlite3'
        before=state.read_bytes()
        result=self.create();path=Path(result['created'])
        verified=b.verify(path)
        self.assertEqual(verified['rows']['task_dependencies'],1)
        with closing(sqlite3.connect(path/'state.sqlite3')) as db:
            self.assertEqual(db.execute('SELECT id,depends_on FROM task_dependencies').fetchall(),
                             [(child['id'],self.task['id'])])
        self.assertEqual(state.read_bytes(),before)

    def test_unknown_additive_table_remains_refused_and_preserved(self):
        state=self.root/'.agentharbor/state.sqlite3'
        with closing(sqlite3.connect(state)) as db,db:
            db.execute('CREATE TABLE unknown_state(value TEXT)')
            db.execute("INSERT INTO unknown_state VALUES ('Preserve unknown data')")
        before=state.read_bytes()
        with self.assertRaises(ValueError): self.create()
        self.assertEqual(state.read_bytes(),before)

    def test_checkpoint_preserves_cleanup_recovery_obligations(self):
        import cleanup_guard
        with closing(ah.database(self.root)) as db, db:
            cleanup_guard.tables(db)
            db.execute('INSERT INTO cleanup_log(path,trash,owner,fingerprint,bytes,state,moved) VALUES (?,?,?,?,?,?,?)',
                       ('build','.agentharbor/trash/example','fixture','a'*64,10,'trashed',1))
        before=(self.root/'.agentharbor/state.sqlite3').read_bytes()
        result=self.create();path=Path(result['created'])
        self.assertEqual(b.verify(path)['rows']['cleanup_log'],1)
        with closing(sqlite3.connect(path/'state.sqlite3')) as db:
            self.assertEqual(db.execute('SELECT path,trash,state FROM cleanup_log').fetchone(),
                             ('build','.agentharbor/trash/example','trashed'))
        self.assertEqual((self.root/'.agentharbor/state.sqlite3').read_bytes(),before)
