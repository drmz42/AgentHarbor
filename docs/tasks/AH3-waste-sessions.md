# AH3: token spend per session (waste sessions)

Goal: a privacy-safe report of the most expensive agent sessions, plus a local panel page.

## Requirements
1. New CLI command `agentharbor waste sessions [--days 7] [--top 10] [--json]` (new module
   `waste_sessions.py`, wired through agentharbor.py like other report commands).
2. Input: Claude Code JSONL transcripts (`type=assistant`, `message.usage`: input_tokens,
   output_tokens, cache_creation_input_tokens, cache_read_input_tokens, `message.model`,
   `sessionId`, `timestamp`, `isSidechain`) under a given `--claude-dir` (default
   `~/.claude/projects`) and Codex rollouts via the existing `insights.codex_session` style reader.
3. Per session output only: opaque short id (first 8 chars of sessionId), tool (claude|codex), model,
   call count, peak context (max of input+cache_read+cache_creation per call), compaction count,
   total uncached+output tokens, first/last timestamp. Sorted by cost proxy, top N.
   Compaction = record with `isCompactSummary` true or `subtype=compact_boundary`, else a call whose
   context fell by more than 50% from the previous call.
4. NEVER emit message text, tool inputs, file paths, cwd, branch names or project names.
   A test must grep the whole output for planted secret-looking text/paths and prove absence.
5. Bounds: skip symlinks, cap file size and file count (reuse insights.py constants), tolerate bad JSON lines.
6. Panel: new "Token spend" page in web_panel.py/web_ui.html, reading `/api/waste/sessions`
   (GET only, 127.0.0.1 only as the existing panel; no new ports, no write route).
7. Tests with synthetic fixtures in tests/ (test_waste_sessions.py); docs/cli.md and docs/web-panel.md
   sections; CHANGELOG entry. Run `python3 -B -m unittest discover -s tests -q`.

## Out of scope (lead does later, not in the box)
Wiring into weekly pl-codeburn, pl-codeburn.pin SHA bump, release/push, installing.
