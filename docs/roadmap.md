# Roadmap

## 0.1.0-alpha.1 — foundation

Working local task transactions, locked worktrees, artifact metadata, instruction/skill/registry templates, documentation budgets, bounded host/service discovery and advisory resource thresholds.

## Before 0.1.0

- Existing-project onboarding with reviewed merges; beginner-oriented installer and upgrade/uninstall contracts.
- Task web panel with scoped authentication and acceptance evidence; crash/retry and recovery improvements.
- Workspace lifecycle, overlap preflight, exact retention owners/review dates and guarded release.
- Cleanup discovery with independent Git/process/lock/path revalidation; destructive modes require disposable preservation tests and explicit opt-in.
- Full VPS metadata inventory via explicit adapters: services, timers, mounts, package/tool versions and configured project roots. Report partial coverage, review diffs before populating registries, and exclude credentials, data contents and arbitrary filesystem crawling.
- Resource guardian: configured CPU/RAM/PID limits for AgentHarbor jobs, reserved system capacity, admission queue, pressure monitoring and optional systemd/cgroup v2 integration. Limits apply only to enrolled workloads; no arbitrary process killing or claim of protection from every host overload.
- Factual registry drift checks with timestamps/evidence, skill integrity and scoped validation evidence reuse.
- Portable installation/recovery checks on a clean disposable Linux environment.

## Version policy

Development tags: `v0.1.0-alpha.N`. Stable patch releases fix defects; minor releases add features. Before 1.0, incompatible contract changes must still be documented with migration guidance. Git tags and GitHub Releases are created for reviewed exact candidates; a version string alone is not a release.
