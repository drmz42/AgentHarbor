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

## Journaled recovery before dispatch

New `guard run` tickets record an additive schema-v1 `dispatch_state` journal.
Admission moves `queued-v1` to `reserved-v1`; a FULL-synchronous transaction
commits `dispatching` immediately before invoking the launcher. Historical
rows migrate to `unknown` only on a new run, never on status or recovery preview.
A crash before dispatch therefore has positive evidence that this Guard never
attempted the payload. A crash after that boundary remains uncertain even when
its systemd unit has been collected.

```sh
agentharbor --project /path/to/project guard --state-dir /private/guard preview-recover JOB_ID
agentharbor --project /path/to/project guard --state-dir /private/guard recover JOB_ID --review TOKEN
```

Preview writes nothing. It requires a journaled `reserved-v1` hold in
`launching`/`needs-review`, an exact enrolled unit identity, original runner
proved gone, and successful systemd proof that the unit is absent and inactive.
A reused PID with a different boot/start identity is not the original runner.
Any unreadable identity, manager failure, loaded/active/failed unit, legacy
unknown phase or already-dispatching row remains held without a review token.
The token binds the private queue directory, current Unix user, entire selected
row and policy. Apply rechecks inside a SQLite write transaction and cancels
only that never-dispatched reservation. It sends no signals, changes no units,
does not delete queue history and never retries or launches the payload.
Changed proof or review refuses. Other held launches still use the stricter
`reconcile` loaded-inactive proof or manual owner investigation.

This is a cooperative user-owned journal, not authentication or a sandbox.
Direct database edits/old external code bypassing the protocol are outside its
contract. Existing services and unknown workloads are never stopped. Ten
preservation/interruption regressions and a disposable real-systemd child-exit
scenario cover the new boundary; exact source-bound CI acceptance is separate.

The queue is a cooperative per-user coordinator. Commands sharing that user can deliberately bypass it or manipulate their own cgroups. No workload outside AgentHarbor is claimed to be constrained. A continuously installed multi-user pressure-monitoring service remains future work.

Workers that share an interactive orchestrator's cgroup can starve it; see [orchestrator isolation](orchestrator-isolation.md) for the separation habits.

## Validation evidence

Disposable tests verify FIFO/concurrent admission, budgets, ancestor cgroup accounting, actual-limit gate refusal, literal arguments, backend refusal and interruption preservation. A local read-only gate smoke requested limits absent from the existing cgroup and returned 78 without executing its payload.

Real kernel acceptance on 2026-10-13 passed four scenarios in unprivileged, network-disabled, read-only-source Docker containers: a weaker-limit gate refused its payload; CPU quota allowed 0.751 CPU seconds in 3.001 wall seconds with 30 throttled periods; a 16-task cap refused the 16th additional thread; and a 64 MiB cap produced confirmed container OOM with exit 137. See [checksum-bound evidence](evidence/README.md).

The Docker evidence proves the gate and kernel controls used by the module; it does not itself exercise the systemd launcher or user-manager lifecycle. Separately, the owner supplied a successful seven-case systemd CI log for candidate `329d10f`; see [the observed CI summary](evidence/systemd-ci-summary-20261013.json). It confirms the integration scenario completed on the disposable runner. The detailed original CI artifact is not yet archived. Neither scope implies a continuously installed host-wide VPS protection service. No application VPS unit or existing service was changed.

## Reproduce kernel acceptance

Use a disposable Linux Docker environment with cgroup v2 and the digest-pinned Python image already available. Docker access is required; the runner itself creates no privileged containers and uses no host network.

```sh
python3 tests/kernel_acceptance.py \
  --image python@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1 \
  --candidate 739cfd319a08e03d1c83ac1fa44d3ffc2ba188a9 \
  --output /absolute/path/to/new-acceptance.json
```

Each fixture has 0.25 CPU, 64 MiB memory, no swap and a 16-task cap. Individual Docker operations have timeouts. The runner checks its exact container ID and producer label before stopping/removing only its fixtures. It refuses to overwrite evidence. Failures preserve a bounded report and exit nonzero. The intentional OOM affects the bounded disposable container, not arbitrary host workloads.

Primary contracts: [systemd-run source documentation](https://github.com/systemd/systemd/blob/main/man/systemd-run.xml), [Linux cgroup v2 documentation](https://www.kernel.org/doc/html/latest/admin-guide/cgroup-v2.html).

## Full systemd acceptance

The separate [Systemd acceptance workflow](../.github/workflows/systemd-acceptance.yml) runs on a disposable GitHub-hosted Ubuntu 24.04 runner. It starts that runner's existing user manager, uses a private test queue and synthetic project directory, and runs the real `guard run` CLI. It never connects to application hosts, requires no repository secrets, has repository read permissions only, and installs no persistent service on an application VPS.

The scenario checks literal arguments, actual CPU throttling, PID refusal, exact-unit journal-confirmed OOM, runtime expiry, serialized admission/defer and interruption preservation. Jobs are limited to 25 percent of one CPU, 64 MiB, 16 tasks and a short runtime. Cleanup inspects only exact fixture unit identities recorded in its private queue, stops only those units if still active, and retains the fixture if cleanup cannot be verified.

The workflow uploads a bounded JSON report as `systemd-acceptance-<candidate SHA>` with 14-day retention. Download and review it from GitHub Actions, verify candidate/guard/CLI/runner hashes, retain the original report privately and index source-safe checksums under `docs/evidence/` before relying on it after artifact expiry. A green unit-test workflow alone is not systemd acceptance. Failure reports explicitly identify failed acceptance and preserve completed-case evidence; they must not be relabelled as passing.

For a downloaded report, use the read-only compatibility checker:

```sh
python3 tests/check_systemd_report.py --report /path/to/report.json --candidate FULL_40_CHARACTER_CANDIDATE_SHA
```

It rejects a wrong candidate, changed guard/CLI/runner, missing cases, unconfirmed fixture cleanup, missing OOM evidence and unconfirmed limits. Compatibility is not proof of provenance: separately verify the actual private Actions run and original artifact. Synthetic validator test fixtures are not acceptance evidence.

For an independently prepared **disposable** Linux host with its user manager already available:

```sh
python3 tests/systemd_acceptance.py --disposable-host --output /existing/directory/new-report.json
```

This command deliberately creates transient user services, induces OOM inside its own limited unit, kills its exact interrupted CLI fixture and may stop its own remaining units. It must not be run on a shared application VPS without that host's operational gates and authorization. The flag is explicit acknowledgement, not evidence that a host is disposable. The successful CI log summary is recorded; the original full-systemd JSON report still needs archival and compatibility checking.

## Inactive controller interfaces

A normal systemd coordinator can run in a leaf with CPU/memory controllers
not enabled by its parent. Admission accepts an absent local max interface
only after readable `cgroup.subtree_control` and `cgroup.controllers` both prove
the corresponding controller inactive. It continues through every ancestor and
keeps all finite ancestor/namespace bounds. Enabled-but-missing interfaces,
permission failures or unavailable proof still refuse admission. The payload
gate remains stricter: real enrolled jobs must expose and satisfy every requested
CPU/memory/swap/PID limit before execution. See the [kernel controller
distribution contract](https://docs.kernel.org/admin-guide/cgroup-v2.html#controlling-controllers).
