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

The source checkpoint reviewed for this maintenance update is
`c6373aee0c7191281ed9251ce3e18e99a1bd6500`. Its implemented contracts below
do not establish a new release or Systemd/kernel acceptance. The retained
[workspace recovery evidence](evidence/workspace-creation-recovery-20261014.json)
and [CI summary](evidence/workspace-creation-recovery-ci-20261014.json) describe
their historical sources and candidate `9e2ca50226b169da885e50fc3895db3bea944047`;
their counts and successful runs do not transfer to this checkpoint. The
[evidence registry](evidence/README.md) identifies the archived summaries as
redacted historical extracts, not verification of rc.5.

Local box checks on Python 3.14.4 at this source checkpoint ran 501 tests with
44 failures, 1 error and 12 skips. The log reports unavailable process boot
identity proof, and an isolated workspace-creation-dependent test still fails.
The 15 focused synthetic workspace-creation recovery tests and 9 identity/Team
preset checks pass. These results leave the full suite unresolved; they neither
replace the historical cloud counts nor establish supported-VM acceptance.

AH8 integration review on 2026-12-30 checked combined candidate
`8adb990550eef04282896b97bbb518ca393cc7c9` against `c08defd`. Changes are
limited to this plan, the two identity/recovery runtime files and their three
focused test files. `PYTHONPATH=tests python3 -B -m unittest
test_guard_recovery test_resource_guard test_workspace_creation_recovery -q`
passed all 61 tests in the Codex3 box; `git diff --check c08defd HEAD` passed.
Review found no integration defect in the conservative unknown-identity gates.
The missing `boot_id` is an environment limitation that prevents native identity
acceptance here; it does not classify every retained full-suite failure. Full
discovery was not rerun, the retained 501-test result remains unresolved, and
synthetic fixtures do not establish supported-VM or Systemd/kernel acceptance.

## P0 sequence

### P0.1 Unknown state contracts

Status is partially implemented; supported-VM reproduction and report coverage
remain open.

- `work_cycle.git_facts()` now returns `status=unknown` and `complete=false`
  when trusted Git cannot be read.
- Existing observations use different explicit contracts: project diagnostics
  mark unreadable Git, disk and memory findings `unknown`; inventory sections
  distinguish `complete`, `partial` and `unavailable`; cleanup refuses incomplete
  tree/workspace coverage or uninspectable processes. Operator hardening reports
  also carry `unknown` findings. These are implemented safeguards, not a claim
  that every report has the same schema or complete failure coverage.
- `resource_guard.process_identity()` validates a boot UUID and numeric process
  start time parsed from the PID's stat record. Missing/invalid boot proof,
  malformed stat data, permission errors and hidden PID stat files remain
  unknown. An absent PID proves death only with readable procfs/self visibility
  and a missing PID directory. Invalid recorded/current identities never release
  Guard waiters or holds; valid identity mismatch or proved absence can establish
  runner death, with separate dispatch/unit checks still required for recovery.
- Journaled workspace creation uses the same strict identity validator before
  Git creation and in recovery. A validated prior boot, valid PID reuse or proved
  absence can establish creator death; legacy/invalid identities, a live creator
  and incomplete holder visibility block recovery. Preview and transactional
  apply recheck the journal, owner/base, exact lock/HEAD, process visibility and
  retention review. Recovery only records `retain`, preserving files, lock and
  reservations; explicit resume is required. See [recovery](recovery.md).
- Committed synthetic regressions in `tests/test_resource_guard.py`,
  `tests/test_guard_recovery.py` and `tests/test_workspace_creation_recovery.py`
  cover malformed/hidden identity proof, changed proof at apply, real-child
  interruption, reviewed retention and preservation. Those local fixtures do not
  prove shared-host process visibility or real Systemd enforcement.
- Remaining: reproduce the historical cloud failures on a supported clean Linux
  VM and classify each as a defect, environment limitation or missing acceptance
  fixture. Record exact source/checker hashes, runner and results, including
  root/config/database/template preservation and interruption recovery. Audit
  remaining diagnostics, inventory, cleanup and operator-report failure paths
  where empty output could still look clean; do not weaken refusal gates.

### P0.2 Capability catalog and module selection

Status is implemented in the CLI and installer wizard at the reviewed source
checkpoint; clean supported-VM first-run acceptance remains open.

- `agentharbor capabilities list` reports group, availability, configuration,
  requirements, commands, risk and disable behavior.
- The catalog covers Core, Tasks, Acceptance, Skills & Context, Agent
  integrations, Security, Cleanup, Backup & Recovery, Inventory & Monitoring,
  Resource Guard, Jobs, Web, Usage & Waste and the Shared server adapter.
- Installer options are derived from the catalog for web, jobs, MCP and waste.
- Reviewed `install.py` already provides Beginner (core + web), Team
  (core + web + jobs + MCP) and Custom (manual selection) presets via `p` in
  the module selector, with EN/RU text. Update starts from installed modules;
  Custom retains the current selection for editing.
- The wizard displays the selected modules and managed-file count from a
  read-only plan, then requires explicit apply confirmation. Installer tests
  cover Team preview cancellation without prefix creation and reviewed module
  selection, rollback and preservation; all-preset end-to-end usability still
  needs the supported-VM first-run evidence in P0.3.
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
