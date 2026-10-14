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
No real-session comparison has been performed by the payload runner.
