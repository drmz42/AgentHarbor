"""Measured context cost, Codex usage import and installed-runtime update checks.

Token figures from instruction files are labeled estimates (characters / 4, no
tokenizer). Session figures come from harness records. Nothing here changes an
installation; update checks print the reviewed installer command to run.
"""
import json
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
import time

import operator_reports

FRONTMATTER = re.compile(r'\A---\n(.*?)\n---\n', re.S)
MAX_SESSION_FILES = 2000
MAX_SESSION_BYTES = 64 * 1024 * 1024


def estimate(text):
    return (len(text) + 3) // 4


def read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 2 * 1024 * 1024:
        return None
    return path.read_text(encoding='utf-8', errors='replace')


HARNESSES = {'claude-code': (('CLAUDE.md', '.claude/CLAUDE.md'), '.claude/skills'),
             'codex': (('AGENTS.md',), '.agents/skills'),
             'gemini': (('GEMINI.md',), None)}


def skill_costs(root, directory):
    rows = []
    for skill in sorted((root / directory).glob('*/SKILL.md'))[:200] if directory else []:
        text = read(skill)
        if text is None:
            continue
        header = FRONTMATTER.match(text)
        head = estimate(header.group(1)) if header else 0
        rows.append({'path': skill.relative_to(root).as_posix(), 'always_estimate': head,
                     'on_invoke_estimate': estimate(text) - head})
    return rows


def instruction_cost(root, name):
    text = read(root / name)
    if text is None:
        return None
    imports = [i for i in re.findall(r'^@(\S+)$', text, re.M)[:10]
               if (root / i).resolve().is_relative_to(root)]  # Claude Code @file imports load too
    return {'path': name, 'always_estimate': estimate(text) + sum(estimate(read(root / i) or '') for i in imports),
            'imports': imports}


def context(root, database):
    harnesses = {}
    for harness, (names, skills_dir) in HARNESSES.items():
        files = [c for c in (instruction_cost(root, n) for n in names) if c]
        skills = skill_costs(root, skills_dir)
        if not files and not skills:
            continue
        harnesses[harness] = {
            'always_on_estimate': sum(f['always_estimate'] for f in files + skills),
            'skills_on_invoke_estimate': sum(s['on_invoke_estimate'] for s in skills),
            'instructions': files, 'skill_count': len(skills),
            'largest_skills': sorted(skills, key=lambda s: -s['on_invoke_estimate'])[:5]}
    result = {'harnesses': harnesses, 'measured': None,
              'note': 'Estimates use characters/4 per harness. Harness system prompts, plugins and tool schemas '
                      'are not included; use measured session figures for real cost.'}
    try:
        db = database(root)
    except ValueError:
        return result
    try:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='session_usage'").fetchone():
            return result
        since = int(time.time()) - 30 * 86400
        rows = [dict(r) for r in db.execute('SELECT * FROM session_usage WHERE ended>=? '
                                             'ORDER BY ended DESC,session LIMIT 5001', (since,))]
        truncated = len(rows) > 5000
        rows = rows[:5000]
        done = {r[0] for r in db.execute("SELECT DISTINCT id FROM events WHERE action='done' AND created>=?", (since,))}
    finally:
        db.close()
    if rows:
        context_in = [r['input'] + r['cache_write'] + r['cache_read'] for r in rows]
        per_task = {}
        for row in rows:
            for task in json.loads(row['tasks']):
                if task in done:
                    per_task[task] = per_task.get(task, 0) + row['output'] + row['input'] + row['cache_write']
        result['measured'] = {
            'days': 30, 'sessions': len(rows), 'truncated': truncated,
            'multi_task_sessions': sum(len(json.loads(r['tasks'])) > 1 for r in rows),
            'attribution': 'Each linked task receives the entire session. Do not sum costs across tasks.',
            'by_harness': dict(sorted(
                {h: sum(r['harness'] == h for r in rows) for h in {r['harness'] for r in rows}}.items())),
            'median_context_tokens_per_session': int(statistics.median(context_in)),
            'median_output_tokens_per_session': int(statistics.median(r['output'] for r in rows)),
            'cache_read_share': round(sum(r['cache_read'] for r in rows) / max(1, sum(context_in)), 3),
            'completed_tasks_with_usage': len(per_task),
            'median_uncached_tokens_per_completed_task': int(statistics.median(per_task.values())) if per_task else None}
    return result


