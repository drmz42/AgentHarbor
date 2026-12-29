"""Reviewed template/default-config upgrades with private preserved originals."""
import hashlib
import json
import os
import re
from pathlib import Path
import tempfile
import init_recovery

MAX_FILES = 100


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()


def current(path):
    return init_recovery.bounded(path) if path.exists() else None


def validate_managed(managed):
    if not isinstance(managed, dict) or len(managed) > MAX_FILES:
        raise ValueError('Template baseline budget exceeded')
    for name, sha in managed.items():
        if (not isinstance(name, str) or Path(name).is_absolute() or '..' in Path(name).parts
                or name.startswith('.agentharbor/') or not isinstance(sha, str)
                or not re.fullmatch('[a-f0-9]{64}', sha)):
            raise ValueError('Invalid template baseline')


def private_directory(path):
    return path.is_dir() and path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o077


def baselines(root, confined):
    state = confined(root, '.agentharbor')
    if not private_directory(state):
        raise ValueError('Project state must be private and user-owned')
    journal = confined(root, '.agentharbor/init-journal.json')
    if journal.exists() and not confined(root, '.agentharbor/init-complete.json').is_file():
        raise ValueError('Finish initialization recovery before upgrading templates')
    path = confined(root, '.agentharbor/template-baseline.json')
    if path.exists():
        value = json.loads(init_recovery.bounded(path, private=True))
        if not isinstance(value, dict) or value.get('schema') != 1 or not isinstance(value.get('managed'), dict):
            raise ValueError('Unknown template baseline; preserve for review')
        validate_managed(value['managed'])
        return value['managed'], init_recovery.digest(init_recovery.bounded(path, private=True))
    if journal.exists():
        value = json.loads(init_recovery.bounded(journal, private=True))
        if not isinstance(value, dict) or value.get('schema') != 1 or value.get('root') != str(root):
            raise ValueError('Unknown initialization journal; preserve for review')
        managed = {e['path']: e['sha256'] for e in value['entries'] if e['preserve'] is False}
        validate_managed(managed)
        return managed, init_recovery.digest(init_recovery.bounded(journal, private=True))
    return {}, None


def pending(root, confined):
    parent = confined(root, '.agentharbor/upgrades')
    if parent.exists():
        if not private_directory(parent):
            raise ValueError('Upgrade history must be private and user-owned')
        count = 0
        for entry in parent.iterdir():
            count += 1
            if count > 100:
                raise ValueError('Upgrade history budget exceeded; preserve for owner review')
            if entry.is_symlink() or not entry.is_dir() or not re.fullmatch('upgrade-[a-f0-9]{64}', entry.name):
                raise ValueError('Pending or unknown upgrade history; preserve for reviewed recovery')
            receipt = confined(root, '.agentharbor/upgrades/' + entry.name + '/complete.json')
            if not receipt.is_file():
                raise ValueError('Pending upgrade history; preserve for reviewed recovery')
            value = json.loads(init_recovery.bounded(receipt, private=True))
            plan_file = confined(root, '.agentharbor/upgrades/' + entry.name + '/plan.json')
            raw = init_recovery.bounded(plan_file, private=True)
            identity = init_recovery.digest(encoded(json.loads(raw)))
            if (not isinstance(value, dict) or value.get('schema') != 1
                    or value.get('plan_sha256') != identity or entry.name != 'upgrade-' + identity):
                raise ValueError('Upgrade history integrity changed; preserve for review')


def merge_defaults(existing, defaults):
    result = dict(existing)
    for name, value in defaults.items():
        if name not in result:
            result[name] = value
        elif isinstance(value, dict):
            if not isinstance(result[name], dict):
                raise ValueError('Known configuration group has an incompatible type')
            result[name] = merge_defaults(result[name], value)
    return result


