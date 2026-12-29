# Reviewed project template and configuration upgrades

The executable installer does not update existing project documents. Use the
current installed client to inspect project changes separately:

```sh
agentharbor --project /path/to/project upgrade preview --owner agent-1 --reason 'Review template/default changes'
agentharbor --project /path/to/project upgrade apply --owner agent-1 --reason 'Review template/default changes' --review TOKEN
```

Inspect the exact plan before applying. `keep` leaves a matching file intact;
`create` adds a missing template; `update-owned` replaces only a template whose
current hash still matches the recorded managed baseline. `candidate-only`
leaves edited or unknown owner documents untouched and stores the new template
privately for manual merging. Legacy projects without a baseline get candidates
rather than assumed ownership. A pending initialization must finish first.

Configuration schema-v1 upgrades only fill missing defaults. Existing values,
unknown/custom keys and the recorded version remain unchanged. Incompatible
known-group types or unknown schemas refuse the operation. Preview reveals
hashes/actions, never configuration values. No database schema migration or
active-state restore is performed; the database is not written or replaced.

A review token binds source bytes, affected current files, configuration,
baseline, database bytes and owner/reason. The recovery review also binds the
database observed at recovery preview. A task edit requires a fresh review. It is cooperative review metadata, not authenticated
permission. Apply locks the project directory against other cooperating
initializers/upgraders. Other editors must follow the project's scope rules;
the lock is not a sandbox against uncooperative edits. Targets are rechecked
before replacement and each replacement is atomic, but a multi-file upgrade
is not one atomic filesystem transaction.

Before switching any project file, apply stores the plan, every original and
new template, and old/new configuration under the private retained
`.agentharbor/upgrades/upgrade-HASH/` bundle. Original/configuration copies are
read back and checksummed before writes. Files are never deleted; originals
are retained, and template permissions are preserved. Matching/no-op projects
create no history; repeated candidate-only preparation reuses its completed
bundle. History is not pruned automatically. Review retention separately.

## Interrupted upgrade

Normal upgrades stop at any pending/unknown history. If a complete staged plan
exists but lacks its completion receipt, use the exact bundle ID from the
preview's `bundle_id` field or the private directory name. It is distinct from
the review token. Existing bundles keep their original IDs.

```sh
agentharbor --project /path/to/project upgrade preview-recover upgrade-HASH --owner agent-1 --reason 'Inspected interrupted upgrade'
agentharbor --project /path/to/project upgrade recover upgrade-HASH --owner agent-1 --reason 'Inspected interrupted upgrade' --review RECOVERY_TOKEN
```

The recorded cooperative owner must match. Preview verifies the retained plan,
originals/configuration copies and new template bytes. Current targets must
match their before or after hashes; changed owner files refuse recovery.
Fresh review binds that observed state. Apply completes forward from staged
bytes without requiring an older executable source checkout. Already applied
matching files stay untouched. An interruption after the baseline switch can
complete just its receipt. Database/config/template edits invalidate the
relevant checks; unexpected state is preserved for manual owner review.

A failure before complete staging leaves unknown partial history protected;
it is not automatically adopted. There is no rollback/delete command, no
production activation and no automatic schema migration. Limits: 100 templates,
100 history bundles, 2 MiB per file and 256 MiB state inspection. Core SQLite
integrity is inspected read-only with a two-second SQL budget; journal states
are refused. This is not concurrent snapshot or external-backup proof.
