# Workspace retention maintenance — 2026-10-14

Workspaces now require a concrete purpose and can link to a task owned by their
creator. Completion checks every linked workspace: terminal disposition,
unchanged Git identity/lock, clean retained source, explicit local retaining
reference, classified artifacts and bounded review dates. Retention preserves
existing holds across recovery and resume; a hold cannot become disposable by
changing its label. Resolved artifacts require evidence and an absent path.

Workspace and project artifact records carry dependency, review owner, release
condition and review date. Optional project artifact metadata is preserved by
checkpoint backup and protected during restore without changing legacy columns.
Ignored output without classification blocks completion. Recipes remain text;
these commands never execute recipes, delete folders or release locks implicitly.

The local audit joins task purpose/status, locks, active scopes and review dates.
Saving uses two fixed private files: report at most 1 MiB, status at most 4 KiB.
Incomplete or oversized enumeration preserves the previous complete report.
No scheduler, service or remote authority is installed by this maintenance.

Validation: 351 native tests, beginner walkthrough and selective installation
passed in disposable synthetic projects. New regressions cover missing purpose,
owned task links, held completion, unclassified output, hold preservation,
retention dates, report bounds and checkpoint preservation. Runtime acceptance
also requires source-bound private CI; shared-host systemd fixtures were not run.
This is unreleased maintenance; the existing private version tag is unchanged.
