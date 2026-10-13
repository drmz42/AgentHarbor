# Guarded cleanup

Discovery (`cleanup discover`, `cleanup preview`) stays read-only. Removal is an
explicit owner workflow for one registered `reproducible` artifact at a time.

1. `cleanup preview-delete --path RELATIVE --owner OWNER` runs a fresh inspection
   and lists every reason the artifact is not eligible. Only when there are none
   does it return a review token bound to the exact content fingerprint
   (relative path, type, size, mtime and inode of up to 20 000 entries).
2. `cleanup delete --path RELATIVE --owner OWNER --review TOKEN` repeats all
   checks, refuses any change since the preview and atomically renames the
   artifact into private `.agentharbor/trash/` on the same filesystem.
3. `cleanup trash` lists entries; `cleanup restore --id N --owner OWNER` moves
   one back if its original path is free.
4. After 24 hours, `cleanup preview-purge --id N --owner OWNER` and
   `cleanup purge --id N --owner OWNER --review TOKEN` delete the trashed copy.
   Symlinks are removed, never followed.

Refusal reasons: not `reproducible`; caller is not the registered owner;
missing or symlinked path; project root, `.git` or `.agentharbor`; Git-tracked or
containing tracked files; overlap with a recorded workspace; different
filesystem or mount boundary; incomplete bounded inspection; special files;
sensitive names (`.env*`, `.ssh`, `.git`, keys, certificates, SQLite/database,
dump or backup files); a visible process with its working directory or an open
file inside; or other users' processes
that cannot be inspected while the path is reachable by them (make a parent
directory private or run as their owner/root).

Own processes whose descriptors are hidden (non-dumpable ones such as
`ssh-agent` or CI runner services) produce a warning instead of a refusal: the
move is restorable, and purge refuses while a visible process uses the trashed
copy.

Age, size, a recipe or a released workspace never make an artifact eligible on
their own. Disposable preservation fixtures cover each refusal, content change
after preview, restore, purge hold and symlink targets staying untouched.
