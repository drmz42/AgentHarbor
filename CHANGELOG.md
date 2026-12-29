# Changelog

## Local 0.2.0-rc.5 candidate

- Require the last review of the current claim when policy demands review.
  Optional structured plans now bind criterion results to the retained commit.
- Add a bounded task brief, task-only Windows MCP, a disposable Git pilot
  and workflow stages on the Linux board.
- Check usage data in backups, preserve byte-exact templates and invalidate
  upgrade and recovery approval on database changes.
- Reject invalid sources and historical upgrade reports, reduce false cache
  hits and validate document routing across operating systems.
- Prepare incomplete proofs with workflow draft and validate them with
  workflow check-proof. Keep task checks usable past 100 unrelated workspaces.
  Keep foreign database IDs out of Linux task and template operations.
- The export omits private coordination identifiers. See docs/release.md.

## Earlier unreleased changes

- Add one task flow from claim and isolated agent launch through transfer, commit-bound submission, return and acceptance.
- Add explicit heavy-job plans, private reports, project health and task evidence storage.
- Connect shared TODO task actions and review submission through installed hl.
- Publish English and Russian product guides, the feature catalog and complete CLI reference with the candidate source package.

- Add a per-user setup wizard and project menu for launching installed agent clients, viewing tasks and handoffs, and managing disposable scratch retention. Existing `hl` project lists can be imported.

- Read the installed `hl` project's box-safe TODO queue, disk budgets and cleanup status from AgentHarbor. Allocate private task scratch under an operator-managed root.
- Record the AstraBooster evidence level and environment in task reviews. Projects can opt into a minimum evidence level for completion.
- Integrate project-scoped local session discovery, task and handoff search, and reviewed rollback to a retained installed release.

- Fix the installer module list: `secret_registry.py` was missing, so an installed `secrets inventory` failed on import; a test now checks that every local module imported by an installed file is installed.
- Add bounded, read-only `waste sessions` token-proxy reports and the local Token spend panel; filter private transcript metadata and suppress reflected HTTP error text. Currency billing and release integration remain deferred.
- Add `secrets inventory`: a read-only host secrets registry that finds secret-looking files by name (never opening them) and, with a reviewed paths-only secrets map, reports unregistered and missing files per restore class; `--state` reports only first-time findings.
- Add a documentation guide for keeping an orchestrator agent responsive (worker isolation, diagnosis, pause instead of kill). No code change.

## 0.1.1 — 2026-10-14 (private release)

- Add exact historical v0.1.0-to-candidate installed upgrade, interrupted-update recovery and reviewed template-preservation acceptance on Python3.11-3.13.

- Add `tasks show ID` as an exact read-only alias of task-cycle inspection; unknown IDs refuse and legacy schemas are preserved.

- Record six owner-authorized actual context sessions with three accepted pairs, measured usage and explicit cache/sample/auxiliary-error limits.

- Prepare paired read-only model-session fixtures and strict usage/CLI acceptance summarization; no model activation occurs automatically.

- Add a deterministic synthetic context-payload benchmark and actual-session comparison protocol; the later paired-session entry records the scoped actual measurements.

- Journal workspace creation and support explicit reviewed retention after the creator exits; incomplete, legacy and ambiguous worktrees stay protected.
- Correct current release status without changing historical evidence or moving tags.

## 0.1.0 — 2026-10-14 (private release)

First owner-accepted release. Everything from the alpha.3 notes below plus:

- Journal Guard dispatch before launch and support explicit reviewed recovery of dead never-dispatched runners; legacy and ambiguous holds remain protected.
- Added `inventory drift`: the latest scheduled observation compared with the reviewed registry, never applied automatically, with an opt-in `drift` notification sent once per new drift.
- Added a selective-setup walkthrough to CI proving standalone modules work without project initialization and never create project state.

## 0.1.0-alpha.3 — 2026-10-13 (private pre-release)

