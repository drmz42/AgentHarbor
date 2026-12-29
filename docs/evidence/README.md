# Acceptance evidence registry

This local distribution redacts repository identifiers in five archived CI
summaries and omits private run and artifact IDs throughout. Treat the
included records as historical extracts. They do not verify rc.5.
Original evidence remains with its owner.

Git owns the reviewed evidence files in this directory. Evidence identifies a subject candidate, source hashes, immutable dependency image, scope and observed results. It is not deployment permission or proof beyond that scope.

| Evidence | Subject | Retention and discovery |
| --- | --- | --- |
| [kernel-acceptance-20261013.json](kernel-acceptance-20261013.json) | Resource Guard from candidate `739cfd319a08e03d1c83ac1fa44d3ffc2ba188a9`; real CPU/PID/OOM and payload-gate tests in Docker cgroup v2 | Retain with the tested source and runner; discover through this index. Superseding evidence is appended, not silently overwritten. No credentials, hostnames, private configuration or command output dumps are included. |
| [systemd-ci-summary-20261013.json](systemd-ci-summary-20261013.json) | Owner-provided successful `Systemd acceptance #1` step log for candidate `329d10f6170668c7f47fb203dc63e95ed3e5871c`, Python 3.12.15, seven passing cases | Retain with the matching guard, CLI and scenario source. This is an observed log summary, not the original detailed report; preserve that report separately when retrieved. |
| [project-doctor-20261013.json](project-doctor-20261013.json) | Bounded read-only local project diagnostics and native/portable preservation tests | Retain with subject source hashes; diagnostic output is not deployment or backup proof. |
| [init-recovery-20261013.json](init-recovery-20261013.json) | Journaled missing-template recovery after core initialization | Retain interruption fixtures and matching source; incomplete core and unjournaled states remain outside scope. |
| [project-upgrades-20261013.json](project-upgrades-20261013.json) | Reviewed owned-template/default upgrades and staged forward recovery | Retain matching source and fixture checks; no database migration or active restore proof. |
| [controller-admission-20261013.json](controller-admission-20261013.json) | Inactive-controller local/parent sampling proof and targeted kernel/regression checks | Historical candidate evidence; latest exact Systemd confirmation is indexed below. |
| [uninstall-recovery-20261013.json](uninstall-recovery-20261013.json) | Durable original-manifest journal and explicit reviewed interrupted uninstall recovery; 292 native and 28 Python 3.12 installer/recovery checks | Retain with exact installer/test hashes. Uses synthetic prefixes; no shared host uninstall or stable release. |
| [uninstall-recovery-ci-20261013.json](uninstall-recovery-ci-20261013.json) | Exact `8aea982` Tests, nine-case Systemd and Python 3.11-3.13 beginner walkthrough confirmation | Safe summary and original-report checksum. Original authenticated artifact is retained privately by its operator, outside Git; no reconstructed metrics. |
| [web-panel-current-20261013.json](web-panel-current-20261013.json) | Current task-panel browser flow, filtering, complete pagination and mobile layout on 66 synthetic tasks | Direct browser observation bound to CLI/panel/UI hashes. Own tab and server closed; private fixture retained, no operator credentials. |
| [checkpoint-restore-20261013.json](checkpoint-restore-20261013.json) | Disposable CLI restore proof and constrained same-inode transactional task-state restoration | 303 native and 25 portable checks; preserved pre-restore checkpoints, protected-record refusals and actual mid-copy rollback. No live-data or whole-host proof. |
| [web-panel-restore-integration-20261013.json](web-panel-restore-integration-20261013.json) | Fresh panel flow and 67-task pagination after cooperative database-lock integration | Matching CLI/panel/UI hashes; mobile390px without overflow and44px buttons. Own tab/server closed; synthetic private state retained. |
| [combined-recovery-ci-20261013.json](combined-recovery-ci-20261013.json) | Exact combined recovery candidate `de3354f`: Tests, nine-case Systemd and beginner walkthrough passed | Original report privately archived, checksum and source fingerprints retained here. No stable/public release or shared-host restore. |
| [guard-recovery-20261014.json](guard-recovery-20261014.json) | Journaled pre-dispatch runner recovery;315 native and32 portable tests | Source-bound synthetic interruption/refusal proof; real-systemd tenth case requires exact CI confirmation. No host activation or history removal. |
| [guard-recovery-ci-20261014.json](guard-recovery-ci-20261014.json) | Exact `dc72584` Tests, ten-case Systemd and beginner/selective walkthrough passed | Original zip/report privately retained; checksum and runtime/runner fingerprints verified; no host activation or publication. |
| [private-release-ci-20261014.json](private-release-ci-20261014.json) | Private 0.1.0 tag on exact d083146; all three workflows and ten Systemd cases passed | Original zip/report retained privately; historical evidence and tags unchanged. |
| [workspace-creation-recovery-20261014.json](workspace-creation-recovery-20261014.json) | Reviewed retention of journaled interrupted worktree creation | Real child/Git interruption, process visibility and preservation fixtures; no shared-project recovery or automatic retry. |
| [workspace-creation-recovery-ci-20261014.json](workspace-creation-recovery-ci-20261014.json) | Exact 9e2ca50 Tests, ten-case Systemd and beginner/selective setup passed | Original report archived privately; exact source/checker fingerprints match; private release tag unchanged. |
| [context-payload-benchmark-20261014.json](context-payload-benchmark-20261014.json) | Three repeatable synthetic document-payload comparisons with actual CLI assertions | Source-bound bytes/characters/words and labeled token estimates; no model calls or observed session savings. |
| [context-payload-ci-20261014.json](context-payload-ci-20261014.json) | Exact 517bb15 Tests, ten-case Systemd and beginner/selective setup passed | Original report privately retained; benchmark/model-token distinction remains explicit. |
| [paired-context-preparation-20261014.json](paired-context-preparation-20261014.json) | Six paired synthetic read-only contexts and strict usage/CLI acceptance parser prepared | 332 native tests; no model sessions activated and no observed token savings claimed. |
| [paired-context-ci-20261014.json](paired-context-ci-20261014.json) | Exact 6c2ea9e Tests, ten-case Systemd and beginner/selective setup passed | Original report privately retained; actual model sessions await owner authorization. |
| [paired-context-results-20261014.json](paired-context-results-20261014.json) | Six owner-authorized actual Codex sessions, three accepted full/routed pairs | Final usage counters and preservation hashes reviewed; variable cache, one failed auxiliary lookup and small-sample limits preserved. |
| [task-lookup-20261014.json](task-lookup-20261014.json) | Exact tasks-show CLI lookup with read-only legacy/state/writer preservation | 337 native and five focused checks; previous benchmark evidence remains historical. |
| [task-lookup-ci-20261014.json](task-lookup-ci-20261014.json) | Exact ae645c3 Tests, ten-case Systemd and beginner/selective setup passed | Original report/checker fingerprints verified; no host activation or publication. |
| [release-upgrade-20261014.json](release-upgrade-20261014.json) | Actual private v0.1.0 installed upgrade and abrupt-child reviewed recovery | Source-bound normal/recovery paths preserve project/owner/config/Guard state; explicit template review separate. |
| [release-upgrade-ci-20261014.json](release-upgrade-ci-20261014.json) | Exact f66e8b7 four workflows, installed upgrade/recovery on Python3.11-3.13 and ten Systemd cases passed | Three original upgrade reports and Systemd report privately retained; exact source/checker proof; candidate only. |








