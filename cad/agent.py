import json
from collections.abc import Callable
from dataclasses import dataclass, field

import duckdb
from openai import OpenAI

from cad import tools
from cad.code_mode import INSTRUCTIONS as CODE_INSTRUCTIONS, run_code

MODEL = "gpt-6-luna"
EFFORT = "low"
MAX_TOOL_CALLS = 6

INSTRUCTIONS = """You answer questions about the Hermes 3 dataset of AI chat conversations, stored in DuckDB.

Tools:
- run_sql for counts, lengths and other numbers, and to read conversations by id. Write DuckDB SQL with one
  clause per line, and round decimals in SQL. To read text, select left(text, 300), not whole messages, and
  fetch several conversations in one query.
- search to find examples. {search_hint}
- describe_schema only if the schema below seems out of date; it returns the same text.

Use both run_sql and search when a question needs numbers and examples.
{limits}
When a category isn't a column, state how you defined it in your answer. Check the top candidates' text
against that definition. Exclude false positives from the ranking even if they match a keyword.
Include ties at the cutoff and describe any gaps in coverage.
Base your answer only on tool results, keep it short, and cite the numbers you found and the pair_ids or
conversation_ids of the examples you show.

Schema:
{schema}
"""


def function(name: str, description: str, properties: dict) -> dict:
    return {
        "type": "function",
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
        "strict": True,
    }


TOOL_SPECS = [
    function(
        "run_sql",
        f"Run one read-only DuckDB SELECT. Returns at most {tools.MAX_ROWS} rows as JSON.",
        {"sql": {"type": "string"}},
    ),
    function(
        "search",
        f"Search over question and answer text. Returns up to {tools.SEARCH_HITS} QA pairs. Ellipses mark shortened text.",
        {"query": {"type": "string"}},
    ),
    function("describe_schema", "List the tables, their columns and usage notes.", {}),
]

OnStep = Callable[[str, str, str], None]


@dataclass
class Step:
    name: str
    arguments: str
    result: str


@dataclass
class Run:
    answer: str = ""
    steps: list[Step] = field(default_factory=list)
    sql_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    usage: list[dict[str, int]] = field(default_factory=list)


def answer(
    conn: duckdb.DuckDBPyConnection,
    question: str,
    on_step: OnStep | None = None,
    model: str = MODEL,
    effort: str = EFFORT,
    hybrid: bool = False,
    code_mode: bool = False,
) -> Run:
    client = OpenAI()
    search_hint = "For BM25 keyword search, pass 2-5 distinctive words."
    mode = "hybrid" if hybrid else "bm25"
    if hybrid:
        search_hint = "Use a short phrase. Search combines keywords with semantic matches from the embedded sample."
    specs = TOOL_SPECS
    limits = f"You have up to {MAX_TOOL_CALLS} tool calls. If truncated is true, narrow the SQL query."
    if code_mode:
        limits = f"You can run up to {MAX_TOOL_CALLS} scripts.\n{CODE_INSTRUCTIONS}"
        specs = [
            function("run_code", "Run Python and return its printed summary.", {"code": {"type": "string"}})
        ]
    request = {
        "model": model,
        "reasoning": {"effort": effort},
        "instructions": INSTRUCTIONS.format(
            limits=limits, schema=tools.describe_schema(conn), search_hint=search_hint
        ),
        "tools": specs,
    }
    run = Run()

    def respond(**kwargs):
        response = client.responses.create(**request, **kwargs)
        run.usage.append({
            "input": response.usage.input_tokens,
            "cached": response.usage.input_tokens_details.cached_tokens,
            "output": response.usage.output_tokens,
            "reasoning": response.usage.output_tokens_details.reasoning_tokens,
        })
        run.input_tokens += response.usage.input_tokens
        run.output_tokens += response.usage.output_tokens
        return response

    response = respond(input=question)
    while calls := [item for item in response.output if item.type == "function_call"]:
        outputs = []
        for call in calls:
            # The Responses API needs an output for every call, including skipped calls.
            if len(run.steps) == MAX_TOOL_CALLS:
                result = "Tool limit reached"
            else:
                args = json.loads(call.arguments)
                if hybrid and call.name == "search":
                    args["mode"] = mode
                if code_mode and call.name == "run_code":
                    result, sql_calls = run_code(conn, args.get("code"), mode=mode)
                    run.sql_calls += sql_calls
                else:
                    if call.name == "run_sql":
                        run.sql_calls += 1
                    result = tools.run_tool(conn, call.name, args)
                run.steps.append(Step(call.name, call.arguments, result))
                if on_step:
                    on_step(call.name, call.arguments, result)
            outputs.append({"type": "function_call_output", "call_id": call.call_id, "output": result})
        response = respond(
            previous_response_id=response.id,
            input=outputs,
            tool_choice="none" if len(run.steps) >= MAX_TOOL_CALLS else "auto",
        )
    run.answer = response.output_text
    return run
