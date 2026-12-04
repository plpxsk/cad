# Caduceus

A simple SQL search agent that answers plain-English questions about the
[Hermes 3 dataset](https://huggingface.co/datasets/NousResearch/Hermes-3-Dataset), queried locally with DuckDB.

The agent runs through the `cad` command.

Data preparation and reports run through `make`.

For how the parts fit together, see [docs/architecture.md](docs/architecture.md).

## Quick start

```bash
make setup                  # create .venv, install the cad package and pytest
source .venv/bin/activate
make data                   # data/raw/*.parquet -> data/hermes3.duckdb (about a minute)
make report                 # data/hermes3.duckdb -> docs/reports/data.md
make test                   # data and tool tests; no network or API key needed
```

`make data` expects the dataset's Parquet files in `data/raw/default/train/`.
To load one small file instead, run the three steps by hand:

```bash
python scripts/data/build.py 0003.parquet
python scripts/data/tables.py
python scripts/data/index.py
```

## Data

`make data` builds every table in `data/hermes3.duckdb`. It is safe to re-run.

| Table | One row per | Columns |
|---|---|---|
| `RAW_CONVERSATIONS` | conversation | `id`, `conversations` (list of `{from, value}`) |
| `MESSAGES` | message | `conversation_id`, `idx` (from 0), `role`, `text` |
| `QA_PAIRS` | human message + the gpt reply after it | `pair_id`, `conversation_id`, `idx`, `system`, `question`, `raw_question`, `answer` |

- Conversation ids are `<file>-<row>`, e.g. `0000-000001`; pair ids add the question's `idx`, e.g. `0000-000001-001`.
- About 9k questions share a boilerplate prompt template; `question` holds just the ask, `raw_question` the full text.
- `QA_PAIRS` has a DuckDB full-text (BM25) index on `question` and `answer`.

## Agent

Copy `.env.example` to `.env` and fill in `OPENAI_API_KEY`; `cad` reads it on start. `.env` is git-ignored.

```bash
cad agent "How many conversations have more than 4 messages?"
cad agent "Show me examples of reversing a linked list"
cad agent "How long are answers about recursion on average? Show one."
```

It prints each tool call and a preview of its result, then the answer.

- Model: OpenAI `gpt-6-luna` with low reasoning effort, through the Responses API, set in `cad/agent.py`.
- Tools: `run_sql`, `search` (BM25 over `QA_PAIRS`) and `describe_schema`.
- At most 6 tool calls per question; tool errors go back to the model so it can retry.
- SQL runs on a read-only connection with file and URL access turned off, at most 50 rows and a 30 s timeout.
- Per-table notes in `cad/tools.py` tell the model how to query each table; add one when it gets a query wrong.

## Layout

```
data/raw/                 downloaded Parquet files (git-ignored)
data/hermes3.duckdb       tables above, built by `make data` (git-ignored)
scripts/data/build.py     RAW_CONVERSATIONS from the Parquet files
scripts/data/tables.py    MESSAGES and QA_PAIRS, with the prompt template stripped
scripts/data/index.py     full-text index on QA_PAIRS
scripts/data/report.py    the summary behind `make report`
cad/cli.py                the `cad` command
cad/agent.py              prompt, model settings and tool-calling loop
cad/tools.py              run_sql, search, describe_schema and their limits
cad/db.py                 the read-only database connection
cad/display.py            terminal output: tool steps, result tables, answer
tests/                    tests for the data scripts and tools on tiny databases
docs/reports/data.md      dataset summary with 10 example conversations
docs/plans/               plans for later work, see TODO.md
```
