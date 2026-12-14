import json

import duckdb
from pydantic_monty import Monty, MontyError

from cad import tools

INSTRUCTIONS = f"""
Use run_code to batch related queries in one sandboxed Python script. Each script starts fresh.
Call run_sql(sql) and search(query) directly. Both return lists of row dictionaries and raise
ValueError on tool errors or more than {tools.MAX_ROWS} SQL rows or {tools.SEARCH_HITS} search hits.
Aggregate in SQL or narrow your search if needed. describe_schema() returns text. Use loops and comprehensions to
combine results. Print only a compact summary with supporting counts and IDs. Only printed
text is returned (up to {{chars}} characters). No files, network or third-party imports.
You can make up to {{calls}} data tool calls per script. The overall call limit counts scripts.
"""


def run_code(conn: duckdb.DuckDBPyConnection, code: str, max_calls: int) -> str:
    remaining = max_calls
    output = ""

    def call(tool, **arguments):
        nonlocal remaining
        if remaining <= 0:
            raise ValueError("Tool call limit reached")
        remaining -= 1
        try:
            with tools.query_timeout(conn):
                if tool is tools.describe_schema:
                    return tool(conn)
                return json.loads(tool(conn, complete=True, **arguments))
        except duckdb.Error as exc:
            raise ValueError(str(exc)) from exc

    def capture(stream: str, text: str) -> None:
        nonlocal output
        output += text[:tools.RESULT_CHARS + 1 - len(output)]

    functions = {
        "run_sql": lambda sql: call(tools.run_sql, sql=sql),
        "search": lambda query: call(tools.search, query=query),
        "describe_schema": lambda: call(tools.describe_schema),
    }
    limits = {
        "max_memory": 32 * 1024 * 1024,
        "max_feed_duration_secs": tools.TIMEOUT_SECONDS,
        "max_suspensions": 64,
    }
    try:
        with Monty() as pool, pool.checkout(limits=limits) as session:
            session.feed_run(code, external_lookup=functions, print_callback=capture)
    except (MontyError, ValueError, TypeError) as exc:
        return f"ERROR: {exc}"[:tools.RESULT_CHARS]
    if len(output) > tools.RESULT_CHARS:
        return output[:tools.RESULT_CHARS - 12] + "\n[truncated]"
    return output.strip() or "No output. Use print() to return a summary."
