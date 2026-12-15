from collections.abc import Iterable

from rich import box
from rich.cells import cell_len
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from .text import clean
from .contract import PanelData

PANEL_WIDTH = 50


def clipped(lines, width):
    rows = []
    for value in lines:
        row = Text(value, no_wrap=True)
        row.truncate(max(0, width), overflow="ellipsis")
        rows.append(row)
    return Text("\n", no_wrap=True).join(rows)


def list_lines(rows, width):
    """Format list rows as one line each: optional [x]/[ ] marker, value right-aligned."""
    lines = []
    for row in rows:
        text = row["text"]
        if "done" in row:
            text = ("[x] " if row["done"] else "[ ] ") + text
        value = row.get("value", "")
        if value and width > cell_len(value) + 2:
            room = width - cell_len(value) - 1
            head = Text(text, no_wrap=True)
            head.truncate(room, overflow="ellipsis")
            lines.append(head.plain + " " * (width - cell_len(head.plain) - cell_len(value)) + value)
        else:
            lines.append(text)
    return lines


def render(panels: Iterable[PanelData]) -> None:
    console = Console(width=PANEL_WIDTH)
    for panel in panels:
        console.print(Panel(
            clipped(panel["lines"], PANEL_WIDTH - 4),
            title=Text(clean(panel["title"])),
            box=box.ROUNDED,
        ))


def line(value: str, *, plain=False) -> None:
    Console().print(Text(clean(value)), soft_wrap=plain)