def preview(root, source, confined, defaults, owner, reason):
    for value in (owner, reason):
        if not isinstance(value, str) or not value.strip() or len(value) > 500 or any(c in value for c in '\n\r'):
            raise ValueError('Owner and reason must be bounded nonempty single lines')
    managed, baseline_hash = baselines(root, confined)
    pending(root, confined)
    # Core integrity is checked but runtime database bytes are never staged or replaced.
    snapshot = init_recovery.state_snapshot(root, confined)
    entries = []
    files = sorted(p for p in (source / 'templates').rglob('*') if p.is_file())
    if not files or len(files) > MAX_FILES:
        raise ValueError('Template upgrade budget exceeded')
    for src in files:
        relative = str(src.relative_to(source / 'templates'))
        confined(source, 'templates/' + relative)
        new = init_recovery.bounded(src)
        dst = confined(root, relative)
        old = current(dst)
        old_hash = init_recovery.digest(old) if old is not None else None
        new_hash = init_recovery.digest(new)
        if old_hash == new_hash:
            action = 'keep'
        elif old is None:
            for parent in dst.parents:
                if parent == root:
                    break
                if parent.exists() and not parent.is_dir():
                    raise ValueError('Template destination parent is not a directory')
            action = 'create'
        elif managed.get(relative) == old_hash:
            action = 'update-owned'
        else:
            action = 'candidate-only'
        entries.append({'path': relative, 'before': old_hash, 'after': new_hash, 'action': action})
    config_path = confined(root, '.agentharbor/config.json')
    old_config = init_recovery.bounded(config_path)
    existing = json.loads(old_config)
    if not isinstance(existing, dict) or existing.get('schema_version') != 1:
        raise ValueError('Unknown configuration schema; upgrade refused')
    new_config_value = merge_defaults(existing, defaults)
    new_config = encoded(new_config_value) if new_config_value != existing else old_config
    config = {'before': init_recovery.digest(old_config), 'after': init_recovery.digest(new_config),
              'action': 'fill-defaults' if new_config != old_config else 'keep'}
    binding = {'schema': 1, 'root': str(root), 'entries': entries, 'config': config,
               'baseline_sha256': baseline_hash, 'managed_before': managed, 'owner': owner, 'reason': reason}
    validate_managed(managed_after(binding))
    # Bind approval to current SQLite bytes without duplicating an identical bundle
    # each time a task changes. Keep existing bundle identities recoverable.
    bundle_id = 'upgrade-' + init_recovery.digest(encoded(binding))
    token = init_recovery.digest(encoded({'plan': binding, 'state': snapshot}))
    return {'review': token, 'bundle_id': bundle_id, 'plan': binding, 'state_inspected': True,
            'database_replaced': False, 'note': 'Update only unchanged managed templates; preserve originals. Edited/unknown owner files receive private candidates. Fill only missing config defaults.'}


def replace_checked(root, relative, expected, raw, confined):
    dst = confined(root, relative)
    old = current(dst)
    if (init_recovery.digest(old) if old is not None else None) != expected:
        raise ValueError('Upgrade target changed during apply; preserve history for review')
    if old is None:
        init_recovery.write_new(dst, raw, private=relative.startswith('.agentharbor/'))
        return
    # Staging is in the same directory for atomic replacement; existing mode is preserved.
    descriptor, name = tempfile.mkstemp(prefix='.agentharbor-upgrade-', dir=dst.parent)
    temp = Path(name)
    try:
        with os.fdopen(descriptor, 'wb') as handle:
            handle.write(raw); handle.flush(); os.fsync(handle.fileno())
        os.chmod(temp, dst.stat().st_mode & 0o777)
        latest = current(confined(root, relative))
        if latest is None or init_recovery.digest(latest) != expected:
            raise ValueError('Upgrade target changed during apply')
        os.replace(temp, dst)
        descriptor = os.open(dst.parent, os.O_RDONLY | os.O_DIRECTORY)
        try: os.fsync(descriptor)
        finally: os.close(descriptor)
    finally:
        if temp.exists():
            temp.unlink()


def managed_after(plan):
    managed = dict(plan['managed_before'])
    for entry in plan['entries']:
        if entry['action'] in ('create', 'update-owned'):
            managed[entry['path']] = entry['after']
    return managed


def baseline_bytes(bundle, plan):
    return encoded({'schema': 1, 'managed': managed_after(plan), 'upgrade': bundle.name})


