---
name: agentharbor-inventory
description: Collect and review local VPS metadata with AgentHarbor and maintain verified project/service facts; exclude secret discovery, remote probes and operational changes.
---

Read the relevant inventory/service/project owner, not all server docs. Prefer `inventory scan --save` with explicit roots; include local containers only when needed. Default output is compact. Snapshots and registry are private and excluded from Git.

Preview the exact snapshot and inspect omitted counts before `inventory apply --review TOKEN`. The token covers the entire update and is not owner permission. Changed baselines refuse apply; review again instead of bypassing the guard.

Unavailable/partial adapters or changed scopes preserve unseen records. Missing marks do not authorize deletion. Preserve annotations. Purpose, installer, owner and health stay unknown until verified; never infer them from names. Update human registries only with accepted facts. Do not collect environment files, keys, database contents, logs, command lines or remote-host inventories.
