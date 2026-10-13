# Artifact registry

Register runtime records through `artifacts register`. Record durable artifact rules here. Neither a registry row nor a reproducible label permits removal.

| Class | Path | Authority | Owner | Retention | Release condition | Discovery |
| --- | --- | --- | --- | --- | --- | --- |

Project `.agentharbor/state.sqlite3` owns local tasks, events and lifecycle metadata. It is private local state, excluded from Git by init for Git projects. Retain while the project is active; back up before later schema upgrades. Credentials and player/customer data do not belong here.

`.agentharbor/inventory/` contains private observed snapshots and the reviewed registry, discovered through `inventory status` and snapshot receipts. Retain while active; no automatic pruning. Snapshots bind content by digest and the registry preserves human annotations. These observations are not backup proof or permission to change services.