def install_plan(root, bundle, plan, confined, resume=False):
    # Read back every retained original before allowing any project switch.
    for entry in plan['entries']:
        if entry['before'] is not None:
            original = init_recovery.bounded(bundle / 'originals' / entry['path'], private=True)
            if init_recovery.digest(original) != entry['before']:
                raise ValueError('Preserved original failed read-back; no overwrite permitted')
    for name, field in (('config-before.json', 'before'), ('config-after.json', 'after')):
        raw = init_recovery.bounded(bundle / name, private=True)
        if init_recovery.digest(raw) != plan['config'][field]:
            raise ValueError('Preserved configuration failed read-back')
    for entry in plan['entries']:
        if entry['action'] in ('keep', 'candidate-only'):
            continue
        raw = init_recovery.bounded(bundle / 'templates' / entry['path'], private=True)
        if init_recovery.digest(raw) != entry['after']:
            raise ValueError('Staged template changed; preserve for recovery')
        dst = confined(root, entry['path'])
        actual = current(dst)
        if resume and actual is not None and init_recovery.digest(actual) == entry['after']:
            continue
        replace_checked(root, entry['path'], entry['before'], raw, confined)
    if plan['config']['action'] != 'keep':
        raw = init_recovery.bounded(bundle / 'config-after.json', private=True)
        if init_recovery.digest(raw) != plan['config']['after']:
            raise ValueError('Staged configuration changed; preserve for recovery')
        actual = current(confined(root, '.agentharbor/config.json'))
        if not (resume and actual is not None and init_recovery.digest(actual) == plan['config']['after']):
            replace_checked(root, '.agentharbor/config.json', plan['config']['before'], raw, confined)
    old_managed, old_baseline_hash = baselines(root, confined)
    baseline = baseline_bytes(bundle, plan)
    path = confined(root, '.agentharbor/template-baseline.json')
    baseline_already_applied = path.exists() and init_recovery.bounded(path, private=True) == baseline
    if old_baseline_hash != plan['baseline_sha256'] and not (resume and baseline_already_applied):
        raise ValueError('Template baseline changed; preserve upgrade for recovery')
    if managed_after(plan) != plan['managed_before'] and not baseline_already_applied:
        expected = init_recovery.digest(current(path)) if path.exists() else None
        replace_checked(root, '.agentharbor/template-baseline.json', expected, baseline, confined)
    init_recovery.write_new(bundle / 'complete.json', encoded({'schema': 1,
                             'plan_sha256': init_recovery.digest(encoded(plan)),
                             'managed': managed_after(plan), 'owner': plan['owner']}), private=True)


def recovery_preview(root, args, confined):
    if not re.fullmatch('upgrade-[a-f0-9]{64}', args.id):
        raise ValueError('Expected an exact upgrade bundle ID')
    bundle = confined(root, '.agentharbor/upgrades/' + args.id)
    if not private_directory(bundle):
        raise ValueError('Upgrade bundle must be private and user-owned')
    if confined(root, '.agentharbor/upgrades/' + args.id + '/complete.json').exists():
        raise ValueError('Upgrade is already complete; recovery refused')
    raw_plan = init_recovery.bounded(confined(root, '.agentharbor/upgrades/' + args.id + '/plan.json'), private=True)
    plan = json.loads(raw_plan)
    if (not isinstance(plan, dict) or plan.get('schema') != 1 or plan.get('root') != str(root)
            or init_recovery.digest(encoded(plan)) != args.id.removeprefix('upgrade-')):
        raise ValueError('Upgrade plan does not match bundle identity')
    if args.owner != plan.get('owner'):
        raise ValueError('Only the recorded cooperative owner can recover this upgrade')
    if not isinstance(args.reason, str) or not args.reason.strip() or len(args.reason) > 500 or any(c in args.reason for c in '\n\r'):
        raise ValueError('Recovery reason must be a bounded nonempty single line')
    entries = plan.get('entries')
    if not isinstance(entries, list) or not entries or len(entries) > MAX_FILES:
        raise ValueError('Invalid upgrade template budget')
    snapshots, seen = [], set()
    for entry in entries:
        relative = entry['path']
        if relative in seen or relative.startswith('.agentharbor/') or entry['action'] not in ('keep', 'candidate-only', 'create', 'update-owned'):
            raise ValueError('Invalid upgrade target')
        seen.add(relative)
        dst = confined(root, relative)
        staged = confined(root, '.agentharbor/upgrades/' + args.id + '/templates/' + relative)
        if init_recovery.digest(init_recovery.bounded(staged, private=True)) != entry['after']:
            raise ValueError('Staged template was changed; recovery refused')
        if entry['before'] is not None:
            original = confined(root, '.agentharbor/upgrades/' + args.id + '/originals/' + relative)
            if init_recovery.digest(init_recovery.bounded(original, private=True)) != entry['before']:
                raise ValueError('Preserved original was changed; recovery refused')
        actual_raw = current(dst)
        actual = init_recovery.digest(actual_raw) if actual_raw is not None else None
        allowed = (entry['before'], entry['after']) if entry['action'] in ('create', 'update-owned') else (entry['before'],)
        if actual not in allowed:
            raise ValueError('Project target changed; preserve for owner review')
        snapshots.append({'path': relative, 'current': actual})
    for name, field in (('config-before.json', 'before'), ('config-after.json', 'after')):
        raw = init_recovery.bounded(confined(root, '.agentharbor/upgrades/' + args.id + '/' + name), private=True)
        if init_recovery.digest(raw) != plan['config'][field]:
            raise ValueError('Preserved configuration was changed')
    config = init_recovery.digest(init_recovery.bounded(confined(root, '.agentharbor/config.json')))
    if config not in (plan['config']['before'], plan['config']['after']):
        raise ValueError('Project configuration changed; recovery refused')
    old_managed, old_hash = baselines(root, confined)
    path = confined(root, '.agentharbor/template-baseline.json')
    already = path.exists() and init_recovery.bounded(path, private=True) == baseline_bytes(bundle, plan)
    if old_hash != plan['baseline_sha256'] and not already:
        raise ValueError('Template baseline changed; recovery refused')
    snapshot = init_recovery.state_snapshot(root, confined)
    binding = {'state': snapshot, 'bundle': args.id, 'plan': init_recovery.digest(raw_plan), 'current': snapshots,
               'config': config, 'baseline': old_hash, 'owner': args.owner, 'reason': args.reason}
    return {'review': init_recovery.digest(encoded(binding)), 'bundle': bundle,
            'plan': plan, 'current': snapshots, 'database_replaced': False}


