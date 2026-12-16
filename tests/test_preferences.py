import asyncio
from importlib import metadata
from types import SimpleNamespace

from textual.widgets import Static

from command_center import state
from command_center.paths import config_dir
from command_center.shell import Dashboard, KeyHelp, PreferencesScreen


def setup(monkeypatch):
    panel = SimpleNamespace(name="a", load=lambda: lambda: {"title": "A", "lines": ["x"]},
                            dist=SimpleNamespace(name="demo-pkg"))
    groups = {"command_center.panels": [panel], "command_center.llm": []}
    monkeypatch.setattr(metadata, "entry_points", lambda *, group: groups[group])
    config_dir().mkdir(parents=True)
    (config_dir() / "config.toml").write_text("catalog_refresh=false")


def window(app):
    return app.screen.query_one("#prefs", Static).content.plain


def test_open_close_and_change_theme_and_language(monkeypatch):
    setup(monkeypatch)

    async def exercise():
        app = Dashboard()
        async with app.run_test() as p:
            await p.press("o")
            assert isinstance(app.screen, PreferencesScreen)
            assert "Tercihler" in window(app) and "‹ sari ›" in window(app)
            await p.press("right")
            assert app.theme == "mavi" and state.preferences()["theme"] == "mavi"
            await p.press("left", "left")
            assert app.theme == "gri"
            await p.press("down", "right")
            assert state.preferences()["language"] == "en"
            assert "Preferences" in window(app) and "English" in window(app)
            assert app.query_one("#too-small", Static).content == "!! Window Size Too Small !!"
            await p.press("enter")
            assert state.preferences()["language"] == "tr"
            await p.press("escape")
            assert app.screen is app.base_screen
            await p.press("o", "o")
            assert app.screen is app.base_screen
    asyncio.run(exercise())


def test_arrows_stay_inside_window_and_wrap(monkeypatch):
    setup(monkeypatch)

    async def exercise():
        app = Dashboard()
        async with app.run_test() as p:
            before = app.focused
            await p.press("o", "up")
            assert app.screen.index == 5  # wrap to quit (last row)
            await p.press("down")
            assert app.screen.index == 0
            await p.press("escape")
            assert app.focused is before
    asyncio.run(exercise())


def test_quit_row_exits_without_confirmation(monkeypatch):
    setup(monkeypatch)

    async def exercise():
        app = Dashboard()
        async with app.run_test() as p:
            # quit is now at index 5 (theme, language, layout, four_column, ascii_bar, quit)
            await p.press("o", "down", "down", "down", "down", "down", "enter")
            await p.pause()
        assert app.shutdown_started
    asyncio.run(exercise())


def test_preferences_blocked_when_too_small_and_listed_in_help(monkeypatch):
    setup(monkeypatch)

    async def exercise():
        app = Dashboard()
        async with app.run_test(size=(80, 23)) as p:
            await p.press("o")
            assert app.screen is app.base_screen
            await p.resize_terminal(80, 30)
            await p.pause()
            await p.press("question_mark")
            assert isinstance(app.screen, KeyHelp)
            assert "Tercihler" in app.screen.query_one(Static).content.plain
    asyncio.run(exercise())
