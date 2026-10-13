from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch
import test_install as original
import install as installer


class InstallRecoveryTests(unittest.TestCase):
    setUp = original.InstallerTests.setUp
    apply = original.InstallerTests.apply

    def interrupt(self):
        self.first = self.apply()
        files, version = installer.payload()
        files['LICENSE'] += b'\nDisposable recovery fixture\n'
        self.files = files
        self.version = version
        with patch.object(installer, 'payload', return_value=(files, version)):
            review = installer.plan(self.prefix, 'update')['review']
            with patch.object(installer, 'atomic_manifest', side_effect=OSError('interrupted')):
                with self.assertRaises(OSError):
                    installer.apply(self.prefix, 'update', review)
        self.orphan = self.prefix / 'releases' / installer.release_id(files)
        self.assertTrue(self.orphan.is_dir())

    def test_reviewed_orphan_adoption_preserves_previous_release_and_unknown_prefix_data(self):
        self.interrupt()
        unknown = self.prefix / 'operator-notes'
        unknown.write_text('Keep')
        with patch.object(installer, 'payload', return_value=(self.files, self.version)):
            plan = installer.plan(self.prefix, 'recover-update')
            self.assertEqual(installer.load(self.prefix)[0]['active'], self.first['release'])
            result = installer.apply(self.prefix, 'recover-update', plan['review'])
        self.assertEqual(result['release'], installer.release_id(self.files))
        self.assertTrue((self.prefix / 'releases' / self.first['release']).is_dir())
        self.assertEqual(unknown.read_text(), 'Keep')
        self.assertEqual(installer.load(self.prefix)[0]['active'], result['release'])

    def test_modified_unknown_missing_and_symlink_orphan_files_refused(self):
        self.interrupt()
        with patch.object(installer, 'payload', return_value=(self.files, self.version)):
            extra = self.orphan / 'unknown.txt'
            extra.write_text('Unique')
            with self.assertRaises(ValueError): installer.plan(self.prefix, 'recover-update')
            self.assertEqual(extra.read_text(), 'Unique')
            extra.unlink()
            file = self.orphan / 'LICENSE'
            file.write_bytes(b'Changed')
            with self.assertRaises(ValueError): installer.plan(self.prefix, 'recover-update')
            file.unlink()
            with self.assertRaises(ValueError): installer.plan(self.prefix, 'recover-update')
            file.symlink_to(installer.SOURCE / 'LICENSE')
            with self.assertRaises(ValueError): installer.plan(self.prefix, 'recover-update')
        self.assertEqual(installer.load(self.prefix)[0]['active'], self.first['release'])

    def test_stale_orphan_and_manifest_reviews_never_switch_active_version(self):
        self.interrupt()
        with patch.object(installer, 'payload', return_value=(self.files, self.version)):
            plan = installer.plan(self.prefix, 'recover-update')
            (self.orphan / 'LICENSE').write_bytes(b'Changed after preview')
            with self.assertRaises(ValueError): installer.apply(self.prefix, 'recover-update', plan['review'])
            (self.orphan / 'LICENSE').write_bytes(self.files['LICENSE'])
            plan = installer.plan(self.prefix, 'recover-update')
            path = self.prefix / 'manifest.json'
            path.write_text(path.read_text()+' ')
            with self.assertRaises(ValueError): installer.apply(self.prefix, 'recover-update', plan['review'])
        self.assertEqual(installer.load(self.prefix)[0]['active'], self.first['release'])

    def test_already_registered_release_and_wrong_source_are_refused(self):
        self.interrupt()
        with self.assertRaises(ValueError): installer.plan(self.prefix, 'recover-update')
        with patch.object(installer, 'payload', return_value=(self.files, self.version)):
            self.apply('recover-update')
            with self.assertRaises(ValueError): installer.plan(self.prefix, 'recover-update')

    def test_failed_recovery_commit_leaves_old_version_and_all_files_recoverable(self):
        self.interrupt()
        before = {str(p.relative_to(self.orphan)):p.read_bytes() for p in self.orphan.rglob('*') if p.is_file()}
        with patch.object(installer, 'payload', return_value=(self.files, self.version)):
            review = installer.plan(self.prefix, 'recover-update')['review']
            with patch.object(installer, 'atomic_manifest', side_effect=OSError('interrupted again')):
                with self.assertRaises(OSError): installer.apply(self.prefix, 'recover-update', review)
            self.assertEqual(installer.load(self.prefix)[0]['active'], self.first['release'])
            self.assertEqual(before, {str(p.relative_to(self.orphan)):p.read_bytes() for p in self.orphan.rglob('*') if p.is_file()})
            self.apply('recover-update')
