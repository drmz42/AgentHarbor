---
name: agentharbor-maintenance
description: Inspect AgentHarbor artifact preservation and local resource pressure; use for storage or overload diagnosis without automatic deletion or service changes.
---

Use `cleanup discover --limit 20` for bounded registered-path sizes, sensitive/mount/symlink markers, Git/workspace protection and positive cwd/fd process observations. Missing processes and incomplete visibility never prove inactivity; every record remains ineligible for deletion.

Start with `cleanup preview` for registered artifact policies or `resources` for advisory host pressure. Both are read-only. Removal is a separate opt-in owner step: `cleanup preview-delete --path P --owner O` checks one registered reproducible artifact and returns a review token only when every preservation check passes; `cleanup delete` moves it to private trash (`cleanup trash`, `cleanup restore --id N`); purge is a second reviewed step after 24 hours. Never request or apply a token the owner did not approve; this skill grants no remediation authority.

Read only the relevant artifact/service registry row. Preserve unknown paths, unfinished source, credentials, data and recovery evidence. Inventory and metadata never authorize cleanup. Report inaccessible metrics as unknown. Operational remediation follows the project owner's authority and recovery requirements.
