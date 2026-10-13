---
description: Write or read an AgentHarbor handoff for the next session
argument-hint: "[latest]"
---

If the argument is `latest`, call `ah_handoff_latest` and summarize it in 3 lines.

Otherwise write a handoff with `ah_handoff_write`: `summary` = what is done and which checks passed, `next` = the single first next action, `task` = the claimed task ID, `blockers` = what you need, `path` = the current workspace. No transcripts, credentials or private data. $ARGUMENTS
