import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import duckdb
from dotenv import load_dotenv

from cad import agent, db, tools

QUERIES = {
    "constant": "SELECT 1",
    "count": "SELECT count(*) FROM QA_PAIRS",
    "groups": "SELECT conversation_id, count(*) FROM MESSAGES GROUP BY conversation_id ORDER BY conversation_id LIMIT 20",
    "columns": "SELECT * FROM (DESCRIBE QA_PAIRS)",
    "wide": "SELECT * FROM QA_PAIRS ORDER BY pair_id LIMIT 50",
}
PROMPT = "Use run_sql exactly once with this exact SQL. Reply only OK after receiving the result.\n{}"


def measure(conn, question, on_step=None):
    run = agent.answer(conn, question, on_step=on_step)
    return {
        "input": run.input_tokens,
        "output": run.output_tokens,
        "total": run.input_tokens + run.output_tokens,
        "calls": run.usage,
        "sql_calls": run.sql_calls,
        "tools": [step.name for step in run.steps],
    }, run.steps


def benchmark(conn, repeats=3):
    for trial in range(1, repeats + 1):
        for name, sql in QUERIES.items():
            rows = len(conn.execute(sql).fetchall())
            metrics, steps = measure(conn, PROMPT.format(sql))
            if len(steps) != 1 or steps[0].name != "run_sql":
                raise ValueError((name, metrics))
            executed = json.loads(steps[0].arguments)["sql"]
            if executed.lower().strip().rstrip(";").split() != sql.lower().split():
                raise ValueError(executed)
            result = steps[0].result
            yield dict(case=name, trial=trial, sql=executed, rows=rows,
                       delivered=len(tools.sql_rows(result, allow_partial=True)), chars=len(result), **metrics)


def verify_aggregate(expected):
    def check(name, arguments, result):
        if name != "run_sql" or result.startswith("ERROR:"):
            raise ValueError("Expected a successful SQL aggregate")
        rows = tools.sql_rows(result)
        if len(rows) != 1 or list(rows[0].values()) != [expected]:
            raise ValueError(f"Expected only the reference aggregate for {arguments}")

    return check


def questions(conn, repeats=3):
    import yaml

    names = ("python_questions", "three_question_conversations", "average_messages")
    cases = {}
    for suite in ("sql", "hard"):
        path = Path(__file__).parent / "cases" / f"{suite}.yaml"
        for case in yaml.safe_load(path.read_text())["cases"]:
            if case["name"] in names:
                expected = conn.execute(case["metadata"]["reference"]).fetchone()[0]
                cases[case["name"]] = case["inputs"], expected

    for trial in range(1, repeats + 1):
        for name in names:
            question, expected = cases[name]
            metrics, steps = measure(conn, question, verify_aggregate(expected))
            if not steps:
                raise ValueError(f"No SQL for {name}")
            yield dict(
                case=name,
                trial=trial,
                question=question,
                reference=expected,
                sql=[json.loads(step.arguments)["sql"] for step in steps],
                chars=[len(step.result) for step in steps],
                **metrics,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--questions", action="store_true")
    args = parser.parse_args()
    load_dotenv()
    with db.connect() as conn:
        report = dict(date=datetime.now(timezone.utc).isoformat(), model=agent.MODEL,
                      effort=agent.EFFORT, database=db.DB_PATH.name, duckdb=duckdb.__version__,
                      max_rows=tools.MAX_ROWS, max_chars=tools.RESULT_CHARS)
        if args.questions:
            report["samples"] = list(questions(conn))
        else:
            report.update(prompt=PROMPT, samples=list(benchmark(conn)))
        json.dump(report, sys.stdout, indent=2)
        print()
