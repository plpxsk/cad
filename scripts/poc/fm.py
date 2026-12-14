"""Compare Apple's on-device Foundation Model (`fm respond`) with the current agent on SQL questions.

    python scripts/poc/fm.py > docs/reports/fm.md

Each question has a reference query. A system passes when the rows of its final SQL match the reference rows.
- fm: one shot. The schema and the question go to `fm respond`, which must reply with one DuckDB query.
- agent: the `cad` agent as it ships (OpenAI, needs OPENAI_API_KEY). Its last successful run_sql call is graded.
"""

import json
import math
import re
import subprocess
import sys
import time

from dotenv import load_dotenv

from cad import agent, db, tools

# (question, reference SQL)
CASES = [
    ("How many conversations are there?", "SELECT count(*) FROM RAW_CONVERSATIONS"),
    (
        "How many conversations have more than 4 messages?",
        "SELECT count(*) FROM (SELECT conversation_id FROM MESSAGES GROUP BY 1 HAVING count(*) > 4)",
    ),
    ("How many human messages are there?", "SELECT count(*) FROM MESSAGES WHERE role = 'human'"),
    ("What is the average answer length in characters?", "SELECT avg(length(answer)) FROM QA_PAIRS"),
    (
        "How many conversations have a non-empty system prompt?",
        "SELECT count(DISTINCT conversation_id) FROM MESSAGES WHERE role = 'system' AND text <> ''",
    ),
    (
        "What is the largest number of messages in a single conversation?",
        "SELECT max(n) FROM (SELECT count(*) AS n FROM MESSAGES GROUP BY conversation_id)",
    ),
    ("How many QA pairs have an answer longer than 2000 characters?", "SELECT count(*) FROM QA_PAIRS WHERE length(answer) > 2000"),
    (
        "How many conversations have exactly 2 messages?",
        "SELECT count(*) FROM (SELECT conversation_id FROM MESSAGES GROUP BY 1 HAVING count(*) = 2)",
    ),
    ("How many questions mention python, ignoring case?", "SELECT count(*) FROM QA_PAIRS WHERE question ILIKE '%python%'"),
    ("How many distinct system prompts are there?", "SELECT count(DISTINCT text) FROM MESSAGES WHERE role = 'system'"),
    (
        "How many conversations have more than one human question?",
        "SELECT count(*) FROM (SELECT conversation_id FROM QA_PAIRS GROUP BY 1 HAVING count(*) > 1)",
    ),
    ("What is the shortest non-empty question length in characters?", "SELECT min(length(question)) FROM QA_PAIRS WHERE question <> ''"),
]

FM_INSTRUCTIONS = """You write DuckDB SQL for a database about AI chat conversations.
Reply with exactly one SELECT statement and nothing else.

Schema:
{schema}"""


def fm_sql(conn, question: str) -> tuple[str | None, float]:
    instructions = FM_INSTRUCTIONS.format(schema=tools.describe_schema(conn))
    started = time.monotonic()
    out = subprocess.run(
        ["fm", "respond", "--no-stream", "--greedy", "--instructions", instructions, question],
        capture_output=True,
        text=True,
    )
    seconds = time.monotonic() - started
    fenced = re.search(r"```(?:sql)?\s*(.*?)```", out.stdout, re.S)
    sql = (fenced.group(1) if fenced else out.stdout).strip()
    return (sql or None), seconds


def agent_sql(conn, question: str) -> tuple[str | None, float]:
    calls = []

    def on_step(name: str, arguments: str, result: str) -> None:
        if name == "run_sql" and not result.startswith("ERROR"):
            calls.append(json.loads(arguments)["sql"])

    started = time.monotonic()
    agent.answer(conn, question, on_step=on_step)
    return (calls[-1] if calls else None), time.monotonic() - started


def rows(conn, sql: str) -> list[list]:
    result = tools.run_tool(conn, "run_sql", {"sql": sql})
    if result.startswith("ERROR"):
        raise ValueError(result)
    return sorted((list(row.values()) for row in tools.sql_rows(result)), key=str)


def same(a: list[list], b: list[list]) -> bool:
    def close(x, y):
        numbers = isinstance(x, int | float) and isinstance(y, int | float)
        return math.isclose(x, y, rel_tol=1e-3) if numbers else x == y

    return len(a) == len(b) and all(
        len(ra) == len(rb) and all(close(x, y) for x, y in zip(ra, rb)) for ra, rb in zip(a, b)
    )


def grade(conn, expected: list[list], sql: str | None) -> str:
    if sql is None:
        return "no SQL"
    try:
        return "pass" if same(rows(conn, sql), expected) else "wrong"
    except ValueError:
        return "error"


def one_line(sql: str | None) -> str:
    return "`" + " ".join((sql or "").split()).replace("|", "\\|") + "`" if sql else ""


def main() -> None:
    load_dotenv(db.ROOT / ".env")
    systems = {"fm": fm_sql, "agent": agent_sql}
    score = dict.fromkeys(systems, 0)
    seconds = dict.fromkeys(systems, 0.0)
    details = []
    table = []
    with db.connect() as conn:
        for question, reference in CASES:
            expected = rows(conn, reference)
            print(question, file=sys.stderr, flush=True)
            row = [question]
            for name, generate in systems.items():
                sql, took = generate(conn, question)
                verdict = grade(conn, expected, sql)
                score[name] += verdict == "pass"
                seconds[name] += took
                row.append(verdict)
                details.append((question, name, verdict, sql))
            print(f"  -> {row[1:]}", file=sys.stderr, flush=True)
            table.append(row)

    print("# Apple Foundation Model vs current agent: SQL accuracy\n")
    print(f"{len(CASES)} questions with a reference query; a pass means the final SQL returns the same rows.\n")
    print("| System | Passed | Accuracy | Avg seconds |\n|---|---|---|---|")
    for name in systems:
        n = len(CASES)
        print(f"| {name} | {score[name]}/{n} | {score[name] / n:.0%} | {seconds[name] / n:.1f} |")
    print("\n| Question | fm | agent |\n|---|---|---|")
    for question, fm_verdict, agent_verdict in table:
        print(f"| {question} | {fm_verdict} | {agent_verdict} |")
    print("\n## SQL\n\n| Question | System | Result | SQL |\n|---|---|---|---|")
    for question, name, verdict, sql in details:
        print(f"| {question} | {name} | {verdict} | {one_line(sql)} |")


if __name__ == "__main__":
    main()
