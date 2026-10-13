# Guarded cleanup

Discovery (`cleanup discover`, `cleanup preview`) stays read-only. Removal is an
explicit owner workflow for one registered `reproducible` artifact at a time.

1. `cleanup preview-delete --path RELATIVE --owner OWNER` runs a fresh inspection
   and lists every reason the artifact is not eligible. Only when there are none
   does it return a review token bound to the exact content fingerprint
   (relative path, type, actual file bytes/link targets, size, mtime and inode of up to 20 000 entries; 1 GiB/10-second content budget).
2. `cleanup delete --path RELATIVE --owner OWNER --review TOKEN` repeats all
   checks, refuses any change since the preview and atomically renames the
   artifact into private `.agentharbor/trash/` on the same filesystem.
3. `cleanup trash` lists entries; `cleanup restore --id N --owner OWNER` moves
   one back if its original path is free.
4. After 24 hours, provide a separately retained user-owned private copy with independent file data. `cleanup preview-purge --id N --owner OWNER --recovery-copy ABSOLUTE_PATH` verifies exact contents and rechecks mounts, sensitive names, process visibility, workspace overlap and retention. `cleanup purge --id N --owner OWNER --recovery-copy ABSOLUTE_PATH --review TOKEN` repeats the proof and deletes only the held duplicate. The retained copy stays. Explicit operator approval is still required; a review hash is not authenticated permission. Symlinks are removed, never followed.

Refusal reasons: not `reproducible`; caller is not the registered owner;
missing or symlinked path; project root, `.git` or `.agentharbor`; Git-tracked or
containing tracked files; overlap with a recorded workspace; different
filesystem or mount boundary; incomplete bounded inspection; special files;
sensitive names (`.env*`, `.ssh`, `.git`, keys, certificates, SQLite/database,
dump or backup files); a visible process with its working directory or an open
file inside; any own/other-user process whose use cannot be inspected. A private directory
does not prove another process lacks a descriptor opened earlier.

Own processes whose descriptors are hidden (for example non-dumpable services)
also block cleanup. Restore remains available; incomplete process visibility
is not evidence that moving or deleting a directory is safe.

Age, size, a recipe or a released workspace never make an artifact eligible on
their own. Disposable preservation fixtures cover each refusal, content change
after preview, restore, purge hold and symlink targets staying untouched.

Before irreversible purge the SQLite recovery path/hash is committed as
`purge-pending`. A filesystem interruption preserves a discoverable recovery
obligation for manual owner review; no automatic retry, restore or disposal is
inferred. `cleanup trash` and purge previews never create/migrate tables.
Checkpoints retain cleanup-log obligations but do not copy external artifact
contents; preserve recovery copies independently. Same-volume recovery copies
do not reclaim total volume space. No automatic recovery-copy deletion exists.
