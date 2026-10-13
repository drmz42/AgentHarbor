# AgentHarbor

Tasks, workspaces, documentation and safe maintenance for AI coding agents on shared servers.

**Version: 0.1.0-alpha.1.** This is a development foundation, not a complete VPS management platform. Python 3.11+ and Git are required; Linux is the initial target. No third-party Python packages, root privileges, daemon installation or network exposure are required.

## What works

- Local SQLite task transactions, stable IDs, exclusive cooperative claims, completion and event history.
- Locked, isolated Git worktree creation and workspace discovery.
- Artifact registration with reproducibility recipes or preservation conditions.
- Project instruction, map, registry, handoff and three demand-loaded skill templates.
- Configurable documentation character budgets, byte/word counts, local link and skill metadata checks.
- Bounded read-only Linux memory, load, disk and systemd-service inventory.
- Advisory resource policy and preservation reports.

## Quick start

Clone this repository into your own tools directory. Run from the clone:

```sh
python3 agentharbor.py --version
python3 agentharbor.py --project /absolute/path/to/your/project doctor
python3 agentharbor.py --project /absolute/path/to/your/project init
python3 agentharbor.py --project /absolute/path/to/your/project docs check
python3 agentharbor.py --project /absolute/path/to/your/project tasks add --title 'Document the project entrypoints'
python3 agentharbor.py --project /absolute/path/to/your/project tasks list
```

The project directory must already exist. Init refuses existing generated template files or state; it never overwrites your AGENTS.md. Existing projects should review and merge the templates manually until merge-mode support is available. For Git projects, init adds only the private state exclusion to local Git info/exclude.

Use the returned task ID with `tasks claim ID --owner YOUR_NAME`, then `tasks done ID --owner YOUR_NAME` after acceptance checks. See [the CLI guide](docs/cli.md) and [Russian quick start](docs/quickstart-ru.md).

## Boundaries

All commands emit JSON. Owners and locks coordinate cooperative workers sharing a Unix account; they are not authentication or security isolation. AgentHarbor does not run AI models or charge for model usage.

Cleanup is report-only. Resource decisions are advisory host snapshots, not enforced CPU/RAM limits, admission control or cgroup-aware guarantees. No process is stopped. Inventory does not recursively read user files, service configuration, logs, credentials or remote hosts. Service names and hardware metadata may still be private; review reports before sharing them.

Local task state is not synchronized between servers. Workspace creation locks unfinished work; automated release/removal is not implemented. A crashed operation may leave a `creating` or `needs-review` record and a protected worktree; review both, never delete automatically.

Static documentation checks do not verify operational facts or measure token savings. No web panel, cleanup apply mode, resource guardian service or GitHub release publisher is included yet. See [the roadmap](docs/roadmap.md).

## Validation

```sh
python3 -m unittest discover -s tests -v
```

Tests use disposable repositories and project state. The GitHub Actions workflow runs them on Python 3.11 and 3.12.

## License

Apache-2.0; see LICENSE. Existing project-specific scripts and private data are not bundled. This alpha is a standalone implementation of the agreed contracts.
