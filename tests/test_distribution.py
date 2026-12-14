import json

import duckdb
import pytest

from evals.distribution import aggregates_only, check, reference


def test_distribution():
    with duckdb.connect() as conn:
        conn.execute("""
            CREATE TABLE messages AS
            SELECT id AS conversation_id
            FROM (VALUES (1, 2), (2, 21), (3, 22)) AS lengths(id, n),
                 range(n)
        """)
        rows = reference(conn)
    assert len(rows) == 21
    assert rows[1] == ["2", "1", "33.33%", "33.33%"]
    assert rows[19] == ["20", "0", "0.00%", "33.33%"]
    assert rows[20] == ["21+", "2", "66.67%", "100.00%"]
    header = "| Messages | Conversations | Percentage | Cumulative percentage |\n|---|---|---|---|\n"
    answer = header + "\n".join("|" + "|".join(row) + "|" for row in rows)
    assert check(answer, rows) == []
    assert check(answer.replace("100.00%", "99.99%"), rows) == ["21+"]


def test_reject_text_before_followup():
    rows = [{"bucket": i, "n": 0, "pct": 0, "running": 0} for i in range(1, 22)]
    aggregates_only("run_sql", "{}", json.dumps(rows))
    rows[0]["n"] = "sample text"
    with pytest.raises(ValueError):
        aggregates_only("run_sql", "{}", json.dumps(rows))


def test_half_percentages_round_up():
    with duckdb.connect() as conn:
        conn.execute("""
            CREATE TABLE messages AS
            SELECT i AS conversation_id FROM range(800) t(i)
            UNION ALL SELECT i FROM range(1, 800) t(i)
        """)
        assert reference(conn)[0][2:] == ["0.13%", "0.13%"]
