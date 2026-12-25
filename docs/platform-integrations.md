# Shared server integrations

Use `platform queue` when your server already provides `hl todo`. Pick the
shared project key explicitly. The queue shows tasks eligible for a worker box.
The shared task menu and `platform todo` send claims, releases, progress and
completion to the existing `hl todo` transaction. `platform review` submits
an acceptance packet to `hl review`. Keep local AgentHarbor tasks for work whose lifecycle your project
manages locally.

```sh
agentharbor platform queue --project-key my-project --limit 20
agentharbor platform disk
agentharbor platform cleanup-status
```

The disk report includes the host's stored usage and budget measurements.
Cleanup status reports when the existing cleanup job last ran. The commands
use a system-installed, root-owned `hl` with the caller's existing access.
Host reports and task titles can contain private information.

## Disposable task storage

Ask the host operator which directory is enrolled in automatic expiration and
how its retention window is measured. Allocate a private file for a task
directly under that existing root.

```sh
agentharbor platform scratch --root /absolute/managed-scratch/expire --task TASK-123
```

The JSON response contains the new path. Allocate one file per disposable
output. Use `--directory` only under an operator-managed root with directory
retention.
Move accepted evidence and unique outputs to the project's retained storage.
The host's cleanup job controls expiration. For a managed worktree, use its
existing worktree and artifact retention rules.

On a standalone host, AgentHarbor's
[guarded cleanup](cleanup.md) can review registered reproducible artifacts.
Use [workspace retention](workspaces.md) for source and unfinished work.

## Review and session context

Invoke AstraBooster in a supported client for multi-step acceptance, then
record the evidence level and environment on the [AgentHarbor task](work-cycle.md).
Use [local session discovery and handoffs](confab-light.md) to recover project
context. The [token report](token-waste.md) uses local usage observations.
