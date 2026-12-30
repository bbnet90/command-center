"""Arrow keys on the dashboard: left/right change column, up/down scroll and then change block."""
import asyncio

import pytest

from command_center import llm, state
from command_center.shell import Dashboard, SideBlock
from test_placement import setup
from test_shell import entry, setup as setup_entries, until


def run(check, size=(100, 40)):
    async def exercise():
        app = Dashboard()
        async with app.run_test(size=size) as p:
            await until(lambda: all(s.data for s in app.sections))
            await p.pause()
            await check(app, p)
    asyncio.run(exercise())


def section(app, key):
    return next(s for s in app.sections if s.key == key)


def test_up_and_down_move_between_blocks_without_wrapping(monkeypatch):
    setup(monkeypatch, ("a", "b", "c"))

    async def check(app, p):
        a, b, c = app.sections
        a.focus()
        await p.press("up")
        assert app.focused is a
        for expected in (b, c, c):
            await p.press("down")
            assert app.focused is expected
        await p.press("up", "up")
        assert app.focused is a
    run(check)


def test_down_scrolls_to_the_end_before_leaving_the_block(monkeypatch):
    long = {"title": "A", "lines": [f"satır {i}" for i in range(20)]}
    setup_entries(monkeypatch, [entry("a", lambda: long), entry("b", lambda: {"title": "B", "lines": ["x"]})])

    async def check(app, p):
        a, b = app.sections
        a.focus()
        await until(lambda: a.max_scroll_y > 0)
        steps = a.max_scroll_y
        await p.press(*["down"] * steps)
        assert app.focused is a
        await until(lambda: a.scroll_y == a.max_scroll_y)
        await p.press("down")
        assert app.focused is b
        await p.press("up")
        assert app.focused is a
        await p.press("up")
        assert app.focused is a
        await until(lambda: a.scroll_y == a.max_scroll_y - 1)
    run(check)


def test_side_columns_reach_every_block_and_are_remembered(monkeypatch):
    setup(monkeypatch, ("a", "b", "c"))
    state.save(placements={"a": "right"}, ai=True)
    monkeypatch.setattr(llm, "providers", lambda: ({"demo": None}, "demo"))

    async def check(app, p):
        a, b, c = app.sections
        side = list(app.query_one("#right").query(SideBlock))
        b.focus()
        await p.press("down", "right")
        assert app.focused is a
        for block in side:
            await p.press("down")
            assert app.focused is block
        await p.press("left")
        assert app.focused is c
        await p.press("right")
        assert app.focused is side[-1]
    run(check)


def test_fourth_column_is_reachable_only_when_shown(monkeypatch):
    setup(monkeypatch)
    state.save(four_column=True)

    async def check(app, p):
        far = app.query_one("#far-left-block")
        app.sections[0].focus()
        await p.press("left", "left")
        assert app.focused is far
        await p.press("left")
        assert app.focused is far
        app.base_screen.set_class(False, "four-column")
        await p.pause()
        app.sections[0].focus()
        await p.press("left", "left")
        assert app.focused is app.query_one("#left-empty")
    run(check, (140, 40))


def test_empty_middle_column_is_skipped(monkeypatch):
    setup(monkeypatch, ("a", "b"))
    state.save(placements={"a": "left", "b": "right"})

    async def check(app, p):
        a, b = app.sections
        a.focus()
        await p.press("right")
        assert app.focused is b
        await p.press("left")
        assert app.focused is a
    run(check)


@pytest.mark.parametrize("key", ["up", "down", "left", "right"])
def test_any_arrow_starts_in_the_middle_when_nothing_has_focus(monkeypatch, key):
    setup(monkeypatch, ("a", "b"))

    async def check(app, p):
        app.base_screen.set_focus(None)
        await p.press(key)
        assert app.focused is app.sections[0]
    run(check)


def test_focus_and_memory_survive_a_rebuild(monkeypatch):
    setup(monkeypatch, ("a", "b", "c"))
    state.save(placements={"c": "right"})

    async def check(app, p):
        section(app, "b").focus()
        await p.press("right")
        assert app.focused is section(app, "c")
        old = app.focused
        await app.rebuild_sections()
        await p.pause()
        assert app.focused is section(app, "c") and app.focused is not old
        await p.press("left")
        assert app.focused is section(app, "b")
    run(check)


def test_arrows_in_an_open_window_leave_the_dashboard_focus_alone(monkeypatch):
    setup(monkeypatch, ("a", "b"))

    async def check(app, p):
        app.sections[0].focus()
        await p.pause()
        for key in ("o", "question_mark"):
            await p.press(key, "down", "up", "down")
            assert app.base_screen.focused is app.sections[0]
            await p.press("escape")
            assert app.focused is app.sections[0]
    run(check)


def test_focused_side_block_shows_the_marker(monkeypatch):
    setup(monkeypatch)

    async def check(app, p):
        block = app.query_one("#right").query(SideBlock).first()
        app.sections[0].focus()
        await p.press("right")
        await p.pause()
        assert str(block.border_title) == "❯ Şimdi çalıyor"
        await p.press("left")
        await p.pause()
        assert str(block.border_title) == "Şimdi çalıyor"
    run(check)


def test_rebuild_forgets_removed_modules_but_keeps_side_blocks(monkeypatch):
    setup(monkeypatch, ("a", "b"))
    state.save(ai=True)
    monkeypatch.setattr(llm, "providers", lambda: ({"demo": None}, "demo"))

    async def check(app, p):
        side = list(app.query_one("#right").query(SideBlock))[-1]
        section(app, "b").focus()
        await p.press("right", "down")
        assert app.focused is side
        del app.entries["b"]
        await app.rebuild_sections()
        await p.pause()
        assert "middle" not in app.last_blocks
        assert app.last_blocks["right"] is side
        await p.press("left")
        assert app.focused is section(app, "a")
    run(check)
