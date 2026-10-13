"""Secret guard: credential-pattern scanning and local Git hooks.

Findings name the file, line and pattern but never the value. Git hooks are the
guard for harnesses without their own hooks (Codex, Gemini CLI, humans). Hooks
are installed only where no hook file exists; existing hooks are never replaced.
"""
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

MAX_FILE = 2 * 1024 * 1024
MAX_FINDINGS = 100
ZERO = '0' * 40
PATTERNS = [
    ('private-key', re.compile(r'-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----')),
    ('aws-access-key', re.compile(r'\b(?:AKIA|ASIA)[0-9A-Z]{16}\b')),
    ('github-token', re.compile(r'\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})\b')),
    ('anthropic-key', re.compile(r'\bsk-ant-[A-Za-z0-9_-]{20,}')),
    ('openai-key', re.compile(r'\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}')),
    ('slack-token', re.compile(r'\bxox[abposr]-[A-Za-z0-9-]{10,}')),
    ('google-api-key', re.compile(r'\bAIza[0-9A-Za-z_-]{35}\b')),
    ('stripe-key', re.compile(r'\b[rs]k_live_[0-9A-Za-z]{20,}')),
    ('telegram-bot-token', re.compile(r'\b\d{8,10}:AA[0-9A-Za-z_-]{33}\b')),
    ('jwt', re.compile(r'\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}')),
    ('url-credentials', re.compile(r'\b[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]{6,}@')),
    ('assigned-secret', None),
]
ASSIGNED_KEY = r'(?i)(?:\b|_)(?:password|passwd|secret|api_?key|access_?token|auth_?token|private_?key)\b["\']?\s*[:=]\s*'
# Real values mix letters and digits; ALL_CAPS placeholders, words and variables do not.
ASSIGNED_VALUE = (r'(?!\$\{|\$[A-Z_]|<|your|example|changeme|xxx|\*\*\*|none|null|true|false)'
                  r'(?=[^\s"\'#]*\d)(?=[^\s"\'#]*[A-Za-z])[^\s"\'#]{12,}')
ASSIGNED_QUOTED = re.compile(ASSIGNED_KEY + r'["\']' + ASSIGNED_VALUE + r'["\']')
ASSIGNED_ANY = re.compile(ASSIGNED_KEY + r'["\']?' + ASSIGNED_VALUE)
CONFIG_FILE = re.compile(r'(^|/)(\.env[^/]*|[^/]+\.(ya?ml|ini|toml|conf|cfg|properties|json))$')
SECRET_PATH = re.compile(r'(^|/)(\.env(\.(?!example$|sample$|template$)[^/]+)?|id_(rsa|ed25519|ecdsa|dsa)|'
                         r'[^/]+\.(pem|key|p12|pfx|keystore|jks)|credentials\.json|\.netrc|\.pgpass)$')
ALLOW_MARK = 'agentharbor:allow-secret'


def scan_text(text, name):
    findings = []
    for number, line in enumerate(text.splitlines(), 1):
        if ALLOW_MARK in line or len(line) > 20000:
            continue
        for kind, pattern in PATTERNS:
            if pattern is None:  # code assigns secrets from expressions; only literals count there
                pattern = ASSIGNED_ANY if CONFIG_FILE.search(name) else ASSIGNED_QUOTED
            if pattern.search(line):
                findings.append({'path': name, 'line': number, 'pattern': kind})
                break
    return findings


def git(root, *args, data=None):
    return subprocess.run(['git', '-C', str(root), *args], capture_output=True, timeout=30, input=data)


def staged(root):
    result = git(root, 'diff', '--cached', '--name-only', '--diff-filter=ACMR', '-z')
    if result.returncode:
        raise ValueError('Not a Git repository or index unreadable')
    findings = []
    for name in [n for n in result.stdout.decode(errors='replace').split('\0') if n][:2000]:
        if SECRET_PATH.search(name):
            findings.append({'path': name, 'line': 0, 'pattern': 'credential-file'})
            continue
        blob = git(root, 'show', ':' + name)
        if blob.returncode or len(blob.stdout) > MAX_FILE or b'\0' in blob.stdout[:8192]:
            continue
        findings.extend(scan_text(blob.stdout.decode(errors='replace'), name))
        if len(findings) >= MAX_FINDINGS:
            break
    return findings[:MAX_FINDINGS]


def files(root, paths):
    findings = []
    for relative in paths[:200]:
        path = (root / relative).resolve()
        if not path.is_relative_to(root):
            raise ValueError('Path escapes the project')
        candidates = [path] if path.is_file() else sorted(path.rglob('*'))[:5000] if path.is_dir() else []
        for item in candidates:
            name = str(item.relative_to(root))
            if '.git' in item.parts or 'node_modules' in item.parts or item.is_symlink() or not item.is_file():
                continue
            if SECRET_PATH.search(name):
                findings.append({'path': name, 'line': 0, 'pattern': 'credential-file'})
                continue
            if item.stat().st_size > MAX_FILE:
                continue
            data = item.read_bytes()
            if b'\0' not in data[:8192]:
                findings.extend(scan_text(data.decode(errors='replace'), name))
            if len(findings) >= MAX_FINDINGS:
                return findings[:MAX_FINDINGS]
    return findings


