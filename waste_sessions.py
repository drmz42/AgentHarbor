"""Bounded, read-only token-spend readers; never return transcript content.

Window is inclusive UTC [now - days, now], using event timestamps, not mtimes.
Missing/invalid timestamps are excluded. Claude sidechains are excluded. Claude
input excludes cache reads/writes, so writes count toward uncached spend; Codex
input includes cached input, which is subtracted. Output includes reasoning when
already included by the harness (never added again). Codex cumulative snapshots
are differenced before window filtering; repeats add no call, and any decreasing
counter begins a new counter epoch. Last-call usage supplies context, with delta
input as fallback. An explicit compaction suppresses the next inferred drop;
otherwise a strictly greater than 50% context drop counts as a compaction.

Readers return only allowlisted fields. IDs with a conventional hex/UUID shape
use their first eight characters; all others are hashed. Models outside known
public model-name shapes are replaced with 'unknown'. No filenames are emitted.
This is a token proxy, not currency cost or billing reconciliation. Truncated
IDs can collide; rows are grouped by full identity and tool before truncation.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
from datetime import datetime, timedelta, timezone

from insights import MAX_SESSION_BYTES, MAX_SESSION_FILES

_MODEL = re.compile(r'(?:claude-(?:opus|sonnet|haiku)(?:-[0-9]+){0,4}|claude-[0-9]+(?:-[0-9]+)?-(?:opus|sonnet|haiku)(?:-[0-9]+)*|gpt-(?:[0-9]+(?:\.[0-9]+)?o?|x)(?:-(?:codex|max|mini|nano|preview|pro|latest|[0-9]{4,8}))*|o[1-9](?:-mini|-pro|-preview)?|codex-mini(?:-latest)?)\Z')


def _model(value):
    return value if isinstance(value, str) and len(value) <= 60 and _MODEL.fullmatch(value) else 'unknown'


def _id(value):
    if re.fullmatch(r'[a-fA-F0-9]{8,}(?:-[a-fA-F0-9]+)*', value):
        return value[:8]
    return hashlib.sha256(value.encode('utf-8', errors='replace')).hexdigest()[:8]


def _time(value):
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        result = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return result.astimezone(timezone.utc) if result.tzinfo else None
    except (ValueError, OverflowError):
        return None


def _count(value):
    return value if type(value) is int and 0 <= value <= 10**15 else 0


def _records(path):
    """No symlink components; no FIFO/device reads; bound even growing files."""
    path = Path(path).absolute()
    try:
        if any(p.is_symlink() for p in (path, *path.parents)):
            return
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_SESSION_BYTES:
                return
            remaining = MAX_SESSION_BYTES
            while remaining > 0:
                line = handle.readline(remaining + 1)
                if not line or len(line) > remaining:
                    break
                remaining -= len(line)
                try:
                    record = json.loads(line)
                except (ValueError, UnicodeError, RecursionError):
                    continue
                if isinstance(record, dict):
                    yield record
    except OSError:
        return


class _Session:
    def __init__(self, session, tool):
        self.row = dict(id=_id(session), tool=tool, model='unknown', calls=0,
                        peak_context=0, compactions=0, total_uncached_output_tokens=0,
                        first_timestamp=None, last_timestamp=None)
        self.previous = None
        self.explicit = False
        self.totals = None
        self.messages = set()
        self.snapshots = set()

    def compact(self, inside):
        if inside:
            self.row['compactions'] += 1
        self.explicit = True

    def call(self, timestamp, inside, model, context, cost):
        if inside:
            row = self.row
            row['calls'] += 1
            row['peak_context'] = max(row['peak_context'], context)
            row['total_uncached_output_tokens'] += cost
            row['model'] = _model(model)
            if self.previous is not None and context * 2 < self.previous and not self.explicit:
                row['compactions'] += 1
            stamp = timestamp.isoformat().replace('+00:00', 'Z')
            if row['first_timestamp'] is None or timestamp < _time(row['first_timestamp']):
                row['first_timestamp'] = stamp
            if row['last_timestamp'] is None or timestamp > _time(row['last_timestamp']):
                row['last_timestamp'] = stamp
        self.previous, self.explicit = context, False


def _read(path, tool, states, since, until, project):
    session = None
    model = None
    for record in _records(path):
        payload = record.get('payload')
        payload = payload if isinstance(payload, dict) else {}
        if tool == 'claude':
            if record.get('isSidechain'):
                continue
            if project is not None and record.get('cwd') != project:
                continue
            identity = record.get('sessionId')
        else:
            if record.get('type') == 'session_meta':
                identity = payload.get('id') or payload.get('session_id')
                session = None
                model = None
                if project is not None and payload.get('cwd') != project:
                    continue
                if isinstance(identity, str) and 0 < len(identity) <= 256:
                    session = states.setdefault((tool, identity), _Session(identity, tool))
            if record.get('type') == 'turn_context':
                if project is not None and payload.get('cwd', project) != project:
                    # Cumulative counters after a project switch include foreign usage.
                    session = None
                model = payload.get('model')
            identity = None
        if tool == 'claude' and isinstance(identity, str) and 0 < len(identity) <= 256:
            session = states.setdefault((tool, identity), _Session(identity, tool))
        elif tool == 'claude':
            session = None
        if session is None:
            continue
        timestamp = _time(record.get('timestamp'))
        if timestamp is None:
            continue
        inside = since <= timestamp <= until
        if (record.get('isCompactSummary') is True or record.get('subtype') == 'compact_boundary'
                or record.get('type') == 'compacted' or payload.get('type') in ('context_compacted', 'compact_boundary')):
            session.compact(inside)
            continue
        if tool == 'claude':
            message = record.get('message')
            if record.get('type') != 'assistant' or not isinstance(message, dict):
                continue
            usage = message.get('usage')
            if not isinstance(usage, dict):
                continue
            mid = message.get('id')
            if isinstance(mid, str):
                if mid in session.messages:
                    continue
                session.messages.add(mid)
            inp, out, write, cached = (_count(usage.get(k)) for k in
                ('input_tokens', 'output_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens'))
            session.call(timestamp, inside, message.get('model'), inp + write + cached, inp + write + out)
        else:
            info = payload.get('info')
            if payload.get('type') != 'token_count' or not isinstance(info, dict):
                continue
            usage = info.get('total_token_usage')
            if not isinstance(usage, dict):
                continue
            totals = tuple(_count(usage.get(k)) for k in ('input_tokens', 'output_tokens', 'cached_input_tokens'))
            fingerprint = (timestamp, totals)
            if fingerprint in session.snapshots:
                continue
            session.snapshots.add(fingerprint)
            previous = session.totals
            session.totals = totals
            if totals == previous:
                continue
            delta = totals if previous is None or any(a < b for a, b in zip(totals, previous)) else tuple(a-b for a,b in zip(totals, previous))
            last = info.get('last_token_usage')
            context = _count(last.get('input_tokens')) if isinstance(last, dict) else delta[0]
            session.call(timestamp, inside, model, context, max(0, delta[0] - delta[2]) + delta[1])


def sessions(claude_dir=None, codex_dir=None, days=7, top=10, *, now=None, project=None):
    """Return ranked safe rows; scan at most MAX_SESSION_FILES candidates total.

    Missing roots are empty. Defaults match local Claude/Codex storage. File
    traversal does not follow directory links. File/count caps apply before
    parsing, including malformed and oversized candidate files. No mtime filter
    is used: copying a transcript must not change its reporting window.
    """
    if type(days) not in (int, float) or not math.isfinite(days) or days <= 0:
        raise ValueError('days must be positive and finite')
    if type(top) is not int or not 1 <= top <= MAX_SESSION_FILES:
        raise ValueError('top is outside report bounds')
    until = now or datetime.now(timezone.utc)
    if until.tzinfo is None:
        raise ValueError('now must include a timezone')
    until = until.astimezone(timezone.utc)
    since = until - timedelta(days=days)
    states, scanned = {}, 0
    for tool, root in (('claude', claude_dir if claude_dir is not None else '~/.claude/projects'),
                       ('codex', codex_dir if codex_dir is not None else '~/.codex/sessions')):
        root = Path(root).expanduser().absolute()
        if any(p.is_symlink() for p in (root, *root.parents)):
            continue
        for directory, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not (Path(directory) / d).is_symlink())
            for name in sorted(files):
                if not name.endswith('.jsonl'):
                    continue
                if scanned >= MAX_SESSION_FILES:
                    break
                scanned += 1
                _read(Path(directory) / name, tool, states, since, until, project)
            if scanned >= MAX_SESSION_FILES:
                break
    rows = [s.row for s in states.values() if s.row['calls']]
    return sorted(rows, key=lambda r: (-r['total_uncached_output_tokens'], r['tool'], r['id']))[:top]
