# Artifact registry

Register runtime records through `artifacts register`. Record durable artifact rules here. Neither a registry row nor a reproducible label permits removal.

| Class | Path | Authority | Owner | Retention | Release condition | Discovery |
| --- | --- | --- | --- | --- | --- | --- |

Project `.agentharbor/state.sqlite3` owns local tasks, events and lifecycle metadata. It is private local state, excluded from Git by init for Git projects. Retain while the project is active; back up before later schema upgrades. Credentials and player/customer data do not belong here.

`.agentharbor/inventory/` contains private observed snapshots and the reviewed registry, discovered through `inventory status` and snapshot receipts. Retain while active; no automatic pruning. Snapshots bind content by digest and the registry preserves human annotations. These observations are not backup proof or permission to change services.

New retained project artifacts require a concrete dependency and review date
within 30 days (`artifacts register --dependency TEXT --review-on DATE`).
Optional `--task ID` links custody to the same owner's claimed task. Schema-v1
`artifact_lifecycle` stores these supplementary fields without changing the
original artifacts table. Checkpoints retain both; older rows without dates
remain legacy custody, never automatically disposable.

Workspace outputs use `workspace register-artifact` with their relative path,
kind, reason and exact hold or metadata-only recipe. Resolving an absent output
requires preservation/release evidence and removes no files.

`.agentharbor/workspace-review.json` is replaceable private diagnostic metadata
(1 MiB maximum), with `workspace-review-status.json` (4 KiB) for latest run state.
Discover through `workspace audit`; saving replaces fixed files, keeps the prior
complete report on failure and creates no accumulating report history. It is
not task, recovery or deletion authority. No timer or service is installed.
