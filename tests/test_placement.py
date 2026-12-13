import asyncio
from importlib import metadata
from types import SimpleNamespace

from textual.widgets import Static

from command_center import state
from command_center.paths import config_dir
from command_center.shell import Dashboard, LayoutScreen


def setup(monkeypatch, names=("a", "b")):
    panels = [SimpleNamespace(name=n, load=lambda n=n: lambda: {"title": n.upper(), "lines": ["x"]},
                              dist=SimpleNamespace(name="demo-pkg")) for n in names]
    groups = {"command_center.panels": panels, "command_center.llm": []}
    monkeypatch.setattr(metadata, "entry_points", lambda *, group: groups[group])
    config_dir().mkdir(parents=True)
    (config_dir() / "config.toml").write_text("catalog_refresh=false")


async def until(predicate):
    for _ in range(100):
        if predicate():
            return
        await asyncio.sleep(.02)
    assert predicate()


def test_place_modules_from_preferences(monkeypatch):
    setup(monkeypatch)

    async def exercise():
        app = Dashboard()
        async with app.run_test(size=(100, 40)) as p:
            await until(lambda: all(s.data for s in app.sections))
            assert app.query_one("#left-empty").display
            await p.press("o", "down", "down", "enter")
            assert isinstance(app.screen, LayoutScreen)
            text = app.screen.query_one("#layout", Static).content.plain
            assert "Modül yerleşimi" in text and "a" in text and "[Orta]" in text
            await p.press("right")
            await until(lambda: [s.column for s in app.sections] == ["right", "middle"])
            assert app.sections[0].parent.id == "right"
            assert state.preferences()["placements"] == {"a": "right"}
            await p.press("left", "left", "left")
            await until(lambda: app.sections[0].column == "left")
            assert app.sections[0].parent.id == "left" and not app.query_one("#left-empty").display
            assert app.sections[1].column == "middle"
            await p.press("escape", "escape")
            assert app.screen is app.base_screen
    asyncio.run(exercise())


def test_saved_placements_are_applied_and_invalid_ones_ignored(monkeypatch):
    setup(monkeypatch, ("a", "b", "c"))
    state.save(placements={"a": "left", "b": "nowhere", "c": 5, "gone": "right"})
    app = Dashboard()
    assert {s.key: s.column for s in app.sections} == {"a": "left", "b": "middle", "c": "middle"}
    state.save(placements="broken")
    assert {s.column for s in Dashboard().sections} == {"middle"}


def test_region_keys_reach_pinned_blocks_and_move_stays_in_column(monkeypatch):
    setup(monkeypatch, ("a", "b", "c"))
    state.save(placements={"a": "left", "b": "left"})

    async def exercise():
        app = Dashboard()
        async with app.run_test(size=(100, 40)) as p:
            await until(lambda: all(s.data for s in app.sections))
            a, b, c = app.sections
            c.focus()
            await p.press("left")
            assert app.focused is a
            await p.press("right_square_bracket")
            assert [s.key for s in app.sections] == ["b", "a", "c"]
            assert [s.key for s in app.column_sections("left")] == ["b", "a"]
            assert state.preferences()["order"] == ["b", "a", "c"]
            await p.press("right_square_bracket")
            assert [s.key for s in app.sections] == ["b", "a", "c"]
            await p.press("right", "right")
            assert isinstance(app.focused, type(app.query_one("#right").query("SideBlock").first()))
    asyncio.run(exercise())


def test_pinned_blocks_resize_but_middle_ones_do_not(monkeypatch):
    setup(monkeypatch)
    state.save(placements={"a": "right"})

    async def exercise():
        app = Dashboard()
        async with app.run_test(size=(100, 40)) as p:
            await until(lambda: all(s.data for s in app.sections))
            pinned, middle = app.sections
            pinned.focus()
            await p.pause()
            before = pinned.outer_size.height
            await p.press("w")
            await p.pause()
            assert pinned.outer_size.height == before + 1
            middle.focus()
            await p.pause()
            height = middle.outer_size.height
            await p.press("w", "s", "d")
            await p.pause()
            assert middle.outer_size.height == height
    asyncio.run(exercise())


def test_layout_window_without_modules_shows_message(monkeypatch):
    setup(monkeypatch)

    async def exercise():
        app = Dashboard()
        async with app.run_test(size=(100, 40)) as p:
            app.sections = []
            app.push_screen(LayoutScreen())
            await p.pause()
            assert "Henüz kurulu modül yok." in app.screen.query_one("#layout", Static).content.plain
            await p.press("left", "right", "up", "down")
            await p.press("escape")
            assert app.screen is app.base_screen
    asyncio.run(exercise())
