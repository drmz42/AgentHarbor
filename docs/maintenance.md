# Registered artifact discovery

`cleanup preview` lists registered policies. `cleanup discover [--limit 20]`
inspects only registered project-relative paths; it never scans arbitrary VPS
folders or executes recipes. Default output covers 20 records, maximum 100, and
reports whether more registered artifacts exist.

Discovery reports logical regular-file bytes, entry counts, oldest observed file
mtime, symlink/mount boundaries and possible secret/database/recovery markers.
A shared 2000-entry budget and measurement deadline bound traversal. Files are not
opened for content and symlinks or foreign devices are never recursively followed.
Partial traversal or inaccessible paths remain explicit; byte totals are partial
observations, not filesystem-allocated disk usage or permission to delete.

The Git check uses literal paths, fixed local Git and no inherited credentials or
remote contact. Tracked and unknown Git state are preserved. Recorded workspaces
remain protected even after unlock-only release. Visible `/proc` cwd/fd metadata
adds bounded positive process-use observations; inaccessible processes, entry/fd
budgets and interrupted observations make coverage incomplete. It never reads
process environments, commands, logs or memory mappings. No matching PID is not
proof of inactivity, and a match list is bounded at 20 PIDs per artifact.

Every record has `deletion_eligible: false`: policy, recipe, size, age and absent
observed process use cannot certify reproducibility, uniqueness or operational
safety. Unregistered data is outside this report. No file, job, lock, service or
permission is changed. Verified reproduction, independent process/lock/path
revalidation and explicit owner-approved deletion remain separate future work.
