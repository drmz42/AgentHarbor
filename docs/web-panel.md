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

The board supports task creation, exclusive claims, completion by the recorded
owner and recent history. Open tasks are the default; explicitly include completed
tasks to inspect them. Lists are bounded at 100 entries in CLI queue order and
history at 100 newest transitions. Owner names are cooperative labels; the token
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
