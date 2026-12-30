"""MPRIS connection handling, with a fake dbus_next so no session bus is needed."""
import asyncio
import json
import sys
import time
from types import ModuleType, SimpleNamespace

import pytest

from command_center import now_playing
from command_center.shell import Dashboard, NowPlayingBlock
from tests.test_shell import panel, setup

# Taken at import time, before conftest replaces it with a stub.
REAL_GET_MPRIS_INFO = now_playing._get_mpris_info
PLAYER = "org.mpris.MediaPlayer2.demo"


def variant(value):
    return SimpleNamespace(value=value)


class FakeBus:
    def __init__(self, fake):
        self.fake = fake
        self.connected = False
        self.closed = False
        fake.buses.append(self)

    async def connect(self):
        if self.fake.fail == "connect":
            raise OSError("no bus")
        self.connected = True
        return self

    def disconnect(self):
        self.connected = False
        self.closed = True

    async def introspect(self, name, path):
        return None

    def get_proxy_object(self, name, path, introspection):
        return SimpleNamespace(get_interface=lambda interface: self)

    async def call_list_names(self):
        if self.fake.fail == "list":
            raise OSError("broken")
        if self.fake.fail == "hang":
            await asyncio.sleep(60)
        return ["org.freedesktop.DBus", PLAYER]

    async def call_get(self, interface, prop):
        return {
            "PlaybackStatus": variant("Playing"),
            "Position": variant(1_000_000),
            "Metadata": variant({"xesam:title": variant("Song")}),
        }[prop]


@pytest.fixture
def fake(monkeypatch):
    fake = SimpleNamespace(buses=[], fail=None)
    package, aio = ModuleType("dbus_next"), ModuleType("dbus_next.aio")
    package.aio = aio
    package.BusType = SimpleNamespace(SESSION=1)
    aio.MessageBus = lambda bus_type: FakeBus(fake)
    monkeypatch.setitem(sys.modules, "dbus_next", package)
    monkeypatch.setitem(sys.modules, "dbus_next.aio", aio)

    def no_pactl(args):
        raise FileNotFoundError("pactl")

    monkeypatch.setattr(now_playing, "_run_pactl", no_pactl)
    monkeypatch.setattr(now_playing, "_get_mpris_info", REAL_GET_MPRIS_INFO)
    monkeypatch.setattr(sys, "platform", "linux")
    return fake


def open_buses(fake):
    return [bus for bus in fake.buses if not bus.closed]


async def refresh(times=1):
    for _ in range(times):
        result = await now_playing.get_now_playing_async()
    return result


async def test_refreshes_share_one_connection(fake):
    result = await refresh(30)
    assert (result.title, result.app) == ("Song", "demo")
    assert len(fake.buses) == 1


async def test_reconnects_after_the_connection_drops(fake):
    await refresh()
    fake.buses[0].connected = False
    assert (await refresh()).title == "Song"
    assert len(fake.buses) == 2
    assert open_buses(fake) == [fake.buses[1]]


@pytest.mark.parametrize("failure", ["connect", "list", "hang"])
async def test_failed_or_slow_setup_closes_the_connection(fake, monkeypatch, failure):
    monkeypatch.setattr(now_playing, "_MPRIS_TIMEOUT", 0.05)
    fake.fail = failure
    assert await refresh() is None
    assert fake.buses and not open_buses(fake)


async def test_unmount_cancels_the_refresh_task_and_disconnects(fake, monkeypatch):
    setup(monkeypatch, [])
    app = Dashboard()
    async with app.run_test() as pilot:
        await pilot.press("escape")
        await pilot.pause()
        block = app.base_screen.query_one(NowPlayingBlock)
        task = block._refresh_task
        assert open_buses(fake)
        await block.remove()
        assert task.done()
        assert not open_buses(fake)


async def test_missing_dbus_next_falls_back_to_pactl(fake, monkeypatch):
    monkeypatch.setitem(sys.modules, "dbus_next.aio", None)
    monkeypatch.setattr(now_playing, "_run_pactl", lambda args: (
        'Sink Input #1\n    application.name = "Firefox"\n    media.name = "Clip"\n'))
    result = await refresh()
    assert (result.title, result.app) == ("Clip", "Firefox")
    assert not fake.buses


@pytest.mark.parametrize("private", [
    {},
    {"_sock": object()},
    {"_sock": object(), "_stream": object(), "_loop": object(), "_disconnect_future": object()},
])
def test_close_survives_missing_or_changed_private_fields(fake, private):
    bus = FakeBus(fake)
    vars(bus).update(private)
    now_playing._close_bus(bus)
    assert bus.closed


