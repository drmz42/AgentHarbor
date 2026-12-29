# Work cycle

intent -> spec -> plan -> code/tests -> review -> incident review -> new intent.

The cycle is kept small so agents can afford to read it. Existing project TODO,
proposal and decision owners stay authoritative; AgentHarbor only adds the
missing pieces.

| Step | Contract |
| --- | --- |
| Intent | `tasks add --title T --why W --success S`. Stored in the additive `task_details` table; schema stays v1. `cycle show ID` returns task, intent and up to 10 reviews. |
| Spec + plan | `cycle spec ID --owner O` creates `docs/agentharbor/specs/ID.md` once from `spec-template.md` (why, success, non-goals, plan, risks). Only for large or risky work. |
| Review | `cycle review ID --owner O --checks TEXT --summary TEXT [--reviewer NAME]` by the recorded owner of a claimed task; adds a `review` event. With `"cycle": {"require_review": true}` in `.agentharbor/config.json`, `tasks done` is refused without review evidence. Default is off for compatibility. |
| Incident | `cycle incident-open --title T --owner O` creates `docs/agentharbor/incidents/DATE-slug.md`. `cycle incident-close --path P --owner O --follow-up TASK_ID` succeeds only when impact, timeline, root cause, detection, fix and prevention are filled and the follow-up task exists, or `decisions.md` names the incident file. `cycle incidents` lists up to 100. |
| Handoff | `handoff write --owner O --summary S --next N [--task ID] [--blockers B] [--path WORKSPACE]` writes a private `0600` packet under `.agentharbor/handoffs/`; `handoff latest` reads the newest. Harness hooks write automatic packets on compaction and session end. |

Text fields are bounded (2000 characters). Review evidence records what was
checked; it does not prove correctness. Never put credentials, private
configuration or user data in task, review, incident or handoff text.

For multi-step acceptance, record the level and environment alongside the
checks. The levels, in order, are `changed`, `build-checked`,
`behavior-checked`, `flow-checked` and `effect-confirmed`. Use the highest
level you observed and describe the read-back in the checks.

```sh
agentharbor --project /absolute/project cycle review AH-000001 --owner OWNER \
  --checks 'Read the test record independently from SQLite' \
  --summary 'Confirmed the write in the disposable project' \
  --evidence-level effect-confirmed --evidence-environment 'local fixture'
```

A project can set `"cycle": {"minimum_evidence_level": "flow-checked"}` to
require a qualifying recorded review for task completion. Without a minimum,
the earlier `require_review` flag still works. Only the latest review
of the current claim counts. Reclaiming requires a new review.
[Strict AstraBooster acceptance](acceptance.md) additionally binds a plan,
proof and decision to a retained commit. This is opt-in per task.

Specs and reviews require the recorded owner of a claimed task. Incident closure
requires its recorded owner. Invalid work-cycle configuration refuses completion
instead of bypassing the review gate. Filesystem documents and SQLite records do
not commit atomically together: preserve partial creations or mismatched incident
state for review after interruption; never retry by overwriting existing files.

Handoff packets are limited to 20000 bytes and the directory to 1000 entries;
unknown, oversized, linked or non-private packets are refused. Atomic replacement
preserves the previous packet after failure. Different owner/session identities
have distinct filenames. No automatic deletion or recovery-point expiry occurs.
Online `backup create` includes task intent, reviews and incident metadata tables;
spec/incident documents, handoffs and external runtime data need separate retention.


`tasks show ID` is the task-oriented read-only alias of `cycle show ID`: both return the same status, owner, intent, dependencies and recent review fields without modifying state.
