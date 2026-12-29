# Harness integration: MCP server, Claude Code plugin and hooks

One harness-neutral core (CLI, SQLite state, templates) with thin adapters.
Every adapter runs the same CLI transactions, so rules live in one tested place.

## MCP server

[Windows pilot](windows-pilot.md) exposes the task subset over stdio only.
Pass `evidence_level` and `evidence_environment` together to `ah_task_review`.
Use the CLI for structured plans, proof and decisions. No plugin or client
configuration is installed automatically. Examples below target Linux.
Validate the executable path and tool list in the actual client before use.

`agentharbor --project PROJECT mcp serve` is a local stdio MCP server (JSON-RPC,
protocol 2025-06-18 with 2025-03-26/2024-11-05 fallback). No network listener.
If PROJECT is a workspace rather than the coordinator project, the project is
found through Git's common directory.

Tools: `ah_task_brief`, `ah_doctor`, `ah_tasks_list`, `ah_task_show`, `ah_task_add`,
`ah_task_claim`, `ah_task_review`, `ah_task_done`, `ah_task_history`,
`ah_spec_create`, `ah_incident_open`, `ah_incident_close`, `ah_workspace_list`,
`ah_workspace_create`, `ah_workspace_status`, `ah_workspace_preflight`,
`ah_workspace_retain`, `ah_workspace_ready`, `ah_handoff_write`,
`ah_handoff_latest`, `ah_docs_check`, `ah_resources`.

Arguments are type- and size-checked before a fixed argument vector is run
without a shell. Reviewed release, lock recovery, inventory apply and Resource
Guard jobs are deliberately not exposed: they stay explicit human CLI steps.

Configuration for other harnesses (adjust the launcher path):

```toml
# Codex: ~/.codex/config.toml
[mcp_servers.agentharbor]
command = "/home/USER/.local/share/agentharbor/bin/agentharbor"
args = ["mcp", "serve"]
```

```jsonc
// Gemini CLI settings.json, OpenCode and other MCP clients use the same shape
{"mcpServers": {"agentharbor": {"command": "/home/USER/.local/share/agentharbor/bin/agentharbor",
                                "args": ["mcp", "serve"]}}}
```

Start the client from the project or one of its workspaces, or pass
`--project PROJECT` before `mcp`.

## Claude Code plugin

`plugins/claude-code` bundles the MCP server, hooks, the project skills, the
optional AstraBooster acceptance skill and the commands `/ah-task`, `/ah-doctor`,
`/ah-handoff`, `/ah-spec`, `/ah-review` and `/ah-incident`. The repository root
is a plugin marketplace.

```text
/plugin marketplace add OWNER/AgentHarbor
/plugin install agentharbor@agentharbor
```

Or for a local checkout: `claude --plugin-dir /path/to/AgentHarbor/plugins/claude-code`.

The plugin does not bundle a second runtime. Its shim runs `AGENTHARBOR_BIN`,
`~/.local/share/agentharbor/bin/agentharbor` or `agentharbor` on `PATH`. Without
a runtime, hooks stay silent (never blocking) and the MCP server fails visibly.
The original prepared package reported about 660 always-on tokens through
`claude plugin details`; this historical estimate does not measure the current
merged package or prove token savings. Skills and commands load on demand.

For a multi-step change whose result must be observed outside the process,
invoke `$astra-booster`. It defines the action, evidence, boundary and evidence
level before work, then requires a falsifiable check and an evidence-based handoff.
It grants no additional tools, permissions or approval.

## Hooks

`agentharbor hook` reads one hook event as JSON on stdin and prints a decision.
It is deterministic, local and stores no transcript contents.

| Event | Behavior |
| --- | --- |
| `SessionStart` | Adds at most 3000 characters: project, claimed tasks, open count and cycle reminder. Handoff retrieval is explicit. |
| `PreToolUse` Bash | Denies hard reset, `git clean -f`, force push, forced branch deletion, recursive deletion of `/`, `~`, `.`, `..` or `*`, recursive `777`, raw device writes and direct SQLite access to `.agentharbor/`. Asks for destructive SQL, host power changes, discarding all local changes and printing likely credential files. Every `&&`, `;`, pipe and substitution segment is checked. |
| `PreToolUse` edits | Denies edits to `.agentharbor/`, to workspaces that are ready, released or need review, and outside reserved preflight scopes when the workspace has any. Asks before editing likely credential files. |
| `PreCompact`, `SessionEnd` | Writes an automatic private handoff packet: Git head/branch, up to 50 changed paths and claimed tasks. One file per session. |

Project policy: `.agentharbor/policy.json` adds up to 50 rules,
`{"protected": [{"pattern": "REGEX", "decision": "ask|deny", "reason": "..."}]}`,
for project-specific protected actions such as production deploys, DNS or public
posts. Patterns longer than 300 characters and other decisions are ignored. An
unreadable or invalid policy turns every command into `ask` while built-in
denials still apply.

Limits: pattern rules are a safety net for cooperative agents, not a sandbox;
obfuscated commands (variables, `eval`, scripts) can bypass them. A broken hook
fails open with a stderr note, because the CLI remains the authority. This package wires hooks for Claude Code. Codex and Gemini CLI also support
hooks, and can use the AgentHarbor CLI, MCP, instructions and Git hooks
independently.

The stdio transport bounds each input line at 1 MiB of UTF-8 and tool output
at 60000 bytes, with a 60-second tool deadline. Oversized messages are drained
without an unbounded read. Initialization and its completion notification precede
tool execution. See the official [stdio contract](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports)
and [lifecycle](https://modelcontextprotocol.io/specification/2025-06-18/basic/lifecycle).
Malformed parameters leave the server usable. A timed-out or output-limited
mutation reports an unconfirmed outcome: inspect task/workspace state before
retrying, because the transaction may already have committed.

Current integration tests exercise the installed runtime, shim, MCP handshake,
task cycle and hook rules without contacting a model provider. The older
headless Claude report remains source-bound historical evidence. Current
real-client acceptance and measured context costs require separate confirmation;
no marketplace publication or account/profile changes occur automatically.
