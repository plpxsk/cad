import json
import threading

import duckdb

MAX_ROWS = 50
RESULT_CHARS = 4000
TIMEOUT_SECONDS = 30
SEARCH_HITS = 8
SNIPPET_CHARS = 300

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

SEARCH_SQL = """
SELECT pair_id, conversation_id, round(score, 2) AS score,
       -- Long questions often paste context first and put the ask at the end.
       CASE WHEN length(question) <= $chars THEN question
            ELSE left(question, $chars // 2) || ' … ' || right(question, $chars // 2) END AS question,
       left(answer, $chars) AS answer
FROM (SELECT *, fts_main_QA_PAIRS.match_bm25(pair_id, $query) AS score FROM QA_PAIRS)
WHERE score IS NOT NULL
ORDER BY score DESC
LIMIT $hits
"""

SCHEMA_SQL = """
SELECT table_name, string_agg(column_name || ' ' || data_type, ', ' ORDER BY ordinal_position)
FROM information_schema.columns
WHERE table_schema = 'main' AND list_contains($tables, table_name)
GROUP BY table_name
ORDER BY table_name
"""


def rows_as_json(cursor: duckdb.DuckDBPyConnection) -> str:
    columns = [d[0] for d in cursor.description]
    rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    text = json.dumps(rows, default=str)
    # Drop whole rows rather than let run_tool cut the JSON mid-string, so the model always gets valid JSON.
    while len(text) > RESULT_CHARS and len(rows) > 1:
        rows.pop()
        text = json.dumps(rows, default=str)
    return text


def run_sql(conn: duckdb.DuckDBPyConnection, sql: str) -> str:
    sql = sql.strip().rstrip(";")
    return rows_as_json(conn.execute(f"SELECT * FROM (\n{sql}\n) LIMIT {MAX_ROWS}"))


def search(conn: duckdb.DuckDBPyConnection, query: str) -> str:
    params = {"query": query, "chars": SNIPPET_CHARS, "hits": SEARCH_HITS}
    return rows_as_json(conn.execute(SEARCH_SQL, params))


def describe_schema(conn: duckdb.DuckDBPyConnection) -> str:
    rows = conn.execute(SCHEMA_SQL, {"tables": list(TABLES)}).fetchall()
    return "\n".join(f"- {table}({columns})\n  {TABLES[table]}" for table, columns in rows)


TOOLS = {"run_sql": run_sql, "search": search, "describe_schema": describe_schema}


def run_tool(conn: duckdb.DuckDBPyConnection, name: str, args: dict) -> str:
    if name not in TOOLS:
        return f"ERROR: unknown tool {name!r}"
    timer = threading.Timer(TIMEOUT_SECONDS, conn.interrupt)
    timer.start()
    try:
        result = TOOLS[name](conn, **args)
    # The error goes back to the model as the tool result, so it can fix its query and retry.
    except Exception as exc:
        result = f"ERROR: {type(exc).__name__}: {exc}"
    finally:
        timer.cancel()
    return result[:RESULT_CHARS]
