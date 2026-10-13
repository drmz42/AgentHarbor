"""Bounded local diagnostics. No remote probes, repairs or secret contents."""
from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time

MAX_STATE = 256 * 1024 * 1024


def diagnose(root, version):
    findings = []
    def add(code, status, message, *command):
        findings.append({'code': code, 'status': status, 'message': message,
                         'next_command': list(command) or None})
    cli = (sys.executable, str(Path(__file__).with_name('agentharbor.py')), '--project', str(root))
    add('python', 'ok' if sys.version_info >= (3, 11) else 'warning',
        'Python 3.11 or later is required.')
    if not root.is_dir():
        add('project', 'warning', 'Project directory does not exist. Choose an existing directory.')
        return {'version': version, 'read_only': True, 'findings': findings, 'ok': False}
    try:
        space = shutil.disk_usage(root)
        add('disk', 'warning' if space.free < 512 * 1024 * 1024 else 'ok',
            'Free disk space: ' + str(space.free // (1024 * 1024)) + ' MiB.', 'df', '-h', '--', str(root))
    except OSError:
        add('disk', 'unknown', 'Disk capacity could not be read.', 'df', '-h', '--', str(root))
    try:
        with Path('/proc/meminfo').open() as handle:
            text = handle.read(16385)
        if len(text) > 16384:
            raise ValueError()
        metrics = {}
        for line in text.splitlines():
            key, _, value = line.partition(':')
            if key in ('MemAvailable', 'SwapTotal'):
                metrics[key] = int(value.split()[0]) // 1024
        available = metrics['MemAvailable']
        swap = metrics['SwapTotal']
        add('memory', 'warning' if available < 512 else 'ok',
            f'Available RAM: {available} MiB; configured swap: {swap} MiB. Host totals do not prove job capacity.',
            'free', '-m')
    except (OSError, ValueError, KeyError, IndexError):
        add('memory', 'unknown', 'Linux RAM/swap metrics are unavailable.', 'free', '-m')
    if not shutil.which('git'):
        add('git', 'unknown', 'Git is unavailable. Install Git through your approved package route.')
    else:
        try:
            # Only status categories are exposed; paths and stderr never enter findings.
            results = [subprocess.run(['git', '--no-optional-locks', '-C', str(root),
                                       'diff', '--quiet', *options],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                      timeout=3, env={**os.environ, 'GIT_OPTIONAL_LOCKS': '0',
                                                     'GIT_CONFIG_COUNT': '0'})
                       for options in (['--no-ext-diff', '--no-textconv', '--ignore-submodules'],
                                       ['--cached', '--no-ext-diff', '--no-textconv', '--ignore-submodules'])]
            if any(result.returncode not in (0, 1) for result in results):
                add('git', 'unknown', 'Git status is unavailable or this is not a repository.')
            else:
                dirty = any(result.returncode == 1 for result in results)
                add('git', 'warning' if dirty else 'ok',
                    'Tracked changes exist; preserve them.' if dirty else 'No tracked changes found; untracked files and submodule contents were not scanned.',
                    'git', '--no-optional-locks', '-C', str(root), 'status', '--short')
        except (OSError, subprocess.TimeoutExpired):
            add('git', 'unknown', 'Git status timed out or could not start.')
    state = root / '.agentharbor'
    path = state / 'state.sqlite3'
    if not state.exists() and not state.is_symlink():
        add('state', 'warning', 'Project has no AgentHarbor state. Preview onboarding before creating it.',
            *cli, 'onboard', 'preview')
    elif (state.is_symlink() or not state.is_dir() or path.is_symlink() or not path.is_file()
          or (state / 'config.json').is_symlink() or not (state / 'config.json').is_file()):
        add('state', 'warning', 'State is partial or linked. Preserve it for owner-reviewed recovery.')
    elif any(Path(str(path) + suffix).exists() or Path(str(path) + suffix).is_symlink()
             for suffix in ('-wal', '-journal', '-shm')):
        add('state', 'unknown', 'SQLite journal sidecars exist. State was not opened; review with the project owner.')
    elif path.stat().st_size > MAX_STATE:
        add('state', 'unknown', 'State exceeds the 256 MiB diagnostic budget.')
    else:
        try:
            # Immutable avoids journal/SHM creation. Journal states are refused above.
            with closing(sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
                deadline = time.monotonic() + 2
                db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
                db.execute('PRAGMA trusted_schema=OFF')
                if db.execute('PRAGMA user_version').fetchone()[0] != 1:
                    raise ValueError()
                if db.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                    raise ValueError()
                doing = db.execute("SELECT count(*) FROM tasks WHERE status='doing'").fetchone()[0]
                held = db.execute("SELECT count(*) FROM workspaces WHERE status!='released'").fetchone()[0]
            add('state', 'ok', f'Schema-v1 state reopened read-only: {doing} claimed tasks, {held} protected workspaces. Age never releases a claim.',
                *cli, 'tasks', 'list', '--limit', '20')
        except (sqlite3.Error, ValueError, OSError):
            add('state', 'warning', 'State integrity or schema could not be verified. Preserve all state for recovery.')
    return {'version': version, 'read_only': True, 'findings': findings,
            'ok': all(f['status'] == 'ok' for f in findings),
            'limitations': 'Point-in-time project/host observations; no service, port, TLS, process, remote or credential inspection. No repair or stale-claim release.'}
