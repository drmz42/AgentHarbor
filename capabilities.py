"""Declarative capability catalog and environment status for AgentHarbor."""
import os
from pathlib import Path
import shutil
import sys


SOURCE = Path(__file__).resolve().parent

CAPABILITY_CATALOG = (
    {
        'id': 'core', 'title': 'Core', 'group': 'Core', 'installable': False,
        'files': ('agentharbor.py', 'launch.py'),
        'requires': ('Python 3.11+', 'Git for project workflows'),
        'commands': ('setup', 'start', 'doctor'), 'risk': 'low',
        'disable': 'Required by every installation',
    },
    {
        'id': 'tasks', 'title': 'Tasks and workspaces', 'group': 'Tasks', 'installable': False,
        'files': ('workspace_lifecycle.py', 'work_cycle.py', 'workflow.py'),
        'requires': ('Initialized project', 'Git for workspaces'),
        'commands': ('tasks', 'workspace', 'cycle', 'workflow'), 'risk': 'medium',
        'disable': 'Project state is preserved. Stop using the commands.',
    },
    {
        'id': 'acceptance', 'title': 'Acceptance and evidence', 'group': 'Acceptance', 'installable': False,
        'files': ('acceptance.py', 'workflow.py', 'third_party/AstraBooster/astra-booster/SKILL.md'),
        'requires': ('Acceptance plan for strict tasks',),
        'commands': ('workflow draft', 'workflow submit', 'workflow check-proof'), 'risk': 'medium',
        'disable': 'Existing task evidence remains readable.',
    },
    {
        'id': 'skills-context', 'title': 'Skills and context', 'group': 'Skills & Context', 'installable': False,
        'files': ('insights.py', 'templates/AGENTS.md'),
        'requires': ('Project instruction files',),
        'commands': ('context measure', 'handoff'), 'risk': 'low',
        'disable': 'Project instructions remain in place.',
    },
    {
        'id': 'mcp', 'title': 'Agent integrations', 'group': 'Agent integrations', 'installable': True,
        'files': ('mcp_server.py', 'harness_hooks.py'),
        'requires': ('An installed client for client-specific flows',),
        'commands': ('mcp serve', 'githooks install'), 'risk': 'medium',
        'disable': 'Remove selected hooks through the client or Git configuration. Project data stays.',
    },
    {
        'id': 'security', 'title': 'Security checks', 'group': 'Security', 'installable': False,
        'files': ('secret_guard.py', 'secret_registry.py'),
        'requires': ('Read-only access to the selected project or host paths',),
        'commands': ('secrets scan', 'secrets inventory'), 'risk': 'medium',
        'disable': 'Read-only scans stop without changing project files.',
    },
    {
        'id': 'cleanup', 'title': 'Cleanup and retention', 'group': 'Cleanup', 'installable': False,
        'files': ('cleanup_guard.py', 'maintenance.py'),
        'requires': ('Explicit preview and operator-reviewed scope',),
        'commands': ('cleanup preview', 'maintenance preview'), 'risk': 'high',
        'disable': 'Cleanup mode is off by default and retained data stays protected.',
    },
    {
        'id': 'backup-recovery', 'title': 'Backup and recovery', 'group': 'Backup & Recovery', 'installable': False,
        'files': ('project_backup.py', 'checkpoint_restore.py', 'init_recovery.py'),
        'requires': ('Private project state', 'Disposable restore target for recovery tests'),
        'commands': ('backup create', 'backup verify', 'backup restore-test'), 'risk': 'high',
        'disable': 'Existing checkpoints remain untouched.',
    },
    {
        'id': 'inventory-monitoring', 'title': 'Inventory and monitoring', 'group': 'Inventory & Monitoring', 'installable': False,
        'files': ('host_inventory.py', 'host_watch.py', 'inventory_schedule.py'),
        'requires': ('Linux metadata tools for host facts',),
        'commands': ('inventory scan', 'watch sample'), 'risk': 'medium',
        'disable': 'No timer or observation unit is activated automatically.',
    },
    {
        'id': 'resource-guard', 'title': 'Resource Guard', 'group': 'Resource Guard', 'installable': False,
        'files': ('resource_guard.py',),
        'requires': ('Linux', 'systemd 254+', 'user manager', 'cgroup v2 controllers'),
        'commands': ('guard run', 'guard status'), 'risk': 'high',
        'disable': 'Guard is opt-in and limits enrolled jobs only.',
    },
    {
        'id': 'jobs', 'title': 'Heavy jobs', 'group': 'Jobs', 'installable': True,
        'files': ('jobs.py',),
        'requires': ('Explicit job plan and project selection',),
        'commands': ('jobs preview', 'jobs run', 'jobs report'), 'risk': 'high',
        'disable': 'Queued job state is preserved. No background worker is installed.',
    },
    {
        'id': 'web', 'title': 'Loopback web panel', 'group': 'Web', 'installable': True,
        'files': ('web_panel.py', 'web_ui.html'),
        'requires': ('Local browser', 'Private project token'),
        'commands': ('web init', 'web serve'), 'risk': 'high',
        'disable': 'Stop the foreground server. Project state and token stay local.',
    },
    {
        'id': 'waste', 'title': 'Usage and waste reports', 'group': 'Usage & Waste', 'installable': True,
        'files': ('waste_sessions.py', 'insights.py'),
        'requires': ('Local session files when measuring usage',),
        'commands': ('usage report', 'waste sessions', 'context measure'), 'risk': 'medium',
        'disable': 'Reports read local inputs only and can be omitted from the install.',
    },
    {
        'id': 'shared-adapter', 'title': 'Shared server adapter', 'group': 'Shared server adapter', 'installable': False,
        'files': ('platform_bridge.py',),
        'requires': ('An installed compatible shared server command',),
        'commands': ('platform',), 'risk': 'high',
        'disable': 'The adapter is skipped when the shared command is unavailable.',
    },
)


