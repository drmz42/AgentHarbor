---
name: agentharbor-tasks
description: Claim and complete AgentHarbor tasks with guarded CLI transitions; use for task work, not unrelated source edits.
---

Run `agentharbor.py --project PROJECT tasks list` to select an open task. Claim its exact ID with `tasks claim ID --owner OWNER` before work. A conflicting claim fails; do not edit the database or bypass ownership.

Complete with `tasks done ID --owner OWNER` only after the task's actual acceptance checks pass. The transaction receipt proves the stored transition, not implementation correctness or deployment. `tasks history` is bounded event discovery; default lists exclude completed tasks. Task text must contain no credentials or private user data.

Start with `tasks brief ID` to see the next check, blockers and latest packet without reading past reviews. Read the full criteria before working. A strict plan requires workflow submission with proof and an explicit decision.

Use `tasks show ID` for exact read-only inspection of status, owner, intent, dependencies and recent reviews. It includes completed tasks and never claims, releases or changes a task. Unknown IDs refuse; no owner argument is needed.
