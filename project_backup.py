"""Private online SQLite checkpoints; reviewed restoration lives in checkpoint_restore."""
from contextlib import closing
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import time
import uuid

MAX_DATABASE = 256 * 1024 * 1024
MAX_CONFIG = 2 * 1024 * 1024
REQUIRED = {'tasks', 'events', 'workspaces', 'artifacts'}
OPTIONAL = {'workspace_lifecycle', 'workspace_edit_scopes', 'task_details', 'task_reviews', 'incidents',
            'task_dependencies', 'cleanup_log', 'artifact_lifecycle', 'review_packets', 'workflow_handoffs',
            'acceptance_contracts', 'session_usage'}
USAGE_COLUMNS = ('session', 'harness', 'ended', 'models', 'input', 'output', 'cache_write', 'cache_read', 'tasks')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inspect_database(path):
    if path.stat().st_size > MAX_DATABASE:
        raise ValueError('Database exceeds 256 MiB checkpoint budget')
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=2)) as db:
        if db.execute('PRAGMA user_version').fetchone()[0] != 1:
            raise ValueError('Unsupported backup database schema')
        deadline = time.monotonic() + 5
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        db.execute('PRAGMA trusted_schema=OFF')
        if db.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
            raise ValueError('Database integrity check failed')
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not REQUIRED.issubset(tables) or tables - REQUIRED - OPTIONAL:
            raise ValueError('Unknown or incomplete backup schema')
        if 'session_usage' in tables:
            columns = tuple(row[1] for row in db.execute('PRAGMA table_xinfo(session_usage)'))
            if columns != USAGE_COLUMNS:
                raise ValueError('Unknown session usage schema')
        return {table: db.execute('SELECT count(*) FROM "' + table + '"').fetchone()[0]
                for table in sorted(tables)}


def directory(root, confined):
    path = confined(root, '.agentharbor/backups')
    if path.exists() and (not path.is_dir() or path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077):
        raise ValueError('Backup directory must be private and user-owned')
    return path


def config_bytes(root, confined):
    path = confined(root, '.agentharbor/config.json')
    if not path.is_file() or path.stat().st_size > MAX_CONFIG:
        raise ValueError('Missing or oversized project configuration')
    raw = path.read_bytes()
    config = json.loads(raw)
    if not isinstance(config, dict) or config.get('schema_version') != 1:
        raise ValueError('Unsupported configuration schema')
    return raw


def verify(path):
    info = path.stat()
    if path.is_symlink() or not path.is_dir() or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError('Unsafe checkpoint directory')
    if {p.name for p in path.iterdir()} != {'state.sqlite3', 'config.json', 'receipt.json'}:
        raise ValueError('Unexpected checkpoint contents; preserve for review')
    for name in ('state.sqlite3', 'config.json', 'receipt.json'):
        file = path / name
        info = file.lstat()
        if file.is_symlink() or not file.is_file() or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_nlink != 1:
            raise ValueError('Unsafe checkpoint file')
    if (path / 'receipt.json').stat().st_size > MAX_CONFIG:
        raise ValueError('Oversized checkpoint receipt')
    receipt = json.loads((path / 'receipt.json').read_text())
    if not isinstance(receipt, dict) or receipt.get('schema') != 1:
        raise ValueError('Unsupported checkpoint receipt')
    for name in ('owner', 'reason', 'release_when'):
        value = receipt.get(name)
        if not isinstance(value, str) or not value.strip() or len(value) > 500 or any(c in value for c in '\n\r'):
            raise ValueError('Invalid checkpoint retention receipt')
    date.fromisoformat(receipt['review_on'])
    for name in ('state.sqlite3', 'config.json'):
        # Hash without loading a potentially large database into memory.
        with (path / name).open('rb') as handle:
            actual = hashlib.file_digest(handle, 'sha256').hexdigest()
        if actual != receipt.get('sha256', {}).get(name):
            raise ValueError('Checkpoint checksum changed')
    if (path / 'config.json').stat().st_size > MAX_CONFIG:
        raise ValueError('Oversized checkpoint configuration')
    config = json.loads((path / 'config.json').read_bytes())
    if not isinstance(config, dict) or config.get('schema_version') != 1:
        raise ValueError('Unsupported checkpoint configuration')
    counts = inspect_database(path / 'state.sqlite3')
    if counts != receipt.get('rows'):
        raise ValueError('Checkpoint record counts differ')
    # Actual isolated reopen/copy proof; this never opens an active project for writes.
    with tempfile.TemporaryDirectory(dir=path.parent, prefix='.verify-') as temp:
        restored = Path(temp) / 'state.sqlite3'
        shutil.copyfile(path / 'state.sqlite3', restored)
        os.chmod(restored, 0o600)
        if inspect_database(restored) != counts:
            raise ValueError('Isolated checkpoint reopen failed')
    return {'verified': True, 'rows': counts, 'isolated_reopen': True,
            'active_restore_supported': True, 'active_restore_requires_separate_review': True, 'checkpoint': str(path)}


