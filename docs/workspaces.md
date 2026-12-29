# Workspace retention and lock release

Completion checks up to 100 linked workspaces and 100 linked artifact
contracts per task. Older or unrelated rows do not consume these quotas.
Each lifecycle scan has a separate 32 MiB contract budget and three-second
limit. Invalid or incomplete records and over-budget scans stop the action.
Preserve the database for review if a limit is reached. A task brief is a
routing hint and never authorizes disposal.

Use `workflow take` for tasks with a structured acceptance plan, including
after a direct claim. Manual creation and annotation cannot attach additional
workspaces to such tasks. Submission, completion and clean release refuse
hidden Git index entries (skip-worktree or assume-unchanged), Git directory
overrides and incomplete index inspection (16 MiB or five seconds).
Preserve local changes before reviewing these flags. Sparse worktrees can
require manual review.

For ordinary tasks create isolated worktrees from a verified local ref:

```sh
agentharbor --project /path/to/project workspace create --path /path/to/new-workspace --owner agent-1 --base main --purpose 'Implement the assigned source and validation changes' --task AH-TASK-ID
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

Replace the date with today through 30 days ahead; overdue reviews never permit deletion. `retain` allows unfinished tracked/untracked source and keeps the Git lock; ignored outputs need explicit artifact custody first. `ready` takes the same fields and checks that tracked,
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

## Reserve edit scopes before work

All agents for a connected repository must select the same coordinator project
with `--project`; initializing separate task databases in individual worktrees
creates separate coordination domains and cannot detect cross-domain conflicts.
Fetch/check the approved source ref under your project's rules first. Preflight
never contacts a remote and cannot prove that a local remote-tracking ref is fresh.

```sh
agentharbor --project /path/to/project workspace preflight --path /path/to/new-workspace --owner agent-1 --base-ref refs/heads/main --target src/feature.py --target docs/feature.md
agentharbor --project /path/to/project workspace claims --path /path/to/new-workspace
```

Preflight checks the recorded owner, active state, exact Git lock/repository, clean
files including ignored output, recorded initial base and current HEAD ancestry.
The recorded base must equal the explicitly selected current local ref. Stale
work is preserved for review; the tool never rebases, discards or moves it.

A SQLite write transaction checks conflicts and reserves the entire requested
batch together. `src` overlaps `src/file.py`; `src-a` does not overlap `src`.
Targets are literal canonical relative paths, not globs, symlinks or runtime/Git
metadata. Declare the complete scope before editing: preflight requires a clean
workspace even for repeat calls. Duplicate requests from the same workspace are
idempotent; new targets extend its reservations. Limits are 20 targets per call,
100 per workspace and 2000 active reservations per coordinator project.

Reservations have no expiry. Retention, missing directories, dead processes and
unknown status never automatically free them. To resume retained work explicitly:

```sh
agentharbor --project /path/to/project workspace resume --path /path/to/new-workspace --owner agent-1 --reason 'Continue accepted task'
```

Resume keeps files, Git locks and all reservations; it allows dirty retained work
but does not certify a fresh base or issue a new edit-preflight receipt. Completion
still requires validation and a fresh ready contract. Reviewed release includes
the reservation list in its token and marks the scopes closed in the same private
transaction that records Git-lock release. It retains their history and leaves
the directory intact. An interrupted transition fails closed rather than guessing
that a reservation is obsolete; manual repair requires project-owner review.

Scope claims coordinate participating agents; they do not prevent filesystem
writes outside declared targets, authenticate owner labels, or promise conflict-free
merges. Project-specific edit permissions, acceptance, merge/publication and cleanup
authority still apply. An additive `workspace_edit_scopes` table preserves the
existing schema-v1 task/event/workspace data. Use the updated client for this
coordination domain: older clients do not understand reservation release.

For a recorded ready workspace left unlocked by an interrupted release, see
[reviewed lock recovery](recovery.md). It restores retention and preserves every
file and edit reservation; it never completes or authorizes cleanup.


Interrupted creation remains protected. Current clients journal the creator before
Git runs; a complete locked worktree can be explicitly retained only after the
creator is gone. See [reviewed creation recovery](recovery.md#journaled-interrupted-workspace-creation).
Unjournaled, missing, unlocked or changed-base trees require manual owner review.

## Purpose, task linkage and completion

New folders require a concrete `--purpose` (20..500 characters) before Git or
database creation. For editing work pass `--task ID` after claiming that task
with the same owner. Direct owner work may omit the ID, and non-editing tasks
may have no workspace. Owner labels remain cooperative names, not authentication.
Legacy contracts need `workspace annotate --path PATH --owner OWNER --purpose
TEXT [--task ID]`; unknown purpose is never guessed. A linked task ID is immutable.

Before ending a session, record retain/ready and run `workspace finish-check
--path PATH --owner OWNER`. Unclassified ignored output, missing purpose or
changed lock/HEAD refuses it. To retain completed work, add `--completed` and
`--retain-ref refs/heads/BRANCH`. Linked-task readiness also needs a retaining
ref before `tasks done`. Every linked workspace must be ready/released or
explicitly completed-retained, with clean committed source contained in that
local retaining ref. Active or unfinished work blocks the task transaction.
Local containment does not prove remote publication, backup or test acceptance.
Completion never unlocks a folder, removes evidence or clears another owner.

`workspace register-artifact --path PATH --owner OWNER --artifact RELATIVE_PATH
--policy retain|reproducible --reason TEXT` records the material's kind and
custody. Retain requires `--dependency`, `--release-when` and `--review-on`;
reproducible output requires a bounded metadata-only `--recipe`. Source and
recovery material stays retained. Never downgrade a retained item into a recipe.
After verified preservation or release by its owner, `workspace resolve-artifact`
requires an absent path and concrete evidence; the command removes no files.
Use approved Git ignore rules for private/generated output rather than tracking
it as source. Registration does not override clean-source completion checks.

Resume preserves task identity, purpose, artifact holds and retention fields.
A completed task cannot be resumed to repurpose its folder; create separate
maintenance work. Artifact reviews remain independent from task completion.

## Bounded local review report

`workspace audit --limit 20` joins recorded tasks, purpose, actual Git locks,
active edit scopes, overdue review dates and unclassified ignored paths. An
active session older than 24 hours without a metadata refresh is a review lead,
not abandonment. Missing/legacy/changed state stays protected; no filesystem
contents, remote crawling or recipe execution occurs.

`--save` replaces private `.agentharbor/workspace-review.json` and
`workspace-review-status.json` rather than creating history. The complete report
is capped at 1 MiB of UTF-8 bytes and status at 4 KiB. Incomplete/oversized
observations retain the previous complete report and record FAIL. Review the
status/timestamp with the report; old diagnostics are not current proof. Limits
are at most 100 rows and a shared 20-second Git budget. No timer, daemon,
external message or cleanup is activated; an operator may schedule this local
command only under the project's existing explicit scheduling rules.
