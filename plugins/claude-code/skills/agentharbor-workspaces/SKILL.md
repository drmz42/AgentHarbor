---
name: agentharbor-workspaces
description: Create isolated Git workspaces and record retention/readiness with reviewed lock release; use for AgentHarbor workspace lifecycle, not arbitrary cleanup or deployment.
---

Use the project's existing edit and validation rules. Create a new locked workspace with `workspace create --path ABSOLUTE_PATH --owner OWNER --base REF`; this resolves a local commit and does not fetch or deploy. Before editing, use `workspace preflight --path PATH --owner OWNER --base-ref refs/heads/BRANCH --target RELATIVE_PATH` (repeat `--target` for a batch). Select the same coordinator `--project` for every agent. Check/fetch the permitted base first; preflight is local, requires clean files and reserves all targets atomically. A conflict or stale base stops editing; preserve work and review it. Inspect reservations with `workspace claims --path PATH`.

Inspect recorded state with `workspace status --path ABSOLUTE_PATH`.

Before stopping substantial work, record `workspace retain` or `workspace ready` with `--path`, the recorded `--owner`, `--reason`, `--dependency`, `--release-when` and future `--review-on YYYY-MM-DD`. Retain preserves unfinished or dirty work. Ready requires a clean workspace including ignored files; its receipt records state, not acceptance-test success. Both keep the Git lock.

After actual acceptance and code retention, use `workspace preview-release --path PATH --owner OWNER --retain-ref refs/heads/BRANCH`. Review the exact local branch and contract, then `workspace release` with the same arguments and `--review TOKEN`. A changed branch, HEAD, contract, foreign lock or unknown files requires fresh review. Only the Git lock is removed; every directory and file remains. Local branch reachability is not remote publication or backup proof.

Owner names are cooperative labels, not authentication. Never edit SQLite, unlock via raw Git to bypass a failed gate, or treat age, released state or missing metadata as deletion authority. Lost locks, paths or interrupted transitions need manual review. Existing project approvals still govern publication, deployment and data deletion.

Resume retained work explicitly with `workspace resume --path PATH --owner OWNER --reason TEXT`; it preserves scopes and files. Missing workspaces and elapsed time never free reservations. Reviewed release closes them; older clients do not understand this scope lifecycle.

If a recorded ready release left its registered folder unlocked, use `workspace preview-recover-lock` and exact-reviewed `recover-lock` with full retention fields. They restore preservation, not completion. Foreign locks, changed HEAD, missing paths and committed releases require manual review; never force-unlock or edit SQLite.
