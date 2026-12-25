# Agent operating guide

Use the project's own authority. AgentHarbor product work belongs to the
AgentHarbor task board; work for another application belongs to that application's
board. Never select a board merely because your terminal started in its folder.

## Establish context before a write

The operator supplies the canonical coordinator directory, repository, task ID,
environment, owner label and allowed edit scope. Read that project's `AGENTS.md`
and relevant documentation. Resolve an ambiguous or mismatched project before
creating a task, editing files, selecting credentials or running deployment tools.
Owner labels are cooperative; they do not grant filesystem access or approval.

Use an absolute installed executable and absolute project path:

```sh
AH=/absolute/path/to/installation/bin/agentharbor
PROJECT=/absolute/path/to/coordinator-project
"$AH" --project "$PROJECT" tasks show AH_TASK_ID
"$AH" --project "$PROJECT" tasks claim AH_TASK_ID --owner agent-1
```

Replace placeholders with operator-supplied values. A missing task, another
owner or unexpected title is a context error; do not silently create a duplicate.
Version 0.2.0-rc.1 requires explicit project selection and operator checks. A shared
multi-project registry and enforced routing remain next-version work.

## Make edits in a task-linked workspace

For a Git-connected coordinator, verify the project's allowed local base is
current under its Git rules. Choose an unused workspace path with an existing
parent, then reserve every intended edit before modifying files:

```sh
"$AH" --project "$PROJECT" workspace create --path /absolute/new-workspace --owner agent-1 --base main --purpose 'Implement the assigned feature and its acceptance checks' --task AH_TASK_ID
"$AH" --project "$PROJECT" workspace preflight --path /absolute/new-workspace --owner agent-1 --base-ref refs/heads/main --target src/feature.py --target docs/feature.md
```

Workspace creation uses a detached Git worktree. If the project uses task
branches, create a uniquely named branch there under its own Git rules. Always
keep the same coordinator in `--project`; initializing a new coordinator inside
each worktree defeats shared task ownership and edit-conflict detection.

Inspect callers, edit within the reserved scope and run checks appropriate to
the change. Coordinate a shared file before another agent edits it. Hooks and
scope claims coordinate participants; they do not block arbitrary filesystem
writes or provide a malicious-code sandbox.

## Record the result and preserve the workspace

Record the actual checks with `cycle review`. Commit accepted source and retain
it in a local branch containing the exact workspace HEAD. Follow
[workspace lifecycle](workspaces.md#purpose-task-linkage-and-completion) for
`retain --completed --retain-ref`, `ready`, `finish-check` and reviewed release.
Every linked workspace must pass its completion contract before `tasks done`.
The tool does not infer remote publication or deployment from a local branch.

For unfinished work, register ignored outputs and retain the workspace with a
concrete reason, dependency, release condition and review date. Write a short
handoff with the exact source/checks, remaining work and blockers. Never mark a
task done because a session is ending. Never remove a lock, force-claim another
agent's work or delete unknown outputs to satisfy a check.

## Respect project and environment boundaries

- Source changes, runtime activation and public publication are separate actions.
- Review tokens bind a specific preview; rerun preview after relevant changes.
- Credentials remain operator-owned; never put them into tasks, reports or Git.
- Multiple projects sharing one Unix user are not securely isolated from it.
- Separate websites, databases, accounts, service ports and deploy permissions
  need an operator-managed hosting design; version 0.2.0-rc.1 does not provision it.

See [CLI contracts](cli.md), [recovery](recovery.md) and
[common problems](troubleshooting.md). Preserve refused/ambiguous state and report
the specific missing dependency instead of inventing a bypass.

Session cost: see [token economy](token-economy.md) for context-size habits.
