from unittest.mock import Mock

import duckdb

from cad import agent, display, tools
from cad.code_mode import run_code


def test_batch_returns_only_summary():
    code = """
rows = run_sql("select i from range(3) as t(i)")
total = 0
for row in rows:
    total += run_sql(f"select {row['i']} + 1 as n")[0]["n"]
print(total)
"""
    with duckdb.connect() as conn:
        assert run_code(conn, code, 4) == "6"
        assert "Tool call limit" in run_code(conn, code, 3)


def test_script_limits():
    with duckdb.connect() as conn:
        assert run_code(conn, 'open("/etc/passwd")', 1).startswith("ERROR:")
        assert run_code(conn, 'run_sql("invalid")', 1).startswith("ERROR:")
        result = run_code(conn, 'print("x" * 10000)', 1)
        assert len(result) == tools.RESULT_CHARS
        assert result.endswith("[truncated]")


def test_missing_code_returns_error_to_model(monkeypatch):
    client = Mock()
    monkeypatch.setattr(agent, "OpenAI", lambda: client)
    call = Mock(type="function_call", arguments="{}", call_id="1")
    call.name = "run_code"
    usage = Mock(input_tokens=0, output_tokens=0)
    client.responses.create.side_effect = [
        Mock(output=[call], usage=usage),
        Mock(output=[], usage=usage, output_text="done"),
    ]
    with duckdb.connect() as conn:
        run = agent.answer(conn, "question", code_mode=True, on_step=display.show_step)
    assert run.answer == "done"
    assert client.responses.create.call_args.kwargs["input"][0]["output"] == "ERROR: missing code"


def test_sql_preserves_wide_rows_and_rejects_overflow():
    with duckdb.connect() as conn:
        sql = f"SELECT repeat('x', 5000) AS txt FROM range({tools.MAX_ROWS})"
        code = f'rows = run_sql("{sql}")\nprint(len(rows), len(rows[-1]["txt"]))'
        assert run_code(conn, code, 1) == f"{tools.MAX_ROWS} 5000"
        sql = f"SELECT * FROM range({tools.MAX_ROWS + 1})"
        assert f"exceeds {tools.MAX_ROWS} rows" in run_code(conn, f'run_sql("{sql}")', 1)


def test_search_returns_top_hits(monkeypatch):
    monkeypatch.setattr(tools, "search_sql", lambda mode: "SELECT repeat($query, 300) AS question FROM hits LIMIT $hits")
    monkeypatch.setattr(tools, "search_hit", lambda row, query: {"question": row[0]})
    with duckdb.connect() as conn:
        conn.execute(f"CREATE TABLE hits AS SELECT * FROM range({tools.SEARCH_HITS})")
        code = 'print(len(search("keyword")))'
        assert run_code(conn, code, 1) == str(tools.SEARCH_HITS)
        conn.execute("INSERT INTO hits VALUES (99)")
        assert run_code(conn, code, 1) == str(tools.SEARCH_HITS)


def test_error_preserves_output(monkeypatch):
    monkeypatch.setattr(tools, "search", Mock(side_effect=RuntimeError("offline")))
    with duckdb.connect() as conn:
        result = run_code(conn, 'print("progress")\nsearch("keyword")', 1)
    assert result.startswith("ERROR:")
    assert "offline" in result
    assert "progress" in result
