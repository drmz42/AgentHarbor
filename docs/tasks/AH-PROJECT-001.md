# AH-PROJECT-001 — Bring AgentHarbor to a usable v0.1.0

Status: private v0.1.0 acceptance and actual context comparison evidenced; shared lifecycle owns closure. Priority: P1. Updated: 2026-10-14.
Lifecycle: the maintainers' private shared TODO task.
This tracked document is the product implementation report; shared TODO owns task lifecycle.
It is not a GitHub Issue or independent task-closing authority. Keep it current when scope,
validation, dependencies or readiness change; record exact candidate commits.

## Local candidate 0.2.0-rc.5

Based on the supplied rc.4 snapshot. See [strict acceptance](../acceptance.md),
[Windows pilot](../windows-pilot.md) and [local verification](../release.md).
The accompanying handoff identifies the exact candidate and test results.
Linux, systemd, kernel, external clients, publication and owner acceptance
remain separate checks. Entries below document earlier work.

## Release candidate 0.2.0-rc.4

Based on private rc.3 integration 4f88c25b93428d82e33b898f1358adf23c1672be.
The panel requires explicit session reporting and both optional modules.
Synthetic HTTP fixtures cover two roots, both providers and default denial.
The launcher previews onboarding and can create a first task. The responsive
board supports English and Russian. Exact candidate CI evidence belongs to
the release record after the commit is built.

## Release candidate 0.2.0-rc.1 — 2026-12-25

Setup, a terminal project menu and a private local maintenance policy now
provide one entry point. Existing hosts can import their readable project
registry. Standalone maintenance starts off; the operator can enable manual
or scheduled scratch expiration with an explicit idle window and cadence.
The launcher opens installed clients within the selected project. See
[setup](../launcher.md) and the [remaining work](../roadmap.md).

The integration candidate adds the optional shared TODO, disk and cleanup
bridge, operator-managed task scratch and structured AstraBooster evidence.
The Confab integration adds project-scoped local session discovery, task
search, selected handoffs and reviewed installer rollback. `d3aa0fa` passed 387
local tests. The combined source before the version bump passed 408 tests.
The installed shared tools returned disk and cleanup reports; an empty
box-safe queue and private scratch allocation were also exercised live.
Scratch defaults to a direct regular file, the type the existing host
expiry policy processes.
The public export has its own root commit and stays subject to exact CI and
owner approval. The read-only Actions route returned HTTP 401.

## Secrets registry — 2026-11-23

`secrets inventory` (module `secret_registry.py`) finds secret-looking files on a
host by name, never opening them, and compares them with a reviewed paths-only
secrets map (restore classes escrow, backup, reissue, offline, external, stale).
It reports unregistered and missing files; `--state` keeps a private list so a
daily timer reports each new file once. The operator's own deployment proved the
idea first (registry-driven escrow plus a daily scan on two hosts); only the
generic, read-only part is here: no SSH, escrow, upload or deletion. Seven
synthetic tests cover names, links, pruning, first-match coverage, map
validation and the CLI. This is a source change, not a release.

## Token-economy maintenance — 2026-11-12

The starter contract now suggests batching independent reads and searching large
files before reading relevant sections. The token-economy guide records the
single-session observation and distinguishes generic guidance from operator-
specific launchers and policies; savings are unmeasured. Existing owner contracts
remain preserved through reviewed onboarding and upgrades. A synthetic onboarding
test covers both a new starter and an existing owner's private candidate.
This is a source change, not a release or a claim of model-token savings.

## Goal and audience

Build a productive, low-context-cost toolkit for AI-assisted projects on shared
Linux VPS hosts, suitable for a first-time VPS owner and experienced operators.
Agents should discover the right owner/skill, claim work, edit in isolated
workspaces, preserve unfinished outputs and run opted-in jobs within verified
resource limits. Include inventory and safe maintenance without exporting the
operator's credentials, private configuration or real host/user data.

Private development repository omitted from the local distribution.
Runtime version: `0.1.1`. The new private release is authoritative only once exact CI passes and its annotated tag exists. Historical Annotated private release tag `v0.1.0` resolves to `d08314657c0a0e6450addb91c80f157f5a2db853`; its tag message records owner acceptance. Public publication remains separate.
Maintenance/checkpoint/periodic-inventory candidate: `aeee8ff6b6267c04e53593eb13b176564a1828bc`.
Work-cycle/MCP/plugin integration is included in the commit updating this report; inspect Git for its exact SHA.
The commit adding this task changes documentation only; inspect Git for its exact
SHA rather than treating the implementation SHA as the repository's future tip.

