# Local session discovery and task handoff

Use AgentHarbor's local reader for metadata from Claude Code, Codex, OpenCode
and Gemini CLI. It needs only Python 3.11+ on Linux and uses the AgentHarbor runtime
package. It doesn't invoke the upstream Confab CLI. There are no added hooks,
MCP tools, network requests, startup jobs, indexes or transcript copies.

```sh
agentharbor --project /absolute/project confab local --provider codex --days 7 --limit 5
agentharbor --project /absolute/project confab local --provider claude-code
agentharbor --project /absolute/project confab local --provider opencode
agentharbor --project /absolute/project confab local --provider gemini
```

A result contains only the provider session ID and last activity timestamp in
UTC. The command matches an exact canonical directory against the recorded
working directory or the Gemini project hash. Select the exact
worktree or launch directory used by the session. A parent project's lookup
doesn't include descendants. IDs have no AgentHarbor task association. A
matching session alone doesn't establish that its work is current or relevant.

The JSONL readers use the default provider storage locations, or `CLAUDE_CONFIG_DIR`,
`CODEX_HOME` and `GEMINI_CLI_HOME` when set to absolute directories. It reads
current JSONL metadata. Older formats and sessions with unreadable or oversized
headers can be absent. Codex search probes recent creation-day directories
and filters by modification time. Old Codex sessions resumed recently may be
absent, as may Claude sessions whose provider directory names are hashed.

Each JSONL lookup checks at most 512 directory entries and 96 candidate files,
with a 16 KiB prefix per file and a 64 KiB Gemini project registry limit.
Codex uses a buffered read of only the first record. The
cooperative scan deadline is two seconds on local storage. It is checked
between operations and can't interrupt a stalled filesystem read. The result
contains at most 20 sessions (10 by default). `scan_limited` indicates a scan
budget was reached, while `more_matches` indicates extra verified results
within the scan. No match is an incomplete signal when storage is unavailable
or when a limit is reached. Session reads reject symlinks, multiply linked
files, files owned by another user, group/world-writable files and special files.

OpenCode lookup reads only IDs and activity timestamps from the existing local
SQLite database, using `session_v2` when present and `session` for older releases.
It uses `$XDG_DATA_HOME/opencode/opencode.db` (falling back to
`~/.local/share/opencode/opencode.db`) or the OpenCode `OPENCODE_DB` override.
The database must be user-owned and at most 256 MiB. The query has a
200,000-Step SQLite VM budget, a 1 MiB page cache target and the same
two-second cooperative deadline. It returns an explicit `storage_status`
if discovery is incomplete. A nonempty WAL or rollback journal, or a changing
database, yields no sessions. Retry against OpenCode's checkpointed database
after it has flushed its writes. The reader uses SQLite immutable mode without
creating or updating sidecars. It excludes text, titles and message data.

The integration only runs when invoked. Set
`AGENTHARBOR_DISABLE_SESSION_DISCOVERY=1` in the caller's environment for an
explicit off switch. AgentHarbor coordination, handoff and usage commands are
independent of session lookup. The host account should still restrict direct
access to provider storage to its intended users.

## Reuse an investigation

1. Use `tasks search 'error phrase'` for titles, or
   `tasks search 'error phrase' --reviews --days 30` for existing review
   summaries and checks. Both searches match a literal phrase across up to
   200 recent records and return at most ten distinct tasks. `--days` filters
   by task creation or review time. Review search returns matching task metadata
   and timestamps without review text. Use `tasks show TASK_ID` for the
   selected task's review evidence, intent and checks.
2. While handing off active work, use the existing
   `handoff write --owner NAME --task TASK_ID --summary 'finding and evidence' --next 'next check'`.
   Include relevant project-relative `file:line` locations and test results.
   Supply `--path` with the relevant worktree so the handoff records its Git head.
3. Retrieve only the chosen task with `handoff latest --task TASK_ID`. This
   returns a bounded summary, next step, blockers, timestamp and recorded Git
   head. Use `--days 7 --head "$(git rev-parse HEAD)"` to require a recent
   note recorded at the receiving worktree's commit. Recheck cited files for
   uncommitted changes even when the commit matches. Treat the note as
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

`confab list` inventories sessions for a Unix account. It can contact GitHub
for updates even though the listing itself is local. On an existing Confab CLI
installation, `confab autoupdate disable` and `confab autoupdate status` control
the automatic check through the upstream config. Inspect the config status first.
Avoid configuring Confab hooks or logging in if offline discovery is the goal.
`confab disable` stops upstream sync daemons, which can attempt a final upload
on shutdown. See [the CLI](https://github.com/ConfabulousDev/confab) and
[its update code](https://github.com/ConfabulousDev/confab/blob/main/cmd/update.go).

Confab Web adds cross-host history, centralized transcript search and viewing,
OAuth, team sharing, analytics and optional model-backed recaps. Its documented
self-host stack includes PostgreSQL, MinIO and an application worker.
AgentHarbor's existing task history, usage reports, handoffs and optional local
task panel cover the local workflow. See
[Confab Web](https://github.com/ConfabulousDev/confab-web) and
[its self-hosting guide](https://github.com/ConfabulousDev/confab-web/blob/main/SELF-HOSTING.md).
