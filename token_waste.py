"""Weekly token-waste report: snapshot `codeburn optimize --json`, compare with the previous week, write a digest.

Report only: nothing here applies a fix (`codeburn optimize --apply` is never called). A snapshot keeps aggregates
and finding titles, never explanations, prompts, file paths or session ids. `snapshot` runs once per account, as that
account (a user's session logs live in their own home); `digest` merges the latest snapshot of every account.
Estimated savings are codeburn's own model and are labelled as such; "measured" ones come from observed cache data.
"""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess
import sys

SCHEMA = 1
KEEP = 26                      # snapshots kept per account (about half a year of weekly runs)
MAX_RAW = 4_000_000            # bytes of codeburn output accepted
ACCOUNT = re.compile(r'^[a-z_][a-z0-9_-]{0,31}$')
DATE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
MIN_GAP, MAX_GAP = 4, 10       # days between a snapshot and the one it is compared with
GRADE_ORDER = 'ABCDEF'

TEXT = {
    'en': {
        'title': 'Agent token-waste report', 'week': 'as of', 'total': 'Total', 'prev': 'vs previous week', 'partial': 'first report for',
        'first': 'first report, nothing to compare', 'save': 'Possible savings', 'measured': 'of it measured',
        'grade': 'grade', 'new': 'new findings', 'gone': 'gone', 'none': 'none', 'account': 'Account',
        'cost': 'Cost', 'sessions': 'Sessions', 'findings': 'Findings', 'estimate': 'Savings are codeburn estimates; '
        '"measured" is derived from observed cache use. Nothing was changed automatically.',
        'missing': 'No snapshot this week', 'sev': 'Severity', 'class': 'Class', 'usd': 'USD',
        'up': 'up', 'down': 'down',
    },
    'ru': {
        'title': 'Отчёт о расходе токенов агентов', 'week': 'на', 'total': 'Всего', 'prev': 'к прошлой неделе', 'partial': 'первый отчёт у',
        'first': 'первый отчёт, сравнивать не с чем', 'save': 'Возможная экономия', 'measured': 'из них измерено',
        'grade': 'оценка', 'new': 'новые находки', 'gone': 'ушли', 'none': 'нет', 'account': 'Аккаунт',
        'cost': 'Расход', 'sessions': 'Сессий', 'findings': 'Находок', 'estimate': 'Экономия — оценка codeburn; '
        '«измерено» считается по реальному использованию кэша. Автоматически ничего не менялось.',
        'missing': 'Снимка за эту неделю нет', 'sev': 'Важность', 'class': 'Класс', 'usd': 'USD',
        'up': 'рост', 'down': 'снижение',
    },
}


def clean(text, limit=160):
    return re.sub(r'[\x00-\x1f\x7f]', ' ', str(text))[:limit].strip()


