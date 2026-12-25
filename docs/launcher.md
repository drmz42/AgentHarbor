# Set up and launch AgentHarbor

Install AgentHarbor and your choice of Codex, Claude Code, Gemini CLI or
OpenCode. Use the installed AgentHarbor executable in the examples.

```sh
agentharbor setup
agentharbor start
```

The wizard saves a private profile for your Unix account. Register an existing
project directory and choose its client and task source. If your server has
the `hl` tools, the wizard offers to import the projects you can access. You
can also import later with `agentharbor projects import-hl --agent codex`.
Import adds missing keys. Use Settings in the menu to edit a registered project.

On a standalone machine, use AgentHarbor's local tasks. Select **Tasks** to preview first-time onboarding, confirm initialization
and choose **Add task**. Cancel at the preview to leave the project untouched.
See [getting started](getting-started.md) for the command-line flow.
For a project with existing instructions, use [reviewed onboarding](onboarding.md).
On a shared server, choose `hl` for projects whose tasks live in the shared TODO.

Typing `agentharbor` in a terminal also opens the menu. Pick the project and an
action. The menu can launch the client in the selected directory or show
the task queue, workspaces, latest handoff, disk usage and project health.
For scripts, use `agentharbor start --project-key my-project`.
Use `agentharbor projects list` to see registered keys.

## Scratch retention

Cleanup starts in **off** mode. The wizard also offers **manual** and
**scheduled**. Choose how many idle days a file must reach before it expires.
For scheduled mode, also choose the interval between passes. The first
launch after a pass is due runs it. For a machine that needs cleanup even when
nobody starts an agent, arrange for your existing scheduler to call
`agentharbor maintenance tick`. It uses the same interval and policy.

```sh
agentharbor maintenance scratch --task TASK-123
agentharbor maintenance preview
agentharbor maintenance run
```

Write reproducible temporary output to the path returned by `scratch`.
Maintenance only expires private files allocated in its own per-user scratch
directory. Hold an exclusive file lock during a long operation if it may
be idle past the retention window. Store unique output in the project or
its retained evidence storage. For existing shared server expiry roots, use
[host-managed scratch](platform-integrations.md). For cleanup of registered
project artifacts, use [reviewed cleanup](cleanup.md).

## Profile and host settings

The profile lives in `${XDG_CONFIG_HOME:-$HOME/.config}/agentharbor/launcher.json`.
Scratch files and the last maintenance timestamp live under
`${XDG_STATE_HOME:-$HOME/.local/state}/agentharbor`. Worktrees, project task
databases and task evidence use the chosen project's own paths and policies.
