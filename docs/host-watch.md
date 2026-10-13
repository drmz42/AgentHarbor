# Host pressure watch

Optional continuous protection for a shared VPS, built on Resource Guard. It
needs an initialized Guard directory (`guard init`) for the same Unix user.

- `watch [--state-dir DIR] sample` reads available memory, swap use, load per
  CPU, root disk free space and kernel pressure (PSI `some avg60` for memory and
  CPU). Thresholds live in `DIR/watch.json` (defaults: 512 MiB available, 80 %
  swap, load 1.5 per CPU, 1024 MiB disk, PSI memory 20 %, PSI CPU 80 %).
- `trigger_samples` consecutive breaches set a hold; `clear_samples` calm samples
  clear it. While the hold is fresh, Guard defers new enrolled jobs with reason
  `host-pressure-hold` (exit 75). A hold older than three intervals is treated as
  stale and ignored, so a stopped watcher never blocks work.
- Breaching samples record the five largest processes by resident memory (name,
  user, PID, MiB only). Nothing is killed, throttled or reniced.
- `notify_project` in `watch.json` sends one opt-in `pressure` notification per
  hold or clear transition through that project's private webhook.
- `watch status` shows the current state; `DIR/watch-log.jsonl` keeps the last
  288 samples (a day at five minutes).
- `watch schedule-preview --minutes N` and `watch schedule-apply --minutes N
  --review TOKEN` write a user service/timer pair for review. They are never
  linked or started automatically; the result prints the activation command.

Scope: the hold protects new Guard jobs of this user. Jobs started outside
Guard, other users and already running work are not controlled. Several users
on one host each run their own watch, or a host owner runs one under a shared
operator account. Real-systemd acceptance covers hold, deferral, unit
verification, clear and admission.