- CI hygiene: actions pinned to exact commits, Dependabot for workflow actions, CODEOWNERS, Tests on Python 3.11-3.13 with a timeout, Systemd acceptance also triggered by shell, template, plugin and panel UI changes. README updated for guarded cleanup, constrained restore and the plugin marketplace commands.

- Added durable uninstall journals and explicit reviewed `recover-uninstall`, preserving unknown files and project state after interruption.

- Added checkpoint restore proof into a throwaway project and constrained reviewed task-state restore with a verified retained pre-restore checkpoint, cooperative project lock and transactional same-inode SQLite copy. Configuration differences, protected records and incomplete process proof refuse.

- Added Gemini CLI session usage import matched by recorded project directory.

- Fixed guarded cleanup on hosts with non-dumpable own processes (ssh-agent, CI runners): hidden own descriptors now warn instead of refusing, visible use still refuses, and purge re-checks visible use. Tests were red on GitHub runners since 8e5e267.

- Fixed first install on fresh accounts: missing `~/.local/share` parents inside the home directory are created (0700) on apply and listed in the preview. Added a beginner walkthrough script and CI workflow for Python 3.11-3.13 and a supported-platforms table.

- Added an opt-in host pressure watch: memory, swap, load, disk and PSI thresholds with hysteresis set a hold that defers new Guard jobs, stale holds never block, largest processes are reported without arguments, pressure notifications are opt-in and periodic user units are generated for review only. Added to real-systemd acceptance.

- Added opt-in guarded cleanup: owner-reviewed, fingerprint-bound removal of registered reproducible artifacts into restorable private trash with a 24-hour hold before a separately reviewed purge. Refuses Git-tracked, workspace-overlapping, sensitive, in-use, cross-mount, changed or uninspectable artifacts.

- Fixed Guard capacity sampling for timer-started jobs: cgroup levels without an enabled controller impose no limit, so scheduled observations are admitted (Systemd acceptance green again).

- Added task dependencies (claim refused until prerequisites are done) and owner-recorded release of abandoned claims, also as MCP tools.

- Added `context measure` (per-harness always-on and on-invoke instruction estimates plus measured session medians), Codex session usage import, and `update check` against a local checkout using the reviewed installer preview.

- Added operator tools: credential-pattern scanning with installable pre-commit/pre-push Git hooks (also blocking force pushes and ref deletion), a PostToolUse credential-output warning, agent coordination view, read-only host hardening audit and update report, single-shot deploy HTTP gate with a deploy recipe template, per-task token usage from session transcripts, and opt-in private webhook notifications for incidents. Plugin commands `/ah-onboard` and `/ah-status`.

- Added reviewed existing-project template/default upgrades, private preserved originals and forward recovery of complete staged interrupted upgrades. Owner edits remain merge candidates; databases and existing configuration values are preserved.

- Added reviewed recovery for interrupted journaled initialization/onboarding. Only missing recorded templates are created; runtime state and existing owner files stay intact. Unknown or changed inputs are preserved and refused.

- Expanded doctor with bounded read-only disk, RAM/swap, Git and project-state findings, safe investigation commands and explicit unknown states. No repair, remote probes or secret output.

- Added a bounded replaceable private inventory observation cache and exact-reviewed optional user timer generation through Resource Guard. No registry auto-apply, service activation or unbounded snapshot accumulation.

- Added private online task/config checkpoints with exact hashes, retention receipts and isolated database reopen verification. Existing recovery points are preserved; active restore and external state collection are not enabled.

- Added exact-reviewed orphan update recovery that verifies the complete staged source payload before manifest adoption. Unknown, modified, incomplete or linked data is preserved and refused.
- Added bounded registered-artifact discovery with partial size/age metrics, sensitive/mount/symlink markers, Git/workspace protection and positive cwd/fd observations. No deletion eligibility is inferred.
- Added the work cycle: optional task intent (why/success) in additive schema-v1 metadata, spec and incident templates, owner-recorded review evidence with an opt-in done gate, incident closure that requires a follow-up task or decision entry, and private handoff packets.

