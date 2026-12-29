# AgentHarbor

[Русский](README.ru.md) · [All features](docs/features.md)

Tasks, workspaces, documentation and safe maintenance for AI coding agents on shared servers.

**Release candidate 0.2.0-rc.5.** This is a development foundation, not a complete VPS management platform. Python 3.11+ and Git are required; Linux is the initial target. No third-party Python packages, root privileges, daemon installation or network exposure are required. Optional guarded jobs additionally require systemd 254+, a reachable user manager and functioning cgroup v2 CPU/memory/PID controllers.

## Try the local candidate

Source snapshot 131e3eec81d4347e708d70ea8e9039975037c567 (rc.4), local
candidate rc.5. This build has no publication or production approval.
Run `python3 -B tests/test_acceptance.py` from this directory to exercise
Git isolation, rejection, transfer and acceptance in a temporary repository.
For the [limited Windows pilot](docs/windows-pilot.md) run
`python -X utf8 -B tests/test_acceptance.py` instead.

Use `tasks brief ID` for a compact handoff. Run
`python -X utf8 -B tests/verify_windows.py -v` for the Windows test matrix.

Use [AstraBooster acceptance](docs/acceptance.md) for multi-step outcomes.
Add `--acceptance .agentharbor/plan.json` to `tasks add`, then use
`workflow submit --proof .agentharbor/proof.json` and a separate
`workflow accept`. See the [example plan](examples/acceptance.json).

## Create your first task in 10 minutes

On Linux with Python 3.11+ and Git, unpack the archive and open a terminal
in its directory. Run the installer as your own user.

```sh
python3 -B install.py wizard
```

For a practice run, accept the default installation directory and confirm
with `y`. Run these commands in the same terminal.

```sh
AH="${XDG_DATA_HOME:-$HOME/.local/share}/agentharbor/bin/agentharbor"
demo=$(mktemp -d)
echo "$demo"
"$AH" setup
"$AH" start
```

1. Enter `demo` as the project key and paste the directory printed above.
   Accept the default client, local tasks and cleanup off. You can manage
   tasks before installing any AI client.
2. Pick **demo → Tasks**. Review the file list and type `y` to initialize.
   Existing instructions stay in place.
3. Pick **Add task**, enter a title and check its ID in the queue. Press
   `0` to exit. Reopen with `"$AH" start` to resume.

For a browser board, select **1 (web)** in the installer. Run
`"$AH" --project "$demo" web init` once and then
`"$AH" --project "$demo" web serve`. Open the printed loopback URL and
paste the contents of `.agentharbor/web-token` from that project.
[Remote access and token handling](docs/web-panel.md).

### Components

Press Enter for core projects, tasks, agent launching, Git workspaces, review,
backups and diagnostics. Type `1 2` to toggle the board and job queue together.
Use `a` for all, `0` for core or `q` to cancel. Review the selection and
destination, then press `y` to install. The wizard prints the exact setup command.

| Number | Module | Use it to |
| --- | --- | --- |
| 1 | `web` | Open the local task board in a browser |
| 2 | `jobs` | Queue heavy checks and reuse results |
| 3 | `mcp` | Connect MCP and agent hooks |
| 4 | `waste` | Analyze token costs and session activity |

Run `python3 -B install.py wizard --operation update` to edit the current selection.
See [installation](docs/installation.md) for scripted installs and custom paths.

After installation, run `agentharbor setup` to register projects, pick a client
and choose scratch retention. Then run `agentharbor` in a terminal to open the
project menu. See the [installation-to-acceptance walkthrough](docs/portable-workflow.md).


## Command line for a separate project

Run from the source directory. Replace the example path with a new directory you already created.

```sh
python3 agentharbor.py --version
python3 agentharbor.py --project /absolute/path/to/your/project doctor
python3 agentharbor.py --project /absolute/path/to/your/project init
python3 agentharbor.py --project /absolute/path/to/your/project docs check
python3 agentharbor.py --project /absolute/path/to/your/project tasks add --title 'Document the project entrypoints'
python3 agentharbor.py --project /absolute/path/to/your/project tasks list
```

