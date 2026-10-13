# Local VPS inventory — alpha.3

Inventory collects bounded metadata, not application secrets or file contents. It neither changes services nor installs software. Default output is compact; raw metadata requires `--full`. No remote hosts, SSH, Git remotes, registry logins or network discovery are used.

## Coverage

| Section | Observations | Boundary |
| --- | --- | --- |
| Host | Platform, kernel, architecture, logical CPUs, total RAM | Current namespace; CPU count is not effective cgroup capacity |
| System services | Installed unit-file state and loaded service state | Local system manager; no descriptions, unit contents or command lines exported |
| User services | Same fields for the invoking user's manager | Other users' managers are not accessed |
| System/user timers | Unit, activated unit, next/last timestamp | Current manager and permissions |
| Mounts | Mount ID, target, filesystem type | No sources, options or remote filesystem probes |
| Block devices | Name, type, size, mountpoints | No labels, UUIDs or block-data reads requested |
| Tools | Allowlisted paths and available version | Versions invoked only for matching trusted root-owned system binaries; wrappers stay unknown |
| Packages | Installed names and versions | dpkg/rpm metadata, not configuration |
| Projects | Paths with known project markers | Explicit roots, two directory levels; marker contents never opened |
| Containers, opt-in | ID, names, image, state | Local Unix socket; no inspect/exec, logs, environment or mounts exported |

This covers supported adapters, not every possible asset. No automatic root access. Inaccessible adapters report `unavailable`; static-only or budget-limited results report `partial`. Docker API version is negotiated locally. Extra sensitive fields in its summary response are discarded before storage/output.

Command adapters have ten-second deadlines and four-MiB output budgets. Docker uses five-second socket timeouts and bounded bodies. Sections have 2,000-entry budgets. Project discovery also bounds directory/entry operations and skips hidden directories, dependencies, build outputs and symlinks. Unsafe roots are partial; no blanket recursive scan of `/` is offered.

## Scan and review

For an initialized project:

```sh
python3 agentharbor.py --project /path/to/project inventory scan --project-root /srv/projects --save
```

This returns counts/statuses and a private snapshot path. Add `--containers` only when needed and the current account already has socket access. Without `--save`, scan writes no project files. `--full` emits the raw snapshot; review it before sharing.

Without `--project-root`, the selected project is the discovery root. `.agentharbor` itself is a managed-project marker. Add explicit roots for other projects/catalogues; discovery stops descending after recognizing a project.

Use the returned path:

```sh
python3 agentharbor.py --project /path/to/project inventory preview --snapshot /path/to/snapshot.json
python3 agentharbor.py --project /path/to/project inventory apply --snapshot /path/to/snapshot.json --review REVIEW_TOKEN
python3 agentharbor.py --project /path/to/project inventory status
```

Preview is read-only: total changes, up to 20 changed records, omitted count, preserved sections and an exact token. `--limit N` shows up to 100; `--full` shows everything. The token covers the whole update, including omitted rows. Review that scope before applying. It binds snapshot/baseline/proposed contents, not independent permission from the owner.

Apply locks the project registry, refuses changed baselines, preserves human `annotations` and unrelated record fields, then atomically replaces only the private registry. Failed/stale reviews leave old state intact. It never writes human service tables, changes live configuration or deletes discovered objects.

## Missing objects and freshness

An unseen object is marked `missing` only after a complete scan in the same known scope. Partial/unavailable scans, changed roots/PATH/boots/namespaces and unknown identity preserve unseen records. A new scope is recorded so subsequent complete scans can detect absence within it. Records/annotations survive missing marks; reappearance restores them.

Scopes use opaque digests of boot/namespace metadata, adapter identity and discovery settings. Raw machine IDs and inherited environment values are not stored. Timestamps describe observations, not permanent truth. Scan again before operational decisions. Missing flags never authorize removal, deployment or privilege changes.

## Storage and authority

`.agentharbor/inventory/` is private local state: directory 0700, snapshots/registry/lock 0600. `snapshot-<digest>.json` owns an observed snapshot; `registry.json` owns reviewed machine facts plus annotations. Source/docs own the collector contract. Discover with `inventory status` and returned paths. Retain while the project is active; no automatic pruning or backup claim. Artifacts over four MiB refuse writes without removing old records.

Keep state out of Git: the package `.gitignore` and Git-project init exclusion cover `.agentharbor/`. Real snapshots are not bundled. Purpose, owner, installer, health and authority still need verified project evidence. Periodic scheduling and a review web UI remain future work.

## Upgrade

Bare `inventory` now means `inventory scan` and returns a compact section summary. Use `inventory scan --full` for raw schema-v1 data. Advisory `resources` keeps its behavior. Existing alpha.1/alpha.2 task state needs no database migration for this module.
