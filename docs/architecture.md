# Caduceus architecture

Caduceus is a simple SQL search agent.

You ask a question about the Hermes chat dataset in plain English, and it answers by querying the data with SQL and keyword search.

You ask through the `cad` command. An LLM decides which queries to run, Caduceus runs them against a local database, and the LLM turns the results into an answer.

Data prep builds the database once from the raw dataset, with `make data`.

```text
          question                          tool requests
  you ─────────────────▶ ┌─────────────┐ ◀──────────────▶ ┌─────┐
      ◀───────────────── │    agent    │    and results   │ LLM │
           answer        │ (cad agent) │                  └─────┘
                         └──────┬──────┘
                                │ tools: SQL, search, schema
                                │ (read-only)
                                ▼
                         ┌─────────────┐
                         │  database   │
                         │tables, index│
                         └──────▲──────┘
                                ┆ built beforehand by
                         data prep (make data)
```

## Building blocks

### Agent

| Part | Built with | What it does | Details |
|---|---|---|---|
| Command-line tool | `cad` (Python) | Where you ask questions; shows each step and the answer | Typer for commands, Rich for terminal output |
| LLM | OpenAI `gpt-6-luna` | Decides which tool to call and writes the answer | Low reasoning effort, through the OpenAI Responses API |
| Tests | pytest | Checks the tools and data prep | Small throwaway databases; no network or API key needed |
| Evals | pydantic-evals | Scores the agent and search against reference queries, relevance conditions and saved baselines | `make eval` for a quick check, `make eval-full` adds repeats and an LLM judge; needs an API key |

### Data

| Part | Built with | What it does | Details |
|---|---|---|---|
| Dataset | Hermes 3 | About 959k chat conversations between people and an AI assistant | By Nous Research, downloaded as Parquet files from Hugging Face |
| Database | DuckDB | One local file holding all tables and the search index | |
| Search index | DuckDB full-text search | Finds questions and answers by keyword | Ranks results with BM25 |
| Task runner | Make | Runs data prep and reports, plus setup and tests | |

## The agent

For example:

```bash
cad agent "How many conversations have more than 3 messages? Show one about Python."
```

What you see, step by step:

1. **Run SQL** counts conversations with more than 3 messages and shows the query and its result: 13,610.
2. **Search** for "Python" shows the top matches, such as "set python 3 as default ubuntu in python".
3. **Answer:** "13,610 conversations have more than 3 messages. Example: pair `0001-160191-001` asks how to set Python 3 as the default on Ubuntu."
4. **Footer:** "2 tool calls · 3.0s".

Behind that is a short loop. The LLM asks for a tool, Caduceus runs it, the result goes back to the LLM, and this repeats until the LLM has enough to answer.

```text
             ┌──────────────── result ────────────────┐
             ▼                                        │
 question ─▶ LLM ── asks for a tool ──▶ Caduceus runs the tool
             │
             └── writes the answer ──▶ you
```

### Tools

| Tool | Good for | Gives back |
|---|---|---|
| Run SQL | Counting, measuring, comparing, reading a conversation | Up to 50 rows |
| Search | Finding example conversations by keyword | Up to 8 pairs with 300-character excerpts and up to 160 characters of matching system context |
| Describe schema | Checking table and column names | The tables, their columns and usage notes |

The LLM also gets a short note about each table, such as "count conversations, not rows". When the agent gets a query wrong, adding a note is usually the fix.

### Safety limits

The LLM writes its own SQL, so Caduceus limits what that SQL can do:

| Limit | Why |
|---|---|
| Read-only database connection | It can't change or delete data |
| No file or network access from SQL | It can't read other files on the machine |
| At most 50 rows and 4,000 characters per SQL result | Keeps results small enough for the LLM to read |
| 30-second time limit per query | Stops queries that run too long |
| At most 6 tool calls per question | Stops it going in circles; after that it has to answer |

When a query fails, the error goes back to the LLM so it can fix the query and try again.

## Data prep

The raw dataset isn't easy to query, so `make data` reshapes it before the agent uses it. It runs three steps, each rebuilding its output from scratch, so running it again is safe.

| Step | Script | Result |
|---|---|---|
| 1. Load | `scripts/data/build.py` | One row per conversation |
| 2. Reshape | `scripts/data/tables.py` | One row per message, and one per question with its answer. About 9k questions share a boilerplate prompt, which is removed so the actual question shows |
| 3. Index | `scripts/data/index.py` | The keyword search index on questions and answers |

The agent queries these tables:

| Table | One row per |
|---|---|
| `RAW_CONVERSATIONS` | conversation, as loaded |
| `MESSAGES` | message (system, user or assistant) |
| `QA_PAIRS` | user question, with the assistant reply that follows it |

`make report` writes a summary of the data to `docs/reports/data.md`.

## Code layout

| Path | Role |
|---|---|
| `cad/cli.py` | The `cad` command |
| `cad/agent.py` | The LLM prompt, settings and tool loop |
| `cad/tools.py` | The three tools, their limits and the table notes |
| `cad/db.py` | The read-only database connection |
| `cad/display.py` | What you see in the terminal: steps, tables, answer |
| `scripts/data/` | Data prep and report scripts, run by `make` |
| `evals/` | Eval suites, checks and baselines, run by `make eval` and `make eval-full` |
| `tests/` | Tests on small throwaway databases; no network or API key needed |

## Search and categories

The [search experiment](plans/search.md) compares BM25, exact cosine similarity and reciprocal rank fusion on a shared sample. The [category guidance](plans/categories.md) asks the agent to define inferred categories and check its top matches. See [results](reports/improvements.md).
