# Weekly token-waste report

`waste` turns [codeburn](https://github.com/getagentseal/codeburn) `optimize` output into a
weekly, comparable report. It is an optional add-on: codeburn is a separate Node.js (>=22.15) tool
that reads the session logs your coding agents already write; AgentHarbor does not install it.

```sh
agentharbor waste snapshot --account NAME --dir STATE_DIR [--codeburn PATH] [--period week]
agentharbor waste digest   --dir STATE_DIR --account NAME [--account NAME2 ...] [--lang ru|en] [--text-out FILE] [--markdown-out FILE]
```

- `snapshot` runs `codeburn optimize --period week --json` once and stores one dated JSON file per
  account under `STATE_DIR/NAME/` (mode 0640, newest 26 kept). It stores aggregates and finding titles
  only: no explanations, file paths, session ids, prompts or fix texts. Run it as the account whose home
  holds the agent logs; the name is a label, not a user switch.
- `digest` merges the latest snapshot of each listed account, compares it with the snapshot 4-10 days
  older (cost change, grade change, new and resolved findings) and writes a short text (messenger) and a
  Markdown page (knowledge base). A missing account is named, never skipped silently.
- Report only. `codeburn optimize --apply` is never called: its config fixes edit `CLAUDE.md`, MCP
  settings and skills, which an operator should review by hand.
- Savings are codeburn's estimates; "measured" is its own cache-based figure. Treat them as hints.
- Scheduling is the operator's: run `snapshot` weekly per account, then `digest`, then deliver the files.
