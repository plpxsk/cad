# Code mode

Code mode lets a model write a program that calls tools, rather than requesting each tool call separately. The program can loop, branch, filter results, and combine data before returning a compact result to the model. This can reduce model round trips and the amount of intermediate data carried in its context.

Cloudflare describes this as code that composes tools. Anthropic describes a similar approach in which tools become code APIs and intermediate data is processed in the execution environment. The pattern does not require MCP or a particular programming language.

## Implementation

Run `cad agent "your question" --code-mode` to enable it. In `cad/agent.py`, this replaces the model's individual tool definitions with a single `run_code` tool and adds instructions for writing Python scripts.

`cad/code_mode.py` executes each script in a fresh Pydantic Monty sandbox with three host-provided functions:

- `run_sql(sql)` returns a list of row dictionaries from DuckDB.
- `search(query)` returns a list of search hits using the default BM25 search.
- `describe_schema()` returns schema text.

SQL still executes in DuckDB through the existing data tools. Python coordinates calls and processes their results. Scripts can use loops and comprehensions to combine results, then print a summary with supporting counts and IDs. Only printed output returns to the model; script variables do not persist between calls.

The sandbox gives generated Python access to these functions without exposing files, network access, or third-party imports. Host functions execute outside the sandbox and retain their own query timeout. Monty is configured with a 32 MiB memory limit, the tool timeout as its feed-duration limit, and a limit of 64 suspensions.

## Architecture

The integration follows this path: model → `run_code` → Monty sandbox → host data functions → DuckDB. Printed output travels back through the agent's existing tool-response loop, where the model can request another script or write its final answer.

In `cad/agent.py`, enabling code mode changes the tool interface presented to the model:

```python
if code_mode:
    request["instructions"] += CODE_INSTRUCTIONS.format(
        chars=tools.RESULT_CHARS, calls=MAX_TOOL_CALLS
    )
    request["tools"] = [
        function("run_code", "Run Python and return its printed summary.",
                 {"code": {"type": "string"}})
    ]
```

The agent dispatches the generated script to `run_code(conn, code, MAX_TOOL_CALLS)` using its existing database connection. In `cad/code_mode.py`, explicit bindings connect sandbox calls to host functions:

```python
functions = {
    "run_sql": lambda sql: call(tools.run_sql, sql=sql),
    "search": lambda query: call(tools.search, query=query),
    "describe_schema": lambda: call(tools.describe_schema),
}
with Monty() as pool, pool.checkout(limits=limits) as session:
    session.feed_run(code, external_lookup=functions, print_callback=capture)
```

The shared `call` wrapper decrements the script's tool budget, applies the query timeout, and converts complete JSON data results into Python values. Schema calls return text directly. The `capture` callback collects printed output for the tool response.

For example, a model-generated script can query data and summarize it within one execution:

```python
rows = run_sql("SELECT role, count(*) AS total FROM MESSAGES GROUP BY role")
print({row["role"]: row["total"] for row in rows})
```

The resulting text is recorded as an agent step and returned as the `function_call_output` for `run_code`. The surrounding Responses API loop remains responsible for continuing the conversation and producing the final answer.

## Results and limits

Code mode requests complete tool results so scripts do not silently calculate over truncated data. SQL results exceeding 50 rows and searches exceeding 8 hits raise errors; the model is instructed to aggregate in SQL or narrow the search. These intermediate results are not subject to the normal tool-output character limit.

Printed output is limited to 4,000 characters and receives a truncation marker when clipped. Empty output prompts the model to use `print()`. Missing code and execution errors return error text so the model can correct its next attempt.

Each script has a data-tool call budget equal to the agent's configured tool-call limit. The outer agent limit counts script calls, while the inner budget counts SQL, search, and schema calls within each script. `cad/display.py` displays code execution steps, and `tests/test_code_mode.py` covers sandbox execution, output handling, and complete-result limits.

## References

- [Cloudflare: How Code Mode works](https://developers.cloudflare.com/agents/tools/codemode/how-it-works/)
- [Anthropic: Code execution with MCP for efficient agents](https://www.anthropic.com/research/code-execution-with-mcp)
