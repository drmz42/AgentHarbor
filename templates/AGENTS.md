# Project agent contract

This starter must be adapted to the project owner's rules. It grants no access or deployment authority.

## Route with minimum context

- Exact task lists: run AgentHarbor `tasks list`; do not load unrelated documentation.
- Known-path diagnosis: read that owner first. Other work: read the relevant row in [the project map](docs/agentharbor/project-map.md).
- Read unchanged instructions once. Load only the skill needed for the task.
- Search source with `rg`, excluding generated output, dependencies, logs and backups.
- Batch independent reads and search large files before reading only relevant sections.
- Keep command output bounded; quiet success and useful failure evidence.

## Work and preserve

- Confirm scope, source base and existing changes before editing. Preserve unrelated work.
- Use isolated worktrees for parallel source work. Locks coordinate cooperative workers; they are not a security sandbox.
- Before editing, reserve explicit paths with workspace `preflight` through the same coordinator project as other agents. Conflicts and stale bases require review.
- Record workspace `retain` or `ready` with owner, dependency, release condition and review date before handoff. Reviewed release only unlocks; it grants no deletion authority.
- Claim tasks through the CLI. Give new tasks a `why` and a `success` check; large or risky work gets a spec first. Record review evidence, then complete only work whose acceptance checks passed. Failures get an incident review that ends in a follow-up task or decision; see the cycle skill.
- Register outputs with a reproducibility recipe or a concrete owner and release condition.
- Never infer deletion permission from age, size, a stopped process or metadata alone.
- Keep credentials, private configuration and user data out of Git, logs and task text.
- Do not change live services, privileges, exposure, costs or external publication without the owner's applicable authorization.

## Validate and maintain

- Run checks appropriate to changed behavior. Reuse passing evidence only when the checker, relevant inputs and environment match.
- Update mapped owners and registries in the same change that adds or changes their responsibility.
- Run AgentHarbor `docs check`; keep detailed conditional guidance outside this file.
- Label unknown facts and unmeasured token savings. Documentation checks do not prove runtime health or readiness.
- Before interruption, preserve the exact source state, verified checks, blockers and next step in [a handoff](docs/agentharbor/handoff.md).

## Project-specific authority

Not inventoried: owner, permitted environments, release approvals, data recovery rules and validation commands. Fill these from owner instructions and verified evidence before operational changes.

- Workspace work needs a concrete purpose and its claimed task ID when applicable. Register ignored outputs, record retain/ready and run workspace finish-check before ending. Task completion checks every linked folder; dates never authorize deletion. Use the workspace skill for the exact CLI route.
