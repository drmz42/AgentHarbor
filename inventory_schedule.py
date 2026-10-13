"""Generate reviewed private user units; never install or activate a timer."""
import os
import hashlib
from pathlib import Path
import stat
import sys

import host_inventory as inventory


def argument(value):
    value = str(value)
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError('Control characters are not supported in unit arguments')
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%') + '"'


def executable_fingerprints(source):
    paths = sorted(source.glob('*.py'))
    if not paths or len(paths) > 100:
        raise ValueError('Executable input count exceeds the reviewed budget')
    fingerprints = {}
    for path in paths:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > inventory.MAX_BYTES:
            raise ValueError('Unsafe or unavailable executable source')
        fingerprints[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return fingerprints


def plan(root, minutes, state_dir=None):
    if not 5 <= minutes <= 1440:
        raise ValueError('Interval must be 5..1440 minutes')
    source = Path(__file__).resolve().parent
    cli = source / 'agentharbor.py'
    python = Path(sys.executable).resolve()
    state_dir = (state_dir or Path.home() / '.local/state/agentharbor/guard').resolve()
    fingerprints = executable_fingerprints(source)
    identity = inventory.digest({'project': str(root), 'source': str(source),
                                 'python': str(python), 'files': fingerprints, 'minutes': minutes,
                                 'guard_state_dir': str(state_dir)})
    unit = 'agentharbor-inventory-' + identity[:24]
    command = [python, cli, '--project', root, 'guard', '--state-dir', state_dir, 'run', '--cpu-percent', '25',
               '--memory-mib', '256', '--pids', '64', '--runtime-seconds', '90', '--',
               python, cli, '--project', root, 'inventory', 'observe']
    service = ('[Unit]\nDescription=AgentHarbor guarded local inventory observation\n\n'
               '[Service]\nType=oneshot\nExecStart=:' + ' '.join(map(argument, command)) +
               '\nTimeoutStartSec=120\nNice=10\nUMask=0077\n')
    timer = ('[Unit]\nDescription=AgentHarbor periodic inventory observation\n\n'
             '[Timer]\nOnActiveSec=1min\nOnUnitActiveSec=' + str(minutes) +
             'min\nAccuracySec=1min\nUnit=' + unit + '.service\n\n'
             '[Install]\nWantedBy=timers.target\n')
    files = {unit + '.service': service, unit + '.timer': timer}
    token = inventory.digest({'identity': identity, 'files': files})
    return {'review_token': token, 'id': identity, 'files': files,
            'directory': str(root / '.agentharbor/inventory/schedules' / identity),
            'activated': False, 'interval_minutes': minutes,
            'prerequisites': ['initialized shared per-user Guard policy', 'user systemd manager',
                              'verified cgroup controllers', 'retained executable paths'],
            'note': 'Review the units; apply writes files only. Registry changes require separate review.'}


def execute(root, args):
    result = plan(root, args.minutes, getattr(args, 'guard_state_dir', None))
    if args.action == 'preview':
        return result
    if args.review != result['review_token']:
        raise ValueError('Schedule source or parameters changed; review again')
    directory = inventory.store(root, create=True) / 'schedules'
    try:
        directory.mkdir(mode=0o700)
    except FileExistsError:
        info = directory.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise ValueError('Unsafe schedule directory; preserved')
    target = directory / result['id']
    # Exclusive creation preserves unknown and interrupted prior generations.
    target.mkdir(mode=0o700)
    for name, content in result['files'].items():
        with os.fdopen(os.open(target / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                               0o600), 'w') as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
    inventory.atomic(target / 'receipt.json', {key: value for key, value in result.items() if key != 'files'})
    fd = os.open(target, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    result['written'] = True
    return result
