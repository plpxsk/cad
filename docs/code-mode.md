# Code mode

Use `cad agent --code-mode "your question"` to let the model batch related
queries in a Python script. A script can loop, filter and combine rows locally
before printing a short summary. This can save model round trips and keep
intermediate results out of the conversation.

## Example

A script can calculate a total from per-role counts and print the share of
messages in each role.

```python
rows = run_sql("SELECT role, count(*) AS n FROM MESSAGES GROUP BY role ORDER BY role")
total = sum(row["n"] for row in rows)
for row in rows:
    print(row["role"], row["n"], round(100 * row["n"] / total, 2))
```

This uses one script and one SQL call. For a single aggregate, a direct SQL
call is usually simpler. Scripts are useful when the next query depends on
what the previous one returned.

## Inside a script

[The agent](../cad/agent.py) exposes only `run_code` to the model. The
[Monty sandbox](../cad/code_mode.py) gives the script three host functions.

- `run_sql(sql)` uses the same [DuckDB query](../cad/tools.py) as direct mode.
  It returns row dictionaries. Values such as dates and decimals keep their
  Python types. A result over 50 rows raises `ValueError`. Aggregate or narrow
  the query before retrying.
- `search(query)` returns up to eight ranked hits. The default is local BM25.
  With `--hybrid`, each search also requests a query embedding from OpenAI.
- `describe_schema()` returns the table definitions and usage notes as text.

Each script starts fresh. Monty limits memory to 32 MiB, feed duration to
30 seconds and suspensions to 64. Scripts have no direct access to files,
network or third-party packages. The host applies a separate 30-second
timeout to each DuckDB query.

## What reaches the model

The model receives up to 4,000 characters per script. Errors appear first,
followed by output printed before the failure. Clipped output ends with
`[truncated]`. A successful script that prints nothing gets a reminder to
use `print()`.

The agent allows six scripts per question. Each script can make six calls
across all three functions. [Run accounting](architecture.md#reading-a-run)
tracks the number of SQL calls separately from the number of scripts.

## References

- [Cloudflare: How Code Mode works](https://developers.cloudflare.com/agents/tools/codemode/how-it-works/)
- [Anthropic: Code execution with MCP for efficient agents](https://www.anthropic.com/research/code-execution-with-mcp)
