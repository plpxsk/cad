import json
from types import SimpleNamespace

import duckdb
import pytest

from cad import agent, db
from evals import grade


@pytest.fixture
def conn(tmp_path):
    path = tmp_path / "test.duckdb"
    with duckdb.connect(path) as setup:
        setup.execute("CREATE TABLE RAW_CONVERSATIONS AS SELECT '0000-000001' AS id")
        setup.execute("CREATE TABLE QA_PAIRS AS SELECT '0000-000001-001' AS pair_id, 2.5 AS score")
    with db.connect(path) as conn:
        yield conn


def sql_step(sql: str, result: str = "[]") -> agent.Step:
    return agent.Step("run_sql", json.dumps({"sql": sql}), result)


def context(run: agent.Run, reference: str = "") -> SimpleNamespace:
    return SimpleNamespace(output=run, metadata={"reference": reference})


def test_same_rows_allows_rounding():
    assert grade.same_rows([[2.4999]], [[2.5]])
    assert not grade.same_rows([[2.4]], [[2.5]])
    assert not grade.same_rows([[1], [2]], [[1]])


def test_same_rows_allows_extra_columns_and_any_order():
    assert grade.same_rows([[1073.97, 1011846]], [[1073.9658]])
    assert grade.same_rows([["b", 2], ["a", 1]], [[1], [2]])
    assert not grade.same_rows([[1, 2]], [[3]])


def test_last_sql_skips_failed_queries():
    run = agent.Run(steps=[sql_step("SELECT 1"), sql_step("SELECT oops", "ERROR: bad")])
    assert grade.last_sql(run) == "SELECT 1"


def test_same_rows_evaluator(conn):
    run = agent.Run(steps=[sql_step("SELECT round(score, 1) FROM QA_PAIRS")])
    assert grade.SameRows(conn).evaluate(context(run, "SELECT score FROM QA_PAIRS")).value
    assert not grade.SameRows(conn).evaluate(context(run, "SELECT 3")).value
    assert not grade.SameRows(conn).evaluate(context(agent.Run(), "SELECT 3")).value


def test_cited_ids_exist(conn):
    found = agent.Run(answer="See 0000-000001 and pair 0000-000001-001.")
    missing = agent.Run(answer="See 0000-000002.")
    assert grade.CitedIdsExist(conn).evaluate(context(found)).value
    assert not grade.CitedIdsExist(conn).evaluate(context(missing)).value


def test_within_tool_limit():
    over = agent.Run(steps=[sql_step("SELECT 1")] * (agent.MAX_TOOL_CALLS + 1))
    assert not grade.WithinToolLimit().evaluate(context(over)).value
