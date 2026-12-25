# Roadmap

## Unified project workflow

The [launcher](launcher.md) already brings projects, client selection,
task lists, workspaces, handoffs and maintenance into the same terminal menu.
The next steps complete the path from selecting a task to recording its result.

1. Add task actions from the menu. Offer the same project-scoped task view
   for the local database and shared TODO, with claims and completion applied
   by the selected task system. Keep the worktree and evidence tied to that
   task ID. Acceptance covers claim conflicts, failed launches and resume.
2. Add a multi-project view to the local dashboard. Show active worktrees,
   pending reviews, Resource Guard status, token usage and the latest host
   maintenance result. Keep session discovery and private evidence scoped to
   the chosen project.
3. Make backup, notification and unattended maintenance options available
   from setup. Show the schedule, last successful run, storage use and
   the result of a restore test. Keep host policy changes separately reviewed.
4. Provide previewed migration from existing launchers and server profiles.
   Preserve project instructions, task history, agent profiles and retained
   artifacts. Verify the imported profile by launching a test project.

## 0.1.0-alpha.1 — foundation

Working local task transactions, locked worktrees, artifact metadata, instruction/skill/registry templates, documentation budgets, bounded host/service discovery and advisory resource thresholds.

## Before 0.1.0

- Guided project-template upgrades and broader interrupted-install recovery. Alpha.3 adds reviewed first-time onboarding, a user-owned installer, atomic executable updates, exact orphan-update adoption and manifest-owned uninstall; manual instruction merges remain explicit.
- Richer task recovery and multi-user identity. Alpha.3 adds a token-authenticated foreground loopback panel with paged/filterable task views and bounded history; no public exposure.
- Guarded disposable workspace cleanup and interrupted-transition recovery. Alpha.3 adds atomic edit-scope preflight, explicit resume, retention/review dates, clean readiness and branch-retention-verified unlock-only release; no worktree deletion.
- Guarded cleanup with independent Git/process/lock/path revalidation; bounded registered-path discovery is implemented, while destructive modes require disposable preservation tests and explicit opt-in.
- Inventory follow-up: disposable scheduled-run acceptance, review UI and more adapters. Alpha.3 adds a bounded observation cache and reviewed user timer generation; activation remains explicit and facts are never applied automatically.
- Reviewed active-state restore and supported migrations. Private online task/config checkpoints and isolated reopen verification are implemented; external runtime/worktree/Guard data needs separate recovery contracts.
- Resource guardian acceptance: real cgroup CPU/OOM/PID/runtime stress tests on a disposable host, robust ambiguous-launch recovery, and an optional continuously monitored multi-user service. Alpha.2 introduces per-user admission and verified transient limits; it does not install the host service. Limits apply only to enrolled workloads.
- Harness adapters: alpha.3 adds the work cycle, a local MCP server and a Claude Code plugin with guard hooks. Next: Git-hook equivalents for harnesses without hooks, an onboarding interview and a measured context benchmark.
- Factual registry drift checks with timestamps/evidence, skill integrity and scoped validation evidence reuse.
- Portable installation/recovery checks on a clean disposable Linux environment.

## Version policy

Development tags: `v0.1.0-alpha.N`. Stable patch releases fix defects; minor releases add features. Before 1.0, incompatible contract changes must still be documented with migration guidance. Git tags and GitHub Releases are created for reviewed exact candidates; a version string alone is not a release.

## 0.1.0-alpha.2 — Resource Guard candidate

Adds a separate private per-user queue, CPU/memory/load admission budgets, ancestor cgroup accounting, verified resource-limited transient user-service launches, and conservative interruption handling. No persistent services are installed.

## 0.1.0 — owner-accepted private release (2026-10-14)

Tasks with intent, dependencies and review evidence; isolated workspaces with edit scopes and reviewed recovery; work-cycle templates; local MCP server and Claude Code plugin with guard hooks; secret guard and Git hooks; Resource Guard with an opt-in host pressure watch; inventory with scheduled observation and drift; guarded cleanup with restorable trash; checkpoints with restore proof and reviewed restore; reviewed installer, updates and uninstall recovery; operator reports and usage measurement. Public visibility and announcement remain separate owner decisions.

## 0.1.0-alpha.3 — Inventory candidate

Adds local metadata adapters, explicit project discovery, private snapshots, scope-aware reviewed registry updates, existing-project onboarding and a reviewed user-owned installer. Human annotations are preserved. Optional timer files can be generated, but no periodic service is activated, no remote discovery is performed and no live service changes are automatic.

## 0.1.1 — private maintenance release (2026-10-14)

Adds reviewed interrupted workspace-creation retention, exact read-only task lookup, scoped actual context measurements and historical installed-upgrade acceptance. Private release requires exact candidate CI and an annotated tag. Public publication uses a separately approved new repository and baseline; the private upgrade workflow requires historical v0.1.0 source.