def codex_session(path):
    """Return (session_id, cwd, model, totals, ended) from a Codex rollout JSONL, or None."""
    meta, model, totals, ended = None, None, None, None
    with path.open(encoding='utf-8', errors='replace') as handle:
        for line in handle:
            if '"session_meta"' not in line and '"token_count"' not in line and '"turn_context"' not in line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            payload = record.get('payload') if isinstance(record, dict) else None
            if not isinstance(payload, dict):
                continue
            if record.get('type') == 'session_meta':
                meta = payload
            elif record.get('type') == 'turn_context':
                model = payload.get('model') or model
            elif payload.get('type') == 'token_count' and isinstance(payload.get('info'), dict):
                usage = payload['info'].get('total_token_usage')
                if isinstance(usage, dict):
                    totals, ended = usage, record.get('timestamp')
    if not meta or not totals:
        return None
    return meta.get('id') or meta.get('session_id'), meta.get('cwd'), model, totals, ended


def import_codex(root, sessions_dir, days):
    sessions_dir = Path(sessions_dir).expanduser().resolve()
    if not sessions_dir.is_dir():
        raise ValueError('Codex sessions directory not found (usually ~/.codex/sessions)')
    since = time.time() - days * 86400
    paths = sorted((p for p in sessions_dir.rglob('*.jsonl') if p.is_file() and not p.is_symlink()
                    and p.stat().st_mtime >= since and p.stat().st_size <= MAX_SESSION_BYTES),
                   key=lambda p: p.stat().st_mtime, reverse=True)[:MAX_SESSION_FILES]
    workspaces = [root]
    db = operator_reports.usage_database(root)
    try:
        workspaces += [Path(r[0]) for r in db.execute('SELECT path FROM workspaces')]
        imported = skipped = 0
        with db:
            operator_reports.usage_tables(db)
            for path in paths:
                parsed = codex_session(path)
                if parsed is None:
                    skipped += 1
                    continue
                session, cwd, model, totals, _ = parsed
                where = Path(cwd or '/').resolve()
                if not any(where == base or base in where.parents for base in workspaces):
                    skipped += 1
                    continue
                cached = int(totals.get('cached_input_tokens') or 0)
                db.execute('INSERT OR REPLACE INTO session_usage VALUES (?,?,?,?,?,?,?,?,?)',
                           ('codex:' + str(session)[:72], 'codex', int(path.stat().st_mtime),
                            json.dumps([str(model or 'unknown')[:60]]),
                            max(0, int(totals.get('input_tokens') or 0) - cached),
                            int(totals.get('output_tokens') or 0),
                            int(totals.get('cache_write_input_tokens') or 0), cached, '[]'))
                imported += 1
    finally:
        db.close()
    return {'imported_sessions': imported, 'skipped_files': skipped, 'scanned_files': len(paths),
            'note': 'Only sessions whose working directory is this project or a recorded workspace are imported. '
                    'Codex sessions are not linked to tasks.'}


def gemini_session(path):
    """Return (session_id, model set, totals) from a Gemini CLI chat JSONL, or None.

    Messages are rewritten as they stream, so the last record per message id wins.
    """
    session, messages = None, {}
    with path.open(encoding='utf-8', errors='replace') as handle:
        for line in handle:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if not isinstance(record, dict):
                continue
            session = session or record.get('sessionId')
            tokens = record.get('tokens')
            if isinstance(tokens, dict) and record.get('id'):
                messages[record['id']] = (str(record.get('model', 'unknown'))[:60], tokens)
    if not session or not messages:
        return None
    totals = {'input': 0, 'output': 0, 'cache_read': 0}
    for _, tokens in messages.values():
        cached = int(tokens.get('cached') or 0)
        totals['input'] += max(0, int(tokens.get('input') or 0) - cached)
        totals['cache_read'] += cached
        totals['output'] += int(tokens.get('output') or 0) + int(tokens.get('thoughts') or 0)
    return session, sorted({model for model, _ in messages.values()}), totals


