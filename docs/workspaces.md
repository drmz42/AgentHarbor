# Workspace retention and lock release

Create isolated worktrees from a verified local ref:

```sh
agentharbor --project /path/to/project workspace create --path /path/to/new-workspace --owner agent-1 --base main
agentharbor --project /path/to/project workspace status --path /path/to/new-workspace
```

`create` records the exact base commit and takes a Git worktree lock with reason
`agentharbor-active`. Paths must be canonical and have an existing parent. A
failed creation remains `needs-review`; no automatic pruning or deletion follows.
Project instructions still decide whether a given base is current and acceptable;
AgentHarbor does not fetch, merge or deploy automatically.

## Retention contract

Before handing off unfinished work, record all retention fields:

```sh
agentharbor --project /path/to/project workspace retain --path /path/to/new-workspace --owner agent-1 --reason 'Unfinished acceptance' --dependency 'Candidate tests' --release-when 'Accepted commits retained and evidence reviewed' --review-on YYYY-MM-DD
```

Replace the date with today or a future review date. `retain` allows dirty work
and keeps the Git lock. `ready` takes the same fields and checks that tracked,
untracked and ignored files are clean. Readiness records the owner assertion and
exact HEAD; it does not run tests or certify a deployment. Review dates require
human follow-up; no timer automatically releases expired work.

## Reviewed release

```sh
agentharbor --project /path/to/project workspace ready --path /path/to/new-workspace --owner agent-1 --reason 'Acceptance passed' --dependency 'Retained branch' --release-when 'Code retained and evidence reviewed' --review-on YYYY-MM-DD
agentharbor --project /path/to/project workspace preview-release --path /path/to/new-workspace --owner agent-1 --retain-ref refs/heads/main
agentharbor --project /path/to/project workspace release --path /path/to/new-workspace --owner agent-1 --retain-ref refs/heads/main --review TOKEN
```

The local branch must retain the workspace HEAD through Git ancestry. A detached
commit existing only in the workspace is insufficient. The review binds the
workspace path, owner, contract, HEAD and retaining branch tip. Apply rechecks the
same repository, exact lock reason, clean files, HEAD, branch ancestry and review
date under a SQLite write transaction. A changed branch or contract invalidates
the preview. No credentials, remote probes or force operations are involved.

Release **only unlocks the Git worktree** and records `released`. The folder,
commits and every file remain. It grants no deletion authority and does not prove
remote publication, backups or absence of running processes. Artifact retention,
process/lock checks and approved cleanup are separate, currently report-only
contracts. Never use released state as permission to remove a directory.

Owner names are cooperative labels, not identity authentication. Another program
outside these tools can edit files or Git locks; AgentHarbor is not a sandbox.
An interrupted unlock/database transition can leave an unlocked workspace with
older stored state. Subsequent verification fails closed on the missing lock;
inspect the folder and Git metadata manually instead of bypassing the check.

Lifecycle contracts use an additive `workspace_lifecycle` table in the existing
schema-v1 private database. The first lifecycle write creates it without altering
tasks, events, artifacts or prior workspace rows. Older clients may display newer
status strings but cannot perform these lifecycle actions. Updated templates are
bundled for new projects; existing projects require manual reviewed adoption.