## Current cleanup and checkpoint safety increment

The cleanup safety candidate is `a21deb0`; its dependency-checkpoint predecessor
is `31033ac`. These are unreleased source candidates. Checkpoints now retain
`task_dependencies` and `cleanup_log`, including outstanding external recovery
obligations; external retained-copy/trash bytes are not checkpoint payloads.
Cleanup review binds actual file contents and symlink targets within bounded
inspection. Unknown process visibility blocks removal, including private paths;
one disappearing descriptor no longer hides other descriptors of that process.
Permanent purge requires a separately retained matching copy with independent
file identities, fresh preservation checks, and explicit operator approval.
A durable `purge-pending` record preserves recovery discovery on interruption.
No host cleanup, service installation, credential change or release was performed.
Focused regression proof: 15 cleanup tests and 10 checkpoint tests passed;
full native suite before concurrent integration passed 276 tests. The combined
candidate requires its own full suite and exact GitHub CI acceptance.

## Current installer recovery increment

Journaled uninstall now writes durable original-manifest authority before any
owned-file deletion. `install.py --operation recover-uninstall` previews and
resumes only that removal after fresh review. Surviving changed files, unsafe
journals, missing authority and relocated prefixes are refused. Unknown files,
external project state and unregistered releases remain. Fourteen injected
interruption/preservation regressions passed, including a second interruption,
missing original manifest, incomplete journal and final journal-removal failure.
292 native tests and all 28 installer/recovery tests in bounded networkless
Python 3.12 passed. Source fingerprints: `docs/evidence/uninstall-recovery-20261013.json`.
Exact installer candidate `8aea9829539eb5382a6ff54e4e6c307726a0e43b` passed Tests
`[private ID omitted]`, Systemd `[private ID omitted]` (nine cases) and Beginner walkthrough
`[private ID omitted]` (Python 3.11-3.13). Original report is privately archived and
the source compatibility checker passed. Safe evidence:
`docs/evidence/uninstall-recovery-ci-20261013.json`. No shared-host uninstall
or stable release occurred.

Previous integrated cleanup candidate `f4fb4a484a73931f0627702a0113b85976245ce9`
has confirmed Tests run `[private ID omitted]`, Systemd run `[private ID omitted]` (all nine
cases, fixture cleanup and registry preservation), and Beginner walkthrough run
`[private ID omitted]` (Python 3.11-3.13), all successful. Original Systemd artifact
`[private ID omitted]` is privately retained; report SHA256
`b3b79c9eb12ab90d6ef275a4058d4d58da6d5b582d7cf72e68154f75fa375c1a`.
The exact-candidate compatibility checker passed. Historical pending/access
statements below describe their earlier candidates, not current access status.
Unknown process visibility now refuses cleanup even for private directories;
permanent purge requires an independently retained verified copy. Older cleanup
notes permitting hidden processes are superseded by `docs/cleanup.md`.

## Current constrained checkpoint restore increment

Claude's committed restore work (`54bcd01`) was integrated without touching its
conflicted workspace. The earlier raw database/config file swap is superseded:
restoration now uses the transactional SQLite backup API in the same database
inode, with configuration byte-identical and unchanged. All cooperating CLI
database connections hold project shared locks; restore uses the exclusive lock.
A verified retained pre-restore checkpoint and disposable actual-CLI target proof
precede mutation. Protected workspace/artifact/lifecycle/edit-scope/cleanup rows,
active/unknown claims, visible holders, incomplete process inspection, SQLite
sidecars, incomplete initialization and stale reviews refuse restoration.
Eleven focused tests include a real interrupted multi-page copy rolling back,
retained recovery, inode/config preservation and successful reviewed rollback.
303 native tests and 25 bounded networkless Python 3.12 restore/installer tests
passed. Fresh Playwright panel checks also passed after the cooperative-lock
change: create/claim/complete, search/status filters, 67 distinct tasks across
four pages, literal markup, mobile390px and44px buttons, connection clearing
and disconnect. Own tab/server were closed; source-bound proof is
`docs/evidence/web-panel-restore-integration-20261013.json`. Source-bound proof: `docs/evidence/checkpoint-restore-20261013.json`.
No shared-host state restore, service change or stable release was performed.

## Implemented

