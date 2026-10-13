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

Other recovery work remains open: partial init/onboarding, incomplete or orphaned
installer releases, interrupted uninstall, failed workspace creation and broader
Guard runner recovery. This command does not repair any of those states. Older
clients still lack this recovery action; keep a reviewed current client available.
