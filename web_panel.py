"""Opt-in loopback task panel; no daemon, reverse proxy or public listener."""
import argparse
import base64
import hashlib
import re
import time
from urllib.parse import urlsplit, parse_qs
from contextlib import closing
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import secrets
import sqlite3


def port_number(value):
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError('Port must be an integer') from None
    if not 0 <= number <= 65535:
        raise argparse.ArgumentTypeError('Port must be between 0 and 65535')
    return number


def token_path(root, confined):
    return confined(root, '.agentharbor/web-token')


def initialize(root, confined, database):
    with closing(database(root)):
        pass
    path = token_path(root, confined)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'w') as handle:
        handle.write(secrets.token_hex(32) + '\n')
        handle.flush()
        os.fsync(handle.fileno())
    return {'token_file': str(path), 'listen': '127.0.0.1 only',
            'note': 'Read the private file locally; paste its value into the panel. Token is never returned by this command.'}


def load_token(root, confined):
    path = token_path(root, confined)
    stat = path.stat()
    if not path.is_file() or stat.st_uid != os.getuid() or stat.st_mode & 0o077 or stat.st_size != 65:
        raise ValueError('Web token must be a private user-owned 64-hex file; run web init')
    token = path.read_text().strip()
    if len(token) != 64 or any(c not in '0123456789abcdef' for c in token):
        raise ValueError('Invalid web token file')
    return token


def annotate_page(db, rows):
    """Only routing metadata. No worktree paths, review text, plan or proof."""
    if not rows:
        return
    by_id = {item['id']: item for item in rows}
    ids = list(by_id)
    placeholders = ','.join('?' for _ in ids)
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'task_dependencies' in tables:
        for task, count in db.execute(
                f'SELECT d.id,count(*) FROM task_dependencies d JOIN tasks t ON t.id=d.depends_on '
                f"WHERE d.id IN ({placeholders}) AND t.status!='done' GROUP BY d.id", ids):
            by_id[task]['blocked_by'] = count
    if 'acceptance_contracts' in tables:
        for (task,) in db.execute(f'SELECT id FROM acceptance_contracts WHERE id IN ({placeholders})', ids):
            by_id[task]['workflow'] = 'required'
    if 'workspace_lifecycle' in tables:
        for (raw,) in db.execute('SELECT contract FROM workspace_lifecycle LIMIT 1001'):
            contract = json.loads(raw)
            if contract.get('workflow') and contract.get('task_id') in by_id:
                by_id[contract['task_id']]['workflow'] = 'required'
    if 'review_packets' in tables:
        for task, decision in db.execute(
                f'SELECT task_id,decision FROM review_packets WHERE seq IN '
                f'(SELECT max(seq) FROM review_packets WHERE task_id IN ({placeholders}) GROUP BY task_id)', ids):
            if decision in ('returned', 'pending', 'accepted'):
                by_id[task]['workflow'] = decision


