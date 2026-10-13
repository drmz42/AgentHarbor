# Interrupted workspace-release recovery

A Git unlock and SQLite commit cannot be one filesystem transaction. If a release
unlocks the worktree and the process stops before its database commit, the old
`ready` record and active edit reservations remain. Normal commands refuse the
missing expected lock. Keep the directory and source; never force-prune it or
remove its reservation rows.

For this specific recorded `ready` + registered-but-unlocked condition:

```sh
agentharbor --project /path/to/project workspace preview-recover-lock --path /path/to/workspace --owner agent-1 --reason 'Interrupted release inspected' --dependency 'Fresh acceptance review' --release-when 'Validated work retained by approved branch' --review-on YYYY-MM-DD
agentharbor --project /path/to/project workspace recover-lock --path /path/to/workspace --owner agent-1 --reason 'Interrupted release inspected' --dependency 'Fresh acceptance review' --release-when 'Validated work retained by approved branch' --review-on YYYY-MM-DD --review TOKEN
```

Replace the date with today or a future date, and TOKEN with the preview's review
value. Both calls use the same complete retention fields. Preview changes nothing.
It checks the recorded owner and ready contract, canonical path, same Git
repository, exact registered worktree, absence of **any** existing lock and HEAD
matching the recorded ready commit. The token binds the selected project, stored
record/contract/reservations, HEAD, Git-status snapshot and new retention fields.
A changed status or record requires another preview. It does not hash or certify
uncommitted file contents; recovery does not edit them.

Apply rechecks under a SQLite write transaction, restores the normal AgentHarbor
Git lock and records `retain` with the reviewed owner/dependency/release date.
Active edit scopes remain reserved. Dirty, untracked and ignored files are
preserved; a protective lock is not a claim that this work is clean or accepted.
Resume explicitly and perform appropriate review/validation before fresh readiness
and release. The operation never marks work released, closes claims or deletes
files. It also never fetches, merges, resets HEAD or changes another owner's lock.

A committed `released` record, changed HEAD, foreign/existing lock, missing folder,
foreign repository or unknown/failed creation is outside this recovery contract
and is refused. Those situations require manual owner review of their actual
source/evidence, not an automatic guess that the path is disposable.

If recovery itself restores the Git lock but its database commit is interrupted,
the older ready record may remain with the exact AgentHarbor lock. A blind retry
is refused because a lock exists. Inspect `workspace status` and Git metadata,
then use the ordinary owner-guarded `workspace retain` with a fresh complete
retention contract to finish recording preservation. Do not bypass the gate with
raw Git unlocks or direct SQLite edits.

Other workspace and Guard recovery work remains open: incomplete core init,
failed workspace creation and broader Guard runner recovery. Journaled installer
uninstall has its own [reviewed recovery contract](installation.md#recover-an-interrupted-uninstall);
legacy unjournaled partial installations remain refused.
The workspace command does not repair these states. The installed updater has
a separate staged-update contract; journaled template initialization is below. Older
clients still lack this recovery action; keep a reviewed current client available.

## Journaled initialization and onboarding recovery

Current `init`/`onboard apply` clients retain a private immutable
`.agentharbor/init-journal.json` after the schema-v1 database and configuration
are created, before copying any template. Successful initialization writes a
separate `init-complete.json` receipt. Never remove a receipt to bypass a gate.

If interruption leaves the journal without a completion receipt:

```sh
agentharbor --project /path/to/project onboard preview-recover --owner agent-1 --reason 'Inspect interrupted initialization'
agentharbor --project /path/to/project onboard recover --owner agent-1 --reason 'Inspect interrupted initialization' --review TOKEN
```

Preview is read-only. Review every `create`, `keep` and `preserve` entry; apply
uses exactly the same owner/reason and token. Both operations lock the project
directory against cooperating initializers. The token binds canonical project,
journal, exact source-template bytes, all relevant current files, database and
configuration hashes and the requested owner/reason. Changed input refuses the
review. Owner labels are cooperative attribution, not authentication.

Apply exclusively creates only missing journaled templates, then records
completion. It never rewrites existing files, database, configuration or Git
excludes. Existing task and workspace data survives unchanged. An original
onboarding collision remains authoritative even when the owner edits it after
interruption; the template is copied only to its recorded private candidate.
Modified initializer-created files or modified candidates are preserved and
refused. Missing owner files, symlinks, hardlinks, corrupt/unknown schemas,
SQLite journal sidecars, nonprivate state and changed template sources stop
recovery. No deletion, reset, state adoption or overwrite is offered.

The database size budget is 256 MiB, file/journal budget 2 MiB, template count
100 and SQLite inspection deadline two seconds. The database is opened
immutable/read-only; this is a point-in-time inspection, not concurrent snapshot
or backup proof. Current source must match the journal; keep the original
reviewed client when upgrading an unfinished initialization.

A second interruption can be previewed again: complete matching files stay,
missing ones are filled. A partially written or changed file is protected for
manual review rather than overwritten. Older unjournaled initialization,
incomplete core database/config creation and receipt corruption are outside
this contract. Existing unknown files and all recovery points remain untouched.
