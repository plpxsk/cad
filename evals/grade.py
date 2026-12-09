import json
import math
import re
from dataclasses import dataclass

import duckdb
from pydantic_evals.evaluators import EvaluationReason, Evaluator, EvaluatorContext

from cad import agent, tools

# Conversation ids look like 0000-000001; pair ids add the question's idx, like 0000-000001-001.
CITED_ID = re.compile(r"\b\d{4}-\d{6}(?:-\d{3})?\b")

MISSING_IDS_SQL = """
SELECT cited.id
FROM unnest($ids) AS cited(id)
WHERE NOT EXISTS (SELECT 1 FROM QA_PAIRS WHERE pair_id = cited.id)
  AND NOT EXISTS (SELECT 1 FROM RAW_CONVERSATIONS WHERE RAW_CONVERSATIONS.id = cited.id)
"""


def rows(conn: duckdb.DuckDBPyConnection, sql: str) -> list[list]:
    result = tools.run_tool(conn, "run_sql", {"sql": sql})
    if result.startswith("ERROR"):
        raise ValueError(result)
    return [list(row.values()) for row in json.loads(result)]


def same_rows(actual: list[list], expected: list[list]) -> bool:
    """Every expected column must appear among the actual columns, in any row order.

    The agent often adds a helpful column, such as the count behind an average, and that shouldn't fail it.
    """

    def close(x, y) -> bool:
        # The agent rounds decimals in SQL, as its prompt asks, so allow a little slack.
        numbers = isinstance(x, int | float) and isinstance(y, int | float)
        return math.isclose(x, y, rel_tol=1e-3) if numbers else x == y

    def same_column(a: list, b: list) -> bool:
        return all(close(x, y) for x, y in zip(sorted(a, key=str), sorted(b, key=str)))

    if len(actual) != len(expected):
        return False
    if not expected:
        return True
    actual_columns = [list(column) for column in zip(*actual)]
    return all(any(same_column(a, e) for a in actual_columns) for e in zip(*expected))


def last_sql(run: agent.Run) -> str | None:
    queries = [
        json.loads(step.arguments)["sql"]
        for step in run.steps
        if step.name == "run_sql" and not step.result.startswith("ERROR")
    ]
    return queries[-1] if queries else None


class Unsaved:
    # Reports record each evaluator's arguments; a connection can't be saved with the baseline.
    def build_serialization_arguments(self) -> dict:
        return {}


@dataclass
class SameRows(Unsaved, Evaluator):
    conn: duckdb.DuckDBPyConnection

    def evaluate(self, ctx: EvaluatorContext) -> EvaluationReason:
        sql = last_sql(ctx.output)
        if sql is None:
            return EvaluationReason(False, "no successful run_sql call")
        with self.conn.cursor() as cursor:
            expected = rows(cursor, ctx.metadata["reference"])
            try:
                actual = rows(cursor, sql)
            except ValueError as error:
                return EvaluationReason(False, str(error))
        return EvaluationReason(same_rows(actual, expected), f"got {actual[:3]}, expected {expected[:3]}")


@dataclass
class CitedIdsExist(Unsaved, Evaluator):
    conn: duckdb.DuckDBPyConnection

    def evaluate(self, ctx: EvaluatorContext) -> EvaluationReason:
        ids = sorted(set(CITED_ID.findall(ctx.output.answer)))
        if not ids:
            return EvaluationReason(True, "no ids cited")
        with self.conn.cursor() as cursor:
            missing = [id for (id,) in cursor.execute(MISSING_IDS_SQL, {"ids": ids}).fetchall()]
        return EvaluationReason(not missing, f"missing {missing}" if missing else f"{len(ids)} ids found")


@dataclass
class WithinToolLimit(Evaluator):
    def evaluate(self, ctx: EvaluatorContext) -> EvaluationReason:
        calls = len(ctx.output.steps)
        return EvaluationReason(calls <= agent.MAX_TOOL_CALLS, f"{calls} tool calls")
