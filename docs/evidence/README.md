# Acceptance evidence registry

Git owns the reviewed evidence files in this directory. Evidence identifies a subject candidate, source hashes, immutable dependency image, scope and observed results. It is not deployment permission or proof beyond that scope.

| Evidence | Subject | Retention and discovery |
| --- | --- | --- |
| [kernel-acceptance-20261013.json](kernel-acceptance-20261013.json) | Resource Guard from candidate `739cfd319a08e03d1c83ac1fa44d3ffc2ba188a9`; real CPU/PID/OOM and payload-gate tests in Docker cgroup v2 | Retain with the tested source and runner; discover through this index. Superseding evidence is appended, not silently overwritten. No credentials, hostnames, private configuration or command output dumps are included. |
| [systemd-ci-summary-20261013.json](systemd-ci-summary-20261013.json) | Owner-provided successful `Systemd acceptance #1` step log for candidate `329d10f6170668c7f47fb203dc63e95ed3e5871c`, Python 3.12.15, seven passing cases | Retain with the matching guard, CLI and scenario source. This is an observed log summary, not the original detailed report; preserve that report separately when retrieved. |

The report is bound to `resource_guard.py` and `tests/kernel_acceptance.py` by SHA-256. Verify both before reusing it. A newer Git SHA alone does not invalidate unchanged guard code, but changes to the guard, checker or environment require new evidence. The test image is a reproducible dependency identified by digest; it is not user data or a recovery point.

All temporary containers were identity-checked and removed. The public Python image remains a locally cached reproducible dependency; this task does not remove shared Docker images.

Full-systemd CI reports are initially diagnostic artifacts in GitHub Actions, retained for 14 days. The owning workflow and discovery route are documented in [Resource Guard](../resource-guard.md). After verifying the exact candidate and source hashes, copy accepted reports here without altering their contents. The successful owner-provided log summary is retained here; the original full report is not yet archived. Do not reconstruct its detailed measurements from the short log.

`web-panel-acceptance-20261013.json` records direct browser task-flow and
layout observations on a disposable loopback project, bound to the CLI, panel
and HTML source hashes. It contains no operational task data or credentials.