The report is bound to `resource_guard.py` and `tests/kernel_acceptance.py` by SHA-256. Verify both before reusing it. A newer Git SHA alone does not invalidate unchanged guard code, but changes to the guard, checker or environment require new evidence. The test image is a reproducible dependency identified by digest; it is not user data or a recovery point.

All temporary containers were identity-checked and removed. The public Python image remains a locally cached reproducible dependency; this task does not remove shared Docker images.

Full-systemd CI reports are initially diagnostic artifacts in GitHub Actions, retained for 14 days. The owning workflow and discovery route are documented in [Resource Guard](../resource-guard.md). After verifying the exact candidate and source hashes, retain original reports
unchanged in the operator-owned private evidence store. Keep only source-safe
summaries, source fingerprints and original-report checksums here; raw operational
reports can contain host facts and do not belong in Git. Early owner-provided log
summaries remain historical observations. The original accepted installer recovery
report is archived privately as documented in its indexed CI summary. Do not
reconstruct detailed measurements from short logs.

`web-panel-acceptance-20261013.json` records direct browser task-flow and
layout observations on a disposable loopback project, bound to the CLI, panel
and HTML source hashes. It contains no operational task data or credentials.

- `private-v0.1.1-ci-20261014.json`: exact private annotated release, four successful workflows and original source-verified upgrade/Systemd artifacts.
