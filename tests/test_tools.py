import json

import duckdb
import pytest

from cad import db, embeddings, tools

PAIRS = [
    ("0000-000001-001", "0000-000001", 1, "How do I reverse a linked list in Python?", "Walk the list and flip each next pointer."),
    ("0000-000002-000", "0000-000002", 0, "What is the capital of France?", "Paris."),
    ("0000-000003-000", "0000-000003", 0, "Write a haiku about autumn leaves.", "Red leaves drift and fall."),
]


@pytest.fixture
def conn(tmp_path):
    path = tmp_path / "test.duckdb"
    with duckdb.connect(path) as setup:
        setup.execute("CREATE TABLE MESSAGES AS SELECT range AS idx FROM range(200)")
        setup.execute(
            "CREATE TABLE QA_PAIRS (pair_id VARCHAR, conversation_id VARCHAR, idx BIGINT, question VARCHAR, answer VARCHAR, system VARCHAR)"
        )
        setup.executemany("INSERT INTO QA_PAIRS VALUES (?, ?, ?, ?, ?, NULL)", PAIRS)
        setup.execute("INSTALL fts")
        setup.execute("LOAD fts")
        setup.execute("PRAGMA create_fts_index('QA_PAIRS', 'pair_id', 'question', 'answer')")
    with db.connect(path) as conn:
        yield conn


def test_select_returns_rows(conn):
    rows = json.loads(tools.run_tool(conn, "run_sql", {"sql": "SELECT count(*) AS n FROM QA_PAIRS;"}))
    assert rows == [{"n": 3}]


def test_rows_are_limited(conn):
    rows = json.loads(tools.run_tool(conn, "run_sql", {"sql": "SELECT idx FROM MESSAGES"}))
    assert rows["truncated"]
    assert len(rows["rows"]) == tools.MAX_ROWS


@pytest.mark.parametrize(
    "sql",
    ["DELETE FROM QA_PAIRS", "CREATE TABLE t AS SELECT 1", "SELECT 1; DROP TABLE QA_PAIRS"],
)
def test_writes_are_rejected(conn, sql):
    assert tools.run_tool(conn, "run_sql", {"sql": sql}).startswith("ERROR:")
    assert conn.execute("SELECT count(*) FROM QA_PAIRS").fetchone() == (3,)


def test_files_are_blocked(conn):
    result = tools.run_tool(conn, "run_sql", {"sql": "SELECT * FROM read_csv('/etc/hosts')"})
    assert result.startswith("ERROR: PermissionException")


def test_slow_query_is_interrupted(conn, monkeypatch):
    monkeypatch.setattr(tools, "TIMEOUT_SECONDS", 0.2)
    sql = "SELECT count(*) FROM range(100000000) a, range(100000000) b"
    assert tools.run_tool(conn, "run_sql", {"sql": sql}).startswith("ERROR: InterruptException")


def test_search_finds_matching_pair(conn):
    hits = json.loads(tools.run_tool(conn, "search", {"query": "linked list"}))
    assert [hit["pair_id"] for hit in hits] == ["0000-000001-001"]


def test_schema_includes_notes(conn):
    schema = tools.run_tool(conn, "describe_schema", {})
    assert "QA_PAIRS(pair_id VARCHAR" in schema
    assert tools.TABLES["QA_PAIRS"] in schema


def test_long_results_drop_rows_and_stay_valid_json(conn, monkeypatch):
    monkeypatch.setattr(tools, "RESULT_CHARS", 70)
    result = tools.run_tool(conn, "run_sql", {"sql": "SELECT idx FROM MESSAGES"})
    assert len(result) <= 70
    assert json.loads(result) == {"truncated": True, "rows": [{"idx": 0}, {"idx": 1}, {"idx": 2}]}


def test_long_text_is_cut(conn, monkeypatch):
    monkeypatch.setattr(tools, "RESULT_CHARS", 20)
    assert len(tools.run_tool(conn, "describe_schema", {})) == 20


def test_unknown_tool_is_an_error(conn):
    assert tools.run_tool(conn, "drop_everything", {}) == "ERROR: unknown tool 'drop_everything'"


