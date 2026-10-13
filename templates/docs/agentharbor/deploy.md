# Deploy recipe

Advisory template; replace every "not recorded" before an agent deploys. Production deploys need the owner's approval listed in AGENTS.md.

- Target and URL: not recorded.
- Build and release command (takes an exact commit SHA): not recorded.
- Rollback command (previous verified SHA): not recorded.
- Health checks: `agentharbor gate --url URL[=STATUS]` for each public endpoint.

## Steps

1. Pick an exact pushed commit SHA; never deploy a branch name or a dirty tree.
2. Run the project's checks for that SHA and `agentharbor secrets scan --staged`.
3. Pre-gate: run the health checks. If they already fail, stop and report; do not deploy into an incident.
4. Record the currently running SHA as the rollback target.
5. Deploy the exact SHA.
6. Post-gate: run the same health checks once.
7. If the post-gate fails and the pre-gate passed: roll back to the recorded SHA, re-run the gate, open an incident with `cycle incident-open`.
8. Record SHA, gate results and outcome in the task review evidence.
