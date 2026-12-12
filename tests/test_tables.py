import importlib.util
from pathlib import Path

import duckdb
import pytest

# scripts/data holds standalone scripts, not a package.
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "data" / "tables.py"
spec = importlib.util.spec_from_file_location("tables", SCRIPT)
tables = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tables)

BOILERPLATE = (
    "You are the text completion model and you must complete the assistant answer below, "
    "only send the completion based on the system instructions."
)
CONVERSATIONS = [
    ("0000-000001", [("system", "Be brief."), ("human", "What is 2 + 2?"), ("gpt", "4"), ("human", "And 3 + 3?"), ("gpt", "6")]),
    ("0000-000002", [("human", f"{BOILERPLATE}\nuser: descriptive answer for sort a list in python with proper code examples and outputs.\nassistant:"), ("gpt", "Use sorted().")]),
    ("0000-000003", [("human", f"{BOILERPLATE}\nsystem:Read a file in Python.\n\nassistant:"), ("gpt", "Use open().")]),
    ("0000-000004", [("human", f"{BOILERPLATE} but no user line"), ("gpt", "?")]),
    ("0000-000005", [("human", f"{BOILERPLATE}\nuser: hi\nassistant: Hello!\nuser: what is your name?\nassistant:"), ("gpt", "Caduceus.")]),
]


@pytest.fixture
def conn():
    conn = duckdb.connect()
    conn.execute('CREATE TABLE RAW_CONVERSATIONS (id VARCHAR, conversations STRUCT("from" VARCHAR, "value" VARCHAR)[])')
    for conversation_id, messages in CONVERSATIONS:
        turns = [{"from": role, "value": text} for role, text in messages]
        conn.execute("INSERT INTO RAW_CONVERSATIONS VALUES (?, ?)", [conversation_id, turns])
    tables.build_messages(conn)
    tables.build_qa_pairs(conn)
    return conn


def questions(conn) -> dict[str, str]:
    return dict(conn.execute("SELECT pair_id, question FROM QA_PAIRS").fetchall())


def test_messages_are_numbered_from_zero(conn):
    rows = conn.execute("SELECT idx, role FROM MESSAGES WHERE conversation_id = '0000-000001' ORDER BY idx").fetchall()
    assert rows == [(0, "system"), (1, "human"), (2, "gpt"), (3, "human"), (4, "gpt")]


def test_qa_pairs_join_each_question_to_its_reply(conn):
    rows = conn.execute(
        "SELECT pair_id, system, question, answer FROM QA_PAIRS WHERE conversation_id = '0000-000001' ORDER BY pair_id"
    ).fetchall()
    assert rows == [
        ("0000-000001-001", "Be brief.", "What is 2 + 2?", "4"),
        ("0000-000001-003", "Be brief.", "And 3 + 3?", "6"),
    ]


def test_prompt_template_and_wrapper_are_stripped(conn):
    assert tables.strip_prompt_template(conn) == 3
    assert questions(conn)["0000-000002-000"] == "sort a list in python"
    assert questions(conn)["0000-000003-000"] == "Read a file in Python."


def test_last_user_line_is_the_ask(conn):
    tables.strip_prompt_template(conn)
    assert questions(conn)["0000-000005-000"] == "what is your name?"


def test_unmatched_template_and_raw_text_are_kept(conn):
    tables.strip_prompt_template(conn)
    assert questions(conn)["0000-000004-000"] == f"{BOILERPLATE} but no user line"
    (raw,) = conn.execute("SELECT raw_question FROM QA_PAIRS WHERE pair_id = '0000-000002-000'").fetchone()
    assert raw.startswith(BOILERPLATE)


def test_rebuilding_pairs_removes_stale_vectors_and_tags(conn):
    conn.execute("CREATE TABLE QA_VECTORS AS SELECT pair_id FROM QA_PAIRS")
    conn.execute("CREATE TABLE CONVERSATION_TAGS AS SELECT conversation_id FROM QA_PAIRS")
    tables.build_qa_pairs(conn)
    tables_left = conn.execute("SHOW TABLES").fetchall()
    assert ("QA_VECTORS",) not in tables_left
    assert ("CONVERSATION_TAGS",) not in tables_left