def import_gemini(root, gemini_dir, days):
    gemini_dir = Path(gemini_dir).expanduser().resolve()
    projects = gemini_dir / 'projects.json'
    if not projects.is_file():
        raise ValueError('Gemini projects.json not found (usually ~/.gemini)')
    mapping = json.loads(projects.read_text()[:1048576]).get('projects', {})
    since = time.time() - days * 86400
    db = operator_reports.usage_database(root)
    try:
        bases = [root] + [Path(r[0]) for r in db.execute('SELECT path FROM workspaces')]
        names = {name for path, name in mapping.items() if isinstance(name, str) and re.fullmatch(r'[\w.-]{1,200}', name)
                 and any(Path(path) == base or base in Path(path).parents for base in bases)}
        imported = scanned = 0
        with db:
            operator_reports.usage_tables(db)
            for name in sorted(names):
                for chat in sorted((gemini_dir / 'tmp' / name / 'chats').glob('*.jsonl'))[:MAX_SESSION_FILES]:
                    if chat.is_symlink() or chat.stat().st_mtime < since or chat.stat().st_size > MAX_SESSION_BYTES:
                        continue
                    scanned += 1
                    parsed = gemini_session(chat)
                    if parsed is None:
                        continue
                    session, models, totals = parsed
                    db.execute('INSERT OR REPLACE INTO session_usage VALUES (?,?,?,?,?,?,?,?,?)',
                               ('gemini:' + str(session)[:72], 'gemini', int(chat.stat().st_mtime), json.dumps(models),
                                totals['input'], totals['output'], 0, totals['cache_read'], '[]'))
                    imported += 1
    finally:
        db.close()
    return {'imported_sessions': imported, 'scanned_files': scanned, 'matched_projects': len(names),
            'note': 'Gemini projects are matched by recorded directory; thoughts count as output. Not linked to tasks.'}


def installed_prefix():
    source = Path(__file__).resolve().parent
    if source.parent.name == 'releases' and (source.parent.parent / 'manifest.json').is_file():
        return source.parent.parent
    default = Path.home() / '.local/share/agentharbor'
    return default if (default / 'manifest.json').is_file() else None


def update_check(source, prefix=None, fetch=False):
    source = Path(source).expanduser().resolve()
    if not (source / 'install.py').is_file() or not (source / 'agentharbor.py').is_file():
        raise ValueError('--source must be an AgentHarbor checkout')
    prefix = Path(prefix).expanduser().resolve() if prefix else installed_prefix()
    if prefix is None:
        raise ValueError('No installed runtime found; pass --prefix')
    result = {'prefix': str(prefix), 'source': str(source)}
    if fetch:
        done = subprocess.run(['git', '-C', str(source), 'fetch', '--quiet', 'origin'], capture_output=True,
                              timeout=60)
        behind = subprocess.run(['git', '-C', str(source), 'rev-list', '--count', 'HEAD..@{upstream}'],
                                capture_output=True, text=True, timeout=10)
        result['source_behind_upstream'] = int(behind.stdout.strip()) if behind.returncode == 0 and not done.returncode else None
    plan = subprocess.run([sys.executable, '-B', str(source / 'install.py'), 'preview', '--operation', 'update',
                           '--prefix', str(prefix)], capture_output=True, text=True, timeout=60)
    try:
        preview = json.loads(plan.stdout)
    except ValueError:
        raise ValueError('Installer preview failed; run it directly to see why')
    if 'error' in preview or plan.returncode:
        raise ValueError('Installer preview refused: ' + str(preview.get('error', 'unknown')))
    manifest = json.loads((prefix / 'manifest.json').read_text())
    result.update({'installed_release': preview['previous_release'], 'installed_version': manifest.get('version'),
                   'available_release': preview['release'], 'available_version': preview['version'],
                   'update_available': preview['release'] != preview['previous_release']})
    if result['update_available']:
        result['next_command'] = ('python3 %s apply --operation update --prefix %s --review %s'
                                  % (source / 'install.py', prefix, preview['review']))
        result['note'] = 'Review the changelog first. The update keeps old releases and never touches project data.'
    if result.get('source_behind_upstream'):
        result['source_note'] = 'The source checkout is behind its upstream; pull it before updating.'
    return result
