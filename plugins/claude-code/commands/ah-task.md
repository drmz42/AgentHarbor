---
description: Show, add, claim or finish an AgentHarbor task
argument-hint: "[list | add <title> | claim <ID> | done <ID>]"
---

Use the AgentHarbor MCP tools for: $ARGUMENTS

- No argument or `list`: call `ah_tasks_list` and show `ID | title | status | owner`, nothing else.
- `add <title>`: ask once for why it matters and how success is checked if not given, then call `ah_task_add` with `why` and `success`.
- `claim <ID>`: call `ah_task_claim` with your session owner name, then `ah_task_show`; suggest `/ah-spec` for large or risky work.
- `done <ID>`: inspect ah_task_show. If it includes acceptance criteria or a workflow is active, use the coordinator CLI for review and stop before any decision. Otherwise run the task's checks, record `ah_task_review`, then `ah_task_done`. Never complete with failing checks.
