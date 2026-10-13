# Changelog

## 0.1.0-alpha.2 — Unreleased

- Added opt-in Resource Guard with per-user FIFO admission, memory reserve, aggregate CPU/memory budgets and concurrency limits.
- Added systemd user-service CPU/memory/PID/runtime properties and a cgroup verification gate before payload execution.
- Added ancestor cgroup capacity checks, conservative interrupted-launch holds and exact-unit reconciliation.
- Added fourth skill and Resource Guard setup/failure contracts. No daemon or existing service changes.
- Added opt-in real Docker cgroup CPU/PID/OOM/gate acceptance runner and checksum-bound passing evidence. Full systemd user-manager integration acceptance remains pending.
- Added a separate read-only-repository Systemd acceptance workflow, opt-in complete CLI integration scenario, and conservative fixture cleanup checks. No passing full-systemd evidence is claimed until its report is reviewed.

## 0.1.0-alpha.1 — Unreleased

- Introduced standalone local CLI for cooperative task transactions, locked Git workspaces and artifact registration.
- Added compact project instructions, registries and three reusable skill templates.
- Added documentation budgets and local metadata/resource reports.
- Cleanup and resource protection are advisory only; enforcement, web UI and complete inventory remain planned.
