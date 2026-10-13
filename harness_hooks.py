"""Harness hook handler (Claude Code hook JSON on stdin, decision JSON on stdout).

Deterministic and local: no network, no transcript contents stored. Built-in
destructive-command rules work without project state; scope and policy rules
read the project database read-only. Internal errors fail open with a note,
because a broken hook must not wedge an agent; the CLI remains the authority.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

import work_cycle

MAX_INPUT = 1024 * 1024
MAX_CONTEXT = 3000
EDIT_TOOLS = {'Edit', 'Write', 'MultiEdit', 'NotebookEdit'}

# (decision, reason, pattern) evaluated against each shell command segment.
BUILTIN_RULES = [
    ('deny', 'Hard reset discards uncommitted work; commit or stash first', r'\bgit\b.*\breset\b.*--hard\b'),
    ('ask', 'Permanent cleanup purge requires explicit owner approval and a retained recovery copy', r'\bcleanup\s+purge\b'),
    ('deny', 'git clean deletes untracked files', r'\bgit\b.*\bclean\b.*\s-[a-zA-Z]*f'),
    ('deny', 'Force push rewrites shared history', r'\bgit\b.*\bpush\b.*(\s--force(-with-lease)?\b|\s-[a-zA-Z]*f\b|\s\+\S)'),
    ('deny', 'Branch deletion needs the owner', r'\bgit\b.*\bbranch\b.*\s(-D|-[a-zA-Z]*D[a-zA-Z]*|--delete\s+--force|--force\s+--delete)(\s|$)'),
    ('deny', 'Recursive deletion of a root, home or parent path',
     r'\brm\s+(-[a-zA-Z]*\s+)*-[a-zA-Z]*[rR][a-zA-Z]*\s+(-[a-zA-Z]*\s+)*(/|/\*|~/?|\$HOME/?|\.\.?/?|\*)(\s|$)'),
    ('deny', 'World-writable recursive permissions', r'\bchmod\b\s+(-[a-zA-Z]*R[a-zA-Z]*|--recursive)\s+0?777\b'),
    ('deny', 'Raw device or filesystem destruction', r'(\bmkfs(\.\w+)?\b|\bdd\b.*\bof=/dev/|>\s*/dev/(sd|nvme|vd|xvd)|:\(\)\s*\{)'),
    ('deny', 'AgentHarbor state is changed only through its CLI', r'\bsqlite3\b.*\.agentharbor/'),
    ('ask', 'Destructive database statement', r'(?i)\b(drop\s+(database|table|schema)|truncate\s+table)\b'),
    ('ask', 'Host power change', r'^(sudo\s+(-\S+\s+)*)?(systemctl\s+)?(shutdown|reboot|poweroff|halt)\b'),
    ('ask', 'Discards local changes', r'\bgit\b.*\b(checkout|restore)\b\s+(--\s+)?\.(\s|$)'),
    ('ask', 'May print credentials', r'(\b(cat|less|head|tail|more)\b.*(\.env\b|id_(rsa|ed25519|ecdsa)\b|\.pem\b|\.key\b))|^\s*(printenv|env)\s*$'),
]
SECRET_FILE = re.compile(r'(^|/)(\.env(\..+)?|id_(rsa|ed25519|ecdsa)|[^/]+\.(pem|key|p12|pfx))$')


def project_root(cwd):
    explicit = os.environ.get('AGENTHARBOR_PROJECT')
    if explicit:
        return Path(explicit).resolve()
    start = Path(cwd or os.getcwd()).resolve()
    for candidate in (start, *start.parents):
        if (candidate / '.agentharbor').is_dir():
            return candidate
    try:
        common = subprocess.run(['git', '-C', str(start), 'rev-parse', '--path-format=absolute', '--git-common-dir'],
                                text=True, capture_output=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    if common:
        root = Path(common).parent
        if (root / '.agentharbor').is_dir():
            return root
    return None


def readonly(root):
    path = root / '.agentharbor/state.sqlite3'
    if path.is_symlink() or not path.is_file():
        return None
    db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=2)
    db.row_factory = sqlite3.Row
    return db


def project_rules(root):
    """Optional .agentharbor/policy.json: {"protected": [{"pattern", "decision", "reason"}]}."""
    path = root / '.agentharbor/policy.json' if root else None
    if not path or not path.is_file() or path.is_symlink():
        return []
    rules = []
    if path.stat().st_size > 65536:
        raise ValueError('Oversized project policy')
    for item in json.loads(path.read_text()).get('protected', [])[:50]:
        decision, pattern = item.get('decision', 'ask'), item.get('pattern', '')
        if decision not in ('ask', 'deny') or not pattern or len(pattern) > 300:
            continue
        rules.append((decision, str(item.get('reason', 'Protected action in project policy'))[:200], pattern))
    return rules


def segments(command):
    # Split on shell separators so a later safe segment cannot mask a dangerous one.
    return [s.strip() for s in re.split(r'\|\||&&|;|\||\n|\$\(|`', command[:20000]) if s.strip()]


def check_command(command, rules):
    verdict = None
    for segment in segments(command) + [command[:20000]]:
        for decision, reason, pattern in rules:
            if re.search(pattern, segment):
                if decision == 'deny':
                    return decision, reason
                verdict = verdict or (decision, reason)
    return verdict


def workspace_for(db, path):
    rows = db.execute("SELECT path,owner,status FROM workspaces").fetchall()
    best = None
    for row in rows:
        base = Path(row['path'])
        if (path == base or base in path.parents) and (best is None or len(row['path']) > len(best['path'])):
            best = row
    return best


def check_edit(root, file_path):
    path = Path(file_path)
    if not path.is_absolute():
        return None
    path = path.resolve()  # workspace paths are recorded canonically
    if SECRET_FILE.search(str(path)):
        verdict = ('ask', 'Editing a likely credential file')
    else:
        verdict = None
    if root is None:
        return verdict
    if path == root / '.agentharbor' or (root / '.agentharbor') in path.parents:
        return 'deny', 'AgentHarbor state is changed only through its CLI'
    db = readonly(root)
    if db is None:
        return verdict
    try:
        row = workspace_for(db, path)
        if row is None:
            return verdict
        if row['status'] in ('ready', 'released', 'needs-review', 'creating'):
            return 'deny', 'Workspace is %s; resume it or use an active workspace first' % row['status']
        if not work_cycle.has_table(db, 'workspace_edit_scopes'):
            return verdict
        targets = [r[0] for r in db.execute(
            "SELECT target FROM workspace_edit_scopes WHERE workspace=? AND status='active' LIMIT 101", (row['path'],))]
        if not targets:
            return verdict
        relative = str(path.relative_to(Path(row['path'])))
        if not any(relative == t or relative.startswith(t + '/') for t in targets):
            return 'deny', ('Outside reserved edit scope (%s); run workspace preflight --target %s first'
                            % (', '.join(targets[:10]), relative))
        return verdict
    finally:
        db.close()


def pre_tool_use(event, root):
    tool, data = event.get('tool_name', ''), event.get('tool_input') or {}
    if tool == 'Bash':
        try:
            extra = project_rules(root)
        except (OSError, ValueError, AttributeError):
            extra = [('ask', 'Unreadable .agentharbor/policy.json; protected actions need review', r'.')]
        try:
            verdict = check_command(str(data.get('command', '')), BUILTIN_RULES + extra)
        except re.error:
            verdict = check_command(str(data.get('command', '')), BUILTIN_RULES) or (
                'ask', 'Invalid pattern in .agentharbor/policy.json; protected actions need review')
    elif tool in EDIT_TOOLS:
        value = data.get('file_path') or data.get('notebook_path')
        path = Path(value) if value else None
        if path is not None and not path.is_absolute():
            path = Path(event.get('cwd') or root or os.getcwd()) / path
        verdict = check_edit(root, str(path)) if path is not None else None
    else:
        verdict = None
    if verdict is None:
        return None
    return {'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': verdict[0],
                                   'permissionDecisionReason': 'AgentHarbor: ' + verdict[1]}}


def session_start(event, root):
    if root is None:
        return None
    lines = ['AgentHarbor project: ' + str(root)]
    db = readonly(root)
    if db is not None:
        try:
            doing = db.execute("SELECT id,title,owner FROM tasks WHERE status='doing' ORDER BY created LIMIT 10").fetchall()
            open_count = db.execute("SELECT count(*) FROM tasks WHERE status='open'").fetchone()[0]
        finally:
            db.close()
        lines.append('Claimed tasks: ' + ('; '.join('%s %s (%s)' % (r['id'], r['title'][:80], r['owner'])
                                                     for r in doing) or 'none') + '. Open: %d.' % open_count)
    packet = work_cycle.latest_handoff(root)
    if packet:
        lines.append('Latest handoff (%s, %s): %s Next: %s' % (
            packet.get('kind'), packet.get('created'), str(packet.get('summary', ''))[:600],
            str(packet.get('next', ''))[:300]))
    lines.append('Cycle: claim -> spec if large -> preflight scope -> code/tests -> cycle review -> done; '
                 'incidents close only with a follow-up task or decision.')
    text = '\n'.join(lines)[:MAX_CONTEXT]
    return {'hookSpecificOutput': {'hookEventName': 'SessionStart', 'additionalContext': text}}


def automatic_handoff(event, root):
    if root is None or not (root / '.agentharbor').is_dir():
        return None
    cwd = Path(event.get('cwd') or os.getcwd()).resolve()
    packet = {'kind': 'automatic', 'event': event.get('hook_event_name'),
              'created': datetime.now(timezone.utc).isoformat(timespec='seconds'),
              'session': str(event.get('session_id', ''))[:80], 'cwd': str(cwd),
              'summary': 'Automatic %s snapshot; verify against the source.' % event.get('hook_event_name'),
              'next': 'Re-read the claimed task and changed files before continuing.',
              'git': work_cycle.git_facts(cwd)}
    db = readonly(root)
    if db is not None:
        try:
            packet['doing'] = [dict(r) for r in db.execute(
                "SELECT id,title,owner FROM tasks WHERE status='doing' ORDER BY created LIMIT 10")]
        finally:
            db.close()
    work_cycle.write_handoff(root, packet)
    if event.get('hook_event_name') == 'SessionEnd' and event.get('transcript_path'):
        import operator_reports
        try:
            operator_reports.record_session_usage(root, event.get('session_id'), event['transcript_path'])
        except (OSError, ValueError, sqlite3.Error):
            pass  # usage is advisory; never fail session end
    return None


def post_tool_use(event, root):
    """Warn when a tool result looks like it contains a credential; the value is never echoed."""
    import secret_guard
    response = event.get('tool_response')
    text = response if isinstance(response, str) else json.dumps(response, ensure_ascii=False)[:200000]
    findings = secret_guard.scan_text(text[:200000], 'tool output')
    if not findings:
        return None
    kinds = sorted({f['pattern'] for f in findings})
    return {'hookSpecificOutput': {'hookEventName': 'PostToolUse', 'additionalContext':
            'AgentHarbor: the last tool output looks like it contains a credential (%s). Do not repeat, log, '
            'commit or send it; tell the owner it may need rotation if it was exposed.' % ', '.join(kinds)}}


HANDLERS = {'PreToolUse': pre_tool_use, 'PostToolUse': post_tool_use, 'SessionStart': session_start,
            'PreCompact': automatic_handoff, 'SessionEnd': automatic_handoff}


def run(raw):
    event = json.loads(raw[:MAX_INPUT] or '{}')
    handler = HANDLERS.get(event.get('hook_event_name'))
    if handler is None:
        return None
    try:
        root = project_root(event.get('cwd'))
    except OSError:
        root = None
    return handler(event, root)


def main():
    try:
        result = run(sys.stdin.read(MAX_INPUT + 1))
    except Exception as exc:  # fail open: report, never block on hook defects
        print('AgentHarbor hook skipped: ' + type(exc).__name__, file=sys.stderr)
        return 0
    if result is not None:
        print(json.dumps(result, ensure_ascii=False))
    return 0
