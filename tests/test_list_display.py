import asyncio
from importlib import metadata
from types import SimpleNamespace

from textual.widgets import Static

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
    monkeypatch.setattr("command_center.plugins.metadata", MockMetadata())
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


def test_dashboard_shows_list_rows_instead_of_block_lines(monkeypatch):
    panel = entry("todo", lambda: {"title": "Görevler", "lines": ["blok satırı"]})
    rows = {"rows": [{"text": "Süt al", "value": "2", "done": False}, {"text": "Ekmek", "done": True}]}
    setup(monkeypatch, [panel], [entry("todo", lambda: rows)])

    async def exercise():
        app = Dashboard()
        async with app.run_test(size=(100, 40)) as p:
            section = app.sections[0]
            await until(lambda: section.items)
            await p.pause()
            shown = section.query_one(Static).content.plain.splitlines()
            assert shown[0].startswith("[ ] Süt al") and shown[0].endswith("2")
            assert shown[1] == "[x] Ekmek" and "blok satırı" not in "\n".join(shown)
    asyncio.run(exercise())


def test_empty_list_says_nothing_to_show(monkeypatch):
    setup(monkeypatch, [entry("todo", lambda: {"title": "T", "lines": ["x"]})],
          [entry("todo", lambda: {"rows": []})])

    async def exercise():
        app = Dashboard()
        async with app.run_test(size=(100, 40)):
            section = app.sections[0]
            await until(lambda: section.data and section.items == [])
            assert section.rows == ["Gösterilecek bir şey yok."]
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
