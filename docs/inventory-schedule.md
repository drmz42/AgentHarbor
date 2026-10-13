# Optional periodic inventory

`inventory observe` maintains one private `.agentharbor/inventory/observation.json`
cache. It replaces only a valid owned AgentHarbor observation; unknown files,
links and unsafe permissions are refused. Interrupted replacement preserves the
previous observation. This generated cache is not a recovery point: use
`inventory scan --save` for immutable retained snapshots.

The cache never applies facts to the reviewed registry. Use `inventory preview`
and `inventory apply --snapshot PATH --review TOKEN` separately. A newer
observation invalidates the older registry review. Collection remains bounded,
local and metadata-only; unavailable adapters remain explicit.

## Generate and review a schedule

```sh
python3 agentharbor.py --project /absolute/project inventory-schedule preview --minutes 60
python3 agentharbor.py --project /absolute/project inventory-schedule apply --minutes 60 --review TOKEN
```

Preview returns both user unit files and a token binding executable paths,
source fingerprints, project and interval. Apply writes a new private directory
under `.agentharbor/inventory/schedules/`; it never overwrites an existing
generation or installs, links, enables or starts any unit. Partial generations
remain for inspection after write failure. Different generations are retained;
do not activate two schedules for the same project.

The generated oneshot invokes the shared per-user Resource Guard with 25% CPU,
256 MiB memory, 64 PIDs and a 90-second payload runtime. Review and tune the
per-user Guard policy before activation; initialize it once with `guard init`.
Advanced setups may pass `--guard-state-dir PATH` to both preview and apply,
using the same shared queue for all participating projects and jobs. Separate
queues do not coordinate aggregate admission.
Guard admission may defer a run, and absent cgroup enforcement fails closed.
The next timer interval retries; failed and unconfirmed jobs remain visible.
This does not protect arbitrary existing processes or guarantee full inventory
completion in 90 seconds. The wrapper has a separate 120-second timeout.

The timer runs initially after one minute and repeats every 5–1440 minutes
after unit activation. It requires a running user manager. No reboot persistence,
linger change, privilege expansion or host daemon is configured. Unit argument
quoting handles spaces, quotes, dollars and percent specifiers without a shell;
control characters are refused. See the official
[service execution contract](https://github.com/systemd/systemd/blob/v254/man/systemd.service.xml)
and [monotonic timer contract](https://github.com/systemd/systemd/blob/v254/man/systemd.timer.xml).

## Operator activation on their own VPS

Keep the generated directory and its executable release paths; moving, updating
or uninstalling them requires reviewing a replacement schedule. For an installed
immutable release, generate units from the exact active executable rather than
a mutable development checkout. Once prerequisites and unit contents are reviewed:

```sh
systemd-analyze --user verify /absolute/generated/NAME.service /absolute/generated/NAME.timer
systemctl --user link /absolute/generated/NAME.service /absolute/generated/NAME.timer
systemctl --user enable --now NAME.timer
systemctl --user status NAME.timer NAME.service
```

Replace NAME and paths with the preview's exact files. Stop future observations
with `systemctl --user disable --now NAME.timer`; inspect an already running
service and Guard reservation separately. Preserve collected snapshots and
reviewed registry data. These commands are operator instructions, not automatic
activation. The repository's local proof covers cache preservation, generation
and unit syntax; end-to-end scheduled operation requires disposable acceptance.
