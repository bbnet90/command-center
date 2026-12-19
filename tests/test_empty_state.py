import asyncio

from textual.widgets import Static

from command_center.catalog_screen import CatalogScreen
from command_center.paths import config_dir
from command_center.shell import Dashboard
from tests.test_shell import entry, setup


def hint(app):
    widget = app.base_screen.query_one("#empty", Static)
    return widget.display, str(widget.render())


def test_no_modules_points_to_the_catalog(monkeypatch):
    setup(monkeypatch, [])

    # Mock MPRIS to avoid network calls
    import command_center.now_playing as now_playing_module
    monkeypatch.setattr(now_playing_module, "_get_mpris_info", lambda: None)

    async def exercise():
        app = Dashboard()
        async with app.run_test() as pilot:
            await pilot.pause()
            assert isinstance(app.screen, CatalogScreen)
            await pilot.press("escape")
            await pilot.pause()
            shown, text = hint(app)
            assert shown and "m tuşuna bas" in text
            assert "0 panel yüklü" in str(app.query_one("#greeting", Static).render())

    asyncio.run(exercise())


def test_hidden_panels_point_to_the_config(monkeypatch):
    setup(monkeypatch, [entry("a", lambda: {"title": "A", "lines": ["x"]})])
    (config_dir() / "config.toml").write_text("catalog_refresh=false\npanels=[]")

    # Mock MPRIS to avoid network calls
    import command_center.now_playing as now_playing_module
    monkeypatch.setattr(now_playing_module, "_get_mpris_info", lambda: None)

    async def exercise():
        app = Dashboard()
        async with app.run_test() as pilot:
            await pilot.pause()
            assert not isinstance(app.screen, CatalogScreen)
            shown, text = hint(app)
            assert shown and "panels listesini" in text

    asyncio.run(exercise())


def test_hint_is_hidden_when_a_panel_is_visible(monkeypatch):
    setup(monkeypatch, [entry("a", lambda: {"title": "A", "lines": ["x"]})])

    # Mock MPRIS to avoid network calls
    import command_center.now_playing as now_playing_module
    monkeypatch.setattr(now_playing_module, "_get_mpris_info", lambda: None)

    async def exercise():
        app = Dashboard()
        async with app.run_test() as pilot:
            await pilot.pause()
            shown, _ = hint(app)
            assert not shown

    asyncio.run(exercise())