- Standard-library Python CLI, Linux-first, Python 3.11+; Git for workspaces.
- Private schema-v1 SQLite task database: stable AH IDs, atomic add/claim/done,
  exclusive cooperative claims, completion by the recorded owner, bounded lists
  and event history. Owner labels are not authentication. No force-claim/reopen.
- Locked detached Git worktrees, exact local base records, lifecycle status,
  owner/reason/dependency/release condition/review date, explicit retain/resume,
  clean readiness and exact-reviewed Git-lock release. All directories remain.
- Atomic edit-scope preflight: same coordinator database for all agents, recorded
  owner and exact lock/repository checks, clean files, exact current local base
  and HEAD ancestry, literal file/directory targets and overlap rejection.
  A batch succeeds wholly or not at all. No timeout-based reservation expiry.
  Release closes scopes; missing folders and interrupted work preserve them.
- Reviewed recovery restores locking/retention after a ready release was interrupted;
  dirty files and scopes remain intact. Foreign locks, changed HEAD, missing paths
  and already released records are refused. See `docs/recovery.md`.
- Artifact passports: retain with owner/release condition or a reproducibility
  recipe stored as metadata. Cleanup now discovers bounded sizes, mount/symlink/sensitive markers, Git/workspace protection and positive process cwd/fd use. It never authorizes deletion.
- Compact AGENTS starter; project map, service/artifact/decision/handoff/inventory
  owners; seven demand-loaded skills for tasks, workspaces, maintenance, docs,
  resource jobs, inventory and the work cycle. Templates contain no original VPS/project data.
- Documentation character budgets, byte/word counts, local links, required files
  and skill frontmatter checks. Token savings and factual freshness are not
  automatically measured; project owners supply actual authority and facts.
- Existing-project onboarding preview/apply with content-bound tokens, no writes
  during preview, byte-preserved existing instructions and private conflicting
  template candidates. Existing runtime state is never reset. Merging is manual.
- Reviewed user-prefix installer, immutable content-addressed releases, file
  integrity checks, atomic executable selection, retained previous releases and
  manifest-owned uninstall. Unknown files, project databases/docs/snapshots and
  independent Guard state survive. No root packages, shell-profile or host-service
  changes. New installer accepts original legacy installation payloads.
- Resource Guard: private per-user FIFO queue, memory reserve/load checks,
  aggregate CPU/memory/concurrency budgets, ancestor cgroup capacity accounting,
  transient user-systemd launches and kernel-limit verification before payload.
  CPU, memory/swap, PIDs and runtime limits apply to enrolled jobs only. Interrupted
  or ambiguous launches retain reservations; no unbounded fallback.
- Bounded local host, system/user services/timers, mount/device, package/tool,
  explicit project-marker and optional local Docker metadata adapters. No remote
  crawling, arbitrary file contents, service configs, credentials or logs.
- Private inventory snapshots and reviewed atomic registry updates with scope
  identity, human annotations, conservative incomplete observations, CAS locking
  and historical missing/reappearing records. No automatic owner/purpose guesses.
- Opt-in foreground loopback task panel: private per-project token, same task
  transactions, create/claim/done, open/completed display and recent history.
  Exact Host/origin validation, Bearer authentication, no cookies/query tokens,
  bounded JSON, no-store/CSP/framing protection and literal title rendering.
  No command runner, cleanup, deployment, public proxy or daemon routes.
- Work cycle (owner request 2026-10-13): task why/success in additive metadata,
  spec and incident templates, owner-recorded review evidence with an opt-in
  done gate, incident closure only with a follow-up task or decision entry, and
  private handoff packets. See docs/work-cycle.md.
- Harness adapters: local stdio MCP server over the same CLI transactions and a
  Claude Code plugin/marketplace with SessionStart context, PreToolUse
  destructive-command and edit-scope guard, project policy rules and automatic
  PreCompact/SessionEnd handoffs. Release/recovery/apply/Guard jobs are not
  exposed as tools. See docs/harnesses.md.

- Exact-reviewed orphan executable-update recovery verifies the complete staged
  payload before adopting it; prior releases, unknown files and runtime data survive.
- Private online database/config checkpoints with hashes, owner/retention receipts,
  bounded creation and isolated reopen verification; constrained reviewed task-state
  restore is documented above. General external-state restore remains separate.
- One bounded private inventory observation cache and reviewed user timer files.
  Generated jobs enroll through Guard; no registry auto-apply or service activation.

## Validation and evidence

