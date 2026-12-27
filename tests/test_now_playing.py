"""MPRIS connection handling, with a fake dbus_next so no session bus is needed."""
import asyncio
import sys
from types import ModuleType, SimpleNamespace

import pytest

from command_center import now_playing
from command_center.shell import Dashboard, NowPlayingBlock
from tests.test_shell import setup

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
