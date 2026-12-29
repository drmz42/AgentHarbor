# AgentHarbor public product master plan

Baseline for this plan is public `main` at `2bdee77cd518541913803a86cb7a1665c47cd1d4`.
The public release candidate is `v0.2.0-rc.5`. The plan uses the exact cloud
review observations from the matching candidate and keeps environment-specific
failures separate from supported Linux acceptance.

## Product promise

AgentHarbor is a local operating environment for AI coding agents working on
one or more projects. It coordinates tasks, context, isolated Git workspaces,
evidence, guarded jobs and recovery. The agent client remains the executor.

The product serves three paths.

| Path | First useful result |
| --- | --- |
| Beginner | Install, register a project, create a task, read the result back |
| Team | Claim work atomically, use isolated worktrees, transfer and accept evidence |
| Operator | Select diagnostics, security, backup, cleanup and monitoring modules |

## Current evidence

The cloud review passed beginner, selective and portable walkthroughs, the
interactive core wizard path, web panel tests and the targeted MCP suite. The
full cloud unittest run reported 478 tests with 8 failures, 25 errors and 12
skips. Its missing `/proc` child visibility and nonstandard binary ownership
make several cleanup, backup, workspace and host inventory results environment
dependent. Those failures require reproduction on a supported clean Linux VM.

The exact public candidate has successful GitHub Tests, Beginner walkthrough,
Release Upgrade and Systemd acceptance runs. Kernel acceptance covers CPU, PID,
memory and gate refusal scenarios. Evidence for a new candidate must remain
bound to its own source SHA and runner.

## P0 sequence

### P0.1 Unknown state contracts

Status is in progress.

- `work_cycle.git_facts()` now returns `status=unknown` and `complete=false`
  when trusted Git cannot be read.
- Add the same explicit unknown/incomplete contract to project diagnostics,
  inventory, cleanup and operator reports where an empty result could look like
  a clean result.
- Reproduce the cloud failures on a supported VM and classify each result as a
  defect, environment limitation or missing acceptance fixture.

### P0.2 Capability catalog and module selection

Status is implemented in the CLI and needs the first-run wizard surface.

- `agentharbor capabilities list` reports group, availability, configuration,
  requirements, commands, risk and disable behavior.
- The catalog covers Core, Tasks, Acceptance, Skills & Context, Agent
  integrations, Security, Cleanup, Backup & Recovery, Inventory & Monitoring,
  Resource Guard, Jobs, Web, Usage & Waste and the Shared server adapter.
- Installer options are derived from the catalog for web, jobs, MCP and waste.
- Add Beginner, Team and Custom presets to the wizard with a read-only plan
  before applying a selection.
- Keep optional modules off unless selected. Preserve data when a module is
  disabled.

### P0.3 First-run path

The required path is install, prerequisite check, preset selection, plan review,
demo or reviewed onboarding, first task, checked result, history and safe
disable. Measure it on a clean supported Linux VM and record the exact version,
commit, machine type, steps and elapsed time.

The wizard and task menu need consistent RU/EN text. Add optional task fields
for `why`, `success` and dependencies. Explain evidence levels in plain terms
when a user submits a result.

### P0.4 Safety, cleanup and recovery presentation

Keep previews, explicit scope, repeated state checks, receipts and recovery
paths. Show unavailable and incomplete observations as such. Display cleanup
scope, excluded paths, recoverability, retention and logical versus physical
bytes. Keep scratch maintenance separate from guarded artifact cleanup.

Show backup coverage and last verified point in health output. Keep executable
rollback separate from project-data restore. Refuse incompatible schema writes.

## P1 sequence

1. Project dashboard with project status, active agents, blockers, next step,
   workspace, evidence and acceptance state.
2. Real client acceptance for Claude Code, Codex, Gemini CLI and OpenCode with
   states for installed, configured, authenticated and verified.
3. Multi-project web panel using the existing CLI and backend contracts.
4. First-hour token and time comparison with matched accepted tasks. Keep
   estimates, actual usage, token proxies and money separate.
5. Public demo cases for one agent, two agents and diagnostics-only cleanup.
6. Public release assets with exact source, checksums, platform matrix and
   release notes.

## Definition of done for the next release candidate

- A clean supported Linux VM completes the beginner path without developer help.
- Existing project files, AGENTS.md, SQLite state and Git state survive onboarding.
- Two synthetic agents demonstrate claim, edit scope, evidence, transfer,
  return, accept and interrupted-work recovery.
- Disabled modules make no changes. Read-only checks never turn unknown into
  success.
- Install, update, rollback, uninstall and recovery preserve project data in a
  disposable prefix.
- Selected Web and MCP modules complete a useful end-to-end task with no public
  listener.
- Resource Guard passes on a compatible disposable VM and clearly reports an
  incompatible environment.
- README, release assets, license notices and supported-platform claims match
  the checks for the exact candidate.

## Explicitly outside this release

Persistent host-wide guarding, multi-tenant isolation, automatic server-wide
optimization, external application data restore and guaranteed token savings
need separate designs and evidence.