def task_page(root, query, token, database):
    if len(query) > 4096:
        raise ValueError('Query exceeds budget')
    parameters = parse_qs(query, keep_blank_values=True, strict_parsing=True, max_num_fields=4,
                          encoding='utf-8', errors='strict')
    if set(parameters) - {'limit', 'status', 'search', 'cursor'} or any(len(v) != 1 for v in parameters.values()):
        raise ValueError('Unsupported or duplicate page parameter')
    value = lambda name, default: parameters.get(name, [default])[0]
    limit = int(value('limit', '20'))
    status = value('status', 'active')
    search = value('search', '')
    if not 1 <= limit <= 100 or status not in ('active', 'open', 'doing', 'done', 'all') or len(search) > 100:
        raise ValueError('Invalid page filters')
    scope = {'status': status, 'search': search, 'limit': limit}
    after = None
    cursor = value('cursor', '')
    if cursor:
        if len(cursor) > 2048 or not re.fullmatch(r'[A-Za-z0-9_-]+\.[0-9a-f]{64}', cursor):
            raise ValueError('Invalid page cursor')
        encoded, signature = cursor.split('.')
        expected = hmac.new(token.encode(), encoded.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise ValueError('Invalid page cursor signature')
        position = json.loads(base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4)))
        if not isinstance(position, dict) or position.get('scope') != scope:
            raise ValueError('Page cursor does not match filters')
        after = position.get('after')
        if (not isinstance(after, list) or len(after) != 2 or type(after[0]) is not int
                or not 0 <= after[0] <= 2**63-1 or not isinstance(after[1], str)
                or not re.fullmatch('AH-[A-F0-9]{12}', after[1])):
            raise ValueError('Invalid cursor position')
    where, arguments = [], []
    if status == 'active':
        where.append("status!='done'")
    elif status != 'all':
        where.append('status=?'); arguments.append(status)
    if search:
        where.append('instr(casefold(title),?)>0'); arguments.append(search.casefold())
    if after is not None:
        where.append('(created>? OR (created=? AND id>?))'); arguments.extend([after[0], after[0], after[1]])
    with closing(database(root)) as db:
        deadline = time.monotonic() + 2
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        db.create_function('casefold', 1, lambda text: text.casefold(), deterministic=True)
        db.execute('BEGIN')
        clause = ' WHERE ' + ' AND '.join(where) if where else ''
        rows = [dict(row) for row in db.execute('SELECT * FROM tasks' + clause + ' ORDER BY created,id LIMIT ?',
                                              [*arguments, limit + 1])]
        annotate_page(db, rows[:limit])
    more = len(rows) > limit
    items = rows[:limit]
    next_cursor = None
    if more:
        last = items[-1]
        encoded = base64.urlsafe_b64encode(json.dumps({'scope': scope, 'after': [last['created'], last['id']]},
                                                     sort_keys=True).encode()).decode().rstrip('=')
        next_cursor = encoded + '.' + hmac.new(token.encode(), encoded.encode(), hashlib.sha256).hexdigest()
    return {'items': items, 'next_cursor': next_cursor, 'filters': scope, 'snapshot': False}


def waste_page(root, query):
    # Paths are deliberately not accepted over HTTP.
    if len(query) > 256:
        raise ValueError('Query exceeds budget')
    parameters = parse_qs(query, keep_blank_values=True, strict_parsing=True,
                          max_num_fields=2, encoding='utf-8', errors='strict')
    if set(parameters) - {'days', 'top'} or any(len(v) != 1 for v in parameters.values()):
        raise ValueError('Unsupported or duplicate parameter')
    values = {}
    from insights import MAX_SESSION_FILES
    for name, default, maximum in (('days', '7', 365), ('top', '10', MAX_SESSION_FILES)):
        value = parameters.get(name, [default])[0]
        if not re.fullmatch(r'[0-9]{1,4}', value) or not 1 <= int(value) <= maximum:
            raise ValueError('Invalid report bounds')
        values[name] = int(value)
    import waste_sessions
    return waste_sessions.sessions(project=str(root), **values)


class PanelServer(HTTPServer):
    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(3)
        return connection, address


def reports_installed():
    return Path(__file__).with_name('waste_sessions.py').is_file()


