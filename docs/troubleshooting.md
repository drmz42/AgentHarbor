# Common problems

| Symptom | What to do |
| --- | --- |
| `agentharbor: command not found` | Use the absolute launcher printed in the installation guide. No PATH or shell-profile change is made automatically. |
| Python syntax/import error | Check `python3 --version`; use Python 3.11+. Keep all runtime modules from the same reviewed source. |
| Git asks for an author identity | Set your own Git name/email under your normal project policy, then retry the practice commit. |
| `init` refuses existing files | Use `onboard preview` for an unconnected existing project. If `.agentharbor` already exists, inspect its tasks/doctor and recovery state; do not initialize over it. |
| Task missing or title belongs to another app | Stop and verify the absolute `--project` directory and task ID. Task state is local to that coordinator, not automatically shared across projects/servers. |
| Task already claimed | Contact the recorded owner. Only its cooperative owner can release the task with a reason; there is no force-claim. |
| Workspace preflight refuses | Check exact repository/base, clean files, recorded lock/owner and overlapping edit reservations. Preserve source and arrange a handoff; do not remove another agent's lock. |
| `tasks done` reports unfinished workspaces | Commit/preserve source, classify ignored artifacts and satisfy every linked workspace completion contract in [workspaces](workspaces.md). |
| Review token is stale | Preview again and inspect the changed plan. Apply must use the same source, target and exact review. |
| Update/uninstall refuses changed managed files | Preserve those files and inspect the original source and manifest. Use explicit [installer recovery](installation.md) for a supported interrupted operation. |
| Guard cannot find a user manager/controller | Basic tasks/docs still work. Guard needs systemd 254+, a reachable user manager and usable cgroup v2 controllers; see [Resource Guard](resource-guard.md). Do not enable host services merely to silence the error. |
| Long-lived agent session stops answering but its service is still active | Do not restart yet. Check cgroup `memory.pressure`, `memory.events` and swap use; see [orchestrator isolation](orchestrator-isolation.md). |
| Browser cannot reach the task panel remotely | The panel binds loopback. Use the documented SSH tunnel and private project token in [web panel](web-panel.md). Do not expose it by changing the bind address or adding a public proxy. |

Commands normally return JSON; use the exit status as well as the message.
Guard jobs have their own completion/defer statuses, documented in [CLI](cli.md).
Keep a report of the exact command, version and redacted error when asking for
help. Do not include `.agentharbor` databases, web tokens, credentials, real
inventory dumps, private host paths or user data in a public issue.

The walkthroughs exercise synthetic disposable projects. Systemd stress fixtures
require a disposable host and explicit acknowledgement; never run them on a
shared application server. A successful unit suite alone is not evidence for
real hosting, backups, systemd acceptance or multi-project security isolation.