- Merged work-cycle/harness increment: 182 native tests passed. 39 targeted Python
  3.12 checks passed in a bounded networkless container; after final spec-owner
  and handoff-identity changes, all 15 work-cycle checks passed again there.
  Seven installed skills and 16 instruction/document files passed fresh-project
  budgets. Source-bound evidence: `docs/evidence/harness-integration-20261013.json`.
- Integration fixes preserve backup intent/review/incident metadata, refuse
  invalid completion configuration and foreign spec/incident owners, protect
  handoffs from unknown/link/oversized data and failed replacement, and bound
  MCP input/output with initialization before any tool mutation. Relative edits
  obey scope checks; bundled skills match current templates.
- Current real Claude client/plugin-validator acceptance is unconfirmed: the local
  validator wrapper reports Claude is not installed for this account. No account
  switch, installation, model call or marketplace publication was performed.

- This maintenance/checkpoint/scheduling increment: 140 native unit tests passed.
  32 targeted installation/checkpoint/maintenance/scheduling tests and five orphan
  recovery tests passed in a bounded networkless Python 3.12 container. User unit
  syntax passed with a disposable runtime directory; no actual manager was started.
  Fresh documentation/skill budgets passed. Evidence is source-bound in
  `docs/evidence/maintenance-checkpoints-schedule-20261013.json`.
- The disposable Systemd CI harness now includes a real timer -> Guard -> private
  observation case, with exact fixture cleanup and preservation on uncertainty.
  The latest CI result remains pending; generated unit syntax is not runtime acceptance.
- Prepared work-cycle/harness patch on the older pagination base: 144 tests were reported passing by its author. Integration acceptance is recorded separately. `claude plugin
  validate` passed for the plugin and marketplace; projected always-on cost is
  about 660 tokens. A disposable headless Claude Code run with an installed
  runtime received session context, called `ah_tasks_list`, had `git reset
  --hard` denied by the hook in bypass-permission mode with the uncommitted file
  preserved, and wrote a SessionEnd handoff.

- Task-board pagination increment: 115 local tests passed; browser next/previous,
  state/search filtering and mobile width checks passed on 137 synthetic tasks.
  Signed cursors reject tampering and filter/limit changes.
- Current recovery increment: 110 local tests passed, including injected interrupted
  release/recovery failures and owner-reviewed protective re-locking. Other partial
  installation/creation states remain outside this recovery contract.
- Previous edit-scope implementation: 105 local tests passed, including competing processes,
  atomic overlap rollback, unsafe paths, stale bases, sticky reservations and
  closure on reviewed release. Fresh template/documentation/skill budgets passed.
- Earlier installer/panel candidate: 98 local tests passed; 12 installed-runtime
  tests passed on Python 3.12 in a bounded networkless container, including actual
  installed CLI panel startup, token authentication and preserved project data.
- Browser acceptance on disposable synthetic data: create → claim → done,
  completed-task visibility, disconnect, literal HTML rendering, cleared token
  input, desktop 1280×900 and mobile 390×844 with no horizontal overflow and
  visible mobile buttons at least 44 px. Browser and test listeners were closed.
- Actual bounded Docker cgroup CPU/PID/OOM/gate refusal fixtures passed previously.
  Evidence: `docs/evidence/kernel-acceptance-20261013.json`.
- Full seven-case systemd CI passed for candidate
  `329d10f6170668c7f47fb203dc63e95ed3e5871c`, confirmed by the owner's copied CI log.
  Provenance is accurately recorded in `docs/evidence/systemd-ci-summary-20261013.json`.
  The original detailed artifact has not been archived; no fabricated metrics.
- Browser observations have exact source hashes in
  `docs/evidence/web-panel-acceptance-20261013.json`. They describe their observed
  candidate, not unrelated later source changes or production acceptance.
- GitHub Tests runs Python 3.11/3.12/3.13; a separate disposable Systemd acceptance
  workflow exercises complete guarded-job behavior. Latest private CI results
  have not been independently retrieved. A deploy key grants Git access only,
  not GitHub Actions/API access; unauthenticated private pages return 404.
- Historical tag record (superseded by the current release section): `v0.1.0-alpha.2` at `e01339cccbfc19300a5a73a58af4e06be7195230`;
  annotated `v0.1.0-alpha.3` on the commit that recorded this line (private
  pre-release at the owner's request, after green Tests/Systemd/walkthrough on
  `de3354f` and `8e0e5b9`). No stable tag or GitHub Release has been created.
  A version string or pushed commit is not release acceptance.