def create(root, args, confined, database):
    for name in ('owner', 'reason', 'release_when'):
        value = getattr(args, name)
        if not value.strip() or len(value) > 500 or any(c in value for c in '\n\r'):
            raise ValueError('Checkpoint retention fields must be bounded single lines')
    if date.fromisoformat(args.review_on) < date.today():
        raise ValueError('Review date must be today or later')
    if confined(root, '.agentharbor/state.sqlite3').stat().st_size > MAX_DATABASE:
        raise ValueError('Database exceeds 256 MiB checkpoint budget')
    original_config = config_bytes(root, confined)
    parent = directory(root, confined)
    parent.mkdir(mode=0o700, exist_ok=True)
    identity = 'checkpoint-' + uuid.uuid4().hex
    final = parent / identity
    with tempfile.TemporaryDirectory(dir=parent, prefix='.create-') as temp:
        stage = Path(temp) / 'checkpoint'
        stage.mkdir(mode=0o700)
        path = stage / 'state.sqlite3'
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(descriptor)
        deadline = time.monotonic() + 5
        def progress(status, remaining, total):
            if time.monotonic() > deadline:
                raise ValueError('Checkpoint copy deadline exceeded')
        with closing(database(root)) as source, closing(sqlite3.connect(path)) as target:
            source.backup(target, pages=64, progress=progress, sleep=.05)
        if config_bytes(root, confined) != original_config:
            raise ValueError('Configuration changed during checkpoint; retry after review')
        (stage / 'config.json').write_bytes(original_config)
        (stage / 'config.json').chmod(0o600)
        counts = inspect_database(path)
        with path.open('rb') as handle:
            database_hash = hashlib.file_digest(handle, 'sha256').hexdigest()
        receipt = {'schema': 1, 'created_at': datetime.now(timezone.utc).isoformat(),
                   'owner': args.owner, 'reason': args.reason, 'release_when': args.release_when,
                   'review_on': args.review_on, 'rows': counts,
                   'sha256': {'state.sqlite3': database_hash, 'config.json': digest(original_config)},
                   'scope': 'project database and full config; web/Guard token files and external state not collected'}
        (stage / 'receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
        (stage / 'receipt.json').chmod(0o600)
        verify(stage)
        for name in ('state.sqlite3', 'config.json', 'receipt.json'):
            with (stage / name).open('rb') as handle:
                os.fsync(handle.fileno())
        descriptor = os.open(stage, os.O_RDONLY | os.O_DIRECTORY)
        try: os.fsync(descriptor)
        finally: os.close(descriptor)
        os.rename(stage, final)
        descriptor = os.open(parent, os.O_RDONLY | os.O_DIRECTORY)
        try: os.fsync(descriptor)
        finally: os.close(descriptor)
    return {'created': str(final), 'verified': True, 'rows': counts, 'retention': 'explicit owner review; no automatic deletion',
            'active_restore_supported': True, 'active_restore_requires_separate_review': True}


def execute(root, args, confined, database):
    if args.action == 'create':
        return create(root, args, confined, database)
    parent = directory(root, confined)
    if args.action == 'list':
        records = []
        if parent.exists():
            with os.scandir(parent) as entries:
                for entry in entries:
                    if not re.fullmatch('checkpoint-[a-f0-9]{32}', entry.name):
                        continue
                    records.append({'id': entry.name, 'symlink': entry.is_symlink()})
                    if len(records) >= 100:
                        return {'checkpoints': records, 'listing_complete': False}
        return {'checkpoints': records, 'listing_complete': True}
    if not re.fullmatch('checkpoint-[a-f0-9]{32}', args.id):
        raise ValueError('Expected an exact checkpoint ID')
    return verify(parent / args.id)
