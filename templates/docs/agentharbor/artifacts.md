# Artifact registry

Register runtime records through `artifacts register`. Record durable artifact rules here. Neither a registry row nor a reproducible label permits removal.

| Class | Path | Authority | Owner | Retention | Release condition | Discovery |
| --- | --- | --- | --- | --- | --- | --- |

Project `.agentharbor/state.sqlite3` owns local tasks, events and lifecycle metadata. It is private local state, excluded from Git by init for Git projects. Retain while the project is active; back up before later schema upgrades. Credentials and player/customer data do not belong here.
