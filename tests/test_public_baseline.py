import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import release_upgrade


class PublicBaselineTests(unittest.TestCase):
    def test_source_only_baseline_works_without_private_git_history(self):
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary)
            with patch('release_upgrade.subprocess.check_output', side_effect=AssertionError('No Git history needed')):
                identity = release_upgrade.export_baseline(destination)
            self.assertEqual(identity, release_upgrade.BASELINE_ARCHIVE_SHA256)
            self.assertTrue((destination / 'install.py').is_file())
            self.assertFalse((destination / '.git').exists())
            self.assertEqual(hashlib.sha256(release_upgrade.BASELINE_ARCHIVE.read_bytes()).hexdigest(), identity)

    def test_changed_baseline_is_refused_before_extracting(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / 'changed.tar'
            archive.write_bytes(b'changed')
            destination = root / 'destination'
            destination.mkdir()
            with patch.object(release_upgrade, 'BASELINE_ARCHIVE', archive):
                with self.assertRaisesRegex(ValueError, 'checksum changed'):
                    release_upgrade.export_baseline(destination)
            self.assertEqual(list(destination.iterdir()), [])