def test_hybrid_combines_ranks_and_keeps_single_source_matches(conn):
    dimensions = embeddings.DIMENSIONS
    conn.execute(f"CREATE TEMP TABLE QA_VECTORS (pair_id VARCHAR, embedding FLOAT[{dimensions}])")
    query = [1.0, 0.0] + [0.0] * (dimensions - 2)
    other = [0.0, 1.0] + [0.0] * (dimensions - 2)
    conn.executemany("INSERT INTO QA_VECTORS VALUES (?, ?)", [(PAIRS[1][0], query), (PAIRS[0][0], other)])

    hits = json.loads(tools.search(conn, "linked", "vector", query))
    assert hits[0]["pair_id"] == PAIRS[1][0]
    hits = json.loads(tools.search(conn, "linked", "hybrid", query))
    assert [hit["pair_id"] for hit in hits] == [PAIRS[0][0], PAIRS[1][0]]
    assert hits[0]["score"] == pytest.approx(1 / 61 + 1 / 62, abs=1e-6)
    assert hits[1]["score"] == pytest.approx(1 / 61, abs=1e-6)
    hits = json.loads(tools.search(conn, "haiku", "hybrid", query))
    assert {hit["pair_id"] for hit in hits} == {row[0] for row in PAIRS}


def test_sql_exact_limit_is_complete(conn):
    rows = tools.run_sql(conn, f"SELECT idx FROM MESSAGES LIMIT {tools.MAX_ROWS}")
    assert len(rows) == tools.MAX_ROWS


def test_oversized_single_row_is_an_actionable_error(conn):
    result = tools.run_tool(conn, "run_sql", {"sql": "SELECT repeat('x', 5000)"})
    assert result.startswith("ERROR:")
    assert "left(" in result


def test_partial_result_is_visible_in_cli(conn, capsys):
    from cad import display

    display.show_result(tools.run_tool(conn, "run_sql", {"sql": "SELECT idx FROM MESSAGES"}))
    assert "Partial SQL result" in capsys.readouterr().out


def test_search_retains_eight_long_matches_and_system_context():
    with duckdb.connect() as conn:
        conn.execute("LOAD fts")
        conn.execute("""
            CREATE TABLE QA_PAIRS AS
            SELECT i::VARCHAR AS pair_id, i::VARCHAR AS conversation_id,
                   i::VARCHAR || repeat('prefix ', 80) || 'Sea Captain' || repeat(' suffix', 80) AS question,
                   repeat('prefix ', 80) || 'captain' || repeat(' suffix', 80) AS answer,
                   CASE WHEN i = 0 THEN 'Act as a sea captain' ELSE 'Be brief' END AS system
            FROM range(8) AS t(i)
        """)
        conn.execute("PRAGMA create_fts_index('QA_PAIRS', 'pair_id', 'question', 'answer')")
        result = tools.run_tool(conn, "search", {"query": "sea captain"})
    assert len(result) > tools.RESULT_CHARS
    hits = json.loads(result)
    assert len(hits) == tools.SEARCH_HITS
    assert [hit["system"] for hit in hits if "system" in hit] == ["Act as a sea captain"]
    for hit in hits:
        assert "Sea Captain" in hit["question"]
        assert "captain" in hit["answer"]
        for field in ("question", "answer"):
            assert hit[field].startswith("… ") and hit[field].endswith(" …")
            assert len(hit[field]) <= 300


def test_semantic_hit_without_literal_match_keeps_the_ask():
    from cad.search import search_hit

    question = "Context " + "x" * 500 + " Summarize this."
    answer = "Summary " + "x" * 500
    hit = search_hit(("a", "b", 1, question, answer, None), "synopsis")
    assert hit["question"].startswith("Context ") and hit["question"].endswith(" Summarize this.")
    assert hit["answer"].startswith("Summary ") and hit["answer"].endswith(" …")


def test_search_prefers_question_matches_and_removes_repeated_prompts():
    with duckdb.connect() as conn:
        conn.execute("LOAD fts")
        conn.execute("""
            CREATE TABLE QA_PAIRS AS SELECT * FROM (VALUES
                ('a', '1', 'example', 'orchard', NULL),
                ('b', '2', 'orchard', 'example', NULL),
                ('c', '3', ' Orchard ', 'example', NULL)
            ) t(pair_id, conversation_id, question, answer, system)
        """)
        conn.execute("PRAGMA create_fts_index('QA_PAIRS', 'pair_id', 'question', 'answer')")
        hits = json.loads(tools.search(conn, "orchard"))
        assert [hit["pair_id"] for hit in hits] == ["b", "a"]
