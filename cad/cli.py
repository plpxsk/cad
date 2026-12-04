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
def ask(question: str) -> None:
    """Answer a question about the data with SQL and search."""
    steps = []

    def on_step(name: str, arguments: str, result: str) -> None:
        steps.append(name)
        display.show_step(name, arguments, result)

    started = time.monotonic()
    with db.connect() as conn, display.console.status("[dim]thinking[/]"):
        text = agent.answer(conn, question, on_step=on_step)
    display.show_answer(text, len(steps), time.monotonic() - started)
