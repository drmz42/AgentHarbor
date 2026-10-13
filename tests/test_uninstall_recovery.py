import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import install as installer


class UninstallRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.prefix = self.base / 'installed'
        preview = installer.plan(self.prefix, 'install')
        installer.apply(self.prefix, 'install', preview['review'])
        self.manifest, _ = installer.load(self.prefix)
        self.note = self.prefix / 'releases' / self.manifest['active'] / 'owner-notes.txt'
        self.note.write_bytes(b'Unique owner data')
        self.project = self.base / 'project.sqlite'
        self.project.write_bytes(b'Unrelated project state')

    def interrupt(self, operation='uninstall', after_manifest=False):
        review = installer.plan(self.prefix, operation)['review']
        unlink = Path.unlink
        removed = []
        def partial(path, *args, **kwargs):
            if str(path.relative_to(self.prefix)) in self.manifest['files']:
                if not after_manifest and len(removed) == 2:
                    raise OSError('Injected owned-file removal interruption')
                removed.append(str(path))
            result = unlink(path, *args, **kwargs)
            if after_manifest and path == self.prefix / 'manifest.json':
                raise OSError('Injected interruption after manifest removal')
            return result
        with patch.object(Path, 'unlink', partial), self.assertRaises(OSError):
            installer.apply(self.prefix, operation, review)
        self.assertTrue((self.prefix / installer.UNINSTALL_JOURNAL).is_file())
        return removed

    def recover(self):
        plan = installer.plan(self.prefix, 'recover-uninstall')
        result = installer.apply(self.prefix, 'recover-uninstall', plan['review'])
        self.assertTrue(result['recovery_complete'])
        self.assertEqual(self.note.read_bytes(), b'Unique owner data')
        self.assertEqual(self.project.read_bytes(), b'Unrelated project state')
        self.assertFalse((self.prefix / installer.UNINSTALL_JOURNAL).exists())
        self.assertFalse((self.prefix / 'manifest.json').exists())
        return result

    def snapshot(self):
        return {str(p.relative_to(self.prefix)): (p.read_bytes(), p.stat().st_mtime_ns)
                for p in self.prefix.rglob('*') if p.is_file()}

    def test_partial_uninstall_read_only_review_and_exact_resume(self):
        self.interrupt()
        before = self.snapshot()
        plan = installer.plan(self.prefix, 'recover-uninstall')
        self.assertEqual(before, self.snapshot())
        self.assertLess(len(plan['recovery']['remaining']), len(self.manifest['files']))
        for operation in ('update', 'uninstall', 'recover-update'):
            with self.assertRaises(ValueError):
                installer.plan(self.prefix, operation)
        self.recover()

    def test_missing_original_manifest_is_recovered_only_from_journal(self):
        self.interrupt(after_manifest=True)
        self.assertFalse((self.prefix / 'manifest.json').exists())
        self.assertEqual(installer.plan(self.prefix, 'recover-uninstall')['recovery']['remaining'], [])
        self.recover()

    def test_second_interruption_still_has_authority_and_preserves_unknowns(self):
        self.interrupt()
        self.interrupt('recover-uninstall')
        self.recover()

    def test_changed_surviving_owned_file_refuses_before_any_new_deletion(self):
        self.interrupt()
        plan = installer.plan(self.prefix, 'recover-uninstall')
        path = self.prefix / plan['recovery']['remaining'][0]
        path.write_bytes(b'Owner changed managed file')
        before = self.snapshot()
        with self.assertRaises(ValueError):
            installer.plan(self.prefix, 'recover-uninstall')
        self.assertEqual(before, self.snapshot())

    def test_recovery_token_binds_present_missing_set(self):
        self.interrupt()
        plan = installer.plan(self.prefix, 'recover-uninstall')
        (self.prefix / plan['recovery']['remaining'][0]).unlink()
        before = self.snapshot()
        with self.assertRaises(ValueError):
            installer.apply(self.prefix, 'recover-uninstall', plan['review'])
        self.assertEqual(before, self.snapshot())
        self.recover()

    def test_changed_manifest_or_missing_journal_never_infers_authority(self):
        self.interrupt()
        path = self.prefix / 'manifest.json'
        original = path.read_bytes()
        path.write_bytes(original + b' ')
        with self.assertRaises(ValueError):
            installer.plan(self.prefix, 'recover-uninstall')
        path.write_bytes(original)
        (self.prefix / installer.UNINSTALL_JOURNAL).unlink()
        before = self.snapshot()
        with self.assertRaises((ValueError, OSError)):
            installer.plan(self.prefix, 'recover-uninstall')
        self.assertEqual(before, self.snapshot())

    def test_journal_symlink_hardlink_permissions_and_relocation_refused(self):
        self.interrupt()
        journal = self.prefix / installer.UNINSTALL_JOURNAL
        raw = journal.read_bytes()
        journal.chmod(0o644)
        with self.assertRaises(ValueError): installer.plan(self.prefix, 'recover-uninstall')
        journal.chmod(0o600)
        alias = self.base / 'linked-journal'
        os.link(journal, alias)
        with self.assertRaises(ValueError): installer.plan(self.prefix, 'recover-uninstall')
        alias.unlink()
        journal.unlink()
        journal.symlink_to(alias)
        alias.write_bytes(raw)
        with self.assertRaises(ValueError): installer.plan(self.prefix, 'recover-uninstall')
        journal.unlink()
        journal.write_bytes(raw)
        journal.chmod(0o600)
        moved = self.base / 'moved-installation'
        self.prefix.rename(moved)
        with self.assertRaises(ValueError): installer.plan(moved, 'recover-uninstall')

    def test_unsupported_journal_cannot_claim_an_unknown_file(self):
        self.interrupt()
        journal = self.prefix / installer.UNINSTALL_JOURNAL
        record = json.loads(journal.read_bytes())
        forged = json.loads(record['manifest_raw'])
        forged['files']['owner-notes.txt'] = installer.digest(b'Unique owner data')
        record['manifest_raw'] = json.dumps(forged)
        record['manifest_sha256'] = installer.digest(record['manifest_raw'].encode())
        journal.write_text(json.dumps(record))
        before = self.snapshot()
        with self.assertRaises(ValueError): installer.plan(self.prefix, 'recover-uninstall')
        self.assertEqual(before, self.snapshot())

    def test_unjournaled_legacy_partial_uninstall_remains_refused(self):
        (self.prefix / next(iter(self.manifest['files']))).unlink()
        before = self.snapshot()
        with self.assertRaises((ValueError, OSError)): installer.plan(self.prefix, 'recover-uninstall')
        with self.assertRaises(ValueError): installer.plan(self.prefix, 'uninstall')
        self.assertEqual(before, self.snapshot())

    def test_cli_recovery_is_explicit_reviewed_and_reports_no_file_contents(self):
        self.interrupt()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = installer.main(['preview', '--prefix', str(self.prefix), '--operation', 'recover-uninstall'])
        self.assertEqual(status, 0)
        plan = json.loads(out.getvalue())
        self.assertNotIn('Unique owner data', out.getvalue())
        self.assertNotIn('manifest_raw', out.getvalue())
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(installer.main(['apply', '--prefix', str(self.prefix), '--operation',
                                           'recover-uninstall', '--review', plan['review']]), 0)
        self.assertEqual(self.note.read_bytes(), b'Unique owner data')

    def test_unknown_state_and_retained_releases_are_not_selected_as_owned(self):
        unknown = self.prefix / 'releases' / ('f' * 64) / 'state.sqlite3'
        unknown.parent.mkdir()
        unknown.write_bytes(b'Unique abandoned source or state')
        self.interrupt()
        self.recover()
        self.assertEqual(unknown.read_bytes(), b'Unique abandoned source or state')

    def test_journal_write_failure_never_starts_owned_file_removal(self):
        review = installer.plan(self.prefix, 'uninstall')['review']
        before = self.snapshot()
        write = installer.write_file
        def interrupted(path, data, mode=0o600):
            if path.name == installer.UNINSTALL_JOURNAL:
                path.write_bytes(b'{"schema":')
                path.chmod(0o600)
                raise OSError('Injected journal write failure')
            return write(path, data, mode)
        with patch.object(installer, 'write_file', interrupted), self.assertRaises(OSError):
            installer.apply(self.prefix, 'uninstall', review)
        after = self.snapshot()
        self.assertEqual({k: v for k, v in after.items() if k != installer.UNINSTALL_JOURNAL}, before)
        with self.assertRaises(ValueError): installer.plan(self.prefix, 'recover-uninstall')

    def test_failure_removing_journal_remains_explicitly_recoverable(self):
        review = installer.plan(self.prefix, 'uninstall')['review']
        unlink = Path.unlink
        def interrupted(path, *args, **kwargs):
            if path.name == installer.UNINSTALL_JOURNAL:
                raise OSError('Injected final journal removal failure')
            return unlink(path, *args, **kwargs)
        with patch.object(Path, 'unlink', interrupted), self.assertRaises(OSError):
            installer.apply(self.prefix, 'uninstall', review)
        self.assertEqual(installer.plan(self.prefix, 'recover-uninstall')['recovery']['remaining'], [])
        self.recover()

    def test_foreign_readable_prefix_refuses_before_journal_or_deletion(self):
        self.prefix.chmod(0o755)
        before = self.snapshot()
        with self.assertRaises(ValueError): installer.plan(self.prefix, 'uninstall')
        self.assertEqual(before, self.snapshot())


if __name__ == '__main__':
    unittest.main()
