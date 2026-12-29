"""Read-only operator reports: agents, host hardening, updates and HTTP gates.

Nothing here changes the host. Findings carry plain-language advice and the
exact next command where one exists; unknown means it could not be read.
"""
from contextlib import closing
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import workspace_lifecycle

AGENT_NAMES = re.compile(r'(^|/)(claude|codex|gemini|opencode|aider|cursor-agent|goose|amp|qwen)(\.exe|\.js)?$')
CLOCK = os.sysconf('SC_CLK_TCK') if hasattr(os, 'sysconf') else 100


def user_name(uid):
    import pwd
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:
        return str(uid)


def boot_time():
    for line in Path('/proc/stat').read_text().splitlines():
        if line.startswith('btime '):
            return int(line.split()[1])
    return None


def agent_processes(limit=50):
    """Agent CLIs by executable/argv name. Command lines beyond the name are not reported."""
    found, btime = [], None
    try:
        btime = boot_time()
    except OSError:
        pass
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            argv = (entry / 'cmdline').read_bytes().split(b'\0')
            names = [a.decode(errors='replace') for a in argv[:3] if a]
            match = next((m.group(2) for n in names for m in [AGENT_NAMES.search(n.split()[0] if n else '')] if m), None)
            if not match:
                continue
            stat = (entry / 'stat').read_text()
            fields = stat[stat.rindex(')') + 2:].split()
            started = btime + int(fields[19]) // CLOCK if btime else None
            try:
                cwd = os.readlink(entry / 'cwd')
            except OSError:
                cwd = None
            found.append({'pid': int(entry.name), 'ppid': int(fields[1]), 'agent': match,
                          'user': user_name(entry.stat().st_uid),
                          'running_minutes': int((time.time() - started) // 60) if started else None, 'cwd': cwd})
        except (OSError, ValueError, IndexError):
            continue
    # One row per agent session: drop helpers whose parent is the same kind of agent.
    kinds = {r['pid']: r['agent'] for r in found}
    found = [r for r in found if kinds.get(r['ppid']) != r['agent']]
    found.sort(key=lambda r: r['pid'])
    for row in found:
        del row['ppid']
    return found[:limit], len(found) > limit


def agents(root, database):
    processes, truncated = agent_processes()
    result = {'processes': processes, 'processes_truncated': truncated, 'claimed_tasks': [], 'workspaces': []}
    if (root / '.agentharbor/state.sqlite3').is_file():
        db = database(root)
        try:
            result['claimed_tasks'] = [dict(r) for r in db.execute(
                "SELECT id,title,owner FROM tasks WHERE status='doing' ORDER BY created LIMIT 50")]
            has_scopes = db.execute("SELECT 1 FROM sqlite_master WHERE name='workspace_edit_scopes'").fetchone()
            for row in db.execute("SELECT path,owner,status FROM workspaces WHERE status!='released' "
                                  "ORDER BY path LIMIT 50"):
                item = dict(row)
                item['scopes'] = [r[0] for r in db.execute(
                    "SELECT target FROM workspace_edit_scopes WHERE workspace=? AND status='active' LIMIT 20",
                    (row['path'],))] if has_scopes else []
                item['exists'] = Path(row['path']).is_dir()
                contract = workspace_lifecycle.metadata(db, row['path']) or {}
                item.update(purpose=contract.get('purpose'), task_id=contract.get('task_id'),
                            review_on=contract.get('review_on'), release_when=contract.get('release_when'))
                item['observed_processes'] = [process['pid'] for process in processes
                    if process.get('cwd') == row['path'] or (process.get('cwd') or '').startswith(row['path'] + '/')]
                result['workspaces'].append(item)
        finally:
            db.close()
    owners = {t['owner'] for t in result['claimed_tasks']} | {w['owner'] for w in result['workspaces']}
    result['note'] = ('Owner labels are cooperative names, not authenticated identities. %d agent processes, '
                      '%d claimed tasks, %d open workspaces, %d distinct owners.'
                      % (len(processes), len(result['claimed_tasks']), len(result['workspaces']), len(owners)))
    return result


def sshd_settings():
    files = [Path('/etc/ssh/sshd_config')] + sorted(Path('/etc/ssh/sshd_config.d').glob('*.conf'))
    values, readable = {}, False
    # sshd uses the first value it sees; drop-ins are included before the main file on Debian/Ubuntu.
    for path in files[1:] + files[:1]:
        try:
            text = path.read_text()[:200000]
            readable = True
        except OSError:
            continue
        for line in text.splitlines():
            parts = line.split(None, 1)
            if len(parts) == 2 and not parts[0].startswith('#') and parts[0].lower() not in ('match',):
                values.setdefault(parts[0].lower(), parts[1].strip().lower())
            elif parts and parts[0].lower() == 'match':
                break
    return values if readable else None


def listening_public():
    ports = set()
    for name in ('/proc/net/tcp', '/proc/net/tcp6'):
        try:
            lines = Path(name).read_text().splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            fields = line.split()
            if len(fields) > 3 and fields[3] == '0A':
                address, port = fields[1].rsplit(':', 1)
                if address.strip('0') == '':
                    ports.add(int(port, 16))
    return sorted(ports)


def host_audit():
    findings = []

    def add(code, status, message, command=None):
        findings.append({'code': code, 'status': status, 'message': message, 'next_command': command})

    ssh = sshd_settings()
    if ssh is None:
        add('ssh', 'unknown', 'SSH server configuration is not readable or not installed.')
    else:
        root_login = ssh.get('permitrootlogin', 'prohibit-password')
        add('ssh-root', 'warning' if root_login == 'yes' else 'ok',
            'Root can log in with a password over SSH; use keys and a normal user.' if root_login == 'yes'
            else 'Root password login over SSH is off (%s).' % root_login,
            'sudoedit /etc/ssh/sshd_config  # PermitRootLogin prohibit-password' if root_login == 'yes' else None)
        password = ssh.get('passwordauthentication', 'yes')
        add('ssh-passwords', 'warning' if password == 'yes' else 'ok',
            'SSH accepts passwords; bots guess them constantly. Use keys, then turn passwords off.'
            if password == 'yes' else 'SSH password login is off.',
            'sudoedit /etc/ssh/sshd_config  # PasswordAuthentication no, after a key login works'
            if password == 'yes' else None)
    ufw = Path('/etc/ufw/ufw.conf')
    if ufw.is_file():
        enabled = 'ENABLED=yes' in ufw.read_text()
        add('firewall', 'ok' if enabled else 'warning',
            'UFW firewall is enabled.' if enabled else 'UFW is installed but disabled.',
            None if enabled else 'sudo ufw allow OpenSSH && sudo ufw enable')
    elif shutil.which('nft') or shutil.which('iptables') or shutil.which('firewall-cmd'):
        add('firewall', 'unknown', 'A firewall tool exists; its rules need root to read.', 'sudo nft list ruleset')
    else:
        add('firewall', 'warning', 'No firewall tool found.', 'sudo apt install ufw')
    ports = listening_public()
    add('open-ports', 'info' if ports else 'ok',
        ('Services listening on all interfaces: ports %s. Each should be meant to be public.'
         % ', '.join(map(str, ports[:30]))) if ports else 'No TCP services listen on all interfaces.',
        'sudo ss -tlnp' if ports else None)
    auto = Path('/etc/apt/apt.conf.d/20auto-upgrades')
    if Path('/etc/debian_version').is_file():
        on = auto.is_file() and re.search(r'Unattended-Upgrade\s+"1"', auto.read_text())
        add('security-updates', 'ok' if on else 'warning',
            'Automatic security updates are on.' if on else 'Automatic security updates are off.',
            None if on else 'sudo apt install unattended-upgrades && sudo dpkg-reconfigure -plow unattended-upgrades')
    else:
        add('security-updates', 'unknown', 'Automatic update policy is only checked on Debian/Ubuntu.')
    brute = [name for name in ('fail2ban-server', 'crowdsec', 'sshguard') if shutil.which(name)]
    add('brute-force', 'ok' if brute else 'info',
        ('Brute-force protection installed: %s.' % ', '.join(brute)) if brute
        else 'No fail2ban/CrowdSec/sshguard found; recommended when SSH is public.',
        None if brute else 'sudo apt install fail2ban')
    reboot = Path('/var/run/reboot-required').exists()
    add('reboot', 'warning' if reboot else 'ok',
        'Updates wait for a reboot; plan a maintenance window.' if reboot else 'No pending reboot flag.')
    try:
        swap = int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('SwapTotal')))
        add('swap', 'ok' if swap else 'info', 'Swap is configured.' if swap
            else 'No swap: memory spikes kill processes instead of slowing them.',
            None if swap else 'sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile')
    except (OSError, StopIteration, ValueError):
        add('swap', 'unknown', 'Swap state unreadable.')
    worst = 'warning' if any(f['status'] == 'warning' for f in findings) else 'ok'
    return {'findings': findings, 'status': worst, 'read_only': True,
            'note': 'Advice only. Apply changes yourself, keep an open SSH session while changing SSH/firewall.'}


def updates():
    result = {'manager': None, 'upgradable': None, 'security': None, 'reboot_required':
              Path('/var/run/reboot-required').exists(), 'read_only': True}
    if shutil.which('apt'):
        result['manager'] = 'apt'
        try:
            text = subprocess.run(['apt', 'list', '--upgradable'], capture_output=True, text=True, timeout=60,
                                  env=dict(os.environ, LC_ALL='C')).stdout
            rows = [l for l in text.splitlines() if '/' in l and 'upgradable' in l]
            result['upgradable'] = len(rows)
            result['security'] = sum('-security' in l for l in rows)
            result['examples'] = [l.split('/')[0] for l in rows[:10]]
            result['next_command'] = 'sudo apt update && sudo apt upgrade' if rows else None
        except (OSError, subprocess.SubprocessError):
            result['unknown'] = 'apt list failed'
    elif shutil.which('dnf'):
        result['manager'] = 'dnf'
        try:
            done = subprocess.run(['dnf', '-q', 'check-update'], capture_output=True, text=True, timeout=120)
            result['upgradable'] = len([l for l in done.stdout.splitlines() if l and not l.startswith(' ')])
            result['next_command'] = 'sudo dnf upgrade' if done.returncode == 100 else None
        except (OSError, subprocess.SubprocessError):
            result['unknown'] = 'dnf check-update failed'
    result['note'] = 'Package list freshness depends on the last apt update; nothing was refreshed or installed.'
    return result


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def gate(checks):
    """checks: ['URL' or 'URL=STATUS']; single GET each, no redirects followed, no retries."""
    if not 1 <= len(checks) <= 20:
        raise ValueError('Give 1-20 --url checks')
    opener = urllib.request.build_opener(NoRedirect)
    results = []
    for check in checks:
        url, _, expected = check.rpartition('=') if re.search(r'=\d{3}$', check) else (check, '', '200')
        if not re.match(r'^https?://[^\s]+$', url):
            raise ValueError('Only http(s) URLs are checked')
        started = time.monotonic()
        try:
            with closing(opener.open(urllib.request.Request(url, headers={'User-Agent': 'AgentHarbor-gate'}),
                                     timeout=10)) as response:
                status = response.status
        except urllib.error.HTTPError as exc:
            status = exc.code
            exc.close()
        except (urllib.error.URLError, OSError) as exc:
            status = None
            error = type(getattr(exc, 'reason', exc)).__name__
        results.append({'url': url, 'expected': int(expected), 'status': status,
                        'ok': status == int(expected), 'ms': int((time.monotonic() - started) * 1000),
                        **({'error': error} if status is None else {})})
    return {'checks': results, 'ok': all(r['ok'] for r in results), 'single_shot': True}


def usage_database(root):
    # Also used by SessionEnd, where no CLI preflight runs. Hold the normal
    # shared project lock for the entire transaction, including table creation.
    from agentharbor import database
    return database(root)


def usage_tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS session_usage(session TEXT PRIMARY KEY,harness TEXT NOT NULL,
                  ended INTEGER NOT NULL,models TEXT NOT NULL,input INTEGER NOT NULL,output INTEGER NOT NULL,
                  cache_write INTEGER NOT NULL,cache_read INTEGER NOT NULL,tasks TEXT NOT NULL)''')


def transcript_usage(path, max_lines=500000):
    totals = {'input': 0, 'output': 0, 'cache_write': 0, 'cache_read': 0}
    models, seen = set(), set()
    import json
    with open(path, encoding='utf-8', errors='replace') as handle:
        for number, line in enumerate(handle):
            if number >= max_lines:
                break
            if '"usage"' not in line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            message = record.get('message') if isinstance(record, dict) else None
            usage = message.get('usage') if isinstance(message, dict) else None
            if not isinstance(usage, dict):
                continue
            key = message.get('id') or record.get('uuid')
            if key in seen:  # streamed chunks repeat the same message usage
                continue
            seen.add(key)
            models.add(str(message.get('model', 'unknown'))[:60])
            totals['input'] += int(usage.get('input_tokens') or 0)
            totals['output'] += int(usage.get('output_tokens') or 0)
            totals['cache_write'] += int(usage.get('cache_creation_input_tokens') or 0)
            totals['cache_read'] += int(usage.get('cache_read_input_tokens') or 0)
    return totals, sorted(models)


def record_session_usage(root, session, transcript, harness='claude-code'):
    import json
    path = Path(transcript)
    if not session or not path.is_file() or path.is_symlink():
        return None
    totals, models = transcript_usage(path)
    db = usage_database(root)
    try:
        with db:
            usage_tables(db)
            tasks = [r[0] for r in db.execute("SELECT id FROM tasks WHERE status='doing' LIMIT 20")]
            db.execute('INSERT OR REPLACE INTO session_usage VALUES (?,?,?,?,?,?,?,?,?)',
                       (str(session)[:80], harness, int(time.time()), json.dumps(models), totals['input'],
                        totals['output'], totals['cache_write'], totals['cache_read'], json.dumps(tasks)))
    finally:
        db.close()
    return totals


def usage_report(root, database, days):
    import json
    db = database(root)
    try:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='session_usage'").fetchone():
            return {'sessions': 0, 'note': 'No usage recorded yet; the Claude Code plugin records it at session end.'}
        since = int(time.time()) - days * 86400
        rows = [dict(r) for r in db.execute('SELECT * FROM session_usage WHERE ended>=? ORDER BY ended DESC,session LIMIT 5001',
                                            (since,))]
    finally:
        db.close()
    truncated = len(rows) > 5000
    rows = rows[:5000]
    keys = ('input', 'output', 'cache_write', 'cache_read')
    total = {k: sum(r[k] for r in rows) for k in keys}
    by_task = {}
    for row in rows:
        for task in json.loads(row['tasks']) or ['(no claimed task)']:
            bucket = by_task.setdefault(task, {k: 0 for k in keys} | {'sessions': 0})
            bucket['sessions'] += 1
            for k in keys:
                bucket[k] += row[k]
    return {'days': days, 'sessions': len(rows), 'tokens': total, 'truncated': truncated,
            'by_task': dict(sorted(by_task.items(), key=lambda i: -i[1]['output'])[:30]),
            'note': 'Tokens from harness transcripts. A session counts toward every task claimed when it ended. '
                    'Prices change; multiply by your plan\'s current rates.'}
