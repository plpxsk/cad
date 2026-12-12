from types import SimpleNamespace
from unittest.mock import Mock

import duckdb
import pytest

from cad import tools
from scripts.data import tags


def database():
    conn = duckdb.connect()
    conn.execute("""
        CREATE TABLE QA_PAIRS AS SELECT * FROM (VALUES
            ('a', 3, 'teacher', 'later turn'),
            ('a', 1, 'teacher', 'solve 2x=8'),
            ('b', 0, NULL, repeat('context ', 200) || 'translate to French')
        ) t(conversation_id, idx, system, question)
    """)
    return conn


def response(category):
    label = SimpleNamespace(choice=category, confidence=0.95)
    return SimpleNamespace(choices={"category": label}, model=tags.MODEL)


def test_opening_turns_and_cache(tmp_path):
    cache = tmp_path / "tags.duckdb"
    client = Mock()
    client.system_one.side_effect = lambda state, questions: response("math" if state["system_prompt"] else "translation")
    with database() as conn:
        assert "CONVERSATION_TAGS" not in tools.describe_schema(conn)
        assert tags.build(conn, client, 2, cache) == 2
        assert "CONVERSATION_TAGS" in tools.describe_schema(conn)
        rows = conn.execute("SELECT conversation_id, category, confidence FROM CONVERSATION_TAGS ORDER BY 1").fetchall()
        assert rows == [("a", "math", 0.95), ("b", "translation", 0.95)]
    states = [call.kwargs["state"] for call in client.system_one.call_args_list]
    assert {"system_prompt": "teacher", "request": "solve 2x=8"} in states
    assert any(s["request"].endswith("translate to French") and len(s["request"]) < 900 for s in states)
    with database() as conn:
        assert tags.build(conn, client, 2, cache) == 0
    with database() as conn:
        conn.execute("UPDATE QA_PAIRS SET question = 'solve 3x=9' WHERE idx = 1")
        assert tags.build(conn, client, 2, cache) == 1


def test_tag_build_resumes_after_interruption(tmp_path):
    cache = tmp_path / "tags.duckdb"
    client = Mock()
    client.system_one.side_effect = [response("math"), RuntimeError("interrupted"), response("translation")]
    with database() as conn, pytest.raises(RuntimeError):
        tags.build(conn, client, 2, cache)
    with database() as conn:
        assert tags.build(conn, client, 2, cache) == 1
        assert conn.execute("SELECT count(*) FROM CONVERSATION_TAGS").fetchone() == (2,)