def number(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def run_codeburn(binary, period='week', timeout=240, environment=None):
    """Run `codeburn optimize --json` (report only) and return its parsed output."""
    command = [str(binary), 'optimize', '--period', period, '--json']
    env = dict(os.environ)
    env.update(environment or {})
    done = subprocess.run(command, capture_output=True, timeout=timeout, env=env, check=False)
    if done.returncode != 0 or len(done.stdout) > MAX_RAW:
        raise ValueError('codeburn optimize failed or produced oversized output (exit %s)' % done.returncode)
    data = json.loads(done.stdout)
    if not isinstance(data, dict) or not isinstance(data.get('summary'), dict) or not isinstance(data.get('findings'), list):
        raise ValueError('codeburn output has an unexpected shape')
    return data


def snapshot(raw, account, today=None):
    """Reduce codeburn output to aggregates; drops explanations, paths, fix texts and session ids."""
    if not ACCOUNT.match(account or ''):
        raise ValueError('Invalid account name')
    summary, period = raw['summary'], raw.get('period') or {}
    findings = []
    for item in raw['findings'][:50]:
        if not isinstance(item, dict) or not item.get('id'):
            continue
        findings.append({'id': clean(item['id'], 80), 'title': clean(item.get('title', '')),
                         'severity': clean(item.get('severity', ''), 16), 'class': clean(item.get('class', ''), 16),
                         'basis': clean(item.get('basis', ''), 16),
                         'savings_usd': round(number(item.get('estimatedSavingsUSD')), 2)})
    return {'schema': SCHEMA, 'account': account, 'date': (today or dt.date.today()).isoformat(),
            'period': {'label': clean(period.get('label', ''), 40), 'start': clean(period.get('start', ''), 32),
                       'end': clean(period.get('end', ''), 32)},
            'grade': clean(summary.get('healthGrade', '?'), 2), 'score': int(number(summary.get('healthScore'))),
            'cost_usd': round(number(summary.get('periodCostUSD')), 2), 'sessions': int(number(summary.get('sessions'))),
            'calls': int(number(summary.get('calls'))),
            'savings_usd': round(number(summary.get('potentialSavingsCostUSD')), 2),
            'savings_percent': round(number(summary.get('potentialSavingsPercent')), 1),
            'measured_savings_usd': round(number(summary.get('measuredSavingsUSD')), 2),
            'findings': findings}


def account_dir(base, account):
    if not ACCOUNT.match(account or ''):
        raise ValueError('Invalid account name')
    return Path(base) / account


def save(base, snap):
    target_dir = account_dir(base, snap['account'])
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / (snap['date'] + '.json')
    temporary = target.with_name('.%s.%d.tmp' % (target.name, os.getpid()))
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
    with os.fdopen(descriptor, 'w') as handle:
        json.dump(snap, handle, indent=1, sort_keys=True)
    os.replace(temporary, target)
    for old in sorted(p for p in target_dir.iterdir() if DATE.match(p.stem) and p.suffix == '.json')[:-KEEP]:
        old.unlink()                  # only this tool's own dated snapshot files, oldest beyond the retention
    return target


def load_all(base, account):
    directory = account_dir(base, account)
    if not directory.is_dir():
        return []
    found = []
    for path in sorted(directory.glob('*.json')):
        if not DATE.match(path.stem) or path.is_symlink():
            continue
        try:
            data = json.loads(path.read_text()[:MAX_RAW])
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get('schema') == SCHEMA and data.get('account') == account:
            found.append(data)
    return found


def previous_of(history, current):
    day = dt.date.fromisoformat(current['date'])
    best = None
    for item in history:
        gap = (day - dt.date.fromisoformat(item['date'])).days
        if MIN_GAP <= gap <= MAX_GAP and (best is None or item['date'] > best['date']):
            best = item
    return best


def compare(previous, current):
    """Week-over-week deltas; `previous` may be None for a first report."""
    if previous is None:
        return {'first': True, 'grade_change': None, 'new': [f['id'] for f in current['findings']], 'gone': []}
    before, after = {f['id'] for f in previous['findings']}, {f['id'] for f in current['findings']}
    old_cost = previous['cost_usd']
    return {'first': False, 'cost_delta': round(current['cost_usd'] - old_cost, 2),
            'cost_percent': round((current['cost_usd'] - old_cost) * 100 / old_cost, 1) if old_cost else None,
            'score_delta': current['score'] - previous['score'],
            'grade_change': None if previous['grade'] == current['grade'] else [previous['grade'], current['grade']],
            'new': sorted(after - before), 'gone': sorted(before - after)}


def money(value):
    return '$%.0f' % value if abs(value) >= 100 else '$%.2f' % value


def signed(delta, percent, words):
    arrow = words['up'] if delta > 0 else words['down']
    return '%s %s%s' % (arrow, money(abs(delta)), '' if percent is None else ' (%+.0f%%)' % percent)


def build_digest(base, accounts, lang='ru', today=None):
    """Return {'text': short Telegram text, 'markdown': full KB page, 'accounts': [...]}."""
    words = TEXT[lang]
    rows, week = [], None
    for account in accounts:
        history = load_all(base, account)
        current = history[-1] if history else None
        if current is None:
            rows.append({'account': account, 'missing': True})
            continue
        week = max(week or current['date'], current['date'])
        rows.append({'account': account, 'snap': current, 'diff': compare(previous_of(history[:-1], current), current)})
    have = [r for r in rows if not r.get('missing')]
    total = round(sum(r['snap']['cost_usd'] for r in have), 2)
    saving = round(sum(r['snap']['savings_usd'] for r in have), 2)
    measured = round(sum(r['snap']['measured_savings_usd'] for r in have), 2)
    comparable = [r for r in have if not r['diff']['first']]
    previous_total = round(sum(r['snap']['cost_usd'] - r['diff']['cost_delta'] for r in comparable), 2)
    line = '%s: %s' % (words['total'], money(total))
    if comparable and len(comparable) == len(have):
        change = round(sum(r['diff']['cost_delta'] for r in comparable), 2)
        line += ', %s %s' % (signed(change, change * 100 / previous_total if previous_total else None, words), words['prev'])
    elif comparable:
        line += ' (%s: %s)' % (words['partial'], ', '.join(r['account'] for r in have if r['diff']['first']))
    else:
        line += ' (%s)' % words['first']
    short = ['%s (%s %s)' % (words['title'], words['week'], week or '-'), line,
             '%s: %s, %s %s' % (words['save'], money(saving), words['measured'], money(measured))]
    table = ['| %s | %s | %s | %s | %s |' % (words['account'], words['cost'], words['grade'], words['sessions'], words['findings']),
             '|---|---:|:---:|---:|---:|']
    notes = []
    for row in rows:
        if row.get('missing'):
            short.append('• %s: %s' % (row['account'], words['missing']))
            table.append('| %s | - | - | - | %s |' % (row['account'], words['missing']))
            continue
        snap, diff = row['snap'], row['diff']
        delta = '' if diff['first'] else ', ' + signed(diff['cost_delta'], diff['cost_percent'], words)
        grade = snap['grade'] if not diff['grade_change'] else '%s→%s' % tuple(diff['grade_change'])
        short.append('• %s: %s%s, %s %s' % (row['account'], money(snap['cost_usd']), delta, words['grade'], grade))
        table.append('| %s | %s%s | %s | %d | %d |' % (row['account'], money(snap['cost_usd']), delta, grade,
                                                      snap['sessions'], len(snap['findings'])))
        titles = {f['id']: f['title'] for f in snap['findings']}
        if diff['new'] and not diff['first']:
            short.append('   %s: %s' % (words['new'], '; '.join(titles.get(i, i) for i in diff['new'][:3])))
        notes.append('### %s\n\n%s: %s; %s: %s\n' % (
            row['account'], words['new'], ', '.join(diff['new']) or words['none'], words['gone'], ', '.join(diff['gone']) or words['none']))
        notes.append('| %s | %s | %s | %s |\n|---|---|---|---:|\n%s\n' % (
            'Finding', words['sev'], words['class'], words['usd'],
            '\n'.join('| %s | %s | %s/%s | %.0f |' % (f['title'].replace('|', '/'), f['severity'], f['class'], f['basis'], f['savings_usd'])
                      for f in snap['findings']) or '| - | | | |'))
    markdown = '# %s\n\n%s %s. %s\n\n%s\n\n%s\n\n%s\n\n_%s_\n' % (
        words['title'], words['week'], week or '-', line, '\n'.join(table), '\n'.join(short[2:3]), '\n'.join(notes), words['estimate'])
    return {'text': '\n'.join(short), 'markdown': markdown, 'week': week, 'accounts': [r['account'] for r in rows],
            'total_usd': total}


def configure(sub):
    snap = sub.add_parser('snapshot', help='run codeburn optimize (report only) for one account and store its snapshot')
    snap.add_argument('--account', required=True)
    snap.add_argument('--dir', type=Path, required=True)
    snap.add_argument('--codeburn', default='codeburn')
    snap.add_argument('--period', default='week', choices=('week', '30days', 'month'))
    snap.add_argument('--timeout', type=int, default=240)
    snap.add_argument('--env', action='append', default=[], metavar='NAME=VALUE', help='extra environment for codeburn')
    digest = sub.add_parser('digest', help='merge the latest snapshots of the given accounts into a digest')
    digest.add_argument('--dir', type=Path, required=True)
    digest.add_argument('--account', action='append', required=True)
    digest.add_argument('--lang', choices=sorted(TEXT), default='ru')
    digest.add_argument('--text-out', type=Path)
    digest.add_argument('--markdown-out', type=Path)


def write_private(path, text):
    temporary = path.with_name('.%s.%d.tmp' % (path.name, os.getpid()))
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
    with os.fdopen(descriptor, 'w') as handle:
        handle.write(text)
    os.replace(temporary, path)


def execute(args):
    if args.action == 'snapshot':
        extra = dict(item.split('=', 1) for item in args.env if '=' in item)
        raw = run_codeburn(args.codeburn, args.period, args.timeout, extra)
        snap = snapshot(raw, args.account)
        path = save(args.dir, snap)
        return {'saved': str(path), 'account': snap['account'], 'cost_usd': snap['cost_usd'],
                'grade': snap['grade'], 'findings': len(snap['findings'])}
    result = build_digest(args.dir, args.account, args.lang)
    for target, key in ((args.text_out, 'text'), (args.markdown_out, 'markdown')):
        if target:
            write_private(target, result[key])
    return {k: result[k] for k in ('week', 'accounts', 'total_usd')} | {'text': result['text']}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    configure(parser.add_subparsers(dest='action', required=True))
    args = parser.parse_args(argv)
    try:
        print(json.dumps(execute(args), ensure_ascii=False, indent=1))
        return 0
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(json.dumps({'error': str(exc) if isinstance(exc, ValueError) else type(exc).__name__}))
        return 1


if __name__ == '__main__':
    sys.exit(main())
