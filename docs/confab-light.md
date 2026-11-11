# Confab light integration (optional)

AgentHarbor can inspect recent **local** Confab CLI session listings on demand.
This is a narrowly scoped observation adapter, not an installation or a replacement
for AgentHarbor's task, handoff, context-cost or resource controls.

## Zero-background first phase

With the Confab CLI already installed on the same Linux account:

```sh
agentharbor --project /absolute/project confab local --provider codex --days 7
agentharbor --project /absolute/project confab local --provider claude-code --days 7
```

Providers: `claude-code`, `codex`, `opencode`, `cursor`.
If the optional `confab` executable is missing, the command returns an
`available: false` result and has no effect. Gemini CLI remains covered by
AgentHarbor's existing `usage import-gemini` and handoff functionality.

Titles are **omitted by default** to avoid copying user prompts into agent
context. An operator who explicitly needs them can pass `--include-titles`.
This mode returns at most 30 entries and waits no more than 15 seconds for the
local Confab CLI. Failed command stderr is never replayed to the agent.

### Resource and privacy boundaries

- This adapter starts no persistent processes and has no new Python packages.
- It never calls Confab `setup`, `hooks`, `sync`, `save` or `retro`; no
  transcript is uploaded by AgentHarbor.
- **Confab itself may check GitHub for updates** while listing sessions. It may
  also maintain its own CLI configuration or logs. For strict offline use,
  review that upstream behavior first.
- The upstream `confab list` command lists sessions for the **Unix user**,
  not necessarily for the selected AgentHarbor project. Do not opt in to
  titles in a shared account unless session visibility is acceptable.
- The CLI may scan local session files while running. Usage is transient and
  depends on session count. No performance or token saving is claimed.
- Not exposed as an AgentHarbor MCP tool or Claude hook. The operator invokes
  it explicitly; no cross-project transcript details are injected by default.
- This does **not** provide offline transcript searching, full retro summaries,
  per-project filtering or shared semantic memory. Those require further work.

## Before considering the full Confab stack

1. Measure baseline AgentHarbor `usage report` and `context measure` per
   representative task and record task success and elapsed time.
2. Evaluate whether local session discovery and existing handoffs prevent
   repeated investigations. Do not infer token savings from file sizes.
3. If full-text search or retrospectives remain necessary, review Confab's
   Docker, PostgreSQL, MinIO and worker memory/disk use in a disposable environment.
4. Approve installation and production storage only after checking privacy,
   resource headroom, backups and rollback requirements.

Confab's hosted `retro` requires its backend. This bridge deliberately does
not enable it.