The project directory must already exist. Init refuses existing generated template files or state; it never overwrites your AGENTS.md. Existing projects use `onboard preview` and an explicitly reviewed `onboard apply`; owner-edited instructions remain preserved and conflicting candidates require manual comparison. For Git projects, init adds only the private state exclusion to local Git info/exclude.

Use the returned task ID with `tasks claim ID --owner YOUR_NAME`, then `tasks done ID --owner YOUR_NAME` after acceptance checks. See [the CLI guide](docs/cli.md) and [Russian quick start](docs/quickstart-ru.md).

For server/project discovery, start with `inventory scan --save` after init. Then review the saved snapshot with `inventory preview` and apply its exact token when authorized. See [inventory coverage and privacy](docs/inventory.md). No real server snapshots or application data are included in this repository.

## What works

- Commit-bound task workflow for claim, launch, resume, transfer, submission and acceptance.
- Shared heavy job slot, bounded job plans, status reports and project health.
- Local SQLite task transactions, stable IDs, exclusive cooperative claims, completion and event history.
- An opt-in loopback web task board with a private project token and no host-service changes.
- Locked, isolated Git worktrees, atomic edit-scope reservations, owner-recorded retention and reviewed unlock-only release.
- Artifact registration with reproducibility recipes or preservation conditions.
- Project instruction, map, registry, handoff and seven demand-loaded skill templates.
- Configurable documentation character budgets, byte/word counts, local link and skill metadata checks.
- Bounded local host, service/timer, mount/device, package/tool, explicit-project and optional container inventory.
- Private inventory snapshots and reviewed atomic registry updates, preserving annotations and partial observations.
- A bounded observation cache and reviewed optional periodic inventory units; activation is explicit.
- Private online task/config checkpoints with hashes and isolated verification.
- Bounded artifact sizing and Git/workspace/process-use discovery, with preservation by default.
- Advisory resource policy and preservation reports.
- Work cycle: task intent (why/success), specs, review evidence before done, incident reviews that close only with a follow-up, and handoff packets. See [the work cycle](docs/work-cycle.md).
- On-demand [local session discovery and targeted task handoffs](docs/confab-light.md).
- Local stdio MCP server, a Claude Code plugin (hooks, commands, skills) and a destructive-command/edit-scope guard. See [harness integration](docs/harnesses.md).
- Beginner guards and reports: secret scanning with Git pre-commit/pre-push hooks, agent coordination view, host hardening audit, update report, deploy HTTP gate, token usage per task and opt-in webhook notifications. See [operator tools](docs/operator-tools.md).
- Opt-in Resource Guard: a shared per-user FIFO admission queue, configurable reserves and budgets, CPU/RAM/PID/runtime limits, and an in-unit check before executing the requested command.

## Start here

- **Installing and using AgentHarbor:** [step-by-step getting started](docs/getting-started.md).
- **Russian instructions:** [установка и начало работы](docs/quickstart-ru.md).
- **Giving work to a coding agent:** [agent operating guide](docs/agent-guide.md).
- **Keeping agent sessions cheap:** [token economy habits](docs/token-economy.md).
- **Keeping an orchestrator agent responsive:** [worker isolation habits](docs/orchestrator-isolation.md).
- **Existing project:** [reviewed onboarding](docs/onboarding.md).
- **Shared TODO, disk and task scratch:** [host integrations](docs/platform-integrations.md).
- **Troubleshooting and recovery:** [common problems](docs/troubleshooting.md).

The guides use separate tool, installation and project directories, and explicit
project selection. Start with a disposable project before using real source.

## Claude Code plugin

After installing the runtime ([installation](docs/installation.md)):

```text
/plugin marketplace add /absolute/path/to/AgentHarbor
/plugin install agentharbor@agentharbor
```

