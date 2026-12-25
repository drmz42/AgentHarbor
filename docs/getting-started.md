# Install and complete your first task

AgentHarbor coordinates local tasks, agent workspaces and project instructions.
Start on a disposable project. It does not create hosting accounts, buy resources,
deploy websites or run AI models for you.

## 1. Check prerequisites and get the source

Use Linux with Python 3.11+ and Git 2.30+. Basic use needs no root access,
third-party Python packages, containers or running systemd user manager.

```sh
python3 --version
git --version
```

Clone the public repository using the URL on its GitHub page, or download its
source archive and extract it. Keep this tools checkout separate from your app
and installation prefix. In the checkout, verify the selected release and run:

```sh
python3 -B -m unittest discover -s tests -q
python3 agentharbor.py --version
```

The expected version for this candidate is `0.2.0-rc.3`. A version string does not prove
source authenticity: use the reviewed release and check its exact CI result.

## 2. Install as your own user

From that tools checkout:

```sh
mkdir -p "$HOME/.local/share"
python3 install.py preview --prefix "$HOME/.local/share/agentharbor"
```

Read the JSON plan. Copy its `review` value and replace `REVIEW_TOKEN` below:

```sh
python3 install.py apply --prefix "$HOME/.local/share/agentharbor" --review REVIEW_TOKEN
"$HOME/.local/share/agentharbor/bin/agentharbor" --version
```

No shell-profile edit is required. In the remaining examples `AH` holds the full
executable path; quote it every time. Keep the source checkout for updates,
rollback and uninstall. Do not install into your app or the source checkout.

Run `"$HOME/.local/share/agentharbor/bin/agentharbor" setup` to choose projects, the agent client and scratch retention.
Use the same executable with `start` for the project menu. See the [initial setup guide](launcher.md).

## 3. Create a practice project

Use a new path. If `ah-practice` already exists, choose another name:

```sh
AH="$HOME/.local/share/agentharbor/bin/agentharbor"
mkdir "$HOME/ah-practice"
PROJECT="$HOME/ah-practice"
git -C "$PROJECT" init -b main
printf 'print("hello")\n' > "$PROJECT/app.py"
git -C "$PROJECT" add app.py
git -C "$PROJECT" commit -m 'Create practice project'
"$AH" --project "$PROJECT" doctor
"$AH" --project "$PROJECT" init
"$AH" --project "$PROJECT" docs check
```

Git needs your usual author name/email configured before the commit. Do not use
`init` on an already connected project. For a real project with existing
instructions, use the preview/apply route in [onboarding](onboarding.md).
It preserves existing files and stages conflicting templates for manual review.

## 4. Add, claim and finish a small task

```sh
"$AH" --project "$PROJECT" tasks add --title 'Verify the greeting' --why 'Confirm the practice app runs' --success 'Python prints hello'
"$AH" --project "$PROJECT" tasks list
```

Copy the returned `AH-...` ID. Replace `AH_TASK_ID` in each command:

```sh
"$AH" --project "$PROJECT" tasks show AH_TASK_ID
"$AH" --project "$PROJECT" tasks claim AH_TASK_ID --owner learner
python3 "$PROJECT/app.py"
"$AH" --project "$PROJECT" cycle review AH_TASK_ID --owner learner --checks 'python3 app.py prints hello' --summary 'Practice greeting verified'
"$AH" --project "$PROJECT" tasks done AH_TASK_ID --owner learner
"$AH" --project "$PROJECT" tasks show AH_TASK_ID
```

The final task status is `done`. This task verifies existing code and needs no
edit workspace. For actual edits, follow the [agent guide](agent-guide.md),
including task-linked workspace completion before marking the task done.

## 5. Connect an agent and use optional modules

Give the agent the exact project path, task ID and owner label. Ask it to read
the project's `AGENTS.md`, the relevant owner and [agent guide](agent-guide.md).
All agents on the same project must use the same `--project` coordinator.
Two different projects get different task databases and instructions.

For MCP clients and the Claude Code plugin use [harness integration](harnesses.md).
The CLI works without either integration. The [web panel](web-panel.md) runs
locally in the foreground; it is optional and is not public hosting.

Install only the modules you need. [Resource Guard](resource-guard.md) has extra
systemd/cgroup requirements and covers enrolled jobs only. Inventory may contain
private host facts: review reports before sharing them.

## 6. Keep your work recoverable

Keep `.agentharbor/` private and outside Git. It contains the task database,
configuration and optional tokens/reports. Use [project checkpoints](backups.md)
and verify restore on an isolated copy. They are not backups of source, external
databases, websites or the whole server.

Read [installation](installation.md) for executable updates/rollback/uninstall,
[project upgrades](project-upgrades.md) for separately reviewed template updates
and [troubleshooting](troubleshooting.md) when a command refuses. Do not delete
state, locks or workspaces to make a refusal disappear.
