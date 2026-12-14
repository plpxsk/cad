import json

import duckdb
from pydantic_monty import Monty

from cad import tools

MAX_CALLS_PER_SCRIPT = 6

INSTRUCTIONS = f"""
Use run_code to batch related queries in a fresh Python sandbox. Each script can make up to
{MAX_CALLS_PER_SCRIPT} calls across these functions:
- run_sql(sql) returns row dictionaries. SQL errors and results over {tools.MAX_ROWS} rows raise ValueError.
- search(query) returns up to {tools.SEARCH_HITS} ranked hits as dictionaries.
- describe_schema() returns text.
Print a compact summary with supporting counts and IDs. You receive up to {tools.RESULT_CHARS} characters
of printed output and errors. No files, network or third-party imports.
"""


def run_code(
    conn: duckdb.DuckDBPyConnection, code: str | None, max_calls: int = MAX_CALLS_PER_SCRIPT, *, mode: str = "bm25"
) -> tuple[str, int]:
    if not code:
        return "ERROR: missing code", 0
    remaining = max_calls
    sql_calls = 0
    output = ""

    def run_sql(sql):
        nonlocal sql_calls
        sql_calls += 1
        rows = tools.run_sql(conn, sql)
        if len(rows) > tools.MAX_ROWS:
            raise ValueError(f"Result exceeds {tools.MAX_ROWS} rows. Aggregate in SQL.")
        return rows

    def call(tool, *args):
        nonlocal remaining
        if remaining <= 0:
            raise ValueError("Tool call limit reached")
        remaining -= 1
        try:
            return tool(*args)
        except duckdb.Error as exc:
            raise ValueError(str(exc)) from exc

    def capture(stream: str, text: str) -> None:
        nonlocal output
        output += text[:tools.RESULT_CHARS + 1 - len(output)]

    functions = {
        "run_sql": lambda sql: call(run_sql, sql),
        "search": lambda query: json.loads(call(tools.search, conn, query, mode)),
        "describe_schema": lambda: call(tools.describe_schema, conn),
    }
    limits = {
        "max_memory": 32 * 1024 * 1024,
        "max_feed_duration_secs": tools.TIMEOUT_SECONDS,
        "max_suspensions": 64,
    }
    try:
        with Monty() as pool, pool.checkout(limits=limits) as session:
            session.feed_run(code, external_lookup=functions, print_callback=capture)
    except Exception as exc:
        error = f"ERROR: {exc}"
        output = f"{error}\n{output}" if output else error
    if len(output) > tools.RESULT_CHARS:
        output = output[:tools.RESULT_CHARS - 12] + "\n[truncated]"
    summary = output.strip() or "No output. Use print() to return a summary."
    return summary, sql_calls