The local-checkout route works independently of repository visibility. Use the
actual public repository URL for a remote marketplace; do not substitute a
private development repository that your users cannot access.

Codex, Gemini CLI and other MCP clients use `agentharbor mcp serve`; see [harness integration](docs/harnesses.md).

## Boundaries

Task commands emit JSON. Wizards, interactive launchers, hooks and MCP have their own interfaces. Owners and locks coordinate cooperative workers sharing a Unix account; they are not authentication or security isolation. AgentHarbor opens the client you install. The client handles its model and account.

Cleanup discovery is report-only; opt-in guarded cleanup moves only owner-reviewed, fingerprint-bound reproducible artifacts into restorable private trash (see [cleanup](docs/cleanup.md)). The existing `resources` command remains an advisory host snapshot. Opt-in `guard run` creates a limited transient user service for its own command; systemd/kernel limits may terminate that enrolled workload on timeout or memory exhaustion. It does not stop unrelated processes, change existing services, install a daemon or enable lingering. Inventory does not recursively read user files, service configuration, logs, credentials or remote hosts. Service names and hardware metadata may still be private; review reports before sharing them.

See [Resource Guard](docs/resource-guard.md) for setup, examples, failure handling and validation limits. Guard budgets cover jobs using the same state directory and Unix user; other workloads and users are outside that queue. Cooperative controls are not a malicious-code sandbox or a guarantee against all VPS overloads.

Local task state is not synchronized between servers. Workspace creation locks unfinished work; automated release/removal is not implemented. A crashed operation may leave a `creating` or `needs-review` record and a protected worktree; review both, never delete automatically.

Static documentation checks do not verify operational facts or measure token savings. Constrained task-state restore is available ([recovery](docs/recovery.md)); configuration and external-state restore, a persistent host-wide resource guardian and a GitHub release publisher remain planned. See [the roadmap](docs/roadmap.md).

## Validation

```sh
python3 -B -m unittest discover -s tests -v
```

Tests use disposable repositories and project state. The GitHub Actions workflow runs them on Python 3.11, 3.12 and 3.13.

Historically, four kernel stress scenarios passed in digest-pinned Docker fixtures; see [acceptance evidence](docs/evidence/README.md).

The `Systemd acceptance` workflow exercises the guarded-job path on a disposable
Ubuntu runner. Historical source-bound results are indexed in the evidence
registry; they are not a public CI run for a newly exported commit. Check all
workflows on the exact public candidate before treating its CI as accepted.
The installed-upgrade workflow uses a checksum-pinned source-only baseline,
without needing private Git history; see [installation](docs/installation.md).

## License

AgentHarbor core uses Apache-2.0. See [LICENSE](LICENSE) and the
[distribution notes](DISTRIBUTION.md) for the bundled MIT AstraBooster
instructions and the original plugin metadata.

Existing project with its own instructions? See [reviewed onboarding](docs/onboarding.md).

For a user-owned executable, see [installation, updates and uninstall](docs/installation.md).

For required workspace purpose, task-linked completion, artifact review dates and bounded private reports, see [workspace lifecycle](docs/workspaces.md). Reviewed release removes only the Git lock; retained data remains protected.

For the local browser task board, see [web panel setup](docs/web-panel.md).

Existing-project template/default changes: [reviewed upgrades](docs/project-upgrades.md).

Read-only beginner diagnostics: [doctor](docs/doctor.md).

Project progress, remaining work and release acceptance: [AH-PROJECT-001](docs/tasks/AH-PROJECT-001.md).

Interrupted worktree unlock? See [owner-reviewed recovery](docs/recovery.md).

Before a future data upgrade, see [private project checkpoints](docs/backups.md).

Source-agent routing: [AGENTS.md](AGENTS.md) and [CLAUDE.md](CLAUDE.md).
Operator-specific CI credentials and host permissions belong to the private
coordination owner; this source repository contains no credential values or
machine-specific authentication paths.
