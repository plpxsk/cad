"""Run an eval suite against the agent and compare it with the saved baseline.

    python -m evals.run                          # quick summary of the sql suite
    python -m evals.run --model gpt-x --effort medium
    python -m evals.run --repeat 3 --details     # repeats and per-case reasons
    python -m evals.run --save                   # keep this run as the new baseline
"""

import argparse
from pathlib import Path

from dotenv import load_dotenv
from pydantic_evals import Dataset, increment_eval_metric
from pydantic_evals.reporting import EvaluationReportAdapter

from cad import agent, db
from evals.grade import CitedIdsExist, SameRows, WithinToolLimit

HERE = Path(__file__).parent


def parse() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("suite", nargs="?", default="sql", help="a file in evals/cases, without .yaml")
    parser.add_argument("--model", default=agent.MODEL)
    parser.add_argument("--effort", default=agent.EFFORT)
    parser.add_argument("--repeat", type=int, default=1, help="runs per case, to see variance")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--details", action="store_true", help="show each evaluator's reason")
    parser.add_argument("--save", action="store_true", help="overwrite the baseline with this run")
    return parser.parse_args()


def main() -> None:
    args = parse()
    load_dotenv(db.ROOT / ".env")
    dataset = Dataset[str, agent.Run, dict].from_file(HERE / "cases" / f"{args.suite}.yaml")
    baseline_path = HERE / "baselines" / f"{args.suite}.json"

    with db.connect() as conn:
        for evaluator in (SameRows(conn), CitedIdsExist(conn), WithinToolLimit()):
            dataset.add_evaluator(evaluator)

        def task(question: str) -> agent.Run:
            # Cases run in parallel threads, and a DuckDB connection is not thread-safe; a cursor is.
            with conn.cursor() as cursor:
                run = agent.answer(cursor, question, model=args.model, effort=args.effort)
            increment_eval_metric("tool_calls", len(run.steps))
            increment_eval_metric("tool_errors", sum(step.result.startswith("ERROR") for step in run.steps))
            increment_eval_metric("input_tokens", run.input_tokens)
            increment_eval_metric("output_tokens", run.output_tokens)
            return run

        report = dataset.evaluate_sync(
            task,
            name=f"{args.model} {args.effort}",
            max_concurrency=args.concurrency,
            repeat=args.repeat,
            metadata={"model": args.model, "effort": args.effort, "repeat": args.repeat},
        )

    baseline = EvaluationReportAdapter.validate_json(baseline_path.read_text()) if baseline_path.exists() else None
    if baseline:
        print(f"Baseline: {baseline.name}")
    report.print(baseline=baseline, include_reasons=args.details, include_total_duration=True)

    if args.save:
        baseline_path.parent.mkdir(exist_ok=True)
        baseline_path.write_bytes(EvaluationReportAdapter.dump_json(report, indent=2))
        print(f"Saved baseline to {baseline_path.relative_to(db.ROOT)}")


if __name__ == "__main__":
    main()
