import time

import typer
from dotenv import load_dotenv

from cad import agent, db, display

app = typer.Typer(no_args_is_help=True)


# Also keeps `cad agent ...` a subcommand: without a callback, Typer turns a lone command into the whole CLI.
@app.callback()
def main() -> None:
    load_dotenv(db.ROOT / ".env")


@app.command("agent")
def ask(
    question: str,
    hybrid: bool = typer.Option(False, "--hybrid"),
    code_mode: bool = False,
    tokens: bool = typer.Option(False, "--tokens", help="Show token counts for the entire run."),
) -> None:
    """Answer a question about the data with SQL and search."""
    started = time.monotonic()
    with db.connect() as conn, display.console.status("[dim]thinking[/]"):
        if hybrid and not conn.execute("SELECT 1 FROM duckdb_tables() WHERE table_name = 'QA_VECTORS'").fetchone():
            raise typer.BadParameter("Build the embedding sample with make vectors before using --hybrid.")
        run = agent.answer(conn, question, on_step=display.show_step, hybrid=hybrid, code_mode=code_mode)
    counts = (run.input_tokens, run.output_tokens) if tokens else None
    display.show_answer(run.answer, len(run.steps), time.monotonic() - started, counts)