SONG = {"packageName": "com.spotify.music", "title": "Şarkı", "content": "Sanatçı"}


@pytest.fixture
def termux(monkeypatch, tmp_path):
    """Pretend to be Termux, with a fake termux-notification-list that runs the given shell line."""
    monkeypatch.setenv("PREFIX", "/data/data/com.termux/files/usr")

    def install(script):
        program = tmp_path / "bin/termux-notification-list"
        program.parent.mkdir(exist_ok=True)
        program.write_text(f"#!/bin/sh\n{script}\n")
        program.chmod(0o755)
        monkeypatch.setenv("PATH", f"{program.parent}:/usr/bin:/bin")
    return install


async def test_android_reads_the_music_notification(termux):
    termux(f"echo '{json.dumps([{**SONG, 'packageName': 'com.whatsapp'}, SONG])}'")
    result = await now_playing.get_now_playing_async()
    assert result.format_lines() == ["♪ Şarkı", "   Sanatçı", "   Uygulama: Spotify"]


@pytest.mark.parametrize("package, found", [
    ("com.google.android.apps.youtube.music", True), ("org.videolan.vlc", True),
    ("com.whatsapp", False), ("com.zhiliaoapp.musically", False), ("com.termux", False), (None, False)])
def test_android_ignores_other_notifications(package, found):
    result = now_playing._parse_notifications(json.dumps([{**SONG, "packageName": package}, "junk"]))
    assert (result is not None) is found


@pytest.mark.parametrize("package, app", [
    ("com.huawei.music", "Huawei Müzik"), ("com.android.mediacenter", "Huawei Müzik"),
    ("com.gokadzev.musify", "Musify"), ("com.gokadzev.musify.fdroid", "Musify"),
    ("com.google.android.youtube", "YouTube")])
def test_android_app_names(package, app):
    result = now_playing._parse_notifications(json.dumps([{**SONG, "packageName": package}]))
    assert (result.title, result.artist, result.app) == ("Şarkı", "Sanatçı", app)


def test_android_prefers_a_titled_song_then_a_player_then_youtube():
    video = {"packageName": "com.google.android.youtube", "title": "Yeni video", "content": ""}
    silent = {"packageName": "com.huawei.music", "title": "", "content": None}
    parse = lambda *rows: now_playing._parse_notifications(json.dumps(rows))
    assert parse(video, silent, SONG).title == "Şarkı"
    assert parse(video, silent).format_lines() == ["♪ şarkı adı alınamıyor", "   Uygulama: Huawei Müzik"]
    assert parse(video).title == "Yeni video"
    assert parse({**video, "title": " "}) is None


async def test_android_says_what_is_missing(termux, monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(now_playing.Unavailable, match="no_api"):
        await now_playing.get_now_playing_async()
    termux("""echo '{"API_ERROR": "Failed to get active notifications"}'""")
    with pytest.raises(now_playing.Unavailable, match="no_access"):
        await now_playing.get_now_playing_async()
    monkeypatch.setattr(now_playing, "_TERMUX_TIMEOUT", .2)
    termux("sleep 30")
    started = time.monotonic()
    with pytest.raises(now_playing.Unavailable, match="no_access"):
        await now_playing.get_now_playing_async()
    assert time.monotonic() - started < 5


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX script")
async def test_android_waiting_call_does_not_block_start_or_quit(termux, monkeypatch):
    setup(monkeypatch, [panel("a")])
    termux("sleep 30")
    started = time.monotonic()
    app = Dashboard()
    async with app.run_test(size=(120, 40)) as p:
        await p.pause(.3)
        assert "bir şey çalmıyor" in str(app.query_one(NowPlayingBlock).render())
        await p.press("q")
    assert time.monotonic() - started < 10


@pytest.mark.parametrize("playing, rows", [
    (None, 1),
    (now_playing.NowPlaying("Çok uzun bir şarkı adı " * 5, "Sanatçı", "demo", 0, 0), 3),
    (now_playing.NowPlaying("Song", "Artist", "demo", 60_000_000, 120_000_000), 5)])
async def test_block_is_as_tall_as_its_text_with_one_empty_line_around(monkeypatch, playing, rows):
    setup(monkeypatch, [panel("a")])

    async def current():
        return playing

    monkeypatch.setattr("command_center.shell.get_now_playing_async", current)
    app = Dashboard()
    async with app.run_test(size=(90, 40)) as p:
        await p.pause(1.3)
        block = app.query_one(NowPlayingBlock)
        assert block.outer_size.height == rows + 4  # two empty lines and the border
        assert block.content_size.height == rows
