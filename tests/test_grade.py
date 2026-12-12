import json
from decimal import Decimal
from types import SimpleNamespace

import duckdb
import pytest

from cad import agent, db, tools
from evals import grade

PAIRS = [
    ("0000-000001-001", "0000-000001", "How do I reverse a linked list?", 2.5),
    ("0000-000002-000", "0000-000002", "What is the capital of France?", 1.0),
]


@pytest.fixture
def conn(tmp_path):
    path = tmp_path / "test.duckdb"
    with duckdb.connect(path) as setup:
        setup.execute("CREATE TABLE QA_PAIRS (pair_id VARCHAR, conversation_id VARCHAR, question VARCHAR, score DOUBLE)")
        setup.executemany("INSERT INTO QA_PAIRS VALUES (?, ?, ?, ?)", PAIRS)
        setup.execute("CREATE TABLE RAW_CONVERSATIONS AS SELECT DISTINCT conversation_id AS id FROM QA_PAIRS")
    with db.connect(path) as conn:
        yield conn


def sql_step(sql: str, result: str = "[]") -> agent.Step:
    return agent.Step("run_sql", json.dumps({"sql": sql}), result)


def context(output, **metadata) -> SimpleNamespace:
    return SimpleNamespace(output=output, metadata=metadata)


def test_same_rows_allows_rounding():
    assert grade.same_rows([[2.4999]], [[2.5]])
    assert not grade.same_rows([[2.4]], [[2.5]])
    assert not grade.same_rows([[1], [2]], [[1]])
    assert grade.same_rows([[Decimal("32.2")]], [[32.2]])


def test_same_rows_allows_extra_columns_and_any_order():
    assert grade.same_rows([[1073.97, 1011846]], [[1073.9658]])
    assert grade.same_rows([["b", 2], ["a", 1]], [[1], [2]])
    assert not grade.same_rows([[1, 2]], [[3]])


def test_successful_sql_skips_failed_queries():
    run = agent.Run(steps=[sql_step("SELECT 1"), sql_step("SELECT oops", "ERROR: bad")])
    assert grade.successful_sql(run) == ["SELECT 1"]


def test_same_rows_evaluator_accepts_any_query(conn):
    run = agent.Run(steps=[sql_step("SELECT count(*) FROM QA_PAIRS"), sql_step("SELECT pair_id FROM QA_PAIRS")])
    assert grade.SameRows(conn).evaluate(context(run, reference="SELECT 2")).value
    assert not grade.SameRows(conn).evaluate(context(run, reference="SELECT 3")).value
    assert not grade.SameRows(conn).evaluate(context(agent.Run(), reference="SELECT 3")).value


def test_checks_without_their_metadata_are_skipped(conn):
    assert grade.SameRows(conn).evaluate(context(agent.Run())) == {}
    assert grade.ExampleCited(conn).evaluate(context(agent.Run())) == {}


def test_cited_ids_exist(conn):
    found = agent.Run(answer="See 0000-000001 and pair 0000-000001-001.")
    missing = agent.Run(answer="See 0000-000009.")
    assert grade.CitedIdsExist(conn).evaluate(context(found)).value
    assert not grade.CitedIdsExist(conn).evaluate(context(missing)).value


def test_example_cited(conn):
    linked_list = "SELECT conversation_id FROM QA_PAIRS WHERE question ILIKE '%linked list%'"
    fits = agent.Run(answer="For example pair 0000-000001-001.")
    wrong = agent.Run(answer="For example 0000-000002.")
    assert grade.ExampleCited(conn).evaluate(context(fits, example=linked_list)).value
    assert not grade.ExampleCited(conn).evaluate(context(wrong, example=linked_list)).value
    assert not grade.ExampleCited(conn).evaluate(context(agent.Run(), example=linked_list)).value


def test_within_tool_limit():
    over = agent.Run(steps=[sql_step("SELECT 1")] * (agent.MAX_TOOL_CALLS + 1))
    assert not grade.WithinToolLimit().evaluate(context(over)).value


def test_search_ranking(conn):
    hits = ["0000-000002-000", "0000-000001-001"]
    scores = grade.SearchRanking(conn).evaluate(context(hits, relevant="question ILIKE '%linked list%'"))
    assert scores == {"precision": 1 / tools.SEARCH_HITS, "unique_precision": 1 / tools.SEARCH_HITS, "reciprocal_rank": 0.5}


def test_same_rows_evaluator_compares_decimals_with_floats(conn):
    run = agent.Run(steps=[sql_step("SELECT round(100.0 * 1 / 3, 1)")])
    assert grade.SameRows(conn).evaluate(context(run, reference="SELECT 33.3::DOUBLE")).value


def test_required_citations_include_every_tie(conn):
    required = [row[1] for row in PAIRS]
    run = agent.Run(answer="First 0000-000001.")
    check = grade.ExampleCited(conn)
    assert not check.evaluate(context(run, required_ids=required)).value
    run.answer += " Tied with 0000-000002-000."
    assert check.evaluate(context(run, required_ids=required)).value


def test_duplicate_questions_only_count_once_for_unique_precision():
    with duckdb.connect() as conn:
        conn.execute("CREATE TABLE QA_PAIRS AS SELECT * FROM (VALUES ('a', 'Same'), ('b', ' same ')) t(pair_id, question)")
        scores = grade.SearchRanking(conn).evaluate(context(["a", "b"], relevant="true"))
    assert scores["precision"] == 2 / tools.SEARCH_HITS
    assert scores["unique_precision"] == 1 / tools.SEARCH_HITS
