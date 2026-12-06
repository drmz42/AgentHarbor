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

## Resolved report contract (source candidate, 2026-12-06)

This is read-only local transcript accounting, not measured currency cost,
provider billing, savings evidence or a release. CLI always emits a JSON array;
`--json` is accepted for compatibility. Defaults: seven days, ten rows,
`~/.claude/projects`, `~/.codex/sessions`. CLI overrides: `--days` integer
1–365, `--top` integer 1–2000, `--claude-dir`, `--codex-dir` (alias
`--sessions-dir`). HTTP accepts only days/top with the same bounds, no paths.
No project initialization is needed for CLI reporting.

Every row has exactly these nine keys: `id`, `tool`, `model`, `calls`,
`peak_context`, `compactions`, `total_uncached_output_tokens`,
`first_timestamp`, `last_timestamp`. Sessions group by full identity and tool;
conventional hexadecimal/UUID identities display their first eight characters,
others display eight SHA-256 hex characters. Display IDs can collide and are
pseudonyms, not anonymization guarantees. Public model-name shapes pass a strict
allowlist; all other names become `unknown`. The model is from the last counted
call in traversal order. Sorting is descending token proxy, then tool and ID.

Claude proxy = input + cache creation + output; peak context = maximum
input + cache creation + cache read. Sidechains are excluded; repeated message
IDs are counted once. Without message IDs, duplicate calls cannot be detected.
Codex cumulative input/output/cached-input snapshots are differenced before
window filtering; proxy = max(0, delta input - delta cached) + delta output.
Repeated snapshots add no call; any decreasing counter begins a new epoch.
Context uses last-call input, falling back to delta input. Reasoning tokens
already included in output are never added separately. A Codex “call” is a
changed usage snapshot, not necessarily a provider request.

The inclusive UTC interval is [now - days, now], using event timestamps rather
than file mtimes. Missing, invalid and naive timestamps are excluded without
changing accounting state. First/last are normalized extrema of counted calls.
Explicit compaction markers count within the window and suppress the next
inferred drop; otherwise a context drop strictly greater than 50% counts.
This heuristic is not proof of a harness compaction. Pre-window events establish
counter/context state. Records and files are processed in traversal order,
not globally timestamp-sorted; incomplete or reordered transcripts can distort
results. Codex session metadata resets the selected model.

Bounds are 2000 JSONL candidates across both roots (Claude first), 64 MiB per
file, with sorted traversal, symlink components skipped, regular files only and
bounded reads even for growing files. Oversized/unreadable files and malformed
JSON lines are skipped; missing roots yield no rows. Caps include rejected
candidates and can omit newer sessions. Directory traversal, aggregate memory
and runtime have no separate global budget; there is no truncation indicator.
Symlink checks are cooperative protection, not a hostile filesystem sandbox.

## Privacy and preservation evidence

Checkpoint `25c3101` adds generic protocol errors: the Python HTTP handler's
fallback error page previously reflected unsupported request methods. No
request text is now included in that fallback. CLI report failures and HTTP
query/read failures also use generic errors. Transcript content, tool inputs,
paths, cwd, branches and project names are excluded from report fields.

`python3 -B -m unittest discover -s tests -p test_waste_sessions.py -q`
passed 17 tests. Synthetic fixtures plant secret text, paths, cwd, branches,
projects and hostile model/session metadata. Integration assertions inspect
whole CLI stdout/stderr and HTTP bodies plus response headers, including
injected read errors and hostile unsupported methods; assert exact row keys;
and compare all synthetic project file bytes before/after. Preserved fixtures
include root owner files, AGENTS.md, config, existing SQLite state and template
files. CLI also preserves an uninitialized project's sentinel database bytes.
HTTP tests exercise authentication, Host/origin refusal, query bounds and
unsupported writes. All inputs are disposable synthetic data; no operator
transcripts, remote hosts, other sessions or real project data were accessed.

## Deferred acceptance and release work

Weekly pl-codeburn integration, pin SHA bump, exact public candidate CI,
installation/upgrade acceptance, push/publication and release remain with the
lead. No systemd/kernel acceptance, deployment, browser automation or measured
currency accounting was performed in this box. Existing source UI navigation
was inspected; browser rendering acceptance remains deferred. A source commit
and passing local tests alone do not establish a release.

Full required check: `python3 -B -m unittest discover -s tests -q` ran 377
tests in 62.545s and FAILED (50 failures, 9 errors) in this restricted box.
Guard errors include unavailable `/proc/sys/kernel/random/boot_id`; a separate
workspace setup reproduction returns generic `FileNotFoundError`. No runtime
gates or out-of-scope files were changed to bypass these failures. Re-running
the 17 waste-session tests passed. Full-suite acceptance remains open; failure
logs and an xhigh request are retained outside Git in the box `.out` directory.
That earlier session did not create DONE or run the final audit.

Continuation verification (2026-12-06): the caller explicitly assigns full-suite
acceptance to the host and requires only the focused checks in this box.
`python3 -B -m unittest tests/test_waste_sessions.py -q` passed 17 tests;
`python3 -B -m unittest tests/test_web_panel.py -q` passed 8 tests;
`git diff --check` passed. The full suite was not rerun. These focused results
do not resolve the historical full-suite failures or establish release acceptance.

SHA-256 of tested inputs at checkpoint `25c3101`:

- `waste_sessions.py`: `bf8d8e1be8e76e612e04e48e29287e95a1356f4e265f0e721c145cff8f090946`
- `web_panel.py`: `d62c5caeedb315d662a5b6670aa1f9c096b6c9157d7fa25de6cabd517286f5fd`
- `tests/test_waste_sessions.py`: `8872291627595c4aa73fb3238a755d95fcbf11636a2e82ef4a2ff04ab08e2b6c`