## Remaining work, in recommended order

Status 2026-10-14: private v0.1.0 tagged at d083146; Tests, Systemd acceptance
and Beginner walkthrough independently confirmed green on that exact commit. Items 1, 3, 4, 7, 9 and the owner additions
(11) are implemented with evidence in the continuation sections below.

1. Done 2026-10-14: owner accepted the v0.1.0 scope; version 0.1.0 is tagged on
   the commit whose Tests, Systemd and Beginner walkthrough runs passed.
   Public visibility, announcement and external publication remain separate
   owner decisions; no silent promotion.
2. Recovery: lost Guard job runners beyond the reviewed `reconcile` path and
   SQLite journal states outside the documented contracts stay manual review.
3. Inventory: more adapters (for example cloud metadata, databases) only on
   demand; drift detection against the reviewed registry is implemented.
4. Done within the private scope: reproducible payload runner plus six owner-authorized
   actual Codex sessions, three accepted pairs with usage/preservation evidence.
   Broader samples and public publication remain separate follow-up scope.
5. Host protection stays deliberately limited to new Guard jobs: nothing kills,
   throttles or controls already-running or non-Guard workloads.

## Scope, safety and working rules

- AgentHarbor development is independent from other maintainer repositories. Focus commits
  and preserve unrelated work. Nothing here authorizes production deployment,
  host privilege/access expansion, public network exposure or paid resources.
- Develop/check in isolated maintainer workspaces. Frozen environments/repos
  must not be contacted or changed; do not bypass a required validation gate.
- No AgentHarbor daemon, proxy/firewall change or production activation has been
  installed on the shared VPS. Testing used synthetic disposable projects and
  bounded fixtures; real inventory diagnostics were retained privately, not pushed.
- Use the existing dedicated Git authorization; do not replace or revoke other
  users' keys. No tokens, private key contents, credential paths, real snapshots
  or private host configuration belong in this repository or this task document.
- Worktrees/evidence are retained with owner/dependency/review contracts. Do not
  infer disposability from temporary-looking paths, age or missing process state.
- The canonical coordination task and full product scope live in the maintainers'
  private task system and coordination repository. This AH-PROJECT-001 file is a
  report, not a replacement for that task or a GitHub Issue.

## Acceptance for closing this umbrella task

A beginner can install the exact reviewed candidate, connect a new or existing
project without overwriting its authority, coordinate agents through one database,
reserve independent edit scopes, preserve/recover interrupted work and use CLI
or the local panel. Resource and inventory limitations are explicit. Cleanup and
any optional host-level protection have independent disposable safety evidence.
Required unit/integration/browser/kernel/systemd checks pass for the relevant
candidate and environment. Documentation, migration/recovery/version contracts
are current, and the owner accepts the v0.1.0 scope. Publication is separately
approved. Until then keep this task open and update evidence and remaining work.

## Continuation 2026-10-13 — local doctor

Added bounded read-only project diagnostics with disk/RAM/swap hints, tracked
Git-change categories, immutable schema-v1 SQLite checks and aggregate
protected claims. Incomplete, linked, corrupt and journal states are preserved;
no title/owner/configuration contents enter output. 193 native tests passed, including ten doctor checks and installed-runtime
preservation. Python 3.12 passed nine doctor checks (one Git case skipped
because the image has no Git) and 13 installer/runtime checks. Source hashes
and limits: `docs/evidence/project-doctor-20261013.json`.
Services/ports/TLS/process checks and recovery actions remain unimplemented.
No host service activation, stable release or CI acceptance is claimed.

## Continuation 2026-10-13 — initialization recovery

New clients journal template initialization after core schema-v1 state creation.
Read-only preview and exact-reviewed recovery fill only missing recorded files,
protect owner contracts and private candidates, retain task/workspace/config
bytes and tolerate a second interruption. Fourteen injected-interruption and
preservation fixtures passed. Older unjournaled or incomplete core init,
unknown schemas and SQLite journal states remain refused for manual review.
207 native tests and all 14 recovery checks on bounded networkless Python 3.12
passed. Source-bound evidence: `docs/evidence/init-recovery-20261013.json`.

## Continuation 2026-10-13 — reviewed project upgrades