- Added a local stdio MCP server exposing task, cycle, workspace, handoff and check commands as validated tools; reviewed release/recovery, inventory apply and Guard jobs stay human CLI steps.

- Added a Claude Code plugin and marketplace manifest: hooks for session context, destructive-command and edit-scope guarding with project policy rules, and automatic handoffs on compaction/session end; six commands and the bundled skills. The plugin runs the installed runtime and never blocks a session when it is missing.

- Added a paged task board with next/previous navigation, state filters and Unicode literal-title search. Signed filter-bound cursors support queues beyond 100 tasks without timestamp-tie gaps; legacy list APIs remain compatible. Pages explicitly expose live-read semantics.

- Added owner-reviewed recovery for recorded ready work left unlocked by an interrupted release. Restores the Git lock and retention while preserving files and edit scopes; other or foreign states fail closed. Includes injected failures on both release and recovery.

- Added local-base edit preflight, atomic file/directory scope reservations, bounded claim discovery and explicit retained-work resume. Scope overlaps fail as a complete batch; reservations survive interrupted work and close only through reviewed release.

- Added an opt-in single-project loopback task web panel with private-token authentication, bounded JSON routes, literal-text rendering and CLI-equivalent atomic transitions. No public listener, proxy or service installation.

- Added workspace retention/readiness contracts, status and content-reviewed Git-lock release with clean-file, exact-lock and retained-branch checks. Release preserves directories and never authorizes deletion. Added the workspace skill and additive schema-v1 metadata.

- Added an explicit-prefix, standard-library installer with reviewed content-addressed updates, integrity checks, atomic active-version selection and manifest-owned uninstall. Project data and unknown installation files are preserved.

- Added existing-project onboarding preview/apply with content-bound reviews, cooperative initialization locking and preserved owner instructions. Conflicting templates are private manual-review candidates; existing runtime state is never reset.

- Added bounded system/user service and timer, mount/device, package/tool, explicit-project and optional local Docker metadata adapters.
- Added private snapshots, compact summaries and exact-reviewed, locked atomic inventory registry updates.
- Preserved human annotations and historical records; partial/unavailable or changed-scope observations do not infer absence.
- Added inventory owner/skill templates and tests for confidentiality boundaries, scope drift, concurrent updates, stale previews and metadata budgets.
- Bare inventory output is now compact; use `inventory scan --full` for the complete schema-v1 snapshot. No task-schema migration or VPS service change.

## 0.1.0-alpha.2 — 2026-10-13

- Added opt-in Resource Guard with per-user FIFO admission, memory reserve, aggregate CPU/memory budgets and concurrency limits.
- Added systemd user-service CPU/memory/PID/runtime properties and a cgroup verification gate before payload execution.
- Added ancestor cgroup capacity checks, conservative interrupted-launch holds and exact-unit reconciliation.
- Added fourth skill and Resource Guard setup/failure contracts. No daemon or existing service changes.
- Added opt-in real Docker cgroup CPU/PID/OOM/gate acceptance runner and checksum-bound passing evidence.
- Added a separate read-only-repository Systemd acceptance workflow, opt-in complete CLI integration scenario, and conservative fixture cleanup checks.
- Preserved the owner-provided successful seven-case systemd CI log for candidate 329d10f. Original detailed CI report archival remains pending; no host-wide daemon acceptance is implied.

## 0.1.0-alpha.1 — Unreleased

- Introduced standalone local CLI for cooperative task transactions, locked Git workspaces and artifact registration.
- Added compact project instructions, registries and three reusable skill templates.
- Added documentation budgets and local metadata/resource reports.
- Cleanup and resource protection are advisory only; enforcement, web UI and complete inventory remain planned.
