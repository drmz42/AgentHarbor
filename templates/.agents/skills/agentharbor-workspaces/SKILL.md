---
name: agentharbor-workspaces
description: Create isolated workspaces, link tasks and record artifact custody, session disposition and reviewed lock release; excludes arbitrary cleanup or deployment.
---

Follow the project's edit and validation rules. Use the same coordinator `--project` for every agent. Check/fetch the approved base first: AgentHarbor never fetches or deploys.

Create with `workspace create --path PATH --owner OWNER --base REF --purpose 'Concrete deliverable' --task TASK_ID`. Purpose is required (20..500 characters); pass the task ID when executing a claimed task. Its owner must match. Direct non-task work may omit the ID. Legacy metadata needs owner `workspace annotate --path PATH --owner OWNER --purpose TEXT [--task ID]`; a recorded task ID cannot be replaced.

Before edits, reserve all paths with `workspace preflight --path PATH --owner OWNER --base-ref refs/heads/BRANCH --target RELATIVE_PATH` (repeat targets). Dirty/stale inputs and overlapping claims stop work. Inspect `workspace status` and `workspace claims`.

Register each generated/evidence output using `workspace register-artifact --path PATH --owner OWNER --artifact RELATIVE_PATH --policy retain|reproducible --reason TEXT`. Retain requires dependency, release condition and a review date within 30 days. A recipe is metadata only. Never downgrade a retained artifact into a recipe. After independent preservation/release, `workspace resolve-artifact` records an absent path and exact evidence; it removes no files.

Before ending a session, record `workspace retain` or `workspace ready` with reason, dependency, release condition and review date, then run `workspace finish-check --path PATH --owner OWNER`. Retain keeps unfinished work; `--completed --retain-ref refs/heads/BRANCH` records finished but held work. Ready requires a clean folder. Linked-task completion needs a retaining ref, and `tasks done` checks every linked workspace: active/unfinished, unknown output, dirty or unretained source refuses it. Non-editing tasks may have no workspaces.

Resume with `workspace resume`; task identity, artifacts and retention fields survive. A completed linked task requires new work, not repurposing its folder. Use `workspace audit [--save]` for purpose/task/lock/deadline findings. Saving replaces one private report (1 MiB maximum) and one status file, preserving the old report on incomplete/oversized results. No timer is activated.

After acceptance, `workspace preview-release --path PATH --owner OWNER --retain-ref refs/heads/BRANCH` and exact-reviewed `workspace release` remove only the Git lock. Directories/files remain. Changed inputs need new review; recovery restores protection, not acceptance. Owner labels are not authentication. Dates, released state, missing metadata or elapsed time never authorize deletion. Keep project approval and recovery rules.
