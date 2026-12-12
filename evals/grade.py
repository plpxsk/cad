import json
import math
import re
from dataclasses import dataclass
from decimal import Decimal

import duckdb
from pydantic_evals.evaluators import EvaluationReason, Evaluator, EvaluatorContext

from cad import agent, tools

# Conversation ids look like 0000-000001; pair ids add the question's idx, like 0000-000001-001.
CITED_ID = re.compile(r"\b\d{4}-\d{6}(?:-\d{3})?\b")
CONVERSATION_ID_CHARS = len("0000-000001")

MISSING_IDS_SQL = """
SELECT cited.id
FROM unnest($ids) AS cited(id)
WHERE NOT EXISTS (SELECT 1 FROM QA_PAIRS WHERE pair_id = cited.id)
  AND NOT EXISTS (SELECT 1 FROM RAW_CONVERSATIONS WHERE RAW_CONVERSATIONS.id = cited.id)
"""


# Reads values directly rather than through run_sql, whose JSON turns DECIMAL results into strings.
def rows(conn: duckdb.DuckDBPyConnection, sql: str) -> list[list]:
    sql = sql.strip().rstrip(";")
    return [list(row) for row in conn.execute(f"SELECT * FROM (\n{sql}\n) LIMIT {tools.MAX_ROWS}").fetchall()]


def same_rows(actual: list[list], expected: list[list]) -> bool:
    """Every expected column must appear among the actual columns, in any row order.

    The agent often adds a helpful column, such as the count behind an average, and that shouldn't fail it.
    """

    def close(x, y) -> bool:
        # The agent rounds decimals in SQL, as its prompt asks, so allow a little slack.
        numbers = isinstance(x, int | float | Decimal) and isinstance(y, int | float | Decimal)
        return math.isclose(float(x), float(y), rel_tol=1e-3) if numbers else x == y

    def same_column(a: tuple, b: tuple) -> bool:
        return all(close(x, y) for x, y in zip(sorted(a, key=str), sorted(b, key=str)))

    if len(actual) != len(expected):
        return False
    if not expected:
        return True
    actual_columns = list(zip(*actual))
    return all(any(same_column(a, e) for a in actual_columns) for e in zip(*expected))


def successful_sql(run: agent.Run) -> list[str]:
    return [
        json.loads(step.arguments)["sql"]
        for step in run.steps
        if step.name == "run_sql" and not step.result.startswith("ERROR")
    ]


def cited_ids(text: str) -> list[str]:
    return sorted(set(CITED_ID.findall(text)))


class Unsaved:
    # Reports record each evaluator's arguments; a connection can't be saved with the baseline.
    def build_serialization_arguments(self) -> dict:
        return {}


@dataclass
class SameRows(Unsaved, Evaluator):
    conn: duckdb.DuckDBPyConnection

    # Any successful query counts: the agent often gets the number first, then fetches an example.
    def evaluate(self, ctx: EvaluatorContext) -> EvaluationReason | dict:
        if "reference" not in ctx.metadata:
            return {}
        queries = successful_sql(ctx.output)
        if not queries:
            return EvaluationReason(False, "no successful run_sql call")
        with self.conn.cursor() as cursor:
            expected = rows(cursor, ctx.metadata["reference"])
            for sql in queries:
                try:
                    if same_rows(rows(cursor, sql), expected):
                        return EvaluationReason(True, sql)
                except duckdb.Error:
                    continue
        return EvaluationReason(False, f"no query returned {expected[:3]}")


@dataclass
class CitedIdsExist(Unsaved, Evaluator):
    conn: duckdb.DuckDBPyConnection

    def evaluate(self, ctx: EvaluatorContext) -> EvaluationReason:
        ids = cited_ids(ctx.output.answer)
        if not ids:
            return EvaluationReason(True, "no ids cited")
        with self.conn.cursor() as cursor:
            missing = [id for (id,) in cursor.execute(MISSING_IDS_SQL, {"ids": ids}).fetchall()]
        return EvaluationReason(not missing, f"missing {missing}" if missing else f"{len(ids)} ids found")


@dataclass
class ExampleCited(Unsaved, Evaluator):
    conn: duckdb.DuckDBPyConnection

    def evaluate(self, ctx: EvaluatorContext) -> EvaluationReason | dict:
        conversations = sorted({id[:CONVERSATION_ID_CHARS] for id in cited_ids(ctx.output.answer)})
        if "required_ids" in ctx.metadata:
            missing = sorted(set(ctx.metadata["required_ids"]) - set(conversations))
            return EvaluationReason(not missing, f"missing {missing}" if missing else "all required conversations cited")
        if "example" not in ctx.metadata:
            return {}
        if not conversations:
            return EvaluationReason(False, "no ids cited")
        sql = f"""
            SELECT DISTINCT conversation_id
            FROM ({ctx.metadata["example"]}) AS example(conversation_id)
            WHERE list_contains($ids, conversation_id)
        """
        with self.conn.cursor() as cursor:
            fitting = [id for (id,) in cursor.execute(sql, {"ids": conversations}).fetchall()]
        return EvaluationReason(bool(fitting), f"{fitting} fit" if fitting else f"none of {conversations} fit")


@dataclass
class WithinToolLimit(Evaluator):
    def evaluate(self, ctx: EvaluatorContext) -> EvaluationReason:
        calls = len(ctx.output.steps)
        return EvaluationReason(calls <= agent.MAX_TOOL_CALLS, f"{calls} tool calls")


@dataclass
class SearchRanking(Unsaved, Evaluator):
    conn: duckdb.DuckDBPyConnection

    def evaluate(self, ctx: EvaluatorContext) -> dict[str, float]:
        hits = ctx.output
        sql = f"""
            SELECT pair_id, lower(trim(question))
            FROM QA_PAIRS WHERE list_contains($ids, pair_id) AND ({ctx.metadata['relevant']})
        """
        with self.conn.cursor() as cursor:
            relevant = dict(cursor.execute(sql, {"ids": hits}).fetchall())
        ranks = [rank for rank, id in enumerate(hits, start=1) if id in relevant]
        return {
            "precision": len(relevant) / tools.SEARCH_HITS,
            "unique_precision": len(set(relevant.values())) / tools.SEARCH_HITS,
            "reciprocal_rank": 1 / ranks[0] if ranks else 0.0,
        }
