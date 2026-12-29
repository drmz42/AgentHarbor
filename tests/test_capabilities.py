import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor
import capabilities
import install


class CapabilityTests(unittest.TestCase):
    def test_catalog_has_unique_ids_and_install_options_match(self):
        items = capabilities.CAPABILITY_CATALOG
        self.assertEqual(len({item['id'] for item in items}), len(items))
        self.assertEqual(set(install.OPTIONS), {item['id'] for item in items if item['installable']})

    def test_cli_catalog_is_read_only_and_reports_resource_requirements(self):
        with tempfile.TemporaryDirectory() as directory:
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                status = agentharbor.main(['--project', directory, 'capabilities', 'list'])
            self.assertEqual(status, 0)
            report = json.loads(stream.getvalue())
            self.assertEqual(report['schema'], 1)
            ids = {item['id'] for item in report['capabilities']}
            self.assertIn('resource-guard', ids)
            self.assertIn('acceptance', ids)
            self.assertFalse((Path(directory) / '.agentharbor').exists())

    def test_show_requires_a_known_capability(self):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            status = agentharbor.main(['capabilities', 'show', 'acceptance'])
        self.assertEqual(status, 0)
        self.assertEqual(json.loads(stream.getvalue())['id'], 'acceptance')
