# Token economy for agent sessions

Practical habits that keep an agent session's context small. They come from one
operator observation, not from an AgentHarbor measurement: in a single
coding-agent session, 13 requests each re-read a 40-67k-token context, so about
70% of cached input was the inherited base context, and two whole-file outputs
(24 KB) were re-read by ten later requests. This is one sample from one session.
No saving is claimed for any habit below; measure your own sessions
([context benchmark](context-benchmark.md), `usage report`).

## Resume one task

Use `tasks brief ID` or MCP `ah_task_brief` first. It reads one database
snapshot and returns a short title, owner, blockers, review requirements,
plan risk/count and the last packet's number, commit and decision when present.
It omits proofs, review bodies and workspace paths. A hint is not approval.
Follow up with `tasks show ID` for intent and criteria or `workflow status ID`
for workspace and transfer details. Check actual source before acting.

Usage and context summaries flag truncation beyond the most recent 5,000
sessions. Session totals attributed to several tasks overlap.

## Habits

- **Tool output can persist in context.** When retained, output may be sent
  again in later requests; the actual cost depends on the client and caching.
- **Batch independent tool calls** into one request instead of one request each.
- **Edit with the edit tool**, not by rewriting large files through shell
  heredocs.
- **Read large files in parts.** Above roughly 8 KB, search first (`rg -n`),
  then read the needed range (`sed -n 'A,Bp'`). Read unchanged instructions
  once per session.
- **Bound command output.** Quiet success, tail failures, filter lists. A
  disposable script that prints one summary line beats pasting a log.
- **One task per session.** An agent cannot clear its own context; start a
  fresh session (or a bounded one-shot run) for the next task and clear after a
  finished batch. Hand over with a short [handoff](work-cycle.md), not a
  transcript.
- **Route cheap work to cheap models** only when the work is bounded and
  verifiable: single-fact lookups and light summaries. Treat their answers as
  unverified until a cited `path:line` or quote is checked mechanically.
  Never route privileged, destructive or credential-touching work this way.
- **Measure before and after.** Record per-session requests, cached input and
  the largest tool outputs, then compare the same task with and without a
  change. Label unmeasured savings as unknown.

## Optional enforcement

A harness can enforce the large-file habit with a pre-tool hook that blocks a
`cat` of a file over a size limit and tells the agent to read parts instead,
with an explicit override word for the rare full read. It must fail open on any
error and must not weaken other guards. AgentHarbor's own hooks
([harness integration](harnesses.md)) do not include such a guard today; adding
one is a runtime change that needs its own task, tests and review.

The generic starter includes batching and selective reading for new projects.
Existing owner instructions are preserved; use the reviewed
[template upgrade](project-upgrades.md) to inspect changes. Operator-specific
launchers, model choices, concurrency limits and host paths are not defaults:
they depend on the operator and harness. Citation checking for delegated work
is useful, but a generic verifier needs its own input and privacy design.

## Where this applies

- Project instruction files (`AGENTS.md`) already ask for minimum-context
  routing and bounded output; keep them short, since they are re-read too.
- The [agent guide](agent-guide.md) covers the task and workspace flow. This page
  covers only the cost of the session around it.
