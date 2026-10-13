# Inventory owner

Machine observations live privately in `.agentharbor/inventory/`; human documentation owns purpose, owner, source, installer, checks and permitted actions.

Use `inventory scan --save` with explicit project roots and optional local container metadata. Preview the returned snapshot. Its token binds the entire update, even when displayed changes are bounded; use `--full` when needed. Apply only within existing owner authority.

Partial/unavailable scans and changed scopes preserve unseen records. Complete same-scope absence marks records missing without deleting them. Timestamps do not prove facts remain current. Missing flags never authorize cleanup or service changes.

Directory mode is 0700 and files 0600. Retain snapshots/registry while active; never commit them or put secrets into annotations. Discover with `inventory status`. Preserve annotations and move only verified, appropriate facts into human documentation.