def hook_script(kind, launcher):
    args = '--project "$(git rev-parse --show-toplevel)" githook %s "$@"' % kind
    default = ' '.join(shlex.quote(word) for word in launcher)
    return ('#!/bin/sh\n# Installed by AgentHarbor githooks install; safe to remove.\n'
            'if [ -n "$AGENTHARBOR_BIN" ]; then exec "$AGENTHARBOR_BIN" %s; fi\n'
            'exec %s %s\n' % (args, default, args))


def hooks_dir(root):
    result = git(root, 'rev-parse', '--path-format=absolute', '--git-path', 'hooks')
    if result.returncode:
        raise ValueError('Not a Git repository')
    return Path(result.stdout.decode().strip())


def install(root, launcher=None):
    directory = hooks_dir(root)
    directory.mkdir(parents=True, exist_ok=True)
    report = {'installed': [], 'kept_existing': []}
    for kind in ('pre-commit', 'pre-push'):
        target = directory / kind
        if target.exists() or target.is_symlink():
            report['kept_existing'].append(str(target))
            continue
        with target.open('x') as handle:
            handle.write(hook_script(kind, launcher))
        os.chmod(target, 0o755)
        report['installed'].append(str(target))
    if report['kept_existing']:
        report['note'] = ('Existing hooks were not changed. Add `agentharbor githook pre-commit` / '
                          '`githook pre-push "$@"` to them manually if wanted.')
    return report


def pre_push(root, lines):
    """stdin: '<local ref> <local sha> <remote ref> <remote sha>' per pushed ref."""
    problems = []
    for line in lines[:1000]:
        parts = line.split()
        if len(parts) != 4:
            continue
        local_ref, local_sha, remote_ref, remote_sha = parts
        if local_sha == ZERO:
            problems.append({'ref': remote_ref, 'problem': 'branch-or-tag-deletion'})
        elif remote_sha != ZERO and git(root, 'merge-base', '--is-ancestor', remote_sha, local_sha).returncode:
            problems.append({'ref': remote_ref, 'problem': 'non-fast-forward (force push)'})
        elif remote_ref.startswith('refs/heads/'):
            base = [] if remote_sha == ZERO else [remote_sha]
            listed = git(root, 'rev-list', '--max-count=200', local_sha, *['^' + b for b in base])
            for commit in listed.stdout.decode().split()[:200]:
                diff = git(root, 'show', '--format=', '--unified=0', '--no-color', commit)
                added = '\n'.join(l[1:] for l in diff.stdout.decode(errors='replace').splitlines()
                                  if l.startswith('+') and not l.startswith('+++'))
                for finding in scan_text(added, commit[:12])[:5]:
                    problems.append({'ref': remote_ref, 'problem': 'credential pattern ' + finding['pattern'],
                                     'commit': commit[:12]})
    return problems


def githook(root, kind, stdin_text):
    """Return process exit status; messages go to stderr only."""
    if os.environ.get('AGENTHARBOR_SKIP_GITHOOK') == '1':
        print('AgentHarbor githook skipped by AGENTHARBOR_SKIP_GITHOOK=1', file=sys.stderr)
        return 0
    if kind == 'pre-commit':
        problems = staged(root)
        for item in problems:
            print('AgentHarbor: %s at %s:%s' % (item['pattern'], item['path'], item['line']), file=sys.stderr)
    elif kind == 'pre-push':
        problems = pre_push(root, stdin_text.splitlines())
        for item in problems:
            print('AgentHarbor: %s on %s %s' % (item['problem'], item['ref'], item.get('commit', '')), file=sys.stderr)
    else:
        raise ValueError('Unknown Git hook')
    if problems:
        print('Blocked. Remove the value (rotate it if it was ever pushed), mark a false positive with '
              '"%s" on that line, or let the owner run once with AGENTHARBOR_SKIP_GITHOOK=1.' % ALLOW_MARK,
              file=sys.stderr)
        return 1
    return 0


def launcher_words():
    """Prefer the installed launcher next to this release; fall back to this source file."""
    source = Path(__file__).resolve().parent
    installed = source.parent.parent / 'bin/agentharbor'
    if source.parent.name == 'releases' and installed.is_file():
        return [str(installed)]
    return [sys.executable, str(source / 'agentharbor.py')]


def execute(root, args):
    if args.command == 'githooks':
        return install(root, launcher_words())
    findings = staged(root) if args.staged else files(root, args.path or ['.'])
    return {'findings': findings, 'ok': not findings, 'values_shown': False,
            'note': 'Pattern scan; it cannot prove that no secret exists.'}
