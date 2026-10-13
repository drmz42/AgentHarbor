---
description: Open, fill and close an AgentHarbor incident review
argument-hint: "<title> | close <path> <follow-up task ID>"
---

Arguments: $ARGUMENTS

- Title: call `ah_incident_open`, then fill impact, timeline, root cause, detection, fix and prevention from evidence (logs, Git history, task events). Mark unknowns explicitly.
- `close`: make sure every section is filled, create the follow-up task with `ah_task_add` (why/success from the prevention section) if none exists, then call `ah_incident_close` with it.
