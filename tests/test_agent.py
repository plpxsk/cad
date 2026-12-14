import json
from types import SimpleNamespace
from unittest.mock import Mock

import duckdb
import pytest
from typer.testing import CliRunner

from cad import agent, cli, db, embeddings


def test_parallel_calls_share_one_budget(monkeypatch):
    client = Mock()
    monkeypatch.setattr(agent, "OpenAI", lambda: client)
    calls = [
        SimpleNamespace(type="function_call", name="describe_schema", arguments="{}", call_id=str(i))
        for i in range(8)
    ]
    usage = SimpleNamespace(input_tokens=10, output_tokens=1,
                            input_tokens_details=SimpleNamespace(cached_tokens=0),
                            output_tokens_details=SimpleNamespace(reasoning_tokens=0))
    client.responses.create.side_effect = [
        SimpleNamespace(id="first", output=calls[:5], usage=usage),
        SimpleNamespace(id="second", output=calls[5:], usage=usage),
        SimpleNamespace(output=[], output_text="done", usage=usage),
    ]
    execute = Mock(return_value="schema")
    monkeypatch.setattr(agent.tools, "run_tool", execute)
    callback = Mock()
    with duckdb.connect() as conn:
        run = agent.answer(conn, "question", callback)

    assert execute.call_count == callback.call_count == len(run.steps) == 6
    final = client.responses.create.call_args.kwargs
    assert final["tool_choice"] == "none"
    assert [item["call_id"] for item in final["input"]] == ["5", "6", "7"]
    assert [item["output"] for item in final["input"]] == ["schema", "Tool limit reached", "Tool limit reached"]
    assert run.answer == "done"


@pytest.mark.parametrize("code_mode", [False, True])
def test_hybrid_search_embeds_the_query(monkeypatch, tmp_path, code_mode):
    client = Mock()
    monkeypatch.setattr(agent, "OpenAI", lambda: client)
    monkeypatch.setattr(agent.tools, "OpenAI", lambda **kwargs: client)
    vector = [1.0] * embeddings.DIMENSIONS
    client.embeddings.create.return_value.data = [SimpleNamespace(embedding=vector)]
    call = SimpleNamespace(type="function_call", name="search", arguments='{"query":"sunlight"}', call_id="1")
    usage = SimpleNamespace(input_tokens=1, output_tokens=1,
                            input_tokens_details=SimpleNamespace(cached_tokens=0),
                            output_tokens_details=SimpleNamespace(reasoning_tokens=0))
    client.responses.create.side_effect = [
        SimpleNamespace(id="first", output=[call], usage=usage),
        SimpleNamespace(output=[], output_text="done", usage=usage),
    ]
    path = tmp_path / "test.duckdb"
    connect = db.connect
    monkeypatch.setattr(db, "connect", lambda: connect(path))
    with duckdb.connect(path) as conn:
        conn.execute("LOAD fts")
        conn.execute("""
            CREATE TABLE QA_PAIRS AS
            SELECT 'id' AS pair_id, 'chat' AS conversation_id, 'plant' AS question, 'photosynthesis' AS answer, NULL AS system
        """)
        conn.execute("PRAGMA create_fts_index('QA_PAIRS', 'pair_id', 'question', 'answer')")
        conn.execute(
            f"CREATE TABLE QA_VECTORS AS SELECT 'id' AS pair_id, ?::FLOAT[{embeddings.DIMENSIONS}] AS embedding",
            [vector],
        )
    args = ["agent", "--hybrid"]
    if code_mode:
        args.append("--code-mode")
        call.name = "run_code"
        call.arguments = json.dumps({"code": 'print(search("sunlight"))'})
    result = CliRunner().invoke(cli.app, [*args, "plants"])
    assert result.exit_code == 0, result.output
    assert "photosynthesis" in client.responses.create.call_args.kwargs["input"][0]["output"]
    assert client.embeddings.create.call_args.kwargs["input"] == ["sunlight"]


@pytest.mark.parametrize("flags", [[], ["--tokens"], ["--code-mode", "--tokens"]])
def test_token_footer(monkeypatch, flags):
    monkeypatch.setattr(db, "connect", lambda: duckdb.connect())
    run = agent.Run(answer="Done", input_tokens=1302, output_tokens=25)
    monkeypatch.setattr(agent, "answer", Mock(return_value=run))
    result = CliRunner().invoke(cli.app, ["agent", *flags, "question"])
    assert result.exit_code == 0, result.output
    footer = result.output.strip().splitlines()[-1]
    assert footer.startswith("0 tool calls · ")
    if "--tokens" in flags:
        assert footer.endswith("s · 1,302 input + 25 output = 1,327 tokens")
    else:
        assert "tokens" not in footer
