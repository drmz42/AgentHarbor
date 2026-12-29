# User-owned installation

AgentHarbor requires Linux, Python 3.11+ and Git for workspaces. The basic task,
documentation and inventory commands use Python's standard library. Resource
Guard separately requires cgroup v2 and a compatible systemd user manager; see
[Resource Guard](resource-guard.md). Installation never starts that manager or
changes host services.

The installer checks the exact 17-template catalog before preparing a
release. Keep notes and editor backups outside that directory. A retained
legacy release containing token_waste.py can be inspected and selected
for rollback. Do not use older software to write projects containing
structured acceptance tasks. Preserve the project and its configuration
separately before switching versions.

Run `python3 -B install.py wizard` for the interactive installer. Add `--lang ru`
for Russian or `--prefix PATH` for a dedicated location. The default path is
`${XDG_DATA_HOME:-$HOME/.local/share}/agentharbor`. A new installation starts
with core selected. Confirm the path and components to write files.

For automation, pass the same `--modules` value to preview and apply. Use
`core`, `all` or a comma-separated list such as `web,jobs`. Available extras
are `web` (local board), `jobs` (heavy checks), `mcp` (server and agent hooks)
and `waste` (token analysis). Web and waste share the session reader.
The Claude Code plugin requires `mcp`. Each release contains the selected
files and shared dependencies. The source checkout provides every command.
Scripted fresh installs default to all for compatibility. Updates default to
the active selection. Run `wizard --operation update` to change it, or use
`--modules` with both update steps. Repeat the chosen modules when recovering
an interrupted component change. Rollback restores the retained selection.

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
not migrated or replaced. Reviewed project template upgrades use the separate `upgrade` command;
general database migrations are not implemented. A byte-verified installation is not a claim of trusted upstream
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
reuse of that path until manually reviewed. New uninstall operations write a durable private recovery journal before
removing any owned file. A partial uninstall requires explicit reviewed recovery
below. Older unjournaled partial states and incomplete/modified journals remain
refused for manual preservation; never recursively remove the prefix or project
state to force recovery. Changes made by other tools outside the cooperative lock are not isolated.

## Reactivate a retained release

Keep the newer reviewed installer source and the installation's previous
release ID from the update preview. To roll the launcher back:

```sh
python3 install.py preview --operation rollback --prefix /path/to/installation --release PREVIOUS_RELEASE_ID
python3 install.py apply --operation rollback --prefix /path/to/installation --release PREVIOUS_RELEASE_ID --review TOKEN
python3 install.py status --prefix /path/to/installation
```

Rollback verifies the installed files and the exact retained release ID, binds
review to the current manifest, and switches the active release atomically under
the installer lock. The newer installer is needed because older installers may
refuse modules introduced by later releases. The operation leaves both release
trees and all project state in place. Review project-state compatibility
separately before rolling back across a schema or project-template change.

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

## Recover an interrupted uninstall

Uninstall now requires a private installation prefix and writes a private,
user-owned `.agentharbor-uninstall.json` before deleting any managed file.
The journal records the exact original manifest, not project data. It remains
until all owned removals and directory updates have completed durably.
While it exists, ordinary status/update/uninstall refuse rather than guessing.

From the reviewed source checkout:

```sh
python3 install.py preview --operation recover-uninstall --prefix /path/to/installation
python3 install.py apply --operation recover-uninstall --prefix /path/to/installation --review TOKEN
```

Preview writes nothing. It verifies the original journal/manifest, every remaining
managed file, path confinement, private ownership and the original installation
prefix. Missing managed files are accepted only with this journal. A missing
manifest after its reviewed removal is also recoverable. The review binds the
exact journal, manifest presence and remaining file set; another interruption
requires a fresh preview. Apply repeats the proof under the installer lock and
removes only checksum-matching manifest-owned files. Unknown files, independent
project state and unregistered release directories stay. A second interruption
keeps the journal for another review.

Changed surviving files, changed manifests, symlinks, linked/public journals,
relocated installations and malformed/absent journals are refused and preserved.
Legacy partial uninstalls have no recorded recovery authority. This feature
finishes a reviewed uninstall; it does not reconstruct a usable executable or
stop jobs. Finish running jobs before uninstalling. Other tools ignoring the
cooperative lock are outside the isolation contract.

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

Use the reviewed `--operation rollback --release PREVIOUS_RELEASE_ID`
procedure above with the current installer. Confirm the active runtime with
`status`. Preserve the project and do not open newer task contracts for writing
with older clients. Recovery after interrupted installs is described above.

## Use only what you need

No module requires the others. Without `init`, a repository can use
`githooks install` and `secrets scan`, `audit host`, `updates`, `agents`,
`doctor`, `inventory scan`, `context measure` and `gate`. Resource Guard and the
host watch need only `guard init` for the Unix user. Tasks, workspaces, the work
cycle, handoffs, cleanup, checkpoints, the web panel and the MCP task tools need
`init` (or `onboard` for an existing project) and say so when it is missing;
none of the standalone commands creates `.agentharbor/`.
`tests/selective_walkthrough.sh SOURCE` checks this in CI.



## Reproducible installed-release upgrade proof

`tests/release_upgrade.py` uses the checksum-pinned source-only 0.1.0 fixture
documented in [test fixtures](../tests/fixtures/README.md). It contains only
installer/runtime/templates, without Git history or operational data, and works
from a repository with one initial commit. A full-history private checkout can
reproduce the same bytes from the historical tag; the same checksum is required.
The runner never fetches or changes tags.

```sh
python3 -B tests/release_upgrade.py --output /absolute/new-report.json
python3 -B tests/check_release_upgrade_report.py --report /absolute/new-report.json --candidate EXACT_40_CHARACTER_SHA
```

The runner installs that exact release into synthetic private prefixes, creates
retained task/dependency/review state, custom configuration and owner instructions,
and separately initializes synthetic Guard state. It then proves normal executable
update and an actual child exit after complete staging but before manifest commit.
The old launcher remains usable. A blind update apply refuses the unregistered
release; exact-reviewed `recover-update` adopts it while retaining the old release.

Both paths preserve every project byte during executable update, independent
Guard state and unknown operator notes. The updated installed CLI executes
`tasks show ID` on the original task. A separate reviewed project-template upgrade
then updates managed skills while preserving owner-edited instructions, configuration
and database bytes. Executable update alone never merges project templates.

Content-addressed release identities prove an actual executable switch,
independently of the displayed version string.
The dedicated Release upgrade workflow repeats both paths on Python3.11-3.13 with
the source fixture and original JSON artifacts. Its report checker rejects
wrong candidate/source/baseline, incomplete scenarios, missing preservation proof
or wrong active/orphan release identity. CI provenance is verified separately.
No real installation, project, service, secrets or model sessions are touched.
The injected exit is not a power-loss, corrupted-core-state or general restore proof.
