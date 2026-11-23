# Operator tools

Read-only reports and guards that remove common beginner pain. None of them
changes the host; outbound network use is limited to `gate` and opt-in `notify`.

| Command | What it does |
| --- | --- |
| `secrets scan [--staged] [--path P]...` | Credential-pattern scan of staged files or paths (AWS, GitHub, Anthropic/OpenAI, Slack, Google, Stripe, Telegram, JWT, URL passwords, private keys, assigned secrets, credential file names). Shows file, line and pattern, never the value. Exit 1 on findings. Mark a false positive with `agentharbor:allow-secret` on the line. |
| `secrets inventory [--root DIR]... [--map FILE] [--state FILE]` | Host secrets registry: walks common host roots (or `--root`) for secret-looking file names (env files, tokens, keys, `.ssh` contents) without opening any file and lists path, owner, mode and size. With `--map` it compares them with a reviewed [secrets map](#secrets-map) and reports unregistered files, registered files that are gone and counts per restore class; exit 1 when anything is unregistered or missing. `--state` (0600) remembers reported paths so `new` lists only first-time findings, for a daily timer. Run it as root to see every file. Read-only. |
| `githooks install` | Adds `pre-commit` (staged secret scan) and `pre-push` (blocks force pushes, ref deletion and new commits with credential patterns) to the repository's hooks directory. Existing hooks are kept unchanged and reported. These hooks give Codex, Gemini CLI and humans the guard Claude Code gets from plugin hooks. Owner bypass for one run: `AGENTHARBOR_SKIP_GITHOOK=1`. |
| `agents` | Running agent CLIs (claude, codex, gemini, opencode, aider, cursor-agent, goose, amp, qwen) with user, minutes and working directory where readable; claimed tasks; open workspaces with reserved scopes and whether the path still exists. Owner labels are not authenticated identities. |
| `audit host` | SSH root/password login, firewall state, services listening on all interfaces, automatic security updates, brute-force protection, pending reboot and swap, each with plain advice and the next command. Root-only facts are reported as unknown. |
| `updates` | Count of pending apt/dnf updates and security updates from the existing package lists, plus reboot flag. Nothing is refreshed or installed. |
| `gate --url URL[=STATUS]...` | One GET per URL (1-20), 10 s timeout, redirects not followed, no retries; exit 1 if any status differs. Use before and after a deploy; see `docs/agentharbor/deploy.md`. |
| `usage report [--days N]` | Token totals (input, output, cache write/read) recorded by the Claude Code plugin at session end from the session transcript, grouped by the tasks claimed at that time. No prices are assumed. |
| `usage import-codex [--sessions-dir DIR] [--days N]` | Imports Codex session totals (default `~/.codex/sessions`, last 30 days) for sessions whose working directory is this project or a recorded workspace. Idempotent; not linked to tasks. Cached input is reported as cache reads. |
| `usage import-gemini [--gemini-dir DIR] [--days N]` | Imports Gemini CLI chat totals (default `~/.gemini`) for projects whose recorded directory is this project or a workspace; streamed message updates are deduplicated, thoughts count as output. Idempotent; not linked to tasks. |
| `context measure` | Per harness (Claude Code: `CLAUDE.md` with `@` imports and `.claude/skills`; Codex: `AGENTS.md` and `.agents/skills`; Gemini: `GEMINI.md`): estimated always-on tokens (characters/4) and on-invoke skill cost, plus measured 30-day medians from recorded sessions: context per session, cache-read share and uncached tokens per completed task. Harness system prompts and plugin schemas are not included. |
| `update check --source CHECKOUT [--prefix P] [--fetch]` | Compares the installed runtime release with a local AgentHarbor checkout through the installer's own preview; prints the exact reviewed `install.py apply --operation update` command when newer. `--fetch` also runs `git fetch` in the checkout and reports how far it is behind. Installs nothing. |
| `notify setup --format json\|slack\|discord\|telegram [--chat-id ID] [--event incident\|manual]` | Reads one https webhook URL from stdin into private `.agentharbor/notify.json` (0600; refused if readable by others). `notify test`, `notify status` (never shows the URL), `notify disable`. Incidents notify automatically when enabled. |

## Secrets map

A lost host is rebuilt from backups, but secrets are scattered: env files, deploy keys, bot tokens, TLS keys,
agent logins. The secrets map writes down, for every secret file, how it comes back. It holds paths only, never
values, so it can live in the operator's private configuration repository.

```json
{
  "schemaVersion": 1,
  "secrets": [
    {"path": "/etc/myapp/app.env", "restore": "escrow", "required": true, "note": "weekly encrypted escrow"},
    {"path": "/etc/nginx/site.htpasswd", "restore": "escrow", "group": "www-data", "mode": "0640"},
    {"path": "/home/*/.ssh/", "restore": "backup", "note": "copied into the admin key store"},
    {"path": "/etc/letsencrypt/", "restore": "reissue"},
    {"path": "/etc/wallet/", "restore": "offline", "note": "owner keeps it offline; never uploaded"},
    {"path": "/root/app.env.before-upgrade", "restore": "stale"}
  ],
  "ignore": ["/etc/pam.d/*"]
}
```

Restore classes: `escrow` (an encrypted copy the operator can restore), `backup` (another verified backup holds
it), `reissue` (issue a new one), `offline` (owner custody, never uploaded), `external` (another operator owns it)
and `stale` (old copy; delete after review and the owner's approval). A path ending in `/` covers everything below
it, `*` also crosses `/`, and the first matching entry wins, so list specific entries before general ones.
`escrow` entries name single files; `owner`, `group` and `mode` record a deliberate exception from root-only
`0600` for the escrow tool that reads them. `required` marks files whose absence must fail a backup.

AgentHarbor only reads the map; it never copies, uploads or deletes a secret. A backup job can take its escrow
set from the same map. Name-based discovery cannot prove that no other secret exists, so review the listing
once by hand before trusting it.

The Claude Code plugin adds a `PostToolUse` warning when Bash, Read or WebFetch
output looks like it contains a credential (the value is never repeated), and
the `/ah-onboard`, `/ah-status` and extended `/ah-doctor` commands. MCP tools:
`ah_agents`, `ah_secrets_scan`, `ah_host_audit`, `ah_updates`, `ah_gate_check`,
`ah_usage_report`, `ah_context_measure`. Notification setup is deliberately not an MCP tool.

Limits: pattern scans cannot prove absence of secrets; process discovery sees
only names and may miss renamed binaries; usage covers harnesses that report
transcripts (Claude Code) or local session logs (Codex, Gemini CLI).


For a repeatable synthetic document-payload comparison and an actual-session
measurement protocol, see [context benchmark](context-benchmark.md). Payload
bytes and estimated instruction tokens are not measured model-token savings.
