from types import SimpleNamespace

import pytest

from cad import agent
from evals.tokens import measure, verify_aggregate


def test_usage_across_sql_call(monkeypatch):
    call = SimpleNamespace(type="function_call", name="run_sql", arguments='{"sql":"SELECT 1"}', call_id="sql")

    def response(tokens, output):
        usage = SimpleNamespace(
            input_tokens=tokens,
            output_tokens=10,
            input_tokens_details=SimpleNamespace(cached_tokens=20),
            output_tokens_details=SimpleNamespace(reasoning_tokens=4),
        )
        return SimpleNamespace(id="test", usage=usage, output=output, output_text="OK")

    responses = iter([response(100, [call]), response(150, [])])
    client = SimpleNamespace(responses=SimpleNamespace(create=lambda **kwargs: next(responses)))
    monkeypatch.setattr(agent, "OpenAI", lambda: client)
    monkeypatch.setattr(agent.tools, "describe_schema", lambda conn: "")
    monkeypatch.setattr(agent.tools, "run_tool", lambda *args: '[{"1": 1}]')

    metrics, steps = measure(None, "Run SELECT 1")
    assert len(steps) == 1
    assert metrics["sql_calls"] == 1
    assert metrics["total"] == 270
    assert metrics["calls"] == [
        {"input": tokens, "cached": 20, "output": 10, "reasoning": 4}
        for tokens in (100, 150)
    ]


def test_only_reference_aggregate_reaches_followup():
    check = verify_aggregate(42)
    check("run_sql", "{}", '[{"count":42}]')
    with pytest.raises(ValueError):
        check("run_sql", "{}", '[{"count":42,"text":"example"}]')
    with pytest.raises(ValueError):
        check("run_sql", "{}", '[{"count":43}]')
    with pytest.raises(ValueError):
        check("search", "{}", '[{"count":42}]')


def test_partial_result_counts_only_delivered_rows(monkeypatch):
    from evals import tokens

    result = '{"truncated":true,"rows":[{"n":42}]}'
    step = agent.Step("run_sql", '{"sql":"SELECT 42;  "}', result)
    monkeypatch.setattr(tokens, "QUERIES", {"wide": "SELECT 42"})
    monkeypatch.setattr(tokens, "measure", lambda *args: ({}, [step]))
    with tokens.duckdb.connect() as conn:
        assert next(tokens.benchmark(conn))["delivered"] == 1
    with pytest.raises(ValueError):
        verify_aggregate(42)("run_sql", "{}", result)
