import json
import re
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from itertools import accumulate

import duckdb
from dotenv import load_dotenv

from cad import agent, db, tools

PROMPT = """Analyze the distribution of conversation lengths in Hermes. Count all message roles.
Use one SQL query returning only the four requested columns. Group conversations by
exact message count from 1 through 20, then 21+ for all longer conversations.
Return only a Markdown table with these headers:
| Messages | Conversations | Percentage | Cumulative percentage |
Include all 21 buckets in ascending order, even empty ones. Use plain integer counts
without commas. Compute both percentages from unrounded counts over all conversations.
Format both with two decimal places and a % sign."""

REFERENCE = """
SELECT least(n, 21), count(*)
FROM (SELECT count(*) AS n FROM MESSAGES GROUP BY conversation_id)
GROUP BY 1
"""


def reference(conn):
    counts = dict(conn.execute(REFERENCE).fetchall())
    total = sum(counts.values())

    def percentage(count):
        value = Decimal(100 * count) / total
        return f"{value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)}%"

    values = [counts.get(i, 0) for i in range(1, 22)]
    return [
        [str(i) if i < 21 else "21+", str(n),
         percentage(n), percentage(running)]
        for i, (n, running) in enumerate(zip(values, accumulate(values)), 1)
    ]


def aggregates_only(name, arguments, result):
    if name != "run_sql" or result.startswith("ERROR:"):
        raise ValueError("Expected a successful SQL query")
    rows = tools.sql_rows(result)
    if len(rows) != 21 or any(
        len(row) != 4 or any(not re.fullmatch(r"\d+(?:\.\d+)?[%+]?", str(v)) for v in row.values())
        for row in rows
    ):
        raise ValueError("Expected 21 rows of numeric aggregates")


def check(answer, expected):
    lines = answer.strip().splitlines()
    cells = [[s.strip() for s in line.strip().strip("|").split("|")] for line in lines]
    if len(lines) != 23 or cells[0] != ["Messages", "Conversations", "Percentage", "Cumulative percentage"]:
        return ["table format"]
    if len(cells[1]) != 4 or not all(re.fullmatch(r":?-+:?", s) for s in cells[1]):
        return ["separator"]
    return [row[0] for row, actual in zip(expected, cells[2:]) if row != actual]


def trial(conn, expected):
    run = agent.answer(conn, PROMPT, on_step=aggregates_only)
    return dict(
        input=run.input_tokens,
        output=run.output_tokens,
        total=run.input_tokens + run.output_tokens,
        cached=sum(call["cached"] for call in run.usage),
        reasoning=sum(call["reasoning"] for call in run.usage),
        calls=run.usage,
        sql=[json.loads(step.arguments)["sql"] for step in run.steps],
        answer=run.answer,
        mismatches=check(run.answer, expected),
    )


if __name__ == "__main__":
    load_dotenv()
    with db.connect() as conn:
        expected = reference(conn)
        report = dict(date=datetime.now(timezone.utc).isoformat(), model=agent.MODEL,
                      effort=agent.EFFORT, database=db.DB_PATH.name, duckdb=duckdb.__version__,
                      max_rows=tools.MAX_ROWS, max_chars=tools.RESULT_CHARS, prompt=PROMPT,
                      reference=expected, samples=[])
        for _ in range(5):
            report["samples"].append(trial(conn, expected))
        print(json.dumps(report, indent=2))
