import asyncio
from importlib import metadata
from types import SimpleNamespace

import pytest
from textual.widgets import Static

from command_center import messages, state
from command_center.command_panels import CommandPanel, Processes
from command_center.paths import config_dir
from command_center.plugins import list_entry
from command_center.rendering import list_lines
from command_center.shell import Dashboard


def entry(name, function):
    return SimpleNamespace(name=name, load=lambda: function, dist=SimpleNamespace(name="demo-pkg"))


def setup(monkeypatch, panels, lists=()):
    groups = {"command_center.panels": panels, "command_center.lists": lists, "command_center.llm": []}
    class MockMetadata:
        @staticmethod
        def entry_points(*, group):
            return groups.get(group, [])
    monkeypatch.setattr(metadata, "entry_points", lambda *, group: groups[group])
    config_dir().mkdir(parents=True)
    (config_dir() / "config.toml").write_text("catalog_refresh=false")


async def until(predicate):
    for _ in range(100):
        if predicate():
            return
        await asyncio.sleep(.02)
    assert predicate()


def test_list_lines_markers_and_value_alignment():
    rows = [{"text": "Süt", "value": "2", "done": False}, {"text": "Ekmek", "done": True}, {"text": "Düz"}]
    lines = list_lines(rows, 20)
    assert lines == ["[ ] Süt            2", "[x] Ekmek", "Düz"]
    assert all(len(line) <= 20 for line in lines)


def test_list_lines_truncate_text_before_value_and_drop_value_when_too_narrow():
    row = {"text": "çok uzun bir görev adı", "value": "12"}
    line = list_lines([row], 12)[0]
    assert len(line) == 12 and line.endswith("12") and "…" in line
    assert list_lines([row], 4) == ["çok uzun bir görev adı"]


def test_list_entry_selection():
    plain = CommandPanel("p", ["x"], "P", None, 1, Processes())
    assert list_entry("p", plain) is None
    plain.list_argv = ["y"]
    assert list_entry("p", plain) is plain


def test_middle_column_always_shows_block_lines(monkeypatch):
    """Middle column always shows block lines, even if module provides a list."""
    panel = entry("todo", lambda: {"title": "Görevler", "lines": ["blok satırı"]})
    rows = {"rows": [{"text": "Süt al", "value": "2", "done": False}, {"text": "Ekmek", "done": True}]}
    setup(monkeypatch, [panel], [entry("todo", lambda: rows)])

    async def exercise():
        app = Dashboard()
        async with app.run_test(size=(100, 40)) as p:
            section = app.sections[0]
            await until(lambda: section.data)
            await p.pause()
            shown = section.query_one(Static).content.plain.splitlines()
            # Middle column always shows block lines, not list rows
            assert shown[0] == "blok satırı"
            assert "[ ] Süt al" not in "\n".join(shown)
    asyncio.run(exercise())


def test_empty_list_shows_block_lines_in_middle(monkeypatch):
    """Middle column shows block lines even when list is empty."""
    setup(monkeypatch, [entry("todo", lambda: {"title": "T", "lines": ["x"]})],
          [entry("todo", lambda: {"rows": []})])

    async def exercise():
        app = Dashboard()
        async with app.run_test(size=(100, 40)):
            section = app.sections[0]
            await until(lambda: section.data and section.items == [])
            # Middle column shows block lines, not empty message
            assert section.rows == ["x"]
    asyncio.run(exercise())


def test_broken_list_falls_back_to_block_lines(monkeypatch):
    setup(monkeypatch, [entry("todo", lambda: {"title": "T", "lines": ["blok satırı"]})],
          [entry("todo", lambda: {"rows": [{"text": ""}]})])

    async def exercise():
        app = Dashboard()
        async with app.run_test(size=(100, 40)) as p:
            section = app.sections[0]
            await until(lambda: section.data)
            await p.pause()
            assert section.items is None
            assert section.query_one(Static).content.plain.splitlines() == ["blok satırı"]
    asyncio.run(exercise())


@pytest.mark.parametrize("column", ["left", "right"])
@pytest.mark.parametrize("lines, rows, expected", [
    (["blok satırı"], [{"text": "Süt al"}], ["Süt al"]),
    (["blok satırı"], [], ["blok satırı"]),
    ([], [], None),
])
def test_side_column_shows_list_then_block_lines_then_empty_message(monkeypatch, column, lines, rows, expected):
    setup(monkeypatch, [entry("todo", lambda: {"title": "T", "lines": lines})],
          [entry("todo", lambda: {"rows": rows})])
    state.save(placements={"todo": column})

    async def exercise():
        app = Dashboard()
        async with app.run_test(size=(200, 40)) as p:
            section = app.sections[0]
            assert section.column == column
            await until(lambda: section.data)
            await p.pause()
            shown = section.query_one(Static).content.plain.splitlines()
            assert shown == (expected or [messages.text("empty")])
    asyncio.run(exercise())
