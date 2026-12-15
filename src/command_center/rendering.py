from collections.abc import Iterable

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from .text import clean
from .contract import ListData, ListRow, PanelData

PANEL_WIDTH = 50
LIST_CONTENT_WIDTH = PANEL_WIDTH - 4


def clipped(lines, width):
    rows = []
    for value in lines:
        row = Text(value, no_wrap=True)
        row.truncate(max(0, width), overflow="ellipsis")
        rows.append(row)
    return Text("\n", no_wrap=True).join(rows)


def render(panels: Iterable[PanelData]) -> None:
    console = Console(width=PANEL_WIDTH)
    for panel in panels:
        console.print(Panel(
            clipped(panel["lines"], PANEL_WIDTH - 4),
            title=Text(clean(panel["title"])),
            box=box.ROUNDED,
        ))


def render_list(rows: list[ListRow], width: int = LIST_CONTENT_WIDTH) -> Text:
    """Render list rows with [✓]/[ ] checkbox, value right-aligned."""
    output_rows = []
    for row in rows:
        text = row["text"]
        value = row.get("value", "")
        done = row.get("done", False)

        checkbox = "[✓]" if done else "[ ]"
        prefix = f"{checkbox} "

        available = width - len(prefix)
        if value:
            value_width = min(len(value), 40)
            text_width = max(0, available - value_width - 1)
            text_part = text[:text_width]
            if len(text) > text_width:
                text_part = text_part[:-1] + "…"
            line_text = f"{prefix}{text_part} {value}"
        else:
            text_part = text[:available]
            if len(text) > available:
                text_part = text_part[:-1] + "…"
            line_text = f"{prefix}{text_part}"

        output_rows.append(Text(line_text, no_wrap=True))

    return Text("\n", no_wrap=True).join(output_rows)


def line(value: str, *, plain=False) -> None:
    Console().print(Text(clean(value)), soft_wrap=plain)
