from unittest.mock import Mock

import duckdb
import pytest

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
        assert run_code(conn, code, 4) == ("6", 4)
        result, calls = run_code(conn, code, 3)
        assert "Tool call limit" in result
        assert calls == 3


def test_script_limits():
    with duckdb.connect() as conn:
        assert run_code(conn, 'open("/etc/passwd")', 1)[0].startswith("ERROR:")
        result, calls = run_code(conn, 'run_sql("invalid")', 1)
        assert result.startswith("ERROR:")
        assert calls == 1
        result, _ = run_code(conn, 'print("x" * 10000)', 1)
        assert len(result) == tools.RESULT_CHARS
        assert result.endswith("[truncated]")


@pytest.mark.parametrize(("arguments", "expected", "sql_calls"), [
    ("{}", "ERROR: missing code", 0),
    ("""{"code":"for i in range(3): print(run_sql('SELECT 1 AS n')[0]['n'])"}""", "1\n1\n1", 3),
])
def test_script_result_and_sql_count(monkeypatch, arguments, expected, sql_calls):
    client = Mock()
    monkeypatch.setattr(agent, "OpenAI", lambda: client)
    call = Mock(type="function_call", arguments=arguments, call_id="1")
    call.name = "run_code"
    usage = Mock(input_tokens=0, output_tokens=0)
    client.responses.create.side_effect = [
        Mock(output=[call], usage=usage),
        Mock(output=[], usage=usage, output_text="done"),
    ]
    with duckdb.connect() as conn:
        run = agent.answer(conn, "question", code_mode=True, on_step=display.show_step)
    assert run.answer == "done"
    assert len(run.steps) == 1
    assert run.sql_calls == sql_calls
    assert client.responses.create.call_args.kwargs["input"][0]["output"] == expected


def test_sql_preserves_wide_rows_and_rejects_overflow():
    with duckdb.connect() as conn:
        sql = f"SELECT repeat('x', 5000) AS txt FROM range({tools.MAX_ROWS})"
        code = f'rows = run_sql("{sql}")\nprint(len(rows), len(rows[-1]["txt"]))'
        assert run_code(conn, code, 1) == (f"{tools.MAX_ROWS} 5000", 1)
        sql = f"SELECT * FROM range({tools.MAX_ROWS + 1})"
        assert f"exceeds {tools.MAX_ROWS} rows" in run_code(conn, f'run_sql("{sql}")', 1)[0]


def test_search_returns_top_hits(monkeypatch):
    monkeypatch.setattr(tools, "search_sql", lambda mode: "SELECT repeat($query, 300) AS question FROM hits LIMIT $hits")
    monkeypatch.setattr(tools, "search_hit", lambda row, query: {"question": row[0]})
    with duckdb.connect() as conn:
        conn.execute(f"CREATE TABLE hits AS SELECT * FROM range({tools.SEARCH_HITS})")
        code = 'print(len(search("keyword")))'
        assert run_code(conn, code, 1) == (str(tools.SEARCH_HITS), 0)
        conn.execute("INSERT INTO hits VALUES (99)")
        assert run_code(conn, code, 1) == (str(tools.SEARCH_HITS), 0)


def test_error_preserves_output(monkeypatch):
    monkeypatch.setattr(tools, "search", Mock(side_effect=RuntimeError("offline")))
    with duckdb.connect() as conn:
        result, _ = run_code(conn, 'print("progress")\nsearch("keyword")', 1)
    assert result.startswith("ERROR:")
    assert "offline" in result
    assert "progress" in result


def test_script_receives_native_sql_values():
    with duckdb.connect() as conn:
        code = '''row = run_sql("SELECT DATE '2025-01-01' AS d, 1.25 AS n")[0]
print(row["d"].year, row["n"] * 2)'''
        assert run_code(conn, code) == ("2025 2.50", 1)