Reviewed template/default upgrades now distinguish managed unchanged files
from owner edits, retain and read back originals before switching, fill only
missing configuration defaults and preserve database bytes. Complete staged
interrupted upgrades support fresh reviewed forward recovery, including an
interruption after the baseline switch. Eighteen focused preservation, stale
review, interruption, private history and idempotence checks passed. Partial
staging, unknown schemas and edited recovery inputs remain protected/refused.
Active restore and general schema migration remain separate unfinished work.

225 native tests and 18 bounded networkless Python 3.12 upgrade checks passed.
Source-bound proof: `docs/evidence/project-upgrades-20261013.json`. The owner
reported a Systemd workflow failure; exact run/log acceptance remains unresolved.

## Scheduling acceptance repair — 2026-10-13

Read-only Actions access confirmed seven Guard scenarios passed but scheduled
observation failed with `metrics-unavailable` / service exit 75. Claude's
`f151ae4` controller fix was integrated with Codex's readable parent/local
inactivity proof, refusal checks and both regression sets in `3df53df`.
250 native tests, 22 focused Guard checks and four real bounded kernel scenarios
passed (matching Guard/checker fingerprints across the source rebase). Original
private reports remain in the operator evidence store; safe source-bound
summary: `docs/evidence/controller-admission-20261013.json`. Exact fixed
Systemd CI remains pending; no stable release or host activation is claimed.

## Continuation 2026-10-13 — CI confirmation, dependencies and release

Systemd acceptance run [private ID omitted] for f151ae4 passed all eight cases including
the timer case (`docs/evidence/systemd-acceptance-f151ae4.json`). Tasks gained
dependencies (claim refused until prerequisites are done) and owner release of
abandoned claims, also as MCP tools.

## Continuation 2026-10-13 — guarded cleanup

Item 3: opt-in reviewed removal now exists (`docs/cleanup.md`). Only registered
reproducible artifacts, owner-only, fingerprint-bound review, every
Git/workspace/process/mount/sensitive-name check re-run at apply, atomic move
into private trash, restore, and purge only after 24 hours with its own review.
Shared hosts: other users' uninspectable processes block removal unless a
parent directory denies them access. Seven preservation fixtures; 259 tests.

## Continuation 2026-10-13 — host pressure watch

Item 4: `watch` samples memory, swap, load, disk and PSI with hysteresis; a fresh
hold defers new Guard jobs (`host-pressure-hold`), a stale hold is ignored and
nothing is killed. Reviewed user timer units are generated, not activated.
Six unit tests plus a new real-systemd acceptance case
(`host-watch-hold-defers-admission`); see `docs/host-watch.md`. Host-wide
control of non-Guard workloads remains intentionally out of scope.

## Continuation 2026-10-13 — clean beginner walkthrough

Item 9: a disposable-container walkthrough (Python 3.11 and 3.12 images, fresh
non-root account) first failed at install because `~/.local/share` did not exist;
the installer now creates missing parents inside home on apply. The full path
then passed on both versions and is now `tests/beginner_walkthrough.sh` in CI for
3.11-3.13. Supported versions, rollback and limits: `docs/installation.md`.
The host-watch acceptance case was moved to its own Guard queue after CI showed
the shared queue keeps the interrupted-runner reservation by design.


## Current browser acceptance — 2026-10-13

Direct Playwright checks on the runtime in `67de857` passed connection/input
clearing, create -> claim -> complete, literal markup rendering, search/status
filters, next/previous and all 66 distinct tasks across four pages (20/20/20/6).
Desktop viewport was 1280x900. Mobile 390x844 had scroll width390 and minimum
visible button height44; disconnect hid the project. Only dummy synthetic
fixture authentication was used. Own tab and foreground server were closed;
other tabs and private synthetic evidence were preserved. Source fingerprints
and limits: `docs/evidence/web-panel-current-20261013.json`.

## Continuation 2026-10-13 — restore and Gemini usage

`backup restore-test` proves a checkpoint by running the real CLI on a throwaway
copy; `backup preview-restore`/`restore` swap state and config under an exclusive
lock with an owner token bound to checkpoint and current state, refuse while
another process holds the database, and keep an automatic pre-restore
checkpoint for rollback (tested round trip). Gemini CLI usage import verified
against real local chats. 270 native tests.


## Combined recovery acceptance — 2026-10-13

