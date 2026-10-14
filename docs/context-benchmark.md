# Reproducible context measurements

Run from the reviewed source checkout:

```sh
python3 -B tests/context_benchmark.py
python3 -B -m unittest discover -s tests -p test_context_benchmark.py -q
```

The runner creates disposable synthetic projects from the shipped templates.
It exercises actual CLI task listing, exclusive claim/completion and documentation
checks. It calls no models, reads no session transcripts and changes no connected
project or installation. Output contains relative source names and hashes, never
fixture paths, credentials or operator facts. Temporary fixtures are owned by the
runner and removed when each case finishes.

## What the first measurement proves

The declared baseline loads every shipped instruction, project document and skill
body once. The routed payload loads `AGENTS.md`, every skill's full frontmatter
catalog entry and only the selected skill body. Exact task listing loads no skill
body. Each part is counted once; missing or unsafe files and unknown routes fail
instead of returning a partial result. UTF-8 bytes, characters and words are direct
measurements. Tokens are explicitly estimated with `ceil(characters/4)` per part.
The existing `context measure` static report is included for comparison; its
frontmatter estimator differs because it excludes delimiter lines.

[Recorded fixture result](evidence/context-payload-benchmark-20261014.json):

| Scenario | Full document payload, bytes | Routed payload, bytes | Bytes avoided |
| --- | ---: | ---: | ---: |
| Exact task list | 17,496 | 4,118 | 13,378 |
| Claim and complete a task | 17,496 | 4,675 | 12,821 |
| Documentation check | 17,496 | 4,732 | 12,764 |

These are controlled document-payload comparisons with scripted acceptance.
They do not replay an AI agent under two prompts. The baseline is an explicit
hypothetical full read, not an observed previous session. Output deliberately
records `observed_model_tokens: null` and `real_session_comparisons: 0`.
There is no measured model-token saving, model-quality improvement or cost saving.
System prompts, tool schemas, plugins, output and subsequent conversation turns
are excluded. Results describe these exact starter tasks, not every project.
Re-run after changing templates or the runner; source hashes identify the inputs.

## Actual-session comparison protocol

Use fresh isolated synthetic fixtures for each condition and the same frozen task,
source tree, model, harness version/settings, tool access and acceptance target.
Declare the full-read and routed manifests before collecting results. Record the
complete user prompt and any routing policy in the private evidence store; neither
condition gets a hidden solution. Alternate condition order and state how cache
warmth, retries and previous conversation context were controlled. Keep failed
acceptance runs and their usage; lower input alone does not prove better results.

For each paired run retain a private record with task/candidate identifiers,
condition, document hashes, model/harness, prompt hash, input/output/cache counters,
measurement source, start/end counter boundaries, acceptance and elapsed time.
Use actual transcript or harness counters. Distinguish cumulative totals from
increments; never sum repeated cumulative snapshots. Missing counters stay null.
Imported `usage report` and `context measure` medians are descriptive project
statistics; they do not establish a paired cold baseline or causal savings.

Report every comparable pair, sample count, acceptance outcomes and median paired
usage difference. Explain excluded or incomplete pairs. Do not mix models, tasks,
cache regimes or incompatible token definitions. Publish only a reviewed sanitized
aggregate; real transcripts, prompts, session identifiers, credentials and operator
paths stay private. Additional model runs retain the owner's cost/access rules.
The payload runner performs no real-session comparisons. A separate owner-authorized
actual-session result is recorded below.


## Prepared actual-session harness

`tests/paired_context.py` can prepare six private synthetic fixtures and summarize
captured Codex events. It never launches models itself. Use a new canonical absolute
destination; existing runs are refused and preserved.

```sh
python3 -B tests/paired_context.py prepare /absolute/private/new-run --model MODEL --codex-version VERSION
python3 -B tests/paired_context.py summarize /absolute/private/new-run
```

The three paired tasks are open-task count, recorded task status/owner and docs
validation. Each pair starts with identical project/runtime bytes. Full and routed
prompts differ only in the declared document payload. Order alternates; each
session is fresh but cache state is not assumed cold. Commands specify the same
model and medium reasoning, read-only sandbox, no user config, no inherited
project instructions and disabled agent delegation. Review local CLI version and
account access before any owner-authorized session. No keys or profiles are copied.

After explicit owner authorization, run each manifest argv in its exact case
folder with `prompt.txt` as stdin and a 120-second time limit; retain stdout as
private `events.jsonl`, stderr privately and the process exit code in
`receipt.json`. Do not bypass sandbox failure or retry beyond the authorized run
count. The harness itself does not perform this activation step; unittest and CI
only use synthetic fixtures and synthetic usage counters clearly labeled as tests.

Summarization requires exactly one `turn.completed` with measured integer input,
cache and output fields; repeated cumulative snapshots, failures and missing
counters refuse comparison. It checks unchanged protected project/runtime bytes
and prompt hashes. A matching answer is insufficient: an exact permitted CLI
command must have completed successfully. Failed acceptance stays in the report
and receives no savings delta. Raw events/prompts remain private; only reviewed
aggregate counters and source/evidence hashes may enter source control.

This provides the prepared execution/measurement path. A prepared manifest or unit
fixture is not a real-session result. Preparation alone establishes no observed usage result. The owner-authorized
six-session result below passed its separate evidence review.

Machine-readable counters and structured responses follow the official
[Codex non-interactive documentation](https://learn.chatgpt.com/docs/non-interactive-mode).


## Actual six-session result — 2026-10-14

The owner authorized exactly six fresh Codex0.162.1 sessions with gpt-6.1-sol,
medium reasoning and read-only fixtures. All ran once, without timeouts or extra
session retries. Three identical-data task pairs used alternating full/routed
order. All final answers, required CLI commands and protected runtime/project
hashes passed; six distinct session streams and process receipts are privately
retained. [Reviewed aggregate](evidence/paired-context-results-20261014.json)
binds the exact source, grader, prompts, events, manifest and receipts by hash.

| Task | Full input tokens | Routed input tokens | Difference |
| --- | ---: | ---: | ---: |
| Open task count | 36,906 | 31,491 | 5,415 |
| Recorded task status/owner | 55,653 | 47,888 | 7,765 |
| Documentation validation | 37,720 | 32,554 | 5,166 |
| Total | 130,279 | 111,933 | 18,346 |

These are actual `turn.completed` input counters, including cache reads and
harness overhead, rather than character-based token estimates. Median paired
input difference was5,415tokens; total observed input reduction was14.08% in
these three tasks. Output and cache counters are included separately in evidence.
Cache was not forced cold and varied; no price/cost saving is inferred.

The routed status session attempted unsupported `tasks show` (exit2) in addition
to its successful `tasks list`; it correctly answered from the listed record.
The paired full session used a successful additional `cycle show`. Both attempts
and their usage are retained, not discarded. This is a small observed end-to-end
comparison, with three tasks and one pair per task, not a statistically established
causal effect of routing alone or a universal efficiency guarantee. No real
project state, credentials, raw prompts or session transcripts were published.
