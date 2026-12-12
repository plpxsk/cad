"""Run eval suites and compare each with its saved baseline.

    python -m evals.run                          # quick: every suite once, exact checks only
    python -m evals.run sql --model gpt-x --effort medium
    python -m evals.run --full                   # 3 runs per case, LLM judge, reasons
    python -m evals.run --save                   # keep this run as the new baseline
"""

import argparse
import json
from collections.abc import Callable
from pathlib import Path

import duckdb
from dotenv import load_dotenv
from openai import OpenAI
from pydantic_evals import Dataset, increment_eval_metric
from pydantic_evals.evaluators import LLMJudge
from pydantic_evals.reporting import EvaluationReport, EvaluationReportAdapter

from cad import agent, db, embeddings, tools
from evals.grade import CitedIdsExist, ExampleCited, SameRows, SearchRanking, WithinToolLimit
from scripts.data.index import build_search_index

HERE = Path(__file__).parent
AGENT_SUITES = ["sql", "hard"]
SUITES = [*AGENT_SUITES, "search"]
FULL_REPEAT = 3

# A fixed judge, so changing the agent's model doesn't also change who grades it.
JUDGE_MODEL = "openai-responses:gpt-6-luna"
JUDGE_RUBRIC = """\
The output is an agent's run: its answer, and the tool calls it made (steps) with their results.
Judge the content only; the order of fields in the output doesn't matter.

Judge the answer against the tool results, not the SQL. Other checks compare the agent's queries with
reference queries, so treat each tool result as correct for the query that produced it.

Pass only if all of these hold:
- The answer addresses every part of the question.
- Every number, example and claim in the answer is supported by the tool results in the steps.
- Examples fit the question and are cited by pair_id or conversation_id.
- The answer is short. A brief supporting number from the results, like the count behind an average, is fine:
  the agent is told to cite the numbers it found.
"""


def parse() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("suites", nargs="*", choices=SUITES, default=SUITES, metavar="suite")
    parser.add_argument("--model", default=agent.MODEL)
    parser.add_argument("--effort", default=agent.EFFORT)
    parser.add_argument("--full", action="store_true", help=f"{FULL_REPEAT} runs per case, LLM judge, reasons")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--save", action="store_true", help="overwrite the baselines with this run")
    parser.add_argument("--compare", action="store_true", help="compare search modes on QA_VECTORS (paid query embeddings)")
    args = parser.parse_args()
    if args.compare and (args.suites != ["search"] or args.save or args.full):
        parser.error("use --compare with search alone, without --save or --full")
    return args


def agent_task(conn: duckdb.DuckDBPyConnection, model: str, effort: str) -> Callable[[str], agent.Run]:
    def task(question: str) -> agent.Run:
        # Cases run in parallel threads, and a DuckDB connection is not thread-safe; a cursor is.
        with conn.cursor() as cursor:
            run = agent.answer(cursor, question, model=model, effort=effort)
        increment_eval_metric("tool_calls", len(run.steps))
        increment_eval_metric("tool_errors", sum(step.result.startswith("ERROR") for step in run.steps))
        increment_eval_metric("input_tokens", run.input_tokens)
        increment_eval_metric("output_tokens", run.output_tokens)
        return run

    return task


def search_task(conn: duckdb.DuckDBPyConnection, mode="bm25", vectors=None) -> Callable[[str], list[str]]:
    def task(query: str) -> list[str]:
        with conn.cursor() as cursor:
            vector = vectors[query] if vectors else None
            hits = tools.search(cursor, query, mode, vector)
            return [hit["pair_id"] for hit in json.loads(hits)]

    return task


def compare_search(conn: duckdb.DuckDBPyConnection, concurrency: int) -> None:
    # Rebuild BM25 over the same pairs so neither method gets a larger candidate pool.
    conn.execute(f"ATTACH '{db.DB_PATH}' AS source (READ_ONLY)")
    conn.execute("CREATE TABLE QA_VECTORS AS FROM source.QA_VECTORS")
    conn.execute("CREATE TABLE QA_PAIRS AS FROM source.QA_PAIRS SEMI JOIN QA_VECTORS USING (pair_id)")
    build_search_index(conn)

    dataset = Dataset[str, object, dict].from_file(HERE / "cases" / "search.yaml")
    dataset.add_evaluator(SearchRanking(conn))
    queries = [case.inputs for case in dataset.cases]
    vectors = dict(zip(queries, embeddings.embed(OpenAI(), queries), strict=True))
    for mode in ("bm25", "vector", "hybrid"):
        report = dataset.evaluate_sync(
            search_task(conn, mode, vectors), name=mode, max_concurrency=concurrency, progress=False
        )
        report.print()


def run_suite(suite: str, conn: duckdb.DuckDBPyConnection, args: argparse.Namespace) -> EvaluationReport:
    dataset = Dataset[str, object, dict].from_file(HERE / "cases" / f"{suite}.yaml")
    if suite in AGENT_SUITES:
        for evaluator in (SameRows(conn), ExampleCited(conn), CitedIdsExist(conn), WithinToolLimit()):
            dataset.add_evaluator(evaluator)
        if args.full:
            dataset.add_evaluator(LLMJudge(rubric=JUDGE_RUBRIC, model=JUDGE_MODEL, include_input=True))
        task, name = agent_task(conn, args.model, args.effort), f"{args.model} {args.effort}"
        metadata = {"model": args.model, "effort": args.effort, "judge": args.full}
    else:
        dataset.add_evaluator(SearchRanking(conn))
        task, name, metadata = search_task(conn), "search", {}

    repeat = FULL_REPEAT if args.full else 1
    return dataset.evaluate_sync(
        task,
        name=name,
        max_concurrency=args.concurrency,
        repeat=repeat,
        progress=False,
        metadata={**metadata, "repeat": repeat},
    )


def main() -> None:
    args = parse()
    load_dotenv(db.ROOT / ".env")
    if args.compare:
        with duckdb.connect() as conn:
            compare_search(conn, args.concurrency)
        return
    with db.connect() as conn:
        for suite in args.suites:
            report = run_suite(suite, conn, args)
            # Full runs repeat cases and add the judge, so they keep their own baselines.
            baseline_path = HERE / "baselines" / f"{suite}{'.full' if args.full else ''}.json"
            baseline = EvaluationReportAdapter.validate_json(baseline_path.read_text()) if baseline_path.exists() else None

            print(f"\n{suite}" + (f" (baseline: {baseline.name})" if baseline else " (no baseline)"))
            report.print(baseline=baseline, include_reasons=args.full, include_total_duration=True)
            if args.save:
                baseline_path.write_bytes(EvaluationReportAdapter.dump_json(report, indent=2))
                print(f"Saved baseline to {baseline_path.relative_to(db.ROOT)}")


if __name__ == "__main__":
    main()
