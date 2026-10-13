# Local project diagnostics

Run `ah --project /absolute/path/to/project doctor` before choosing a repair.
The JSON report contains short findings, `ok` and `read_only`, and a
`next_command` argument array when a safe investigation command is available.
A successful command exit means a report was produced; it does not mean every
finding passed. Inspect `ok` and each status (`ok`, `warning`, `unknown`).

The first implementation checks Python, free disk space, Linux available RAM
and configured swap, tracked Git changes, and schema-v1 project-state integrity.
The 512 MiB disk/RAM warning thresholds are diagnostic hints, not admission
policy. Host totals do not account for cgroup capacity; use Guard for jobs.
Git ignores untracked files and submodule contents and disables optional index
writes, external diff programs and textconv. No filenames or Git stderr appear
in findings. Each Git query has a three-second timeout.

State inspection opens SQLite immutable/read-only with a two-second SQL budget
and 256 MiB size limit. Symlink, incomplete, corrupt, unknown-schema and journal
sidecar states are preserved. A database with WAL/SHM/journal sidecars is not
opened because an immutable snapshot would omit live journal changes. This is
point-in-time observation, not concurrent transaction or backup proof. Task
contents, owner names and configuration values are never printed. Aggregate
claims remain protected regardless of age. No automatic recovery or unlock.

The command does not collect services, ports, TLS, agent processes, secrets or
remote facts. Those diagnostics remain planned. It does not create state,
change services, contact a network endpoint or execute a recommended repair.
Uninitialized projects receive the onboarding **preview** command. Partial or
unsafe state requires owner-reviewed recovery; never delete it to retry init.
