# Keeping an orchestrator agent responsive

An *orchestrator* is a long-lived interactive agent session (for example one you
drive from a phone) that starts *workers*: agent CLI runs, browsers, dev servers,
package installs and test suites. This guide records a failure mode seen on a
shared single-disk VPS and a small set of habits that prevent it. It is
guidance only: AgentHarbor adds no code, service or host change for it.

## Symptom: the orchestrator looks dead, but did not crash

The session stops answering and the remote client shows it as disconnected for
hours. The service is still `active` with the same main PID. Nothing was killed.

Cause: workers started from the orchestrator inherit its cgroup, so they share
its memory limit. When they grow, the whole group sits at `memory.high` and
swap fills. On one disk, swap-in competes with every other read and write, so
every process, including the orchestrator, spends its time waiting in
uninterruptible I/O. It is a slow stall, not a crash, and a restart destroys the
state you wanted to keep.

## Diagnose before restarting

For the orchestrator's cgroup (cgroup v2), read:

- `memory.pressure` (`some`/`full` averages above a few percent for minutes);
- `memory.events` (`high` count rising; `oom`/`oom_kill` stay 0 in this failure);
- `memory.current` against `memory.high` and `memory.max`, and
  `memory.swap.current` against `memory.swap.max`;
- `/proc/pressure/io` and processes in state `D`.

Confirm the service identity (main PID, start time) first. Restart only when
the evidence shows a real crash or a deadlock that pressure does not explain.

## Habits that prevent it

1. **Separate workers from the orchestrator.** Run workers in a sibling cgroup
   slice with its own memory, CPU and task caps, not under the orchestrator's
   service. Use a slice name without a dash: in systemd a dash creates an
   implicit parent slice that carries none of your settings.
2. **Give the orchestrator priority.** Higher `CPUWeight`/`IOWeight` and a
   `MemoryLow` reservation, with the workers' weights lower. Weights only act
   under contention, so they cost nothing when the host is idle.
3. **Admit workers through a guard.** A launcher that limits concurrent
   workers (slots), refuses to start when load or free memory is poor (exit 75
   means "busy, retry later"), bounds each run with `RuntimeMaxSec` and, when
   the run ends, stops leftover children such as browsers and dev servers.
   [`guard run`](resource-guard.md) already provides per-user admission and
   limits for jobs of the user who owns the manager; a system-level slice is
   operator-owned configuration for workers run as another user.
4. **Pause instead of kill.** Freezing the workers' slice (`systemctl freeze`
   and `thaw`, the cgroup freezer) stops all of them without losing state and
   returns CPU and memory pressure immediately. Some agent CLIs ignore SIGINT in
   non-interactive mode; check your tool and use SIGTERM for a clean stop.
5. **Make workers resumable.** Record each worker's session ID in a file so a
   stopped worker continues with a short follow-up message instead of
   starting over.

## Limits of this guidance

- Frozen workers keep their open network connections; remote APIs may time out
  and the worker must handle that after `thaw`.
- Caps cannot help if the orchestrator itself is the large process.
- Values such as 4 GiB, two worker slots or a load limit of 4 came from one
  six-CPU, 16 GiB host and are examples, not sizing advice. Measure your own
  host before copying them.
- This was observed on one host; real-load behaviour of the fix was not yet
  measured when this was written. It is not a security boundary: any user with
  enough privilege can move processes between cgroups.