Exact candidate `de3354f0a6175a3c2df6d848c72104ca9a3c8046` passed Tests
`[private ID omitted]`, Systemd `[private ID omitted]` (all nine scenarios with complete fixture
cleanup and registry preservation), and Beginner walkthrough `[private ID omitted]`.
Original artifact `[private ID omitted]` is privately archived with report SHA256
`9dc5be371048649d9c066beec0ed3f49a1548173cfba2eda5ecadb2136bf0352`;
the exact-candidate compatibility checker passed. Source-safe provenance:
`docs/evidence/combined-recovery-ci-20261013.json`.
These are scoped technical checks, not general migration, external-state restore,
universal host protection or stable/public release approval. Keep the umbrella
open until the owner accepts the documented v0.1 scope and release decision.

## Continuation 2026-10-14 — drift and selective setup

`inventory drift` compares the latest timer observation with the reviewed
registry (read-only, bounded, opt-in one-time notification). Selective use of
standalone modules without `init` is documented and checked in CI
(`tests/selective_walkthrough.sh`). Remaining-work list rewritten to current
state. 304 native tests.


## Continuation 2026-10-14 — journaled pre-dispatch recovery

New Guard tickets durably journal admission/dispatch before calling systemd.
Explicit `preview-recover`/`recover` cancels only a dead original runner's
never-dispatched reservation with fresh absent/inactive enrolled-unit proof.
Legacy/dispatching/unknown jobs, changed rows/policy and unreadable proof stay
held. No signals, service changes, payload retry or history deletion. Status and
preview never migrate the queue; new-run migration marks old rows unknown.
315 native tests and32 bounded networkless Python3.12 recovery/Guard checks
passed. A tenth real-systemd scenario exits a child before dispatch and checks
that no payload ran. Exact candidate CI is pending. Source-bound evidence:
`docs/evidence/guard-recovery-20261014.json`. Existing alpha.3 remote tag points
`c65b20983781b925bcd80144f29b4cb17d5a37cf`; the repository remains private.
This increment does not publish/move tags or activate Guard on application hosts.

## Journaled recovery CI confirmation — 2026-10-14

Exact `dc7258415d4d8b1268191760645fc56cc86804cb` passed Tests `[private ID omitted]`,
Systemd `[private ID omitted]` (all ten cases), and Beginner walkthrough `[private ID omitted]`.
The new case exits a real child after admission but before dispatch, proves no
payload ran, and cancels only that reservation without signals. Original zipped
artifact `[private ID omitted]` is privately retained; report SHA256
`13de40fe704fa4b2f50c1d8e7d27d5fab931832d763c3dc35cc8b6f662c974ca`.
Exact-candidate source compatibility checker passed. Safe provenance:
`docs/evidence/guard-recovery-ci-20261014.json`. No tag, service activation or
publication was performed; unknown/already-dispatched reservations remain held.


## Private release audit — 2026-10-14

Fetched current main and verified descendant ancestry. Claude's release commit
`d08314657c0a0e6450addb91c80f157f5a2db853` changes version metadata,
release notes and the installer version-change fixture; recovery behavior is
unchanged. Annotated `v0.1.0` peels to that commit. Tests `[private ID omitted]`,
Systemd `[private ID omitted]` (all ten cases), and Beginner walkthrough `[private ID omitted]`
passed. Original zipped artifact `[private ID omitted]` is retained privately; report
SHA256 `476fa49bad7d7c2b53e5b760c8e0b1b3cfa499a2304b2d07c9cd7e413a006553`.
The exact-source checker passed before this maintenance increment. Safe provenance:
`docs/evidence/private-release-ci-20261014.json`. No tag was created or moved by
this audit; no host activation, public visibility change or announcement occurred.
Historical sections and evidence retain their original candidate scope.

## Journaled workspace-creation recovery — 2026-10-14

New workspace creation journals its original process identity in the existing
protected lifecycle table before Git starts. Reviewed recovery retains only a
registered, exactly locked, unchanged-base tree after the creator is gone.
Missing proof, live/hidden creators, stale tokens and legacy/foreign/changed
worktrees refuse. Files, reservations and locks survive; explicit resume follows
review. Disposable real-child interruption and rollback/checkpoint preservation
proof is in `docs/evidence/workspace-creation-recovery-20261014.json`.
326 native tests and eleven focused real-process recovery checks passed.
No shared-project recovery, automatic retry or deletion is authorized.


## Workspace-creation recovery CI confirmation — 2026-10-14

