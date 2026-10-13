"""Opt-in continuous host pressure watch for Resource Guard.

A sample reads host memory, swap, load, root disk and kernel pressure (PSI).
Sustained pressure (N consecutive samples) sets a hold that Guard admission
honours by deferring new enrolled jobs; N calm samples clear it. A hold older
than three intervals is stale and ignored, so a dead watcher never blocks work.
Nothing is killed, throttled or reniced: the watch only defers new Guard jobs,
reports the largest processes by name and can notify the owner. Units for a
periodic user timer are generated for review, never installed or started.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import pwd
import shutil
import sys
import time

DEFAULT_WATCH = {'interval_minutes': 5, 'min_available_mib': 512, 'max_swap_used_percent': 80,
                 'max_load_per_cpu': 1.5, 'min_disk_free_mib': 1024, 'max_psi_memory_some_avg60': 20.0,
                 'max_psi_cpu_some_avg60': 80.0, 'trigger_samples': 2, 'clear_samples': 2, 'notify_project': ''}
LOG_LIMIT = 288


def policy(state_dir):
    path = state_dir / 'watch.json'
    if not path.is_file():
        return dict(DEFAULT_WATCH)
    loaded = json.loads(path.read_text()[:65536])
    merged = dict(DEFAULT_WATCH, **{k: v for k, v in loaded.items() if k in DEFAULT_WATCH})
    for key, value in merged.items():
        if key == 'notify_project':
            if not isinstance(value, str):
                raise ValueError('notify_project must be a path string')
        elif isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            raise ValueError('Invalid watch policy value: ' + key)
    if not 5 <= merged['interval_minutes'] <= 1440 or merged['trigger_samples'] < 1 or merged['clear_samples'] < 1:
        raise ValueError('interval_minutes must be 5..1440 and sample counts positive')
    return merged


def psi(name, proc=Path('/proc')):
    try:
        for line in (proc / 'pressure' / name).read_text().splitlines():
            if line.startswith('some '):
                return float(dict(item.split('=') for item in line.split()[1:])['avg60'])
    except (OSError, ValueError, KeyError):
        return None
    return None


def measure(proc=Path('/proc'), disk='/'):
    info = {}
    for line in (proc / 'meminfo').read_text().splitlines():
        key, _, rest = line.partition(':')
        if key in ('MemTotal', 'MemAvailable', 'SwapTotal', 'SwapFree'):
            info[key] = int(rest.split()[0]) // 1024
    usage = shutil.disk_usage(disk)
    swap_total = info.get('SwapTotal', 0)
    return {'memory_available_mib': info['MemAvailable'], 'memory_total_mib': info['MemTotal'],
            'swap_used_percent': round(100 * (swap_total - info.get('SwapFree', 0)) / swap_total, 1) if swap_total else 0.0,
            'load_per_cpu': round(os.getloadavg()[0] / max(1, len(os.sched_getaffinity(0))), 2),
            'disk_free_mib': usage.free // 1048576,
            'psi_memory_some_avg60': psi('memory', proc), 'psi_cpu_some_avg60': psi('cpu', proc)}


def breaches(rules, metrics):
    found = []
    if metrics['memory_available_mib'] < rules['min_available_mib']:
        found.append('memory-low')
    if metrics['swap_used_percent'] > rules['max_swap_used_percent']:
        found.append('swap-high')
    if metrics['load_per_cpu'] > rules['max_load_per_cpu']:
        found.append('load-high')
    if metrics['disk_free_mib'] < rules['min_disk_free_mib']:
        found.append('disk-low')
    if metrics['psi_memory_some_avg60'] is not None and metrics['psi_memory_some_avg60'] > rules['max_psi_memory_some_avg60']:
        found.append('memory-pressure')
    if metrics['psi_cpu_some_avg60'] is not None and metrics['psi_cpu_some_avg60'] > rules['max_psi_cpu_some_avg60']:
        found.append('cpu-pressure')
    return found


def largest_processes(limit=5, proc=Path('/proc')):
    """Largest resident processes by name and user; no arguments, environments or paths."""
    page = os.sysconf('SC_PAGE_SIZE')
    rows = []
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            rss = int((entry / 'statm').read_text().split()[1]) * page // 1048576
            name = (entry / 'comm').read_text().strip()[:32]
            user = pwd.getpwuid(entry.stat().st_uid).pw_name
        except (OSError, ValueError, KeyError, IndexError):
            continue
        rows.append({'pid': int(entry.name), 'name': name, 'user': user, 'rss_mib': rss})
    return sorted(rows, key=lambda r: -r['rss_mib'])[:limit]


def load_state(state_dir):
    path = state_dir / 'watch-state.json'
    if not path.is_file():
        return {'hold': False, 'pressure_streak': 0, 'calm_streak': 0, 'since': None, 'sampled_at': None}
    return json.loads(path.read_text()[:65536])


def write_private(path, text):
    temporary = path.with_name('.' + path.name + '.%d.tmp' % os.getpid())
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'w') as handle:
        handle.write(text)
    os.replace(temporary, path)


def sample_once(state_dir, now=None, metrics=None):
    now = time.time() if now is None else now
    rules = policy(state_dir)
    metrics = measure() if metrics is None else metrics
    found = breaches(rules, metrics)
    state = load_state(state_dir)
    was_holding = state.get('hold', False)
    if found:
        state['pressure_streak'] = state.get('pressure_streak', 0) + 1
        state['calm_streak'] = 0
        if state['pressure_streak'] >= rules['trigger_samples'] and not was_holding:
            state.update(hold=True, since=now)
    else:
        state['calm_streak'] = state.get('calm_streak', 0) + 1
        state['pressure_streak'] = 0
        if was_holding and state['calm_streak'] >= rules['clear_samples']:
            state.update(hold=False, since=None)
    state.update(sampled_at=now, interval_minutes=rules['interval_minutes'], reasons=found, metrics=metrics)
    if found:
        state['largest_processes'] = largest_processes()
    write_private(state_dir / 'watch-state.json', json.dumps(state, indent=2) + '\n')
    log = state_dir / 'watch-log.jsonl'
    lines = log.read_text().splitlines()[-(LOG_LIMIT - 1):] if log.is_file() else []
    lines.append(json.dumps({'at': int(now), 'hold': state['hold'], 'reasons': found}))
    write_private(log, '\n'.join(lines) + '\n')
    transition = None if state['hold'] == was_holding else ('hold' if state['hold'] else 'clear')
    state['transition'] = transition
    if transition and rules['notify_project']:
        import notify
        project = Path(rules['notify_project'])
        text = ('Host pressure hold: %s. New Guard jobs wait.' % ', '.join(found)) if transition == 'hold' \
            else 'Host pressure cleared; Guard admits jobs again.'
        try:
            state['notified'] = notify.send(project, 'pressure', text)['sent']
        except (OSError, ValueError):
            state['notified'] = False
    return state


def hold_reason(state_dir, now=None):
    """Called by Guard admission. Stale or unreadable watch state never blocks."""
    try:
        state = load_state(state_dir)
        if not state.get('hold') or not state.get('sampled_at'):
            return None
        age = (time.time() if now is None else now) - state['sampled_at']
        return 'host-pressure-hold' if age <= 3 * 60 * state.get('interval_minutes', 5) else None
    except (OSError, ValueError, TypeError):
        return None


def status(state_dir):
    state = load_state(state_dir)
    state['active_hold'] = hold_reason(state_dir) is not None
    state['policy'] = policy(state_dir)
    if state.get('sampled_at'):
        state['sampled_at_utc'] = datetime.fromtimestamp(state['sampled_at'], timezone.utc).isoformat(timespec='seconds')
    return state


def schedule(state_dir, minutes, review=None):
    if not 5 <= minutes <= 1440:
        raise ValueError('Interval must be 5..1440 minutes')
    source = Path(__file__).resolve().parent
    python = Path(sys.executable).resolve()
    command = ' '.join('"%s"' % str(part).replace('%', '%%') for part in
                       (python, source / 'agentharbor.py', 'watch', '--state-dir', state_dir, 'sample'))
    identity = hashlib.sha256(json.dumps([str(source), str(python), str(state_dir), minutes]).encode()).hexdigest()
    unit = 'agentharbor-watch-' + identity[:16]
    files = {unit + '.service': ('[Unit]\nDescription=AgentHarbor host pressure sample\n\n[Service]\nType=oneshot\n'
                                 'ExecStart=:' + command + '\nTimeoutStartSec=60\nNice=5\nUMask=0077\n'),
             unit + '.timer': ('[Unit]\nDescription=AgentHarbor host pressure watch\n\n[Timer]\nOnActiveSec=1min\n'
                               'OnUnitActiveSec=%dmin\nAccuracySec=30s\nUnit=%s.service\n\n[Install]\n'
                               'WantedBy=timers.target\n' % (minutes, unit))}
    token = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    target = state_dir / 'watch-units' / identity[:16]
    result = {'files': files, 'directory': str(target), 'review': token, 'activated': False,
              'activate': 'systemctl --user link %s/*.service %s/*.timer && systemctl --user start %s.timer'
                          % (target, target, unit)}
    if review is None:
        return result
    if review != token:
        raise ValueError('Units changed since preview; preview again')
    target.mkdir(parents=True, mode=0o700)
    for name, content in files.items():
        write_private(target / name, content)
    result['written'] = True
    return result


def execute(args):
    import resource_guard
    # Watch state lives beside the user's Guard queue; run `guard init` first.
    state_dir = resource_guard.safe_directory(args.state_dir or Path.home() / '.local/state/agentharbor/guard')
    if args.action == 'sample':
        return sample_once(state_dir)
    if args.action == 'status':
        return status(state_dir)
    return schedule(state_dir, args.minutes, args.review if args.action == 'schedule-apply' else None)