def execute(root, args, source, confined, defaults):
    import fcntl
    descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return _execute_locked(root, args, source, confined, defaults)
    finally:
        os.close(descriptor)


def _execute_locked(root, args, source, confined, defaults):
    if args.action in ('preview-recover', 'recover'):
        result = recovery_preview(root, args, confined)
        if args.action == 'preview-recover':
            return {'review': result['review'], 'bundle': args.id, 'current': result['current'], 'database_replaced': False}
        if args.review != result['review']:
            raise ValueError('Upgrade recovery preview is stale; preview again')
        install_plan(root, result['bundle'], result['plan'], confined, resume=True)
        return {'recovered': True, 'bundle': args.id, 'database_replaced': False}
    result = preview(root, source, confined, defaults, args.owner, args.reason)
    if args.action == 'preview':
        return result
    if result['review'] != args.review:
        raise ValueError('Upgrade preview is stale; preview again')
    plan = result['plan']
    if all(e['action'] == 'keep' for e in plan['entries']) and plan['config']['action'] == 'keep':
        return {'upgraded': False, 'already_current': True, 'database_replaced': False}
    parent = confined(root, '.agentharbor/upgrades')
    parent.mkdir(mode=0o700, exist_ok=True)
    bundle = parent / result['bundle_id']
    if bundle.exists():
        return {'upgraded': False, 'already_complete': True, 'bundle': str(bundle), 'database_replaced': False}
    bundle.mkdir(mode=0o700)
    # Retain all originals and verified new inputs before changing project files.
    for entry in plan['entries']:
        raw = init_recovery.bounded(confined(source, 'templates/' + entry['path']))
        if init_recovery.digest(raw) != entry['after']:
            raise ValueError('Template source changed during staging')
        init_recovery.write_new(bundle / 'templates' / entry['path'], raw, private=True)
        original = current(confined(root, entry['path']))
        if (init_recovery.digest(original) if original is not None else None) != entry['before']:
            raise ValueError('Project file changed during staging')
        if original is not None:
            init_recovery.write_new(bundle / 'originals' / entry['path'], original, private=True)
    config = init_recovery.bounded(confined(root, '.agentharbor/config.json'))
    if init_recovery.digest(config) != plan['config']['before']:
        raise ValueError('Configuration changed during staging')
    new_value = merge_defaults(json.loads(config), defaults)
    new_config = encoded(new_value) if new_value != json.loads(config) else config
    if init_recovery.digest(new_config) != plan['config']['after']:
        raise ValueError('Configuration defaults changed during staging')
    init_recovery.write_new(bundle / 'config-before.json', config, private=True)
    init_recovery.write_new(bundle / 'config-after.json', new_config, private=True)
    init_recovery.write_new(bundle / 'plan.json', encoded(plan), private=True)
    install_plan(root, bundle, plan, confined)
    return {'upgraded': True, 'bundle': str(bundle), 'database_replaced': False,
            'updated': [e['path'] for e in plan['entries'] if e['action'] in ('create', 'update-owned')],
            'merge_candidates': [e['path'] for e in plan['entries'] if e['action'] == 'candidate-only'],
            'configuration_changed': plan['config']['action'] != 'keep',
            'retention': 'Preserved originals and candidates; no automatic history deletion.'}
