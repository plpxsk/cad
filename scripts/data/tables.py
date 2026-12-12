from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "data" / "hermes3.duckdb"

# About 9k questions use one prompt template: boilerplate first, the actual ask on the last "user:"
# or "system:" line, then "assistant:". Most asks are wrapped again as "descriptive answer for <topic>
# with proper code examples and outputs." Without stripping both, these questions all look the same
# in previews and search.
TEMPLATE_PREFIX = "You are the text completion model"
TEMPLATE_ASK = r"(?s).*\n(?:user|system):\s*(.+?)\s*\n+assistant:\s*$"
DESCRIPTIVE_WRAPPER = r"(?is)^descriptive answer for (.+?) with proper code examples? and outputs?\.?$"

MESSAGES_SQL = """
CREATE OR REPLACE TABLE MESSAGES AS
SELECT id AS conversation_id,
       generate_subscripts(conversations, 1) - 1 AS idx,
       unnest(conversations).from AS role,
       unnest(conversations).value AS text
FROM RAW_CONVERSATIONS
ORDER BY conversation_id, idx
"""

QA_PAIRS_SQL = """
CREATE OR REPLACE TABLE QA_PAIRS AS
SELECT q.conversation_id || '-' || lpad(q.idx::VARCHAR, 3, '0') AS pair_id,
       q.conversation_id,
       q.idx,
       s.text AS system,
       q.text AS question,
       q.text AS raw_question,
       a.text AS answer
FROM MESSAGES q
JOIN MESSAGES a ON a.conversation_id = q.conversation_id AND a.idx = q.idx + 1 AND a.role = 'gpt'
LEFT JOIN MESSAGES s ON s.conversation_id = q.conversation_id AND s.idx = 0 AND s.role = 'system'
WHERE q.role = 'human'
ORDER BY pair_id
"""

TEMPLATE_PARAMS = {"prefix": TEMPLATE_PREFIX, "ask": TEMPLATE_ASK, "wrapper": DESCRIPTIVE_WRAPPER}

STRIP_TEMPLATE_SQL = """
UPDATE QA_PAIRS
SET question = regexp_replace(regexp_extract(raw_question, $ask, 1), $wrapper, '\\1')
WHERE starts_with(raw_question, $prefix) AND regexp_matches(raw_question, $ask)
"""


def build_messages(conn: duckdb.DuckDBPyConnection) -> None:
    conn.execute(MESSAGES_SQL)


def build_qa_pairs(conn: duckdb.DuckDBPyConnection) -> None:
    conn.execute("DROP TABLE IF EXISTS QA_VECTORS")
    conn.execute("DROP TABLE IF EXISTS CONVERSATION_TAGS")
    conn.execute(QA_PAIRS_SQL)


def strip_prompt_template(conn: duckdb.DuckDBPyConnection) -> int:
    (changed,) = conn.execute(STRIP_TEMPLATE_SQL, TEMPLATE_PARAMS).fetchone()
    return changed


def count(conn: duckdb.DuckDBPyConnection, table: str) -> int:
    (rows,) = conn.execute(f"SELECT count(*) FROM {table}").fetchone()
    return rows


def main() -> None:
    with duckdb.connect(DB_PATH) as conn:
        build_messages(conn)
        print(f"MESSAGES: {count(conn, 'MESSAGES'):,} rows")
        build_qa_pairs(conn)
        print(f"QA_PAIRS: {count(conn, 'QA_PAIRS'):,} rows")
        print(f"QA_PAIRS: prompt template stripped from {strip_prompt_template(conn):,} questions")


if __name__ == "__main__":
    main()
