from datetime import date
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch
import agentharbor as ah
import maintenance as m


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        ah.initialize(self.root)

    def register(self, relative, policy='reproducible'):
        args=ah.parser().parse_args(['artifacts','register','--path',relative,'--policy',policy,
                                   '--owner','fixture','--reason','Fixture output','--recipe','metadata only',
                                   '--release-when','Owner acceptance','--dependency','Fixture custody','--review-on',date.today().isoformat()])
        ah.artifacts(self.root,args)

    def discover(self, limit=20):
        args=ah.parser().parse_args(['cleanup','discover','--limit',str(limit)])
        with patch.object(m,'tracked',return_value='unknown'),patch.object(m,'process_usage',return_value={'complete':False,'checked':0,'matches':{}}):
            return m.discover(self.root,args,ah.confined,ah.database)

    def test_sizes_retention_sensitive_files_and_unknown_processes_never_authorize_deletion(self):
        artifact=self.root/'build';artifact.mkdir()
        (artifact/'bundle.js').write_bytes(b'x'*15)
        (artifact/'.env').write_bytes(b'private')
        (artifact/'save.sqlite3').write_bytes(b'data')
        self.register('build','retain')
        result=self.discover();row=result['artifacts'][0]
        self.assertEqual(row['size']['bytes'],26)
        self.assertEqual(row['size']['sensitive_markers'],2)
        self.assertFalse(row['process_inspection_complete'])
        self.assertFalse(row['deletion_eligible'])
        self.assertFalse(result['deletion_supported'])
        self.assertEqual((artifact/'.env').read_bytes(),b'private')

    def test_entry_budget_and_symlinks_do_not_traverse_unknown_content(self):
        artifact=self.root/'build';artifact.mkdir()
        outside=self.root/'outside';outside.mkdir();(outside/'unique').write_bytes(b'x'*100)
        (artifact/'link').symlink_to(outside,target_is_directory=True)
        result=m.measure(artifact,self.root.stat().st_dev,{'left':10,'deadline':time.monotonic()+5})
        self.assertEqual(result['symlinks'],1);self.assertEqual(result['bytes'],0)
        for n in range(10):(artifact/str(n)).write_bytes(b'x')
        limited=m.measure(artifact,self.root.stat().st_dev,{'left':3,'deadline':time.monotonic()+5})
        self.assertLessEqual(limited['entries'],3);self.assertFalse(limited['complete'])

    def test_missing_unsafe_and_limited_registered_paths_remain_preserved(self):
        self.register('missing');self.register('other')
        result=self.discover(1)
        self.assertTrue(result['more_registered_artifacts']);self.assertFalse(result['artifacts'][0]['exists'])
        (self.root/'missing').symlink_to('/tmp',target_is_directory=True)
        self.assertIn('preserved',self.discover(1)['artifacts'][0]['inspection'])

    def test_workspace_records_even_released_protect_registered_artifacts(self):
        artifact=self.root/'workspace';artifact.mkdir();self.register('workspace')
        with closing(sqlite3.connect(self.root/'.agentharbor/state.sqlite3')) as db, db:
            db.execute('INSERT INTO workspaces VALUES (?,?,?,?)',(str(artifact),'a'*40,'fixture','released'))
        self.assertTrue(self.discover()['artifacts'][0]['workspace_protected'])

    def test_visible_process_cwd_and_fd_matches_without_reading_environments(self):
        proc=self.root/'proc';proc.mkdir();process=proc/'123';process.mkdir();(process/'fd').mkdir()
        artifact=self.root/'artifact';artifact.mkdir()
        (process/'cwd').symlink_to(artifact,target_is_directory=True)
        (process/'fd/3').symlink_to(artifact/'output')
        (process/'environ').write_bytes(b'DO NOT READ')
        result=m.process_usage([artifact],proc)
        self.assertEqual(result['matches'][str(artifact)],[123]);self.assertTrue(result['complete'])
        self.assertEqual((process/'environ').read_bytes(),b'DO NOT READ')

    def test_foreign_mount_device_is_not_traversed(self):
        artifact=self.root/'artifact';artifact.mkdir();(artifact/'unique').write_bytes(b'keep')
        result=m.measure(artifact,self.root.stat().st_dev+1,{'left':10,'deadline':time.monotonic()+5})
        self.assertEqual(result['mount_boundaries'],1);self.assertEqual(result['bytes'],0)

    def test_same_device_bind_mount_marker_is_not_traversed(self):
        artifact=self.root/'artifact';artifact.mkdir();(artifact/'unique').write_bytes(b'keep')
        result=m.measure(artifact,self.root.stat().st_dev,{'left':10,'deadline':time.monotonic()+5},mounts={artifact})
        self.assertEqual(result['mount_boundaries'],1);self.assertEqual(result['bytes'],0)

    def test_symlink_parent_and_unknown_mount_visibility_fail_closed(self):
        outside=self.root/'outside';outside.mkdir();(outside/'unique').write_bytes(b'keep')
        (self.root/'link').symlink_to(outside,target_is_directory=True)
        result=m.measure(self.root/'link/unique',self.root.stat().st_dev,{'left':10,'deadline':time.monotonic()+5},base=self.root)
        self.assertFalse(result['complete']);self.assertEqual(result['bytes'],0)
        with patch.object(m,'mount_points',return_value=None):
            result=m.measure(outside,self.root.stat().st_dev,{'left':10,'deadline':time.monotonic()+5})
        self.assertFalse(result['complete']);self.assertEqual(result['bytes'],0)
