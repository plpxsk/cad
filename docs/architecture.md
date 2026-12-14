# Caduceus architecture

The agent gives a language model a read-only SQL tool. DuckDB runs the query
locally. The model reads the result and either asks for another query or writes
the answer. Search and schema lookup are available alongside SQL.

## Follow a question through the code

Suppose you ask how many conversations have more than four messages.

1. [The CLI](../cad/cli.py) opens the [database](../cad/db.py) and calls
   `agent.answer` with your question.
2. [The agent](../cad/agent.py) sends the schema, instructions and tool definitions
   to the OpenAI Responses API. The model might request this query.

   ```sql
   SELECT count(*) AS conversations
   FROM (
       SELECT conversation_id
       FROM MESSAGES
       GROUP BY conversation_id
       HAVING count(*) > 4
   )
   ```

3. [The SQL tool](../cad/tools.py) runs the query and returns Python dictionaries,
   one per row. The CLI shows the query and a preview. The model receives the
   result as JSON and can answer using the count.

## Two ways to run the same SQL

`tools.run_sql` reads at most 51 rows. The extra row tells the caller whether
the result exceeds the 50-row limit. Both modes use a read-only connection
with external access disabled and a 30-second timeout per DuckDB query.

| | Direct calls (default) | [Code mode](code-mode.md) |
|---|---|---|
| Model requests | `run_sql`, `search` or `describe_schema` | A Python script that can call those tools |
| SQL result | JSON, up to 50 rows and 4,000 characters | Python rows, up to 50, with native values |
| Overflow | Mark partial rows with `truncated`. Return an error if the first row cannot fit. | Raise an error so the script cannot compute over a partial result. |
| Model sees | Tool results or errors | Printed summary and any error, up to 4,000 characters total |
| Budget | Six tool calls per question | Six scripts per question, six data calls per script |

[The sandbox adapter](../cad/code_mode.py) runs each script in a fresh Monty
session. Only the host functions have access to the database. Search uses
local BM25 by default in either mode. Hybrid search embeds the query before
starting the DuckDB timer.

## Reading a run

`Run.steps` records each tool call made by the model. `Run.sql_calls` counts
attempts to run SQL, including failed queries and queries inside scripts.
A script that calls SQL three times is one step and three SQL calls. Calls
blocked by a budget, schema lookups and searches do not count as SQL calls.

`Run.usage` records input, cached input, output and reasoning tokens per model
response. [The token benchmark](../evals/tokens.py) saves SQL call counts
alongside usage. See the [baseline report](reports/sql-tokens.md) for examples.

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

## Search and categories

The [search experiment](plans/search.md) compares BM25, exact cosine similarity and reciprocal rank fusion on a shared sample. The [category guidance](plans/categories.md) asks the agent to define inferred categories and check its top matches. See [results](reports/improvements.md).
