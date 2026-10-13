---
description: Connect a project to AgentHarbor through a short owner interview
argument-hint: "[project path]"
---

Project: $ARGUMENTS (default: current directory). Goal: a beginner ends with working rules, not a questionnaire.

1. Read what exists first (README, AGENTS.md/CLAUDE.md, package files, Git remote, deploy scripts). Never overwrite existing instructions.
2. Ask at most 6 questions in one message, only what you cannot infer: what the project is; where it runs (local, VPS, cloud) and what is production; what must never happen without the owner (deploy, data deletion, payments, DNS, public posts…); how to check it works (test/build commands, health URL); backup expectations; language for reports.
3. Run `agentharbor onboard preview`, show the file list, then `onboard apply --review TOKEN` only after the owner agrees.
4. Fill `AGENTS.md` "Project-specific authority" from the answers. Write protected actions to `.agentharbor/policy.json` as `{"protected": [{"pattern", "decision": "ask"|"deny", "reason"}]}`; test each pattern against one example command.
5. Offer, do not force: `githooks install`, `"cycle": {"require_review": true}`, `notify setup`, first tasks via `ah_task_add` with why/success.
6. Finish with `ah_doctor` and `ah_host_audit`; report the 3 most important next steps in plain language.
