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
including optional lifecycle/edit-scope tables. Config can contain private custom
fields: treat the entire checkpoint as confidential. Separate web token files,
Guard credentials/queue/policy, inventory snapshots/registry, source/worktrees,
services and application/player databases are not collected. This is not a full
VPS backup, off-host recovery point or cryptographic origin authentication.

Active restore is deliberately unavailable: replaying old reservations into a
live coordinator or replacing a database with active writers needs a separate
reviewed recovery contract. Verification proves a copied database can be reopened
and its rows agree, not that old worktree paths or external services remain valid.
Store/protect checkpoints under the project's recovery rules; never infer deletion
authority from a review date, age or a successful checksum check.

Schema-v1 checkpoints include the declared optional `task_dependencies` table.
Isolated verification preserves dependency edges together with tasks; unsupported
new tables still refuse capture and preserve the active database.

The declared optional `cleanup_log` table is also captured, including pending
recovery paths/hashes. This preserves obligations, not the external trash or
recovery-file bytes: those copies need independent retention/recovery proof.
