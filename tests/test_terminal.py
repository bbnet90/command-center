"""Terminal exit and startup tests using Textual's run_test()."""
import asyncio
import signal
from pathlib import Path
from types import SimpleNamespace

import pytest

from importlib import metadata
from command_center.paths import config_dir
from command_center.shell import Dashboard


def entry(name, function):
    return SimpleNamespace(name=name, load=lambda: function, dist=SimpleNamespace(name="demo-pkg"))


def setup(monkeypatch, panels=(), providers=()):
    groups = {"command_center.panels": panels, "command_center.llm": providers}
    monkeypatch.setattr(metadata, "entry_points", lambda *, group: groups[group])
    config_dir().mkdir(parents=True)
    (config_dir() / "config.toml").write_text("catalog_refresh=false")


@pytest.mark.parametrize("scenario", ["q", "ctrl-c", "term", "hup", "empty", "first-frame"])
async def test_terminal_exit(monkeypatch, scenario):
    if scenario == "first-frame":
        setup(monkeypatch, [entry("probe", lambda: {"title": "FirstFrameTitle", "lines": ["ready"]})])
    else:
        setup(monkeypatch, [entry("probe", lambda: {"title": "Probe", "lines": ["ready"]})] if scenario != "empty" else [])

    app = Dashboard()

    async with app.run_test(size=(120, 40)) as pilot:
        if scenario == "first-frame":
            # Wait for first frame to render and background fetch to complete
            await pilot.pause()
            await asyncio.sleep(0.5)
            # Check that the panel content is rendered
            from textual.widgets import Static
            # Query for the panel content Static (the one with "ready" text)
            statics = app.query(Static)
            panel_content = None
            for static in statics:
                text = static.content.plain if hasattr(static.content, 'plain') else str(static.content)
                if "ready" in text:
                    panel_content = text
                    break
            assert panel_content is not None, "Panel content with 'ready' not found"
            assert "ready" in panel_content

        elif scenario == "empty":
            # Check that empty state message is shown
            await pilot.pause()
            from textual.widgets import Static
            static = app.query_one("#empty", Static)
            assert static.display
            text = static.content.plain if hasattr(static.content, 'plain') else str(static.content)
            assert "panel yok" in text or "kataloğu" in text or "modül" in text

        elif scenario == "q":
            # Press 'q' to quit
            await pilot.press("q")
            # App should shutdown
            assert app.shutdown_started

        elif scenario == "ctrl-c":
            # Simulate Ctrl+C by calling shutdown
            await app.shutdown()
            assert app.shutdown_started

        elif scenario in ("term", "hup"):
            # Simulate SIGTERM/SIGHUP by calling shutdown
            await app.shutdown()
            assert app.shutdown_started


async def test_shutdown_during_package_operation(monkeypatch):
    """Test that quitting during package operation prompts for confirmation."""
    from command_center.package_process import PackageProcess

    setup(monkeypatch)

    app = Dashboard()
    # Simulate a running package operation
    app.packages.child = "mock-child"

    async with app.run_test() as pilot:
        await pilot.press("q")
        # Should show confirmation dialog, not shutdown immediately
        assert not app.shutdown_started
        # The quit_prompt should be set
        assert app.quit_prompt