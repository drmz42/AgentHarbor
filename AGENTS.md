# AgentHarbor source work

- Source, tests and release evidence live in this repository. Read `README.md`
  and only the relevant `docs/` owner; `docs/tasks/AH-PROJECT-001.md` records
  unfinished v0.1 acceptance. A pushed commit/version string is not a release.
- Work in isolated Git workspaces and preserve unrelated changes. Fetch the
  allowed source base, review ancestry, commit focused paths and push exact
  candidates without force/history rewrite. Coordinate overlapping agent scopes.
- Validate changed runtime contracts with disposable synthetic projects; run
  `python3 -B -m unittest discover -s tests -q`. Root/config/database/template
  preservation and interruption recovery need targeted evidence. Keep original
  private CI artifacts outside Git and record source/checker hashes in safe summaries.
- Systemd/kernel acceptance requires a disposable environment and its explicit
  acknowledgement. Never launch those destructive fixtures on a shared project
  host or stop unrelated services. Do not weaken gates to get a green result.
- Credentials remain in operator-owned private configuration. Use the operator's
  approved helper to consume them internally; never copy token/key values into
  prompts, agent packets, output, logs, Git or other profiles. API write/publication,
  account/privilege changes, real-data deletion and paid actions need owner authority.
- Maintainer coordination on HeroLoop is owned by the private working repository's
  `docs/game/agentharbor-project.md` under its own `AGENTS.md`. That owner maps the
  shared Codex/Claude task, approved read-only Actions route and host restrictions.
  This generic source repository contains no machine-specific credential locations.
- Codex owns installer/recovery safety integration and source-bound acceptance.
  Claude's committed checkpoint restore contribution is preserved and integrated;
  its conflicted workspace stays untouched. Coordinate overlapping paths and
  review the exact combined input.
