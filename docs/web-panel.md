# Local task panel

The opt-in panel uses the same task database and atomic transitions as the CLI.
It runs in the foreground and binds only `127.0.0.1`; no Nginx, firewall rules,
service installation, public listener or automatic startup is configured.

After `init` or reviewed onboarding:

```sh
agentharbor --project /path/to/project web init
agentharbor --project /path/to/project web serve --port 8765
```

Open the exact `http://127.0.0.1:8765` URL printed by the server. Read
`/path/to/project/.agentharbor/web-token` locally and paste its value into the
connection form. The token is created exclusively with mode 0600, never returned
in command JSON, URLs, cookies or access logs. Repeated `web init` refuses the
existing token. The panel keeps the pasted value only in tab memory, clears the
input after connection and discards it on disconnect/reload. Closing the browser
does not stop the foreground server; stop it with Ctrl-C.

When AgentHarbor runs on a remote VPS, use an existing authorized SSH connection
to forward your **local** port; this changes no server access or firewall rules:

```sh
ssh -N -L 8765:127.0.0.1:8765 USER@YOUR_VPS
```

Then open the exact loopback URL on your computer. Existing account authorization
still applies. If choosing another panel port, use that port on both sides of the
forward. No public reverse-proxy deployment is supported in this alpha.

The form supports optional purpose and success text (500 characters each).
The paged API includes an unfinished prerequisite count and workflow stage
when applicable. It omits packet contents, proofs and local paths. The UI
routes structured review back to the CLI. HTTP cannot supply plan filenames
or accept review packets. Use `tasks show ID` for intent and `workflow status ID`
for the full review.

The board supports task creation, exclusive claims, completion by the recorded
owner and recent history. Open tasks are the default; explicitly include completed
tasks to inspect them. The board uses 20-row pages in CLI queue order, with next/previous controls,
state filters and Unicode casefold substring search. History remains bounded
at 100 newest transitions. Legacy list endpoints remain bounded at 100. Owner names are cooperative labels; the token
allows project task administration, not separate authenticated agent identities.
Refresh manually after other agents change tasks. Rejected transitions should be
reviewed against the current task state; no claim stealing or force-completion is
provided. These are task-state receipts, not implementation acceptance evidence.

The UI includes no shell runner, cleanup, deployment or host mutation route.
Task titles render as literal text. API requests require a Bearer token, the exact
loopback Host and same-origin browser requests; no CORS permissions or cookie
sessions are enabled. Requests have an 8 KiB body limit and per-connection timeout.
The single-thread server is intended for a small local board, not high-traffic or
Internet-facing deployment. A local process outside these tools is not isolated.

All UI/API responses are no-store, deny framing and use a restrictive content
security policy. Credential and task access logging is disabled. Keep the token
private like the task database. A token-file change takes effect only when the
server restarts; automated token rotation and remote exposure are not implemented.

## Page API and live changes

`GET /api/tasks/page?limit=20&status=active&search=TEXT` returns `items`,
`next_cursor`, `filters` and `snapshot: false`. Accepted limits are 1–100; states
are `active`, `open`, `doing`, `done`, `all`. Search is a literal substring of the
title, Unicode casefolded, at most 100 characters; `%` is not a wildcard.
Pass `cursor` on the next request with exactly the same filters and limit.
Cursors are signed with the private project token and bind the filter combination
and `(created,id)` position. They are not authentication credentials; every page
still requires the normal Bearer token, Host and origin checks. Unknown/duplicate
parameters, oversized queries and tampered/reused cursors are refused.

Pages use stable ordering, including timestamp ties, and avoid offset drift on a
fixed dataset. They are live reads, not a frozen transaction-wide snapshot: tasks
added before the current position or changing state can alter later pages. Refresh,
filter changes and task transitions restart at the first page. The database query
has a two-second SQLite instruction deadline; this is not a host resource guard.
Failed page requests preserve the rendered board and require refresh/retry.

## Token spend

Install both `web` and `waste` and pass `--project-sessions` to `web serve`
to enable this page. By default the endpoint returns 404 before any scan.
Only sessions with a working directory matching the selected project qualify.
Claude usage needs a matching cwd on each message. Codex needs a matching
session header and a change of directory in turn metadata ends attribution.
The report trusts locally generated metadata. Keep transcript storage private.

The Token spend page reads authenticated `GET /api/waste/sessions`, using local
Claude/Codex default roots. Optional `days=7` (1–365) and `top=10` (1–2000)
are the only query parameters; duplicates, paths and malformed queries return
400. Missing transcripts return `[]`; unavailable reads return a generic 409.
The existing loopback Host, origin and project-token checks apply. There is no
report write route or new listener. Protocol errors use generic JSON without
reflecting request text. No remote host or session is contacted.

The array uses the exact [CLI report fields](cli.md#session-token-proxy).
“Spend” means a ranked token proxy, not measured currency or billing. Metadata
is filtered; private local transcripts are never served. Limits, accounting
heuristics and deferred release work are recorded in [AH3](tasks/AH3-waste-sessions.md).
