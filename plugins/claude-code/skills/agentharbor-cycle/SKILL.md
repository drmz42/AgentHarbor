---
name: agentharbor-cycle
description: Run the AgentHarbor work cycle (intent, spec, review, incident, handoff); use when adding, finishing or reviewing tasks, or after a failure.
---

Loop: intent -> spec -> plan -> code/tests -> review -> incident review -> new intent.

- Add tasks with `tasks add --title T --why W --success S`. `cycle show ID` returns intent and review evidence.
- Large or risky work: `cycle spec ID --owner O` creates `docs/agentharbor/specs/ID.md`; fill why, success, non-goals, plan and risks before editing. Small work skips the spec.
- If `tasks show ID` contains an acceptance plan, work in `workflow take` or `resume`. Check each criterion, state the environment and keep unconfirmed effects open. Submit a commit with `workflow submit ID ... --proof FILE`. A separate reviewer can return or accept that packet. Use `workflow status ID` for the next handoff.
- Before ordinary `tasks done`, self-review the diff, run the task's checks and record `cycle review ID --owner O --checks TEXT --summary TEXT [--reviewer NAME]`. With `"cycle": {"require_review": true}` in `.agentharbor/config.json`, done is refused without it.
- After a failure that affected users, data or work: `cycle incident-open --title T --owner O`, fill every section, then `cycle incident-close --path P --owner O --follow-up TASK_ID` (or add a `decisions.md` entry naming the file). This is the loop back to intent.
- Before stopping or when context is full: `handoff write --owner O --summary S --next N [--task ID]`. `handoff latest` reads it back; harness hooks also write automatic packets.

Review evidence records what was checked, not that the change is correct. Never put credentials or private data in task, review, incident or handoff text.