def install_options():
    labels = {
        'mcp': ('MCP server and agent hooks', 'Сервер MCP и хуки агентов'),
        'jobs': ('Queue heavy checks and reuse results', 'Очередь тяжёлых проверок и повторное использование результатов'),
        'web': ('Local task board', 'Локальная веб-доска задач'),
        'waste': ('Token analysis and session reports', 'Анализ затрат токенов и отчёты по сессиям'),
    }
    by_id = {item['id']: item for item in CAPABILITY_CATALOG}
    return {item_id: (by_id[item_id]['files'], *labels[item_id])
            for item_id in ('web', 'jobs', 'mcp', 'waste')}


def _files_present(item):
    return all((SOURCE / relative).is_file() for relative in item['files'])


def _environment(item):
    if item['id'] == 'resource-guard':
        if os.name == 'nt':
            return 'unavailable', 'Linux is required'
        if shutil.which('systemd-run') is None:
            return 'unavailable', 'systemd-run is not installed'
        if not Path('/sys/fs/cgroup/cgroup.controllers').is_file():
            return 'unavailable', 'cgroup v2 is not visible'
        return 'available', 'systemd and cgroup checks still require a user manager'
    if item['id'] == 'shared-adapter':
        return ('available', 'compatible shared command detected') if shutil.which('hl') else ('unavailable', 'compatible shared command is not installed')
    return 'available', 'local files are present'


def catalog(project=None):
    project = Path(project).resolve() if project else None
    result = []
    for item in CAPABILITY_CATALOG:
        availability, reason = _environment(item) if _files_present(item) else ('unavailable', 'source files are incomplete')
        configured = 'not-applicable'
        if project:
            state = project / '.agentharbor'
            if item['id'] in ('tasks', 'skills-context', 'acceptance'):
                configured = 'configured' if state.is_dir() else 'requires-project-init'
            elif item['id'] == 'web':
                configured = 'configured' if (state / 'web-token').is_file() else 'requires-web-init'
            else:
                configured = 'available'
        result.append({
            'id': item['id'], 'title': item['title'], 'group': item['group'],
            'installable': item['installable'], 'availability': availability,
            'configured': configured, 'verified': 'see exact release checks',
            'requires': list(item['requires']), 'commands': list(item['commands']),
            'risk': item['risk'], 'disable': item['disable'], 'reason': reason,
        })
    return {'schema': 1, 'python': sys.version.split()[0], 'platform': sys.platform,
            'project': str(project) if project else None, 'capabilities': result}
