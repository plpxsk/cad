# Caduceus

A simple SQL search agent that answers plain-English questions about the
[Hermes 3 dataset](https://huggingface.co/datasets/NousResearch/Hermes-3-Dataset), queried locally with DuckDB.

The agent is an LLM with three tools: `run_sql`, `search` (BM25 by default, optional hybrid search) and `describe_schema`.

With `--code-mode`, the model can call those tools from a sandboxed Python script and summarize the results.

## Quick start

You'll need Python 3.12+, Make and an OpenAI API key.

```bash
make setup
source .venv/bin/activate
```
Then, run `make data` to download the [Hermes 3 training files](https://huggingface.co/datasets/NousResearch/Herames-3-Dataset) into `data/raw/default/train/` as `.parquet` files, then build the database and search index.

```bash
make data
```

Set `OPENAI_API_KEY` in your shell or in `.env` (see [the template](.env.example)).

```bash
cad agent "How many conversations have more than four messages, counting every role?"
```

The CLI shows the SQL and a preview of the result before the final answer.

```text
● run_sql
  SELECT count(*) AS conversations_more_than_four_messages
  FROM (
    SELECT conversation_id
    FROM MESSAGES
    GROUP BY conversation_id
    HAVING count(*) > 4
  )

   conversations_more_than_four_messages
   ─────────────────────────────────────
   11,081

11,081 conversations have more than four messages, counting every role.

1 tool call · 3.0s
```

**API usage.** DuckDB runs locally in read-only mode. Agent calls use the paid
OpenAI API and send your question, the schema and tool output, which can
include conversation text.

## Usage

Add `--tokens` to include token counts across all model responses in the final status line.

```text
1 tool call · 3.0s · 1,302 input + 25 output = 1,327 tokens
```

```bash
cad agent "Which conversations have the most human messages? Include ties."
cad agent --code-mode "Find the three longest conversations and show the first question in each."
```

| Mode | What the model can do | What it receives |
| --- | --- | --- |
| Default | Make up to six tool calls | SQL results up to 50 rows and 4,000 characters, with partial results flagged |
| [Code mode](docs/code-mode.md) | Run up to six scripts with six tool calls each | Up to 4,000 characters of printed output and errors per script |

Both modes use the same SQL tool with a 30-second query timeout. Scripts can
work with full rows locally. Queries over 50 rows raise an error inside a script.

Keyword search works out of the box. For semantic matches, run `make estimate`
to check the cost, then `make vectors` and add `--hybrid` to either mode.
Building vectors sends sampled questions and answers to OpenAI. Each hybrid
search also makes a paid embedding request.

## Development

```bash
make test                   # Local tests, no API key or dataset needed
python -m evals.run search  # Local BM25 checks on the full database
```

With the full database and an API key, `make eval` runs the agent and search
suites. `python -m evals.tokens` benchmarks SQL token usage. Both make paid
OpenAI requests.

## Design philosophy

Keep the path from question to answer easy to trace. You should be able to
read the [agent loop](cad/agent.py), follow a query into [DuckDB](cad/tools.py)
and see which rows support the answer. Let SQL do the counting and grouping.
Use Python when one query depends on the result of another.

## Documentation

- [Architecture](docs/architecture.md) · [Code mode](docs/code-mode.md)
- [Dataset and tables](docs/reports/data.md) · [Conversation tags](docs/reports/tags.md)
- [SQL token benchmarks](docs/reports/sql-tokens.md) · [Search experiments](docs/reports/improvements.md)
