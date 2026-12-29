# Private project checkpoints

Before future data/config upgrades, create a reviewed-retention checkpoint:

```sh
agentharbor --project /path/to/project backup create --owner OWNER --reason 'Before upgrade' --release-when 'Owner accepts recovery review' --review-on YYYY-MM-DD
agentharbor --project /path/to/project backup list
agentharbor --project /path/to/project backup verify checkpoint-EXACT_ID
```

The online SQLite backup API captures a consistent database while other ordinary
task transactions continue. The full project config is copied byte-for-byte and
rechecked after capture. Configuration drift aborts the checkpoint rather than
inventing a combined state. Maximum database size is 256 MiB, config/receipt size
2 MiB; copy and SQLite verification use bounded deadlines. New directories/files
are private (0700/0600) under `.agentharbor/backups/` and stay excluded from Git.

A receipt records owner, reason, release condition, review date, table counts and
SHA-256 hashes. Create verifies database integrity and a separate temporary copy
reopen before publishing the completed directory; later verify repeats these
checks. Unsupported/incomplete schemas, unexpected files, linked files or changed
hashes are refused. Failed private staging is removed; existing verified recovery
points are never expired or removed by this command. Listing is bounded at 100.

Scope is the task/event/workspace/artifact database and full project config,
including optional lifecycle/edit-scope tables, acceptance contracts, packet
proofs and session usage. Nonempty session usage on either side blocks active
task-only restore. Keep an independent copy of the project files and evidence. Config can contain private custom
fields: treat the entire checkpoint as confidential. Separate web token files,
Guard credentials/queue/policy, inventory snapshots/registry, source/worktrees,
services and application/player databases are not collected. This is not a full
VPS backup, off-host recovery point or cryptographic origin authentication.

Active restore is a separate explicit reviewed command, described below.
Checkpoint verification alone is not restoration permission and does not prove
that old worktree paths or external services remain valid.
Store/protect checkpoints under the project's recovery rules; never infer deletion
authority from a review date, age or a successful checksum check.

Schema-v1 checkpoints include the declared optional `task_dependencies` table.
Isolated verification preserves dependency edges together with tasks; unsupported
new tables still refuse capture and preserve the active database.

The declared optional `cleanup_log` table is also captured, including pending
recovery paths/hashes. This preserves obligations, not the external trash or
recovery-file bytes: those copies need independent retention/recovery proof.

## Disposable restore proof

`backup restore-test CHECKPOINT_ID` copies a verified checkpoint into a private
throwaway project and runs the real CLI task list, history and doctor against it.
The throwaway is removed; the active project, configuration and external state
remain unchanged. This proves copied task-state usability, not external workspaces,
credentials, service activation or a whole-host recovery plan.

## Reviewed active task-state restore

```sh
agentharbor --project /path/to/project backup preview-restore CHECKPOINT_ID --owner OWNER
agentharbor --project /path/to/project backup restore CHECKPOINT_ID --owner OWNER --review TOKEN
```

Active restore is deliberately constrained: schema-v1 task/event state, ordinary
user-owned database, private state, SQLite DELETE journal mode and configuration
byte-identical to the checkpoint. Both current and checkpoint state must have no
workspace, artifact, lifecycle/edit-scope or cleanup obligation rows and no active
or unknown task claims. Replaying or dropping those protections is refused.
Any SQLite sidecar, incomplete initialization, visible database holder or unknown
process inspection also refuses. Unknown processes are never stopped automatically.
Preview is read-only and gives no token when blocked. Review binds the project,
checkpoint hashes, current state/config, owner and database identity. Owner labels
are cooperative attribution, not authenticated production approval.

Apply takes an exclusive project-directory lock. Every cooperating AgentHarbor
database connection holds a shared lock for its lifetime; configuration upgrade
and initialization already use the exclusive lock. Busy operations fail immediately.
The original state is copied into a verified, fsynced private pre-restore checkpoint
with owner/reason/retention before any mutation. The target is also proved in a
throwaway project, then inputs and process proof are rechecked. Recovery points
stay discoverable in `backup list`; receipts identify the intended restore.

The SQLite backup API writes the target in one destination transaction while
keeping the database inode. It commits completely or rolls back an unfinished
copy. Configuration is never replaced, and no journal/WAL/SHM file is manually
deleted. See the [SQLite backup transaction contract](https://www.sqlite.org/c3ref/backup_finish.html).
Copies have a five-second deadline; successful completion is not reported as an
aborted copy. Verified row counts and the original inode are checked afterwards.
To roll back, preview and restore the retained pre-restore checkpoint with a fresh
review under the same restrictions. Never delete recovery points automatically.

Other tools ignoring the cooperative lock are outside this isolation contract.
Restoring configuration, live workspaces/artifact obligations, unknown schemas,
Guard/inventory state, application data or Production needs a separate recovery
plan and its own approval. This is not general migration or whole-host recovery.
