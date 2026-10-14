# Exact read-only task lookup

Status: private maintenance candidate; shared coordination owns lifecycle.

## Trigger and behavior

The actual paired context benchmark retained a failed `tasks show ID` attempt.
The CLI previously required `cycle show ID` for exact inspection. `tasks show ID`
now returns the same core status/owner, intent, dependencies, blocked state and ten
recent reviews, including completed tasks. Unknown IDs refuse. This is a read-only
alias, not a claim, release, reopen or migration. Existing cycle behavior remains.

The implementation calls the existing `work_cycle.details` before any mutation
transaction. Task/event/config/database bytes and optional schema tables stay
unchanged. Cooperating SQLite reserved writers do not block this SELECT path.
Starter and plugin task skills document the supported command; changed templates
retain their existing exact-source initialization/upgrade review rules.

## Proof

Five disposable checks exercise actual CLI parity and completed tasks, dependency
and review visibility with byte preservation, legacy core-only schemas without
DDL, unknown/SQL-shaped inputs, and inspection with an existing reserved writer.
337 native and five focused checks passed. Source fingerprints are recorded in
`docs/evidence/task-lookup-20261014.json`; exact CI is recorded separately. No actual model-session rerun, host activation, tag or publication.
Historical benchmark results are preserved for their original source candidate.
