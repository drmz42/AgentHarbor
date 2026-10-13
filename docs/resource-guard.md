# Resource Guard — alpha.2

Resource Guard is an opt-in command launcher, not an installed host-wide watchdog. It creates transient **user** services only for commands explicitly enrolled with `guard run`. Requirements: Linux, Python 3.11+, systemd 254+, cgroup v2, an already available user systemd manager, and CPU/memory/PID controllers that really apply to the created service. No sudo, system-service changes, automatic lingering or unrestricted fallback.

## Setup

```sh
python3 agentharbor.py guard init
python3 agentharbor.py guard status
python3 agentharbor.py --project /absolute/path/to/project guard run --cpu-percent 50 --memory-mib 256 --pids 128 --runtime-seconds 30 -- python3 -c 'print("bounded job")'
```

Default state: `~/.local/state/agentharbor/guard/`, owned by the current Unix user, mode 0700. All participating projects should use this same directory. To use an explicit directory, put `--state-dir PATH` after `guard` and before `init`, `status`, `run` or `reconcile`. A separate directory forms a separate queue and does not share budgets.

Init creates private `policy.json` and schema-v1 `queue.sqlite3`. It refuses existing directories. Preserve state while queued/running/review-held jobs exist. Queue records contain IDs, unit names, limits, local process identity and state; they do not persist command arguments or job output. There is no automatic history pruning in this alpha.

## Admission policy

| Setting | Default | Meaning |
| --- | --- | --- |
| `max_jobs` | 2 | Maximum simultaneous launching/running/review-held jobs |
| `reserve_memory_mib` | 512 | Memory left outside enrolled job budgets |
| `cpu_budget_percent` | 75 | Combined job CPU quota as a percentage of effective CPU capacity |
| `max_load_per_cpu` | 1.0 | Admission refuses when host load/effective CPU exceeds this value |
| `default_memory_mib` | 256 | Per-job hard memory cap |
| `default_cpu_percent` | 50 | Per-job CPU quota; 100 means one CPU, not the whole VPS |
| `default_pids` | 128 | Per-job task/thread limit |
| `default_runtime_seconds` | 600 | Per-job lifetime limit |

Defaults are conservative examples, not universal sizing recommendations. Review `policy.json` against your machine and workload. Requests are checked against available memory, all ancestor memory limits, CPU affinity/ancestor quotas, existing job budgets, load and queue order. Memory reserve is an admission budget, not kernel protection for arbitrary system services. Host load can include unrelated workloads and may conservatively defer container jobs.

`--wait-seconds N` waits at most N seconds (0–3600) in FIFO order. Default 0 cancels immediately if admission is unavailable, returning exit 75 with a reason. Waiting does not create a background daemon. If the head ticket cannot fit its budget, later tickets wait until it is admitted, times out or its never-launched waiter exits.

## Execution and failure

The launcher requests `CPUQuota`, `MemoryHigh`, `MemoryMax`, zero swap, `TasksMax`, `RuntimeMaxSec`, group-scoped termination and group OOM handling. A gate inside the transient service checks actual `cpu.max`, `memory.max`, `memory.swap.max` and `pids.max` before exec. Missing or weaker limits refuse the payload with exit 78. No shell is used; environment expansion in command arguments is disabled. Commands needing secrets should obtain them through their own approved mechanism, not command-line arguments or queue records.

Job stdout/stderr stream to CLI stderr; the final receipt is JSON on stdout. The CLI propagates the job return status when its completion is confirmed. Negative signal statuses become CLI exit 1. Unsupported backends fail before enrollment; they never run the command without limits.

A lost/interrupted runner or unconfirmed result preserves a `needs-review` reservation. `guard status` shows it. `guard reconcile ID` releases only after the original runner is proved gone and the exact enrolled unit is loaded and inactive/failed. An absent/collected unit alone is insufficient for reconciliation because launch completion is unknown. These ambiguous holds require operator investigation; no force-release, process kill or direct database editing command is provided.

The queue is a cooperative per-user coordinator. Commands sharing that user can deliberately bypass it or manipulate their own cgroups. No workload outside AgentHarbor is claimed to be constrained. A continuously installed multi-user pressure-monitoring service remains future work.

## Validation evidence

Disposable tests verify FIFO/concurrent admission, budgets, ancestor cgroup accounting, actual-limit gate refusal, literal arguments, backend refusal and interruption preservation. A local read-only gate smoke requested limits absent from the existing cgroup and returned 78 without executing its payload. systemd responses are fixtures; this candidate has **not** run live CPU/OOM/PID stress workloads under a real user manager. Real enforcement acceptance on a disposable Linux host is required before treating this as a proven VPS protection service.

Primary contracts: [systemd-run source documentation](https://github.com/systemd/systemd/blob/main/man/systemd-run.xml), [Linux cgroup v2 documentation](https://www.kernel.org/doc/html/latest/admin-guide/cgroup-v2.html).
