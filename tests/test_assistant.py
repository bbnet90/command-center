"""The assistant block: switched on in the preferences, visible only with a connected model."""
import pytest
from textual.widgets import Static

from command_center import llm, state
from command_center.shell import Dashboard, NowPlayingBlock
from tests.test_shell import panel, setup


def connect(monkeypatch, name):
    monkeypatch.setattr(llm, "providers", lambda: ({name: None} if name else {}, name))


@pytest.mark.parametrize("enabled, provider, shown", [
    (None, None, False), (None, "demo", False), (True, None, False), (True, "demo", True), ("yes", "demo", False)])
async def test_visible_only_when_switched_on_and_connected(monkeypatch, enabled, provider, shown):
    setup(monkeypatch, [panel("a")])
    connect(monkeypatch, provider)
    if enabled is not None:
        state.save(ai=enabled)
    app = Dashboard()
    async with app.run_test(size=(120, 40)) as p:
        await p.pause()
        block = app.query_one("#assistant", Static)
        assert block.display is shown
        assert not shown or "Bağlı: demo" in str(block.render())


async def test_preferences_switch_it_and_say_when_no_model_is_connected(monkeypatch):
    setup(monkeypatch, [panel("a")])
    connect(monkeypatch, None)
    app = Dashboard()
    async with app.run_test(size=(120, 40)) as p:
        block = app.query_one("#assistant")
        await p.press("o", "up", "up", "enter")
        assert "Yapay zeka  ‹ Açık › (bağlı değil)" in app.screen.query_one("#prefs", Static).content.plain
        assert state.preferences()["ai"] is True and not block.display
        connect(monkeypatch, "demo")
        await p.press("left", "right")
        assert "bağlı değil" not in app.screen.query_one("#prefs", Static).content.plain
        assert block.display
        await p.press("escape")
        block.focus()
        await p.press("o", "up", "up", "enter", "escape")
        await p.pause()
        assert not block.display and app.focused is not block
        await p.press("right")
        assert isinstance(app.focused, NowPlayingBlock) or app.focused in app.sections
