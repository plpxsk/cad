import json

from rich import box
from rich.console import Console, RenderableType
from rich.markdown import Markdown
from rich.markup import escape
from rich.padding import Padding
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

PREVIEW_ROWS = 5
SHORT_COLUMN = 20
LONG_COLUMN = 70
SEARCH_COLUMNS = ["pair_id", "score", "question"]

console = Console()


def print_indented(renderable: RenderableType) -> None:
    console.print(Padding(renderable, (0, 0, 0, 2)))


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def cell(value) -> str:
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float):
        return f"{value:,.0f}" if value.is_integer() else f"{value:,.2f}"
    return " ".join(str(value).split())


def middle(text: str, width: int) -> str:
    if len(text) <= width:
        return text
    head = (width - 3) // 2
    tail = width - 3 - head
    return f"{text[:head].rstrip()} … {text[-tail:].lstrip()}"


def column_widths(columns: list[str], cells: list[list[str]]) -> list[int]:
    widths = [max(len(column), *(len(row[i]) for row in cells)) for i, column in enumerate(columns)]
    # Short columns (ids, numbers) keep their width; long text columns share what is left of the terminal.
    # Fixed widths also stop rich from hiding whole columns when space runs out.
    short = [width for width in widths if width <= SHORT_COLUMN]
    long_count = len(widths) - len(short)
    if not long_count:
        return widths
    room = console.width - 4 - 2 * len(columns) - sum(short)
    long_width = min(max(room // long_count, 10), LONG_COLUMN)
    return [width if width <= SHORT_COLUMN else min(width, long_width) for width in widths]


def rows_table(rows: list[dict], columns: list[str]) -> Table:
    cells = [[cell(row[column]) for column in columns] for row in rows[:PREVIEW_ROWS]]
    widths = column_widths(columns, cells)
    table = Table(box=box.SIMPLE_HEAD, header_style="dim", pad_edge=False)
    for column, width in zip(columns, widths):
        table.add_column(column, no_wrap=True, overflow="ellipsis", width=width)
    for row in cells:
        table.add_row(*(Text(middle(text, width)) for text, width in zip(row, widths)))
    return table


def record_table(row: dict, columns: list[str]) -> Table:
    table = Table(box=None, show_header=False, pad_edge=False)
    table.add_column(style="dim", no_wrap=True)
    table.add_column(overflow="fold")
    for column in columns:
        table.add_row(column, Text(cell(row[column])))
    return table


def show_rows(rows: list[dict], columns: list[str]) -> None:
    if len(rows) == 1 and len(columns) > 2:
        console.print()
        print_indented(record_table(rows[0], columns))
        return
    print_indented(rows_table(rows, columns))
    if len(rows) > PREVIEW_ROWS:
        print_indented(f"[dim]… {plural(len(rows) - PREVIEW_ROWS, 'more row')}[/]")


def show_result(result: str, columns: list[str] | None = None) -> None:
    if result.startswith("ERROR"):
        print_indented(Text(result, style="red"))
        return
    rows = json.loads(result)
    if isinstance(rows, dict) and rows["truncated"]:
        print_indented("[yellow]Partial SQL result. More rows were omitted.[/]")
        rows = rows["rows"]
    if not rows:
        print_indented("[dim]no rows[/]")
        return
    show_rows(rows, columns or list(rows[0]))


def show_step(name: str, arguments: str, result: str) -> None:
    args = json.loads(arguments)
    if name == "run_code":
        console.print("[bold green]●[/] [bold]run_code[/]")
        if args.get("code"):
            print_indented(Syntax(args["code"], "python", background_color="default", word_wrap=True))
        print_indented(Text(result))
    elif name == "run_sql":
        console.print("[bold cyan]●[/] [bold]run_sql[/]")
        print_indented(Syntax(args["sql"], "sql", background_color="default", word_wrap=True))
        show_result(result)
    elif name == "search":
        console.print(f"[bold magenta]●[/] [bold]search[/] [dim]{escape(json.dumps(args['query']))}[/]")
        show_result(result, SEARCH_COLUMNS)
    else:
        console.print(f"[bold blue]●[/] [bold]{escape(name)}[/]")
    console.print()


def show_answer(text: str, tool_calls: int, seconds: float, tokens: tuple[int, int] | None = None) -> None:
    console.rule(style="dim")
    console.print(Markdown(text))
    status = f"{plural(tool_calls, 'tool call')} · {seconds:.1f}s"
    if tokens is not None:
        inputs, outputs = tokens
        status += f" · {inputs:,} input + {outputs:,} output = {inputs + outputs:,} tokens"
    console.print(f"\n[dim]{status}[/]")
