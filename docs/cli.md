# CLI contracts

Invoke `python3 agentharbor.py --project PROJECT COMMAND`. Project selection precedes the command. Commands return JSON; ordinary errors return exit code 1. Guard jobs stream their own output to stderr and propagate completion status or exit 75 when deferred/unconfirmed. Use `--help` for argument syntax.

| Command | Behavior |
| --- | --- |
| `doctor` | Bounded read-only disk, RAM/swap, tracked Git changes and project-state integrity findings; see [diagnostics](doctor.md) |
| `init` | Creates private schema-v1 state and unpopulated documentation/skill templates; refuses collisions |
| `tasks add --title TEXT --acceptance PLAN.json` | Require [AstraBooster criteria](acceptance.md) and commit-bound acceptance |
| `workflow draft ID --owner NAME --environment ENV` | Print an incomplete proof for the strict task and clean workspace HEAD. All pass flags start false |
| `workflow check-proof ID --owner NAME --environment ENV --proof FILE` | Check the current proof against the plan and project minimum, report its weakest level without submitting |
| `workflow submit ID … --proof PROOF.json` | Validate one result per criterion. Use workflow status and an explicit accept or return |
| `tasks brief ID` | Read the routing hint, blockers and review stage without history or proof text |
| `tasks add --title TEXT` | Adds an open task and event atomically |
| `tasks list [--all] [--limit N]` | Returns up to N tasks, excluding completed by default; N is 1–100 |
| `tasks add ... --depends TASK_ID` | Up to 20 existing prerequisite tasks; claim is refused until all are done; `cycle show` lists them |
| `tasks release ID --owner NAME --reason TEXT` | Recorded owner hands a claimed task back to open; files and workspaces are untouched |
| `tasks claim ID --owner NAME` | Claims an open task under a serialized transaction; competing claims fail |
| `tasks done ID --owner NAME` | Completes a doing task only for its recorded owner; no reopening |
| `tasks show ID` | Exact read-only task, owner/status, intent, dependencies and ten recent reviews; includes completed tasks; same payload as `cycle show ID` |
| `tasks search QUERY [--reviews] [--days N] [--limit N]` | Bounded literal search of task titles or review text in the selected project; returns task metadata |
| `tasks history [--limit N]` | Returns recent transition events |
| `workspace create --path NEW_PATH --owner NAME [--base REF]` | Adds a locked detached worktree at the resolved local base commit |
| `workspace list` | Reports at most 100 recorded workspaces; no remote fetch |
| `artifacts register --path RELATIVE --policy retain --reason TEXT --owner NAME --release-when TEXT` | Registers a preservation contract inside the selected project |
| `artifacts register --path RELATIVE --policy reproducible --reason TEXT --owner NAME --recipe TEXT` | Records an explicit recipe as metadata; never executes it |
| `artifacts list`, `cleanup preview` | Returns at most 100 registered policies; no sizing or deletion eligibility assessment |
| `tasks add --title TEXT [--why TEXT] [--success TEXT]` | Optional intent stored in additive `task_details`; see [work cycle](work-cycle.md) |
| `cycle show ID`, `cycle review`, `cycle spec`, `cycle incident-open`, `cycle incident-close`, `cycle incidents` | Intent, review evidence, specs and incident reviews; see [work cycle](work-cycle.md) |
| `handoff write`, `handoff latest` | Private handoff packets under `.agentharbor/handoffs/` |
| `handoff latest --task ID [--days N] [--head SHA]` | Compact task handoff with optional age and Git commit filters |
| `confab local --provider PROVIDER [--days N] [--limit N]` | Optional local provider session metadata; see [Confab Light](confab-light.md) |
| `hook` | Harness hook event on stdin, decision JSON on stdout; always exits 0; see [harness integration](harnesses.md) |
| `mcp serve` | Local stdio MCP server over the same CLI transactions |
| `backup restore-test ID` | Copies a verified checkpoint into a throwaway project, runs the CLI (tasks, history, doctor) against it and removes it; the active project is untouched |
| `backup preview-restore ID --owner O`, `backup restore ID --owner O --review TOKEN` | Reviewed task-state-only restore with identical configuration and no protected workspace/artifact/claim records: fresh review, exclusive cooperative gate, transactional SQLite copy and verified retained pre-restore checkpoint; see backups.md |
| `cleanup preview-delete`, `cleanup delete`, `cleanup trash`, `cleanup restore`, `cleanup preview-purge`, `cleanup purge` | Opt-in reviewed removal of one registered reproducible artifact into restorable trash; see [guarded cleanup](cleanup.md) |
| `watch [--state-dir DIR] sample\|status\|schedule-preview\|schedule-apply` | Opt-in host pressure watch whose hold defers new Guard jobs; see [host watch](host-watch.md) |
| `secrets scan`, `secrets inventory`, `githooks install`, `agents`, `audit host`, `updates`, `gate`, `usage report`, `usage import-codex`, `usage import-gemini`, `context measure`, `update check`, `notify ...` | Operator reports and guards; see [operator tools](operator-tools.md) |
| `docs check` | Checks bundled documentation paths, budgets, local file links and skill frontmatter |
| `inventory [scan] [--project-root PATH] [--containers] [--save] [--full]` | Bounded local metadata adapters; compact default, optional private snapshot or raw JSON |
| `inventory preview --snapshot PATH [--limit N] [--full]` | Read-only complete-update token, changes and explicit omitted count |
| `inventory apply --snapshot PATH --review TOKEN` | Locked atomic update of private machine facts, preserving human annotations and unseen partial-scope records |
| `inventory drift [--limit N] [--notify]` | Compares the latest scheduled observation with the reviewed registry without changing it: counts per section/action, bounded change list and the preview command; `--notify` sends one opt-in `drift` notification per new drift |
| `inventory status [--full]` | Compact reviewed-registry counts or explicit raw state |
| `resources` | Applies configurable minimum available host memory and load-per-host-CPU thresholds to an advisory snapshot |
| `guard [--state-dir PATH] init` | Creates private per-user queue and policy; no service installation |
| `guard [--state-dir PATH] status` | Shows up to 100 recent jobs and admission policy |
| `guard [--state-dir PATH] run [LIMITS] [--wait-seconds N] -- COMMAND ARGS` | Queues and launches an opted-in command in a verified, limited transient user service |
| `guard [--state-dir PATH] reconcile ID` | Releases a held reservation only after runner-exit and exact inactive-unit proof |

