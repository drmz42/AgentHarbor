# AgentHarbor

[![Release](https://img.shields.io/github/v/release/drmz42/AgentHarbor?include_prereleases&sort=semver&color=14b8a6)](https://github.com/drmz42/AgentHarbor/releases)
[![Tests](https://img.shields.io/github/actions/workflow/status/drmz42/AgentHarbor/tests.yml?branch=main&label=tests&color=14b8a6)](https://github.com/drmz42/AgentHarbor/actions/workflows/tests.yml)
[![Systemd acceptance](https://img.shields.io/github/actions/workflow/status/drmz42/AgentHarbor/systemd-acceptance.yml?branch=main&label=systemd%20acceptance&color=22d3ee)](https://github.com/drmz42/AgentHarbor/actions/workflows/systemd-acceptance.yml)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776ab)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-Apache--2.0-f59e0b)](LICENSE)

**Coordinate AI coding agents on shared Linux hosts. Keep work isolated, make handoffs readable, and prove the result before it is accepted.**

[Русская версия](README.ru.md) · [Documentation](docs/features.md) · [Release candidate](https://github.com/drmz42/AgentHarbor/releases/tag/v0.2.0-rc.5)

![AgentHarbor architecture](docs/assets/agentharbor-overview.svg)

AgentHarbor is a local control plane for AI-assisted software projects. It gives agents a shared task workflow, locked Git workspaces, structured evidence, recovery paths and guarded execution while keeping project state on the host that owns it.

The current public candidate is `0.2.0-rc.5`. The core is Apache-2.0. The bundled AstraBooster acceptance skill is MIT licensed and carries its own notice.

## Why teams use it

| Problem | AgentHarbor answer |
| --- | --- |
| Several agents touch one repository | Atomic task claims, edit scopes and isolated Git worktrees |
| Work stops halfway through a session | Handoffs, retained workspaces and reviewed recovery |
| A green command does not prove delivery | Commit-bound acceptance plans, evidence levels and downstream readback |
| Heavy checks compete for memory and CPU | Optional FIFO Resource Guard with cgroup and systemd limits |
| Project instructions drift | Bounded templates, maps, skills and reviewed upgrades |
| Agents need different clients | CLI, MCP, Claude Code plugin and Git hooks |

## How the pieces fit

```mermaid
flowchart LR
    A[Claude Code\nCodex\nGemini CLI] -->|CLI / MCP / hooks| H[AgentHarbor core]
    H --> T[Tasks and intent]
    H --> W[Locked Git workspaces]
    H --> E[Evidence and handoffs]
    H --> G[Guarded jobs]
    T --> P1[Project A]
    W --> P1
    E --> P2[Project B]
    G --> P3[Project C]
```

The core is local and explicit. Project state is stored in each project, while the runtime and optional Guard state live in user-owned directories. AgentHarbor does not require a daemon, root privileges, a network listener or a third-party Python package.

## Start in ten minutes

Requirements are Linux, Python 3.11 or newer and Git.

```sh
python3 -B install.py wizard
```

At the module screen, press `p` and choose Beginner, Team or Custom. Beginner
adds the loopback task board, Team adds the board, bounded jobs and MCP, and
Custom keeps manual selection. The wizard shows the plan before applying it.

For a disposable practice project, choose the default user-owned installation and run:

```sh
AH="${XDG_DATA_HOME:-$HOME/.local/share}/agentharbor/bin/agentharbor"
demo=$(mktemp -d)
"$AH" setup
"$AH" start
```

Choose the project key `demo`, select the project directory, then open **Tasks**. The wizard keeps existing instructions and lets you add a first task without installing an AI client.

For a direct project setup:

```sh
python3 -B agentharbor.py --version
python3 -B agentharbor.py --project /absolute/path/to/project init
python3 -B agentharbor.py --project /absolute/path/to/project tasks add \
  --title 'Document the project entrypoints' \
  --why 'Agents need a shared starting point' \
  --success 'The entrypoints are documented and reviewed'
python3 -B agentharbor.py --project /absolute/path/to/project tasks list
```

Use `onboard preview` and an explicit reviewed `onboard apply` for an existing project with owner instructions. AgentHarbor preserves those files and stages conflicts for manual review.

## The serious-task path

For a task that crosses storage, jobs, APIs, authentication, rendered UI or another agent, add an acceptance plan:

```sh
cp examples/acceptance.json .agentharbor/plan.json
AH="${XDG_DATA_HOME:-$HOME/.local/share}/agentharbor/bin/agentharbor"
"$AH" --project /absolute/path/to/project tasks add \
  --title 'Deliver the reviewed change' \
  --acceptance .agentharbor/plan.json
"$AH" --project /absolute/path/to/project workflow take TASK_ID --owner agent-1 --agent codex
"$AH" --project /absolute/path/to/project workflow submit TASK_ID --owner agent-1 \
  --summary 'Implemented and verified the change' \
  --checks 'Read back the resulting state from the destination' \
  --level flow-checked --environment 'disposable Linux project' \
  --proof .agentharbor/proof.json
```

Invoke `$astra-booster` in a supported client when the requested result leaves the process. AstraBooster makes the action, evidence and boundary explicit, chooses a check that could disprove success, and records the highest evidence level actually observed. It grants no extra permissions and does not replace the project owner’s approval.

Read the [acceptance guide](docs/acceptance.md), [work cycle](docs/work-cycle.md) and [agent guide](docs/agent-guide.md) for the complete flow.

## What is included

- Task intent, dependencies, claims, reviews, transfers and commit-bound completion.
- Locked detached worktrees with edit-scope reservations, retention conditions and recovery.
- Handoffs, incident reviews, artifact passports and bounded private reports.
- A loopback task board with token authentication and safe default headers.
- Local stdio MCP, Claude Code commands and hooks, seven project skills and AstraBooster.
- Secret scanning, Git hooks, host inventory, diagnostics and reviewed onboarding.
- Optional jobs and Resource Guard with FIFO admission, CPU, memory, PID and runtime limits.
- Checkpoints, interrupted update recovery, reviewed template upgrades and manifest-owned uninstall.

See the [feature catalog](docs/features.md) for the full list.

## Optional modules

| Module | What it adds | Enable with |
| --- | --- | --- |
| Web | Loopback task board | `web` |
| Jobs | Bounded heavy checks and reusable results | `jobs` |
| MCP | MCP server and agent hooks | `mcp` |
| Waste | Session and token reports | `waste` |

Run `python3 -B install.py wizard --operation update` to change the selection. The [installation guide](docs/installation.md) explains scripted installs, updates, rollback and recovery.

## Client integrations

Install the runtime first, then use the Claude Code marketplace plugin:

```text
/plugin marketplace add https://github.com/drmz42/AgentHarbor
/plugin install agentharbor@agentharbor
```

For a local checkout, use `claude --plugin-dir /absolute/path/to/AgentHarbor/plugins/claude-code`. Codex, Gemini CLI and other MCP clients use `agentharbor mcp serve`. The plugin loads commands and skills on demand.

## Safety model

AgentHarbor coordinates trusted participants on one Unix account. Owner labels are coordination metadata and are not authentication. Hooks and edit scopes are cooperative controls, not a malicious-code sandbox.

Resource Guard applies limits only to commands enrolled with `guard run`. It does not stop unrelated processes, install a host-wide daemon or modify existing services. Cleanup and recovery preserve ambiguous state for review. Inventory avoids reading credentials, logs and arbitrary project files.

## Validation

The exact public `main` candidate has passing GitHub checks for Python 3.11, 3.12 and 3.13, the beginner walkthrough, installed upgrade recovery and disposable Systemd acceptance. Disposable kernel acceptance covers CPU, PID, memory and gate refusal scenarios.

Run the local suite from a clean checkout:

```sh
python3 -B -m unittest discover -s tests -v
sh tests/beginner_walkthrough.sh "$PWD"
sh tests/selective_walkthrough.sh "$PWD"
python3 -B tests/portable_walkthrough.py
```

The project [release guide](docs/release.md) lists the exact upgrade and evidence checks. The current candidate is a release candidate. Production host activation, external client login and public service exposure remain outside the package.

## Documentation map

- [Getting started](docs/getting-started.md)
- [Installation, updates and uninstall](docs/installation.md)
- [Tasks and work cycle](docs/work-cycle.md)
- [Acceptance plans](docs/acceptance.md)
- [Workspaces and recovery](docs/workspaces.md) · [Recovery](docs/recovery.md)
- [MCP and Claude Code integration](docs/harnesses.md)
- [Resource Guard](docs/resource-guard.md)
- [Operator tools](docs/operator-tools.md)
- [Web panel](docs/web-panel.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Public product master plan](docs/master-plan.md)

## License

AgentHarbor core is Apache-2.0. AstraBooster is bundled under MIT with its [license](third_party/AstraBooster/LICENSE) and [notice](third_party/AstraBooster/NOTICE.md). See [distribution notes](DISTRIBUTION.md).
