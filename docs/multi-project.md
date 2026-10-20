# Multi-project operation — private next-version design

This is next-version work. It is not a capability claim for public 0.1.1 and
does not authorize host activation. The first increment requires explicit
`--project` on task mutations; current working directory alone cannot select a
task board. Read-only commands retain their existing behavior. MCP already
passes the selected coordinator explicitly through the CLI.

## Project contract

Each independent product owns a repository, canonical task authority, source and
workspace roots, instructions, artifact retention and release permissions. A
task branch belongs inside its project's repository; it is not a substitute for
separating different products. Register an existing project without relocating
its files, copying secrets, importing its tasks or restarting services.

A versioned project passport will bind:

- Stable project ID and display name.
- Canonical root, repository identity and approved source refs.
- Task adapter and canonical coordinator/board; prefixes are display metadata.
- Workspace and artifact roots with explicit owner and retention.
- Environment IDs, permitted operations and independent runtime allocation.
- Site identity, domain, internal endpoint, service, data/secret references,
  release root, health checks and rollback policy.

Secrets are references, never stored values. Registry mutations need preview,
content-bound review and atomic update; duplicate IDs and ambiguous roots,
symlinks, repository/board mismatch or allocation collisions fail before writes.
Unknown/malformed registries must not silently fall back to the terminal's cwd.

## Agent entry and task routing

Resolve `project -> environment -> task -> workspace` before work. Show a compact
context receipt and validate it on task mutations and protected dispatch. A stale
or mismatched receipt refuses; no automatic task creation on another board.
Support existing project task adapters without making a global product-specific
prefix or one application's TODO the shared authority.

Current increment blocks implicit task mutations and proves two independent
local boards. It does not verify an explicitly supplied but incorrect project,
provide a central registry yet or enforce OS isolation. Those remain open work.

## Multi-site runtime

Use independent services/containers, loopback ports, database roles/volumes,
secret access, releases, health and rollback per project/environment. A shared
reverse proxy maps approved domains to those endpoints. Plan first; privileged
installation, account/access changes, DNS/TLS/firewall and public traffic cutover
keep separate operator approval. Cooperating agents cannot authenticate each
other with owner labels; Unix permissions and process isolation must provide
actual access restrictions.

Before adoption, prove on two synthetic projects/sites that edits, tasks and
releases stay independent, collisions refuse, rollback affects only its target,
and resource pressure has bounded effects. The host, disk and reverse proxy
remain shared failure domains. Existing production applications are not test
fixtures and migration is a separately scoped project-owned task.