Budgets and resource thresholds live in `.agentharbor/config.json`. Defaults are examples, not recommended capacity guarantees. The memory reserve must be tuned to the actual workloads. Container quotas, per-job estimates and CPU affinity are not accounted for yet.

That paragraph describes the older advisory `resources` command. Resource Guard has a separate per-user `policy.json` and ancestor-cgroup-aware admission; see [its contract](resource-guard.md).

Init can leave partial local state if a filesystem write fails. A normal retry still refuses existing state. Current clients journal template materialization after core state is complete: use `onboard preview-recover` then `onboard recover --review TOKEN` with the same owner/reason to fill missing recorded templates. Older, unjournaled or incomplete core state requires manual owner review. See [recovery](recovery.md). State is not a backup. Copy it securely before a future schema upgrade; unknown schema versions are refused.

Inventory lives under `.agentharbor/inventory/` and does not change the task schema. Its compact default differs from alpha.2 bare inventory; use `--full` for raw data. See [the inventory contract](inventory.md).

`onboard preview` lists proposed template creation/preservation without writes.
`onboard apply --review TOKEN` initializes once with existing files preserved; see [onboarding](onboarding.md).

`workspace status`, `retain`, `ready`, `preview-release` and `release` add
owner-recorded retention contracts and reviewed unlock-only transitions; see
[workspace lifecycle](workspaces.md). No directory deletion is implemented.

`web init` creates a private project token once. `web serve [--port PORT]`
runs the foreground loopback task panel; see [web panel](web-panel.md).

`workspace preflight --path PATH --owner OWNER --base-ref REF --target RELATIVE`
reserves a clean workspace edit batch atomically; repeat `--target` up to 20 times.
`workspace claims --path PATH` inspects reservations.
`workspace resume --path PATH --owner OWNER --reason TEXT` resumes retained work
without discarding files or scopes. See [workspace contracts](workspaces.md).

`workspace preview-recover-lock` and `workspace recover-lock --review TOKEN`
restore protective locking and retention after a recorded ready release was
interrupted. Both require owner, path and complete retention fields; see
[recovery contract](recovery.md).

`workspace preview-recover-create` and `workspace recover-create --review TOKEN`
retain a journaled interrupted creation only after the original creator is gone
and the registered lock/base are unchanged. Both require complete retention fields;
see [creation recovery](recovery.md#journaled-interrupted-workspace-creation).

`cleanup discover [--limit N]` reports bounded registered-path metadata, Git/workspace
protection and visible cwd/fd use. All paths remain ineligible for deletion; see
[maintenance](maintenance.md).

`backup create --owner OWNER --reason TEXT --release-when TEXT --review-on DATE`
creates a private online database/config checkpoint and proves an isolated reopen.
`backup list` and `backup verify ID` inspect retained checkpoints; active restore
is not enabled. See [project backups](backups.md).

`inventory observe` updates one private replaceable observation without modifying
the reviewed registry. `inventory-schedule preview|apply --minutes N [--review TOKEN]`
reviews/generates guarded user units without activation. See [periodic inventory](inventory-schedule.md).

`upgrade preview|apply` accepts `--owner`, `--reason` and an exact apply
`--review TOKEN`. It updates unchanged managed templates with private retained
originals, prepares candidates for owner changes and fills missing config defaults.
`upgrade preview-recover|recover ID` completes a verified staged interrupted
upgrade. Database/schema/restore/host operations are excluded. See
[project upgrades](project-upgrades.md).

`guard preview-recover ID` / `guard recover ID --review TOKEN` implement the journaled pre-dispatch recovery contract in [Resource Guard](resource-guard.md#journaled-recovery-before-dispatch).

## Session token proxy

`waste sessions [--days 7] [--top 10] [--json]` returns a JSON array, including
without `--json`. Days must be an integer 1–365, top 1–2000. Override local
inputs with `--claude-dir DIR` and `--codex-dir DIR` (`--sessions-dir` is an
alias); defaults are `~/.claude/projects` and `~/.codex/sessions`.
Reports select the exact project directory from transcript metadata. Missing
or ambiguous paths are excluded. Use `--all-projects` on the CLI for an
explicit account-wide report. Missing inputs produce an empty report. No project initialization is required.

Rows contain exactly `id`, `tool`, `model`, `calls`, `peak_context`,
`compactions`, `total_uncached_output_tokens`, `first_timestamp`,
`last_timestamp`. Ranking uses uncached input plus output (Claude cache writes
included), not money. IDs are shortened hex identities or hashes; unknown model
names become `unknown`. Content, paths, cwd, branches and projects are excluded.
The inclusive UTC event window ignores mtimes and excludes invalid timestamps,
future events and Claude sidechains. Reads are bounded to 2000 candidate JSONL
files total and 64 MiB per file; symlinks are skipped. Reports can be incomplete.
See [resolved accounting and limitations](tasks/AH3-waste-sessions.md).
