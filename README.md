# Caduceus

A simple SQL search agent that answers plain-English questions about the
[Hermes 3 dataset](https://huggingface.co/datasets/NousResearch/Hermes-3-Dataset), queried locally with DuckDB.

The agent is an LLM with 3 tools: `run_sql`, `search` (BM25 by default, optional hybrid search) and `describe_schema`.

For how the parts fit together, see [docs/architecture.md](docs/architecture.md).

## Quick start

```bash
make setup                  # create .venv, install the cad package and pytest
source .venv/bin/activate
make data                   # data/raw/*.parquet -> data/hermes3.duckdb (about a minute)
make report                 # data/hermes3.duckdb -> docs/reports/data.md
make test                   # data and tool tests; no network or API key needed
make eval                   # agent and search accuracy, tokens and latency against the saved baselines
```

`make data` expects the dataset's Parquet files in `data/raw/default/train/`.
To load one small file instead, run the three steps by hand:

```bash
python scripts/data/build.py 0003.parquet
python scripts/data/tables.py
python scripts/data/index.py
```

## Data

`make data` builds the three core tables in `data/hermes3.duckdb`. It is safe to re-run.

| Table | One row per | Columns |
|---|---|---|
| `RAW_CONVERSATIONS` | conversation | `id`, `conversations` (list of `{from, value}`) |
| `MESSAGES` | message | `conversation_id`, `idx` (from 0), `role`, `text` |
| `QA_PAIRS` | human message + the gpt reply after it | `pair_id`, `conversation_id`, `idx`, `system`, `question`, `raw_question`, `answer` |

- Conversation ids are `<file>-<row>`, e.g. `0000-000001`; pair ids add the question's `idx`, e.g. `0000-000001-001`.
- About 9k questions share a boilerplate prompt template; `question` holds just the ask, `raw_question` the full text.
- `QA_PAIRS` has a DuckDB full-text (BM25) index on `question` and `answer`.

## Conversation categories

`make tags` uses TypeSafe Jev with `TYPESAFE_API_KEY` from `.env`. The default sample contains 100 conversations ordered by a hash of their ids. Change the count with `make tags CONVERSATIONS=1000`. Each uncached conversation incurs one paid request to TypeSafe with up to 300 system prompt characters and the first and last 400 characters of the first cleaned question.

Jev chooses one primary task from the [category definitions](cad/categories.py). `CONVERSATION_TAGS` stores the conversation id, category, confidence and model. A conversation can change topic later. Treat these labels as estimates about the opening request.

```sql
SELECT category, count(*) AS conversations, round(avg(confidence), 2) AS mean_confidence
FROM CONVERSATION_TAGS
GROUP BY category
ORDER BY conversations DESC
```

Each completed build replaces the active sample. The separate `data/tags.duckdb` cache survives interruptions and `make data`. Rebuilding the pairs clears the active table. Rerun `make tags` to restore it. Changing the source excerpt, model, instructions or categories invalidates cached predictions.

## Search experiments

BM25 runs locally. To compare it with embedding search and reciprocal rank fusion, start with a deterministic sample of 50,000 pairs. The first estimate downloads the tokenizer if needed. The build sends uncached question and answer text to OpenAI. The comparison embeds the 40 queries once and rebuilds the keyword index in memory over the same sample.

```bash
make estimate                         # uncached tokens and estimated cost
make vectors                          # paid, requires OPENAI_API_KEY
python -m evals.run search --compare  # paid query embeddings
python -m evals.run search            # local BM25 on the full database
```

Set `PAIRS` to the same count on both Make targets to change the sample size. Each build replaces `QA_VECTORS` with the selected sample. `make data` clears the table and leaves `data/embeddings.duckdb` intact. Rerunning `make vectors` restores matching vectors from that cache, including completed batches from interrupted builds.

After building vectors, try `cad agent --hybrid "Show me examples of how plants make food from sunlight"`. Each search embeds the query through OpenAI. The agent combines keyword matches from all pairs with semantic matches from the embedded sample.

See the [comparison report](docs/reports/improvements.md) for results and limitations.

## Agent

Copy `.env.example` to `.env` and fill in `OPENAI_API_KEY`; `cad` reads it on start. `.env` is git-ignored.

```bash
cad agent "How many conversations have more than 4 messages?"
cad agent "Show me examples of reversing a linked list"
cad agent "How long are answers about recursion on average? Show one."
```

Add `--code-mode` to batch queries in a sandboxed Python subprocess, for example
`cad agent --code-mode "Compare answer lengths for recursion and sorting and show examples."`
In Python, pass `code_mode=True` to `agent.answer`. Each script can call the existing tools
up to six times, and each question allows six scripts. The model receives up to 4,000
characters of printed output, including any error. SQL returns complete rows even when
they exceed 4,000 characters and raises an error above 50 rows. Search returns the top
eight hits. Combine `--code-mode` with `--hybrid` (or set both Python flags to `True`)
to use hybrid ranking inside scripts. Each search still makes an embedding request.

It prints each tool call and a preview of its result, then the answer.

- Model: OpenAI `gpt-6-luna` with low reasoning effort, through the Responses API, set in `cad/agent.py`.
- Tools: `run_sql`, `search` (BM25 by default, optional hybrid search) and `describe_schema`.
- At most 6 tool calls per question; tool errors go back to the model so it can retry.
- SQL runs on a read-only connection with file and URL access turned off and a 30 s timeout. SQL results that exceed 50 rows or 4,000 characters carry a `truncated` flag. A single oversized first row returns a request to narrow the query.
- Search returns up to eight distinct questions. BM25 weights question matches twice as heavily as answer matches. Ellipses mark shortened text. A matching system prompt appears alongside the question and answer.
- Per-table notes in `cad/tools.py` tell the model how to query each table; add one when it gets a query wrong.

## Evals

Evals use [pydantic-evals](https://ai.pydantic.dev/evals/) and compare each run with a saved baseline in `evals/baselines/`. Agent suites need `OPENAI_API_KEY` and the full database. The default search suite runs locally.

```bash
make eval                                    # quick: every suite once
make eval-full                               # 3 runs per case, LLM judge, reasons
python -m evals.run sql --model gpt-x --effort medium
python -m evals.run --save                   # keep this run as the new baseline
```

| Suite | Cases | Runs | Scored by |
|---|---|---|---|
| `sql` | 12 counting questions | the agent | exact checks |
| `hard` | 40 questions covering categories, ties, false premises, multi-step SQL and examples | the agent | exact checks |
| `search` | 40 queries, 20 exact terms and 20 paraphrases | the `search` tool alone | precision@8, precision counting distinct questions, and reciprocal rank of the first relevant hit |

Agent checks:

- `SameRows`: one of the agent's successful queries returns the reference query's rows. Extra columns and row order don't matter, and numbers may differ by 0.1%.
- `ExampleCited`: the answer cites a conversation that fits the question, when the case asks for an example. Cases with `required_ids` require every listed conversation, including ties.
- `CitedIdsExist`: every pair or conversation id in the answer exists.
- `WithinToolLimit`: it made at most `MAX_TOOL_CALLS` tool calls.
- `LLMJudge`, with `--full` only: the answer covers the question, stays on the tool results and cites its examples. The judge model is fixed in `evals/run.py`, so changing the agent's model doesn't change the grader.

The agent suites also record tool calls, tool errors, tokens and time per case. Full runs keep their own baselines (`*.full.json`), since repeats and the judge change the table.

To add a case, add it to a file in `evals/cases/`, then save new baselines.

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
cad/embeddings.py         embedding model and dimensions
cad/search.py             keyword, vector and hybrid ranking
cad/tools.py              run_sql, search, describe_schema and their limits
cad/db.py                 the read-only database connection
cad/display.py            terminal output: tool steps, result tables, answer
evals/cases/              eval suites: questions, reference queries, relevance conditions
evals/baselines/          the last saved eval report for each suite
evals/grade.py            the checks each eval case runs
evals/run.py              runs a suite and compares it with its baseline
tests/                    tests for the data scripts, tools and eval checks on tiny databases
docs/reports/data.md      dataset summary with 10 example conversations
docs/plans/               design notes and checks, see TODO.md
```
