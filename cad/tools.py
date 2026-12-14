import json
import threading
from contextlib import contextmanager

import duckdb
from openai import OpenAI

from cad import embeddings
from cad.categories import CATEGORIES
from cad.search import search_hit, search_sql

MAX_ROWS = 50
RESULT_CHARS = 4000
TIMEOUT_SECONDS = 30
SEARCH_HITS = 8

# What the column list can't say. Each note is here because a query goes wrong without it.
TABLES = {
    "RAW_CONVERSATIONS": (
        "One row per conversation (959k); id is the conversation_id used by the other tables. "
        "conversations is a list of {from, value} structs. "
        "Prefer MESSAGES or QA_PAIRS; use this only for whole-conversation lists."
    ),
    "MESSAGES": (
        "One row per message. role is 'system', 'human' or 'gpt'. idx starts at 0 within a conversation. "
        "For conversation length count messages with GROUP BY conversation_id, not MAX(idx). "
        "Many conversations start with an empty system message (text = ''). "
        "For character roleplay, check system prompts such as 'Pretend to be X', 'Act as X', "
        "'Roleplay as X' or 'You are <Name>'. Verify the character in context."
    ),
    "CONVERSATION_TAGS": (
        "One Jev prediction per sampled conversation, based on the opening system prompt and first question. "
        "category is the primary task: " + ", ".join(CATEGORIES) + ". "
        "Use for tagged sample analysis. Report the sample size and definition. "
        "For whole-dataset questions use MESSAGES or QA_PAIRS and verify matches independently."
    ),
    "QA_PAIRS": (
        "One row per human message with the gpt reply right after it. pair_id is '<conversation_id>-<idx>'. "
        "A multi-turn conversation has several rows, so count conversations with count(DISTINCT conversation_id), "
        "never count(*), on both sides of a share: "
        "count(DISTINCT conversation_id) FILTER (WHERE ...) / count(DISTINCT conversation_id). "
        "system is the conversation's system prompt: NULL if it has none, '' if empty. "
        "count(DISTINCT system) skips NULL but counts ''. "
        "question is the user's ask; for about 9k templated prompts the boilerplate is stripped and raw_question "
        "keeps the full text. Use question for text and lengths, e.g. length(answer)."
    ),
}

SCHEMA_SQL = """
SELECT table_name, string_agg(column_name || ' ' || data_type, ', ' ORDER BY ordinal_position)
FROM information_schema.columns
WHERE table_schema = 'main' AND list_contains($tables, table_name)
GROUP BY table_name
ORDER BY table_name
"""


def rows_as_json(cursor: duckdb.DuckDBPyConnection, *, limit: int | None = None) -> str:
    columns = [d[0] for d in cursor.description]
    rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    if limit is not None:
        if len(rows) > limit:
            raise ValueError(f"Result exceeds {limit} rows. Narrow the search or aggregate in SQL.")
        return json.dumps(rows, default=str)
    text = json.dumps(rows, default=str, ensure_ascii=False)
    if len(rows) <= MAX_ROWS and len(text) <= RESULT_CHARS:
        return text

    # Reserve room for the notice so the model can distinguish partial results from complete ones.
    rows = rows[:MAX_ROWS]
    while rows:
        text = json.dumps({"truncated": True, "rows": rows}, default=str, ensure_ascii=False)
        if len(text) <= RESULT_CHARS:
            return text
        rows.pop()
    return "ERROR: First row too large. Select fewer columns or shorten text with left()."


def sql_rows(result: str, *, allow_partial: bool = False) -> list[dict]:
    rows = json.loads(result)
    if isinstance(rows, list):
        return rows
    if allow_partial and rows.get("truncated"):
        return rows["rows"]
    raise ValueError("Expected a complete SQL result")


def run_sql(conn: duckdb.DuckDBPyConnection, sql: str, *, complete: bool = False) -> str:
    sql = sql.strip().rstrip(";")
    with query_timeout(conn):
        return rows_as_json(conn.execute(f"SELECT * FROM (\n{sql}\n) LIMIT {MAX_ROWS + 1}"), limit=MAX_ROWS if complete else None)


def search(conn: duckdb.DuckDBPyConnection, query: str, mode="bm25", vector=None) -> str:
    params = {"hits": SEARCH_HITS}
    if mode != "vector":
        params["query"] = query
    if mode != "bm25":
        if vector is None:
            vector = embeddings.embed(OpenAI(timeout=TIMEOUT_SECONDS, max_retries=0), [query])[0]
        params["vector"] = vector
    with query_timeout(conn):
        rows = conn.execute(search_sql(mode), params).fetchall()
    return json.dumps([search_hit(row, query) for row in rows], ensure_ascii=False)


def describe_schema(conn: duckdb.DuckDBPyConnection) -> str:
    with query_timeout(conn):
        rows = conn.execute(SCHEMA_SQL, {"tables": list(TABLES)}).fetchall()
    return "\n".join(f"- {table}({columns})\n  {TABLES[table]}" for table, columns in rows)


TOOLS = {"run_sql": run_sql, "search": search, "describe_schema": describe_schema}


@contextmanager
def query_timeout(conn: duckdb.DuckDBPyConnection):
    timer = threading.Timer(TIMEOUT_SECONDS, conn.interrupt)
    timer.start()
    try:
        yield
    finally:
        timer.cancel()


def run_tool(conn: duckdb.DuckDBPyConnection, name: str, args: dict) -> str:
    if name not in TOOLS:
        return f"ERROR: unknown tool {name!r}"
    try:
        result = TOOLS[name](conn, **args)
    # The error goes back to the model as the tool result, so it can fix its query and retry.
    except Exception as exc:
        result = f"ERROR: {type(exc).__name__}: {exc}"
    if (name == "describe_schema" or result.startswith("ERROR:")) and len(result) > RESULT_CHARS:
        return result[:RESULT_CHARS - 1] + "…"
    return result
