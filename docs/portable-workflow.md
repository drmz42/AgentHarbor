# From installation to acceptance

[Русский](portable-workflow.ru.md) · [All features](features.md)

Use Linux with Python 3.11 or later and Git. Install any agent client you plan
to launch via its own distribution. For a shared server, use a Unix account
with access to the project and configure optional integrations through setup.

## Install and run

Clone the source or unpack a release archive, then enter that directory.

```sh
python3 -B agentharbor.py --version
AH_PREFIX="${XDG_DATA_HOME:-$HOME/.local/share}/agentharbor"
mkdir -p "$(dirname "$AH_PREFIX")"
python3 -B install.py preview --prefix "$AH_PREFIX"
python3 -B install.py apply --prefix "$AH_PREFIX" --review YOUR_REVIEW_VALUE
AH="$AH_PREFIX/bin/agentharbor"
"$AH" --version
"$AH" setup
"$AH" start
```

Use the exact `review` value from the preview. The same binary launches
your registered clients and runs individual CLI commands. Use
`agentharbor start --project-key KEY` for a configured project from a script.
See [updates, rollback and uninstall](installation.md).

## Work on a task

For an empty project, create a Git repository and initial commit, then run
`agentharbor --project PROJECT init`. For an existing project, follow the
reviewed onboarding sequence. [New project](getting-started.md) · [Existing project](onboarding.md)

In the terminal menu choose the project, **Tasks**, then **Take and launch**.
The launcher opens a locked worktree for the task. It passes
`AGENTHARBOR_PROJECT`, `AGENTHARBOR_TASK` and `AGENTHARBOR_OWNER` to the client.
You can inspect task status while the client is open. Exit the agent before
transferring the task or submitting it for review.

```sh
"$AH" --project "$PROJECT" tasks add --title 'Add a health check' \
  --why 'Operators need to see if the service is ready' --success 'A fixture confirms readiness'
"$AH" --project "$PROJECT" workflow take TASK_ID --owner operator --agent codex
"$AH" --project "$PROJECT" workflow storage TASK_ID --owner operator --scratch
"$AH" --project "$PROJECT" workflow status TASK_ID
```

Use the returned evidence directory for material you want to retain. Scratch
expires under the selected user policy. Register the custody of ignored
worktree outputs before submitting. To continue the same worktree use
`workflow resume`. To transfer it, use
`workflow transfer TASK_ID --owner operator --to next-owner --summary 'Continue the fixture checks'`.
Workspace artifact custody follows the new workspace owner. Project-level
artifact registrations have their own custody records.

Commit the work in its worktree, then submit its exact HEAD. AgentHarbor
keeps it on a local task branch or checks the explicit `--retain-ref`.

```sh
"$AH" --project "$PROJECT" workflow submit TASK_ID --owner operator \
  --summary 'Added a readiness check' --checks 'Confirmed the fixture from its result store' \
  --level effect-confirmed --environment 'disposable project'
"$AH" --project "$PROJECT" workflow accept TASK_ID --packet SEQUENCE \
  --reviewer reviewer --feedback 'Verified the retained commit and test result'
```

Use `workflow return` with the same reviewer and packet flags to request
changes. The next submission gets a new sequence. Use `workflow status`
to view the current packet, transfer history and worktree. Owner and reviewer
labels coordinate agents who share an account. See [workspace custody](workspaces.md)
and [evidence policy](work-cycle.md).

## Service checks and jobs

`agentharbor --project PROJECT health --verify-backup` combines project
diagnostics, disk use, scratch preview, latest checkpoint age and the last
job report. Verification reads the checkpoint and checks its stored
contents. Use `backup restore-test` to try opening a copy in isolation.

Jobs are an opt-in plan of explicit local commands. Save an example plan
outside the worktree, then adapt it to your project.

```json
{"jobs":[{"id":"unit","argv":["python3","-B","-m","unittest","discover","-s","tests","-q"],"timeout_seconds":600}]}
```

```sh
"$AH" --project "$PROJECT" jobs preview --plan "$PLAN" --budget-seconds 600
"$AH" --project "$PROJECT" jobs run --plan "$PLAN" --budget-seconds 600
"$AH" --project "$PROJECT" jobs report
```

A Unix account has one heavy-job slot across its projects. Commands run
sequentially without a shell, within per-job timeouts and a total budget.
The foreground runner can be invoked by the user's existing scheduler.
Configure application logs inside the job if needed. The runner records
statuses and exit codes. Run the command once interactively to confirm it
discovers the intended tests. Exit zero alone does not establish coverage.

An explicit `cache_key` allows reuse for up to one hour from the original
successful check in a completed, successful plan. Git HEAD, executable,
arguments, timeout and environment must match. Use the worktree root.
Untracked or ignored files outside `.agentharbor/`, hidden index changes,
symlinks, submodules or an index listing over 1 MiB disable reuse. Checks
depending on private state, external inputs, installed dependencies or a
fresh side effect should omit the key or change it whenever inputs change.

For an existing shared TODO server, use the `hl` integration for project
import, task mutations, review submission, disk and cleanup status. [Shared server configuration](platform-integrations.md)
