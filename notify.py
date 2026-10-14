"""Opt-in outbound notifications through one owner-configured webhook.

The webhook URL is a credential: it is read from stdin, stored in a private
0600 file and never printed. Nothing is sent unless the owner configured it.
"""
import json
import os
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request

FORMATS = ('json', 'slack', 'discord', 'telegram')
EVENTS = ('incident', 'pressure', 'drift', 'manual')


def path(root):
    return root / '.agentharbor/notify.json'


def load(root):
    target = path(root)
    if not target.is_file() or target.is_symlink():
        return None
    if target.stat().st_mode & 0o077:
        raise ValueError('notify.json must be private (chmod 600)')
    return json.loads(target.read_text()[:8192])


def setup(root, kind, chat_id, events, stdin=None):
    url = (stdin or sys.stdin).readline().strip()
    if kind not in FORMATS or not re.match(r'^https://[^\s]+$', url) or len(url) > 2000:
        raise ValueError('Provide an https webhook URL on stdin and a known --format')
    if kind == 'telegram' and not re.match(r'^-?\d{1,20}$|^@\w{4,64}$', chat_id or ''):
        raise ValueError('Telegram needs --chat-id')
    events = sorted(set(events or EVENTS))
    if any(e not in EVENTS for e in events):
        raise ValueError('Unknown event')
    target = path(root)
    temporary = target.with_name('.notify.%d.tmp' % os.getpid())
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w') as handle:
        json.dump({'url': url, 'format': kind, 'chat_id': chat_id or '', 'events': events}, handle)
    os.replace(temporary, target)
    return {'configured': True, 'format': kind, 'events': events, 'url_shown': False}


def payload(config, text):
    kind = config['format']
    if kind == 'slack':
        return {'text': text}
    if kind == 'discord':
        return {'content': text[:1900]}
    if kind == 'telegram':
        return {'chat_id': config['chat_id'], 'text': text[:3900], 'disable_web_page_preview': True}
    return {'source': 'agentharbor', 'text': text}


def send(root, event, text):
    config = load(root)
    if config is None or event not in config.get('events', []):
        return {'sent': False, 'reason': 'not configured for this event'}
    body = json.dumps(payload(config, '[AgentHarbor] ' + text[:3500])).encode()
    request = urllib.request.Request(config['url'], data=body, method='POST',
                                     headers={'Content-Type': 'application/json', 'User-Agent': 'AgentHarbor'})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return {'sent': 200 <= response.status < 300, 'status': response.status}
    except urllib.error.HTTPError as exc:
        return {'sent': False, 'status': exc.code}
    except (urllib.error.URLError, OSError) as exc:
        return {'sent': False, 'error': type(getattr(exc, 'reason', exc)).__name__}


def execute(root, args):
    if args.action == 'setup':
        return setup(root, args.format, args.chat_id, args.event)
    if args.action == 'status':
        config = load(root)
        return {'configured': bool(config), 'format': config and config['format'],
                'events': config and config['events'], 'url_shown': False}
    if args.action == 'disable':
        target = path(root)
        if target.is_file() and not target.is_symlink():
            target.unlink()
        return {'configured': False}
    result = send(root, 'manual', args.message or 'Test notification')
    if not result['sent']:
        raise ValueError('Notification not sent: %s' % (result.get('reason') or result.get('status') or result.get('error')))
    return result
