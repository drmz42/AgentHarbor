import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import systemd_acceptance as acceptance


class SystemdHarnessTests(unittest.TestCase):
    def test_failed_payload_is_never_accepted(self):
        result = subprocess.CompletedProcess([], 1, json.dumps({'state': 'finished', 'exit_code': 1}), '')
        with self.assertRaises(AssertionError):
            acceptance.receipt(result)

    def test_unconfirmed_unit_is_never_accepted(self):
        result = subprocess.CompletedProcess([], 0, json.dumps({'state': 'needs-review'}), '')
        with self.assertRaises(AssertionError):
            acceptance.receipt(result)

    def test_explicit_disposable_acknowledgement_required(self):
        with self.assertRaises(SystemExit):
            acceptance.main(['--output', '/unused/report.json'])

    def test_existing_evidence_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / 'report.json'
            file.write_text('original evidence')
            with self.assertRaises(SystemExit):
                acceptance.main(['--disposable-host', '--output', str(file)])
            self.assertEqual(file.read_text(), 'original evidence')

    def test_cleanup_rejects_foreign_unit_identity(self):
        with patch.object(acceptance.subprocess, 'run') as command:
            with self.assertRaises(AssertionError):
                acceptance.cleanup_units([{'unit': 'unrelated.service'}])
            command.assert_not_called()

    def test_cleanup_stops_only_exact_recorded_active_unit(self):
        unit = 'agentharbor-' + 'a'*32 + '.service'
        with patch.object(acceptance.subprocess, 'run', side_effect=[
            subprocess.CompletedProcess([], 0, 'LoadState=loaded\nActiveState=active\n', ''),
            subprocess.CompletedProcess([], 0)]) as command:
            acceptance.cleanup_units([{'unit': unit}])
        self.assertEqual(command.call_args_list[1].args[0], ['systemctl', '--user', 'stop', unit])


if __name__ == '__main__':
    unittest.main()
