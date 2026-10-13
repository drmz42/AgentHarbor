---
name: agentharbor-resources
description: Launch explicitly authorized heavy jobs through AgentHarbor Resource Guard, or inspect its admission queue; exclude unrelated processes and host service reconfiguration.
---

Use one per-user guard directory across participating projects. Read `guard status` and the configured policy before a heavy job. Launch through `guard run` with suitable CPU, memory, PID and runtime caps; a CPU quota of 100 means one CPU. Exit 75 means deferred/unconfirmed, not completed work. Never retry through an unrestricted launcher to bypass admission.

Missing cgroup enforcement refuses execution. Interrupted launches retain their reservation. Use `guard reconcile ID` only for the exact completed unit with its runner gone; ambiguous absence remains a hold. Do not change other processes, user-manager configuration, privileges or live services as part of queue recovery. Record actual checks, not assumed protection or token savings.
