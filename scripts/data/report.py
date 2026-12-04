import textwrap
from datetime import date
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "data" / "hermes3.duckdb"
REPORT_PATH = ROOT / "docs" / "reports" / "data.md"

OVERVIEW_SQL = """
SELECT count(*) AS conversations,
       sum(len(conversations)) AS messages,
       median(len(conversations)) AS median_messages,
       round(avg(len(conversations)), 2) AS mean_messages,
       max(len(conversations)) AS max_messages
FROM RAW_CONVERSATIONS
"""

SYSTEM_MESSAGES_SQL = """
SELECT CASE WHEN conversations[1].from <> 'system' THEN 'no system message'
            WHEN conversations[1].value = '' THEN 'empty system message'
            ELSE 'system prompt with text' END AS system_message,
       count(*) AS conversations,
       round(100.0 * count(*) / sum(count(*)) OVER ())::INT AS percent
FROM RAW_CONVERSATIONS
GROUP BY ALL
ORDER BY conversations DESC
"""

ROLES_SQL = """
SELECT t.turn.from AS role,
       count(*) AS messages,
       round(avg(length(t.turn.value)))::BIGINT AS mean_chars,
       median(length(t.turn.value))::BIGINT AS median_chars
FROM RAW_CONVERSATIONS, unnest(conversations) AS t(turn)
GROUP BY ALL
ORDER BY messages DESC
"""

LENGTHS_SQL = """
SELECT CASE WHEN n <= 3 THEN n::VARCHAR
            WHEN n <= 6 THEN '4–6'
            WHEN n <= 10 THEN '7–10'
            ELSE '11+' END AS messages,
       count(*) AS conversations
FROM (SELECT len(conversations) AS n FROM RAW_CONVERSATIONS)
GROUP BY ALL
ORDER BY min(n)
"""

SYSTEM_PROMPTS_SQL = """
SELECT left(conversations[1].value, 100) AS system_prompt, count(*) AS conversations
FROM RAW_CONVERSATIONS
WHERE conversations[1].from = 'system'
GROUP BY ALL
ORDER BY conversations DESC
LIMIT 10
"""

# Ordering by hash(id) gives a spread-out sample that is the same on every run.
EXAMPLES_SQL = """
SELECT id,
       [t.value FOR t IN conversations IF t.from = 'human'][1] AS question,
       [t.value FOR t IN conversations IF t.from = 'gpt'][1] AS answer
FROM RAW_CONVERSATIONS
ORDER BY hash(id)
LIMIT 10
"""


def cell(value) -> str:
    if isinstance(value, (int, float)):
        return f"{value:,}"
    return str(value).replace("|", "\\|") or "*(empty)*"


def markdown_table(conn: duckdb.DuckDBPyConnection, sql: str) -> str:
    cursor = conn.execute(sql)
    columns = [column[0] for column in cursor.description]
    rows = cursor.fetchall()
    align = ["---:" if isinstance(value, (int, float)) else "---" for value in rows[0]]
    lines = [
        "| " + " | ".join(columns) + " |",
        "|" + "|".join(align) + "|",
        *("| " + " | ".join(cell(value) for value in row) + " |" for row in rows),
    ]
    return "\n".join(lines)


def shorten(text: str) -> str:
    return textwrap.shorten(text, width=240, placeholder=" …")


def main() -> None:
    with duckdb.connect(DB_PATH, read_only=True) as conn:
        cursor = conn.execute(OVERVIEW_SQL)
        overview = dict(zip([column[0] for column in cursor.description], cursor.fetchone()))
        system_messages = markdown_table(conn, SYSTEM_MESSAGES_SQL)
        roles = markdown_table(conn, ROLES_SQL)
        lengths = markdown_table(conn, LENGTHS_SQL)
        system_prompts = markdown_table(conn, SYSTEM_PROMPTS_SQL)
        examples = conn.execute(EXAMPLES_SQL).fetchall()

    examples_md = "\n\n".join(
        f"{i}. `{id_}`  \n   **User:** {shorten(question)}  \n   **Assistant:** {shorten(answer)}"
        for i, (id_, question, answer) in enumerate(examples, start=1)
    )

    report = f"""# Hermes 3 data summary

Generated {date.today()} by `make report` from `RAW_CONVERSATIONS` in `data/hermes3.duckdb`.
Source: [`NousResearch/Hermes-3-Dataset`](https://huggingface.co/datasets/NousResearch/Hermes-3-Dataset), Parquet files in `data/raw/default/train/`.

Conversations: **{overview["conversations"]:,}**; messages: **{overview["messages"]:,}**.

Messages per conversation: median {overview["median_messages"]:g}, mean {overview["mean_messages"]}, max {overview["max_messages"]}.

System messages, judged by each conversation's first message:

{system_messages}

Messages by role:

{roles}

Messages per conversation:

{lengths}

Most common system prompts, first 100 characters:

{system_prompts}

## Examples

Ten conversations sampled by hashing their ids, showing the first user and assistant messages, shortened.

{examples_md}
"""

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(report)
    print(f"wrote {REPORT_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
