from types import SimpleNamespace
from unittest.mock import Mock

import duckdb

from cad import agent


def test_parallel_calls_share_one_budget(monkeypatch):
    client = Mock()
    monkeypatch.setattr(agent, "OpenAI", lambda: client)
    calls = [
        SimpleNamespace(type="function_call", name="describe_schema", arguments="{}", call_id=str(i))
        for i in range(8)
    ]
    usage = SimpleNamespace(input_tokens=10, output_tokens=1)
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