Exact `9e2ca50226b169da885e50fc3895db3bea944047` passed Tests `[private ID omitted]`
(Python 3.11-3.13), Systemd `[private ID omitted]` (all ten cases) and Beginner
walkthrough `[private ID omitted]`. Original zipped artifact `[private ID omitted]` is retained
privately; report SHA256
`bceb661c1f3ba54b44b9e02d5414512fd22406c08ef021243b1443f151a74385`.
Exact-source compatibility checker passed. Safe provenance:
`docs/evidence/workspace-creation-recovery-ci-20261014.json`.
Private `v0.1.0` stays on d083146; this is subsequent unreleased maintenance.
No shared-project recovery, service activation or public publication occurred.


## Context payload benchmark — 2026-10-14

A deterministic runner exercises three actual CLI scenarios on fresh synthetic
projects, binds shipped templates/runtime/runner hashes and compares explicit
full-read versus routed document payloads. Repeated runs produce identical JSON.
Full payload is17,496bytes; routed task list4,118, task lifecycle4,675 and docs
check4,732bytes. Characters/4 tokens remain estimates; observed model counters
are null and real paired sessions zero. See `docs/context-benchmark.md` and
`docs/evidence/context-payload-benchmark-20261014.json`. No token/cost-saving
claim, model call, transcript import or public benchmark publication occurred.
Actual paired-session measurement remains open under the documented protocol.


Exact benchmark candidate `517bb156dac88c3987afa8e52a2acb5d3c2f5bd6` passed
329 native tests, Tests `[private ID omitted]` (Python3.11-3.13), Systemd `[private ID omitted]`
(all ten cases), and Beginner walkthrough `[private ID omitted]`. Original artifact
`[private ID omitted]` privately retained; exact-source checker passed. Safe provenance:
`docs/evidence/context-payload-ci-20261014.json`. Actual paired-model token
measurement remains open; neither scripted acceptance nor payload reduction
proves observed model-token savings.


## Prepared paired-session measurement — 2026-10-14

Six controlled read-only fixtures cover task listing, status/owner lookup and docs
validation, with identical paired project/runtime bytes and alternated order.
The preparation/summarization harness starts no models and copies no credentials.
Strict event counters require a single completed turn; successful answers require
actual permitted CLI execution and unchanged protected fixture/prompt inputs.
Offline preservation/counter/acceptance regressions passed. Additional model
sessions require explicit owner authorization; prepared fixtures are not measured
usage evidence. The actual-session efficiency item remains open.


Prepared measurement candidate `6c2ea9ea78d1a64ef95acedaeabf7be6696a46ae`
passed332 native tests, Tests `[private ID omitted]`, Systemd `[private ID omitted]` (ten cases),
and Beginner walkthrough `[private ID omitted]`. Original artifact `[private ID omitted]`
privately retained; exact-source checker passed. Safe provenance:
`docs/evidence/paired-context-ci-20261014.json`. No model session was activated.


## Actual-token acceptance — 2026-10-14

The owner explicitly approved six additional benchmark agents. All six completed
once in read-only synthetic fixtures using the same gpt-6.1-sol/medium and
Codex0.162.1. Final answers, required CLI execution and unchanged source/data
hashes passed in all three paired tasks. Observed full/routed input totals are
130,279/111,933; median paired difference5,415tokens. Variable cache, small sample
and one unsuccessful auxiliary CLI attempt are recorded without hiding usage.
`docs/evidence/paired-context-results-20261014.json` contains reviewed actual
counters and evidence hashes; raw prompts/events/process receipts remain private.
The documented private v0.1 acceptance and context-measurement scope is fulfilled;
shared coordination owns the actual task closure. Public visibility/announcement,
additional samples/adapters and ambiguous manual recovery remain separate scope.
No new purchases, tag changes, host activation or public publication occurred.

Workspace retention maintenance is recorded separately in
`AH-WORKSPACE-RETENTION-001.md`; its completion and artifact contracts supersede
the earlier permissive workspace defaults without changing historical evidence.

## Private v0.1.1 acceptance — 2026-10-14

Owner-approved annotated `v0.1.1` resolves to `7fa66cf2176e57642ce71b480a6eb4c4d5255541`. Historical runs for Tests, Systemd (all 10), Beginner and Release upgrade (Python 3.11–3.13, two cases each) passed. 340 native checks passed; all original artifact compatibility/preservation checks passed. Evidence: `../evidence/private-v0.1.1-ci-20261014.json`. Previous tags and historical evidence remain unchanged. Shared lifecycle owns closure; public publication and host activation remain separate.
