# AgentHarbor features

[Русский](features.ru.md) · [Installation and workflow](portable-workflow.md) · [Commands and flags](commands.md)

## Release candidate additions

[Acceptance plans](acceptance.md) bind evidence to a commit. [Task briefs](token-economy.md)
summarize dependencies and review state. The [Windows pilot](windows-pilot.md)
supports a source-based subset. The full catalog below targets Linux.

## Setup and project profiles

Register project roots, choose terminal clients, select local tasks or shared TODO, import readable hl projects, and launch interactively or by project key. [Guide](launcher.md)

## Installation and upgrades

Reviewed user-prefix install, content-addressed releases, atomic switch, reviewed rollback, update recovery and journaled uninstall recovery. [Guide](installation.md)

## Onboarding and templates

New project initialization, existing-project onboarding, interrupted initialization recovery, and reviewed upgrades for templates and defaults. [Guide](onboarding.md)

## Tasks and dependencies

SQLite transactions, stable IDs, intent, success criteria, dependency checks, claims, completion, release, history and bounded search. [Guide](work-cycle.md)

## Task workflow and review packets

Claim and launch a worktree, resume it, transfer custody, draft a commit-bound packet, request changes or accept the selected packet, and inspect its history. [Guide](portable-workflow.md)

## Review evidence and incidents

Specs, AstraBooster evidence level and environment, project review thresholds, and incident reports that require a follow-up decision. [Guide](work-cycle.md)

## Worktree lifecycle

Locked Git worktrees, exact base and scope reservations, purpose and owner records, retained or ready dispositions, audited release and reviewed interruption recovery. [Guide](workspaces.md)

## Artifact custody and scratch

Task evidence folders, disposable allocations, explicit retention or reproducibility recipes, cleanup discovery, reviewed trash, restore and guarded purge. [Guide](cleanup.md)

## Maintenance policy

Disabled, manual or scheduled idle-file expiry, reports and optional scheduler invocation. Existing servers can provide their own expiry location. [Guide](launcher.md)

## Local web board

Loopback task board with a private token, search, paging, status filters, task actions, recent history and token-spend view. [Guide](web-panel.md)

## Jobs and overnight checks

Explicit job plans, previews, one account-wide heavy slot, deadlines, timeout cleanup, optional check reuse and a persistent report. [Guide](portable-workflow.md)

## Resource Guard and pressure alerts

FIFO guarded user jobs, verified cgroup CPU, RAM, swap, PID and runtime limits, dispatch recovery, host pressure observations and optional notifications. [Guide](resource-guard.md)

## Project health and host discovery

Doctor, disk and checkpoint status, job reports, metadata scans for local services, timers, devices, packages, project markers and optional containers. [Guide](inventory.md)

## Inventory automation

Private snapshots, reviewed registry changes and drift, bounded cached observations, previewed scheduling units and opt-in drift reporting. [Guide](inventory-schedule.md)

## Checkpoints and recovery

Private SQLite and config checkpoints, checksums, retention receipts, isolated restore tests and reviewed constrained task-state restoration. [Guide](backups.md)

## Agent integration and context

Claude Code marketplace plugin, lifecycle hooks, command and edit guards, stdio MCP, bounded Confab discovery and task-specific handoffs. [Guide](harnesses.md)

## Documentation and context budgets

Project maps and skill templates, character budgets, byte and word counts, local link and metadata checks, context reports and a reproducible benchmark. [Guide](context-benchmark.md)

## Secrets and operator tools

Secret scanning and Git hooks, read-only paths-only secrets inventory, agent coordination, read-only host hardening audit, update report and HTTP gate. [Guide](operator-tools.md)

## Token usage and waste

Task usage reporting, Codex and Gemini usage imports, private Claude/Codex session spend. [Guide](cli.md)

## Notifications

Explicit JSON, Slack, Discord or Telegram webhook profiles with supported incident, pressure, drift and manual events. [Guide](operator-tools.md)

## Shared server adapter

Read eligible hl tasks, delegate claim, release, progress or completion, submit review packets, show disk budgets and cleanup status, and allocate host-managed scratch. [Guide](platform-integrations.md)