def make_server(root, port, confined, database, tasks, *, project_sessions=False):
    with closing(database(root)):
        pass
    token = load_token(root, confined)
    nonce = secrets.token_hex(16)
    reports = project_sessions and reports_installed()
    template = Path(__file__).with_name('web_ui.html').read_text(encoding='utf-8')
    ui = template.replace('__NONCE__', nonce).replace('__REPORTS__', str(reports).lower()).encode()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.0'
        server_version = 'AgentHarbor'
        sys_version = ''

        def log_message(self, *_):
            pass  # Headers, task titles and tokens never enter access logs.

        def send_error(self, code, message=None, explain=None):
            # BaseHTTPRequestHandler otherwise reflects hostile request text.
            self.send(code, {'error': 'HTTP request refused'})

        def send(self, code, value, html=False):
            data = value if html else json.dumps(value, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header('Content-Type', 'text/html; charset=utf-8' if html else 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('X-Frame-Options', 'DENY')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Security-Policy',
                             "default-src 'none'; script-src 'nonce-" + nonce + "'; style-src 'nonce-" + nonce + "'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(data)

        def allowed(self, authenticated=True):
            expected_host = '127.0.0.1:' + str(self.server.server_port)
            if self.headers.get_all('Host', []) != [expected_host]:
                self.send(403, {'error': 'Use the exact loopback URL printed by web serve'})
                return False
            origins = self.headers.get_all('Origin', [])
            if origins and origins != ['http://' + expected_host]:
                self.send(403, {'error': 'Cross-origin requests are refused'})
                return False
            if authenticated:
                authorization = self.headers.get_all('Authorization', [])
                if len(authorization) != 1 or not hmac.compare_digest(authorization[0].encode('utf-8'), ('Bearer ' + token).encode()):
                    self.send(401, {'error': 'Project token required'})
                    return False
            return True

        def do_GET(self):
            if self.path == '/':
                if self.allowed(False):
                    self.send(200, ui, html=True)
                return
            if not self.allowed():
                return
            if urlsplit(self.path).path == '/api/waste/sessions':
                try:
                    if not reports:
                        self.send(404, {'error': 'Session reports disabled'})
                        return
                    self.send(200, waste_page(root, urlsplit(self.path).query))
                except ValueError:
                    self.send(400, {'error': 'Invalid session report query'})
                except (OSError, OverflowError):
                    self.send(409, {'error': 'Session report unavailable; inspect local inputs'})
                return
            if urlsplit(self.path).path == '/api/tasks/page':
                try:
                    self.send(200, task_page(root, urlsplit(self.path).query, token, database))
                except (ValueError, OSError, sqlite3.Error):
                    self.send(409, {'error': 'Invalid page request or cursor; restart from the first page'})
                return
            if self.path not in ('/api/tasks', '/api/tasks/all', '/api/history'):
                self.send(404, {'error': 'Unknown route'})
                return
            try:
                args = argparse.Namespace(action='history' if self.path == '/api/history' else 'list',
                                          limit=100, all=self.path == '/api/tasks/all')
                self.send(200, tasks(root, args))
            except (ValueError, OSError, sqlite3.Error):
                self.send(409, {'error': 'Project state unavailable; inspect it locally'})

        def do_POST(self):
            if not self.allowed():
                return
            if self.path != '/api/tasks':
                self.send(404, {'error': 'Unknown route'})
                return
            if self.headers.get_all('Transfer-Encoding') or self.headers.get_all('Content-Type', []) != ['application/json']:
                self.send(400, {'error': 'Expected fixed-length JSON'})
                return
            try:
                lengths = self.headers.get_all('Content-Length', [])
                if len(lengths) != 1 or not lengths[0].isdigit() or not 1 <= int(lengths[0]) <= 8192:
                    raise ValueError('Request must contain at most 8192 bytes')
                raw = self.rfile.read(int(lengths[0]))
                if len(raw) != int(lengths[0]):
                    raise ValueError('Incomplete request')
                body = json.loads(raw.decode('utf-8'))
                if not isinstance(body, dict) or body.get('action') not in ('add', 'claim', 'done'):
                    raise ValueError('Expected add, claim or done')
                fields = {'title'} if body['action'] == 'add' else {'id', 'owner'}
                optional = {'why', 'success'} if body['action'] == 'add' else set()
                if (not fields <= body.keys() or body.keys() - {'action'} - fields - optional
                        or any(not isinstance(body[key], str) or len(body[key]) > 500
                               for key in body.keys() - {'action'})):
                    raise ValueError('Invalid task fields')
                self.send(200, tasks(root, argparse.Namespace(**body)))
            except (ValueError, RecursionError):
                # JSON parse messages may include untrusted contents; return a bounded generic error.
                self.send(409, {'error': 'Invalid request or task transition; refresh and verify title, owner and state'})
            except (OSError, sqlite3.Error):
                self.send(409, {'error': 'Project state unavailable; inspect it locally'})

    return PanelServer(('127.0.0.1', port), Handler)


def execute(root, args, confined, database, tasks):
    if args.action == 'init':
        return initialize(root, confined, database)
    with make_server(root, args.port, confined, database, tasks,
                     project_sessions=getattr(args, 'project_sessions', False)) as server:
        print(json.dumps({'url': 'http://127.0.0.1:' + str(server.server_port),
                          'scope': 'single project; foreground loopback server', 'stop': 'Ctrl-C'}), flush=True)
        try:
            server.serve_forever(poll_interval=0.5)
        except KeyboardInterrupt:
            pass
    return {'web_panel': 'stopped'}
