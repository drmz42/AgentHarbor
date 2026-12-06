import contextlib
import datetime as dt
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah
import token_waste as waste


def raw(cost=100.0, grade='C', score=60, findings=None, saving=20.0, measured=5.0):
    findings = [{'id': 'reread', 'title': 'Claude is re-reading the same files', 'severity': 'high', 'class': 'nudge',
                 'basis': 'estimated', 'estimatedSavingsUSD': 12.5,
                 'explanation': 'SECRET-PATH /srv/private/x.py', 'fix': {'text': 'paste this'}}] if findings is None else findings
    return {'period': {'label': 'Last 7 Days', 'start': '2026-11-28', 'end': '2026-12-05'},
            'summary': {'healthGrade': grade, 'healthScore': score, 'periodCostUSD': cost, 'sessions': 10, 'calls': 200,
                        'potentialSavingsCostUSD': saving, 'potentialSavingsPercent': 20.0, 'measuredSavingsUSD': measured},
            'findings': findings}


def snap(account, day, **kwargs):
    return waste.snapshot(raw(**kwargs), account, dt.date.fromisoformat(day))


class TokenWasteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)

    def test_snapshot_drops_private_text(self):
        data = snap('alice', '2026-12-05')
        text = json.dumps(data)
        self.assertNotIn('SECRET-PATH', text)
        self.assertNotIn('paste this', text)
        self.assertEqual(data['findings'][0]['savings_usd'], 12.5)
        self.assertEqual(data['cost_usd'], 100.0)

    def test_account_name_is_validated(self):
        for name in ('../x', 'A b', '', 'a/b'):
            with self.assertRaises(ValueError):
                waste.snapshot(raw(), name)

    def test_save_is_private_atomic_and_pruned(self):
        start = dt.date(2026, 1, 1)
        for week in range(waste.KEEP + 3):
            waste.save(self.base, snap('alice', (start + dt.timedelta(days=7 * week)).isoformat()))
        files = sorted((self.base / 'alice').glob('*.json'))
        self.assertEqual(len(files), waste.KEEP)
        self.assertEqual(files[0].stem, (start + dt.timedelta(days=21)).isoformat())
        self.assertFalse(stat.S_IMODE(files[0].stat().st_mode) & 0o027)
        self.assertEqual([p for p in (self.base / 'alice').iterdir() if p.name.startswith('.')], [])

    def test_compare_week_over_week(self):
        old = snap('alice', '2026-11-28', cost=100, grade='C', score=60)
        new = snap('alice', '2026-12-05', cost=150, grade='D', score=40, findings=[
            {'id': 'cache', 'title': 'Cache writes', 'severity': 'medium', 'class': 'nudge', 'basis': 'measured',
             'estimatedSavingsUSD': 3}])
        diff = waste.compare(old, new)
        self.assertEqual((diff['cost_delta'], diff['cost_percent'], diff['score_delta']), (50.0, 50.0, -20))
        self.assertEqual(diff['grade_change'], ['C', 'D'])
        self.assertEqual((diff['new'], diff['gone']), (['cache'], ['reread']))
        self.assertTrue(waste.compare(None, new)['first'])

    def test_previous_needs_a_weekly_gap(self):
        current = snap('alice', '2026-12-05')
        history = [snap('alice', d) for d in ('2026-12-03', '2026-11-28', '2026-11-10')]
        self.assertEqual(waste.previous_of(history, current)['date'], '2026-11-28')
        self.assertIsNone(waste.previous_of([snap('alice', '2026-12-04')], current))

    def test_digest_first_run_then_comparison_and_missing_account(self):
        waste.save(self.base, snap('alice', '2026-12-05', cost=120))
        first = waste.build_digest(self.base, ['alice', 'bob'], 'ru')
        self.assertIn('сравнивать не с чем', first['text'])
        self.assertIn('bob: Снимка за эту неделю нет', first['text'])
        waste.save(self.base, snap('alice', '2026-11-28', cost=100))
        waste.save(self.base, snap('bob', '2026-12-05', cost=50, grade='A'))
        second = waste.build_digest(self.base, ['alice', 'bob'], 'en')
        self.assertEqual(second['total_usd'], 170.0)
        self.assertIn('Total: $170 (first report for: bob)', second['text'])
        self.assertIn('• alice: $120, up $20.00 (+20%)', second['text'])
        self.assertIn('| alice |', second['markdown'])
        self.assertNotIn('SECRET-PATH', second['markdown'])

    def test_run_codeburn_reports_failure_and_bad_shape(self):
        script = self.base / 'cb.py'
        script.write_text('#!/usr/bin/env python3\nimport sys, json\nprint(json.dumps({"x": 1}) if "--json" in sys.argv else "")\n')
        script.chmod(0o755)
        with self.assertRaises(ValueError):
            waste.run_codeburn(script)
        script.write_text('#!/usr/bin/env python3\nimport sys\nsys.exit(3)\n')
        with self.assertRaises(ValueError):
            waste.run_codeburn(script)
        script.write_text('#!/usr/bin/env python3\nimport sys, json\nassert sys.argv[1:] == ["optimize","--period","week","--json"]\n'
                          'print(json.dumps(%r))\n' % raw())
        self.assertEqual(waste.run_codeburn(script)['summary']['healthGrade'], 'C')

    def test_cli_never_applies_fixes_and_writes_outputs(self):
        script = self.base / 'cb.py'
        script.write_text('#!/usr/bin/env python3\nimport sys, json\nassert "--apply" not in sys.argv\nprint(json.dumps(%r))\n' % raw())
        script.chmod(0o755)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ah.main(['--project', str(self.base), 'waste', 'snapshot', '--account', 'alice', '--dir', str(self.base / 'd'),
                            '--codeburn', str(script)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())['grade'], 'C')
        text, markdown = self.base / 'digest.txt', self.base / 'digest.md'
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ah.main(['--project', str(self.base), 'waste', 'digest', '--dir', str(self.base / 'd'), '--account', 'alice',
                            '--text-out', str(text), '--markdown-out', str(markdown)])
        self.assertEqual(code, 0)
        self.assertIn('alice', text.read_text())
        self.assertTrue(markdown.read_text().startswith('# '))

    def test_standalone_main_reports_errors_as_json(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = waste.main(['snapshot', '--account', 'BAD NAME', '--dir', str(self.base), '--codeburn', '/nonexistent'])
        self.assertEqual(code, 1)
        self.assertIn('error', json.loads(out.getvalue()))


if __name__ == '__main__':
    unittest.main()
