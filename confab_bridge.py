"""Optional, on-demand Confab local session list without a backend.

This adapter never calls Confab setup, save, sync or retro, and never installs
anything. Session titles are opt-in because they can contain private prompts.
"""
import re
import shutil
import subprocess

PROVIDERS = ('claude-code', 'codex', 'opencode', 'cursor')
ROW = re.compile(r'^\s*([A-Za-z0-9_.-]{3,40})\s{2,}(.{1,60}?)\s{2,}(\d+[smhd] ago)\s*$')


def local_sessions(provider, days=7, include_titles=False, executable=None):
    if provider not in PROVIDERS:
        raise ValueError('Unsupported Confab provider')
    if not isinstance(days, int) or not 1 <= days <= 30:
        raise ValueError('Days must be between 1 and 30')
    binary = executable or shutil.which('confab')
    if not binary:
        return {'available': False, 'provider': provider, 'sessions': [],
                'note': 'Optional Confab CLI not installed; AgentHarbor remains fully operational.'}
    try:
        completed = subprocess.run(
            [binary, 'list', '--provider', provider, '-d', f'{days}d'],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=15,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError('Confab local listing timed out') from exc
    if completed.returncode != 0:
        # Do not echo CLI stderr: it may contain private local paths or prompts.
        raise ValueError('Confab local listing failed; inspect it directly in the terminal')

    sessions = []
    for line in completed.stdout.splitlines():
        match = ROW.fullmatch(line)
        if match is None:
            continue
        session = {'id_prefix': match.group(1), 'last_activity': match.group(3)}
        if include_titles:
            session['title'] = match.group(2)
        sessions.append(session)
        if len(sessions) == 30:
            break

    return {'available': True, 'provider': provider, 'days': days, 'sessions': sessions,
            'truncated_to': 30, 'titles_included': bool(include_titles),
            'note': 'Local Confab CLI only; no transcript sync or backend. '
                    'Confab may perform its own GitHub version check.'}
