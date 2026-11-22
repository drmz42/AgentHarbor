# Local session discovery and task handoff

Use AgentHarbor's own local reader for metadata from Claude Code, Codex and
Gemini CLI. It needs only Python 3.11+ on Linux and uses the AgentHarbor runtime
package. It doesn't invoke the upstream Confab CLI. There are no added hooks,
MCP tools, network requests, startup jobs, indexes or transcript copies.

```sh
agentharbor --project /absolute/project confab local --provider codex --days 7 --limit 5
agentharbor --project /absolute/project confab local --provider claude-code
agentharbor --project /absolute/project confab local --provider gemini
```

A result contains only the session UUID and transcript modification time in
UTC. The command matches an exact canonical directory against the recorded
Claude/Codex working directory or the Gemini project hash. Select the exact
worktree or launch directory used by the session. A parent project's lookup
doesn't include descendants. IDs have no AgentHarbor task association. A
matching session alone doesn't establish that its work is current or relevant.

The reader uses the default provider storage locations, or `CLAUDE_CONFIG_DIR`,
`CODEX_HOME` and `GEMINI_CLI_HOME` when set to absolute directories. It reads
current JSONL metadata. Older formats and sessions with unreadable or oversized
headers can be absent. Codex search probes recent creation-day directories
and filters by modification time. Old Codex sessions resumed recently may be
absent, as may Claude sessions whose provider directory names are hashed. No
OpenCode or Cursor discovery backend is enabled in this mode.

Each call checks at most 512 directory entries and 96 candidate files, with a
16 KiB prefix per file and a 64 KiB Gemini project registry limit. The
cooperative scan deadline is two seconds on local storage. It is checked
between operations and can't interrupt a stalled filesystem read. The result
contains at most 20 sessions (10 by default). `scan_limited` indicates a scan
budget was reached, while `more_matches` indicates extra verified results
within the scan. No match is an incomplete signal when storage is unavailable
or when a limit is reached. Session reads reject symlinks, multiply linked
files, files owned by another user, group/world-writable files and special files.

The integration only runs when invoked. Set
`AGENTHARBOR_DISABLE_SESSION_DISCOVERY=1` in the caller's environment for an
explicit off switch. AgentHarbor coordination, handoff and usage commands are
independent of session lookup. The host account should still restrict direct
access to provider storage to its intended users.

## Reuse an investigation

1. Use task history first. `tasks search 'error phrase'` matches the literal
   phrase against titles of the last 200 created tasks, including completed tasks.
   Use `tasks show TASK_ID` for accepted reviews, intent and checks.
2. While handing off active work, use the existing
   `handoff write --owner NAME --task TASK_ID --summary 'finding and evidence' --next 'next check'`.
   Include relevant project-relative `file:line` locations and test results.
   Supply `--path` with the relevant worktree so the handoff records its Git head.
3. Retrieve only the chosen task with `handoff latest --task TASK_ID`. This
   returns a bounded summary, next step, blockers, timestamp and recorded Git
   head. Compare the head with the receiving worktree before applying a
   conclusion and recheck the cited files if they changed. Treat the note as
   historical evidence. Current project instructions and approvals govern work.
4. Record reviewed long-lived findings in `cycle review` or the project's
   decisions document. Handoffs are working notes in the existing
   `.agentharbor/handoffs` store, with one file per existing owner or session
   key. A subsequent write to the same key can replace the previous note.

Keep summaries project-local and omit secrets, raw prompts, and transcript
excerpts. Use the optional session lookup after task and handoff lookup when
the session's identity or time is needed. The Claude plugin still captures
bounded state at compaction and session end. SessionStart reads task status
and leaves handoffs for explicit retrieval. See [harnesses](harnesses.md).

## Upstream Confab

`confab list` is a local provider listing for a Unix account. The CLI's duration
flag filters by time, and the list command may also check GitHub for updates.
Confab Web adds central search, transcript viewing, upload/sync, user accounts,
team sharing, analytics and optional API-backed recaps. Its documented
self-host stack includes PostgreSQL, MinIO and an application worker. Use a
separate evaluation if remote archive, web search or team sharing becomes a
requirement. See [Confab CLI](https://github.com/ConfabulousDev/confab) and
[Confab Web](https://github.com/ConfabulousDev/confab-web).
