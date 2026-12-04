import json
from collections.abc import Callable

import duckdb
from openai import OpenAI

from cad import tools

MODEL = "gpt-6-luna"
EFFORT = "low"
MAX_TOOL_CALLS = 6

INSTRUCTIONS = """You answer questions about the Hermes 3 dataset of AI chat conversations, stored in DuckDB.

Tools:
- run_sql for counts, lengths and other numbers, and to read conversations by id. Write DuckDB SQL with one
  clause per line, and round decimals in SQL. To read text, select left(text, 300), not whole messages, and
  fetch several conversations in one query.
- search to find examples. It is keyword (BM25) search, so pass 2-5 distinctive words, not a long list.
- describe_schema only if the schema below seems out of date; it returns the same text.

Use both run_sql and search when a question needs numbers and examples. You have at most {max_calls} tool calls.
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
        f"Keyword (BM25) search over question and answer text. Returns the top {tools.SEARCH_HITS} QA pairs.",
        {"query": {"type": "string"}},
    ),
    function("describe_schema", "List the tables, their columns and usage notes.", {}),
]

OnStep = Callable[[str, str, str], None]


def answer(conn: duckdb.DuckDBPyConnection, question: str, on_step: OnStep | None = None) -> str:
    client = OpenAI()
    request = {
        "model": MODEL,
        "reasoning": {"effort": EFFORT},
        "instructions": INSTRUCTIONS.format(max_calls=MAX_TOOL_CALLS, schema=tools.describe_schema(conn)),
        "tools": TOOL_SPECS,
    }
    response = client.responses.create(**request, input=question)
    tool_calls = 0
    while calls := [item for item in response.output if item.type == "function_call"]:
        outputs = []
        for call in calls:
            result = tools.run_tool(conn, call.name, json.loads(call.arguments))
            tool_calls += 1
            if on_step:
                on_step(call.name, call.arguments, result)
            outputs.append({"type": "function_call_output", "call_id": call.call_id, "output": result})
        response = client.responses.create(
            **request,
            previous_response_id=response.id,
            input=outputs,
            tool_choice="none" if tool_calls >= MAX_TOOL_CALLS else "auto",
        )
    return response.output_text
