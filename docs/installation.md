# User-owned installation

AgentHarbor requires Linux, Python 3.11+ and Git for workspaces. The basic task,
documentation and inventory commands use Python's standard library. Resource
Guard separately requires cgroup v2 and a compatible systemd user manager; see
[Resource Guard](resource-guard.md). Installation never starts that manager or
changes host services.

From a reviewed source checkout, choose a **new dedicated directory** whose
parent already exists and belongs to your user:

```sh
mkdir -p "$HOME/.local/share"
python3 install.py preview --prefix "$HOME/.local/share/agentharbor"
python3 install.py apply --prefix "$HOME/.local/share/agentharbor" --review TOKEN
"$HOME/.local/share/agentharbor/bin/agentharbor" --version
```

Replace TOKEN with the review value from preview. Both commands must use the same
source checkout and prefix. Preview writes nothing. Apply installs a launcher,
content-addressed Python/template releases and a private manifest. The prefix is
not the source checkout or a project directory. No root access, packages, shell
profile edits, global commands, downloads or service installation are performed.
Keep the source checkout (including `install.py`) for update/uninstall operations;
the installed runtime contains only the CLI, dependencies, license and templates.

To use a new project:

```sh
"$HOME/.local/share/agentharbor/bin/agentharbor" --project /path/to/project init
```

For projects with existing instructions, use [reviewed onboarding](onboarding.md).
The executable works from any directory and passes CLI arguments literally.

## Update

Review the new source candidate before running:

```sh
python3 install.py preview --operation update --prefix "$HOME/.local/share/agentharbor"
python3 install.py apply --operation update --prefix "$HOME/.local/share/agentharbor" --review TOKEN
python3 install.py status --prefix "$HOME/.local/share/agentharbor"
```

The installer verifies all previously managed file hashes before any update.
Modified or missing managed files stop the operation for manual review. New code
is staged in a separate release directory, then a manifest switch selects it
atomically. Old releases remain available; unknown files are preserved. Updating
to an already registered candidate can also select a previous release. Concurrent
cooperating installer operations serialize using the prefix parent's directory
lock; a busy operation fails immediately rather than waiting.

This updates the executable and bundled templates. Existing projects' instructions,
configuration, task databases, snapshots, artifacts and Guard queue/policy are
not migrated or replaced. Project template upgrades and database migrations are
not implemented. A byte-verified installation is not a claim of trusted upstream
provenance or successful systemd acceptance.

## Uninstall

```sh
python3 install.py preview --operation uninstall --prefix "$HOME/.local/share/agentharbor"
python3 install.py apply --operation uninstall --prefix "$HOME/.local/share/agentharbor" --review TOKEN
```

Only manifest-owned files whose content hashes still match are removed, followed
by empty installation directories. Unknown files remain. Project data, project
templates, Git workspaces and the independent Resource Guard state are untouched.
This does not stop existing jobs; finish them before uninstalling their executable.

A failed update before the manifest switch leaves the previous active release
usable. An unregistered release left by interruption is preserved and prevents
reuse of that path until manually reviewed. An interrupted uninstall may leave a
partial installation that fails integrity checks. Preserve the reported files and
inspect them; never force recovery by recursively removing the prefix or project
state. Changes made by other tools outside the cooperative lock are not isolated.

## Recover a staged update after interruption

If an update staged its complete release but stopped before the manifest switch,
keep that source checkout and select explicit recovery:

```sh
python3 install.py preview --operation recover-update --prefix /path/to/installation
python3 install.py apply --operation recover-update --prefix /path/to/installation --review TOKEN
```

Recovery verifies the existing installation and the entire unregistered release
against the exact current source payload. It rejects missing/modified files,
unknown directories/files, symlinks, hardlinks, unexpected ownership and writable
foreign access. Preview writes nothing. Apply rechecks under the cooperative lock
and switches only the manifest; the old release, unknown prefix files and project
data remain. Ordinary update never automatically adopts an orphan. An incomplete
or different release requires manual preservation/review, not forced deletion.

## Supported platforms

| Component | Requirement | Verified |
| --- | --- | --- |
| Core CLI, tasks, workspaces, cycle, MCP, hooks, reports | Linux, Python 3.11+, Git 2.30+ | Python 3.11, 3.12, 3.13 (CI walkthrough), 3.14 (local); Debian/Ubuntu |
| Resource Guard, host watch, scheduled inventory | systemd 254+ user manager, cgroup v2 with cpu/memory/pids controllers | Ubuntu 24.04 GitHub runner (Systemd acceptance) |
| Claude Code plugin | Claude Code with plugin support and an installed runtime | `claude plugin validate` and headless sessions |
| Web panel | any local browser; loopback only | browser acceptance |

A fresh account may lack `~/.local/share`; install creates missing parents inside
the home directory (private, 0700) only on apply and lists them in the preview.

`tests/beginner_walkthrough.sh SOURCE` replays the beginner path in a throwaway
home: install, new project, existing-project onboarding that keeps the owner's
`AGENTS.md`, tasks with intent and dependencies, workspace and edit-scope
reservation, review and done, handoff, Git hooks blocking a credential, MCP
handshake, reports, update check and uninstall preview. It runs in CI on every
push for Python 3.11-3.13.

Rollback: `install.py preview --operation update` from an older checkout selects
that release; old releases stay until uninstall. Recovery after interrupted
installs is described above; project data is never touched by install, update or
uninstall.

