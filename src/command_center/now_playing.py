"""System-wide audio capture via MPRIS (D-Bus) and PulseAudio/PipeWire (pactl).

MPRIS provides position/length for native players (Spotify, VLC, mpv, browsers with extension).
pactl provides metadata only (no progress) for browsers without extension.
"""
from __future__ import annotations

import asyncio
import shutil
import subprocess
import sys
from contextlib import suppress
from dataclasses import dataclass
from typing import Optional

# Platform check at module level
_IS_LINUX = sys.platform.startswith("linux")

_MPRIS_TIMEOUT = 3.0
# One session-bus connection, reused across refreshes, and the event loop that owns it.
_bus = None
_bus_loop = None


@dataclass
class NowPlaying:
    title: str
    artist: str
    app: str
    position_us: int
    length_us: int

    def format_lines(self) -> list[str]:
        if not self.title:
            return ["şu an bir şey çalmıyor"]

        lines = [f"♪ {self.title}"]
        if self.artist:
            lines.append(f"   {self.artist}")
        bar = format_progress_bar(self.position_us, self.length_us)
        lines.append(f"   {bar}")
        lines.append(f"   Uygulama: {self.app}")

        pos = format_time(self.position_us)
        length = format_time(self.length_us)
        lines.append(f"   {pos} / {length}")

        return lines


def _run_pactl(args: list[str]) -> str:
    # Check if pactl is available before running
    if shutil.which("pactl") is None:
        raise FileNotFoundError("pactl not found in PATH")

    result = subprocess.run(
        ["pactl"] + args,
        capture_output=True,
        text=True,
        timeout=5,
    )
    if result.returncode != 0:
        raise RuntimeError(f"pactl failed: {result.stderr.strip()}")
    return result.stdout


def _parse_properties(text: str) -> dict[str, str]:
    props: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"')
        props[key] = value
    return props


def format_progress_bar(position_us: int, length_us: int, width: int = 20) -> str:
    """ASCII progress bar. 20 chars, each = 5%. '=' filled, '-' empty. Values in microseconds."""
    if length_us <= 0:
        return "[" + "-" * width + "]"
    filled = int(width * position_us / length_us)
    filled = max(0, min(width, filled))
    return "[" + "=" * filled + "-" * (width - filled) + "]"


def format_time(us: int) -> str:
    """Format microseconds as M:SS, or --:-- if unknown."""
    if us <= 0:
        return "--:--"
    total_sec = us // 1000000
    return f"{total_sec // 60}:{total_sec % 60:02d}"


def _close_bus(bus) -> None:
    """Disconnect and release the descriptor.

    dbus_next's disconnect() only shuts the socket down and leaves closing it to
    the garbage collector.
    """
    with suppress(Exception):
        bus.disconnect()
    # A dropped connection leaves its error here; read it so asyncio does not print it.
    lost = getattr(bus, "_disconnect_future", None)
    if lost is not None and lost.done() and not lost.cancelled():
        lost.exception()
    sock = getattr(bus, "_sock", None)
    if sock is None:
        return
    loop = getattr(bus, "_loop", None)
    fd = sock.fileno()
    if fd != -1 and loop is not None and not loop.is_closed():
        loop.remove_reader(fd)
        loop.remove_writer(fd)
    with suppress(Exception):
        bus._stream.close()
    sock.close()


def close_mpris() -> None:
    """Close the shared D-Bus connection, if there is one."""
    global _bus, _bus_loop
    bus, _bus, _bus_loop = _bus, None, None
    if bus is not None:
        _close_bus(bus)


async def _get_bus(message_bus, bus_type):
    """Return the shared connection, opening a new one if needed."""
    global _bus, _bus_loop
    loop = asyncio.get_running_loop()
    if _bus is not None:
        if _bus_loop is loop and _bus.connected:
            return _bus
        close_mpris()
    bus = message_bus(bus_type=bus_type)
    try:
        await bus.connect()
    except BaseException:  # includes cancellation by the timeout
        _close_bus(bus)
        raise
    _bus, _bus_loop = bus, loop
    return bus


async def _get_mpris_info() -> Optional[NowPlaying]:
    """Get player info via MPRIS D-Bus. Prefers a player with status 'Playing'."""
    # Lazy imports to avoid hard dependency on dbus_next
    try:
        from dbus_next.aio import MessageBus
        from dbus_next import BusType
    except ImportError:
        return None

    try:
        bus = await _get_bus(MessageBus, BusType.SESSION)
        proxy = bus.get_proxy_object(
            "org.freedesktop.DBus",
            "/org/freedesktop/DBus",
            await bus.introspect("org.freedesktop.DBus", "/org/freedesktop/DBus"),
        )
        dbus_iface = proxy.get_interface("org.freedesktop.DBus")
        names = await dbus_iface.call_list_names()
    except Exception:
        close_mpris()
        return None

    players = [n for n in names if n.startswith("org.mpris.MediaPlayer2.")]
    if not players:
        return None

    playing_player = None
    first_player = None

    for player in players:
        try:
            player_proxy = bus.get_proxy_object(
                player,
                "/org/mpris/MediaPlayer2",
                await bus.introspect(player, "/org/mpris/MediaPlayer2"),
            )
            props_iface = player_proxy.get_interface("org.freedesktop.DBus.Properties")

            status = await props_iface.call_get(
                "org.mpris.MediaPlayer2.Player", "PlaybackStatus"
            )
            status_str = str(status.value)

            if first_player is None:
                first_player = (player, player_proxy, props_iface)
            if status_str == "Playing":
                playing_player = (player, player_proxy, props_iface)
                break
        except Exception:
            continue

    target = playing_player or first_player
    if target is None:
        return None

    player, player_proxy, props_iface = target

    try:
        metadata = await props_iface.call_get(
            "org.mpris.MediaPlayer2.Player", "Metadata"
        )
        status = await props_iface.call_get(
            "org.mpris.MediaPlayer2.Player", "PlaybackStatus"
        )
        position = await props_iface.call_get(
            "org.mpris.MediaPlayer2.Player", "Position"
        )

        meta = metadata.value
        title = meta.get("xesam:title").value if meta.get("xesam:title") else ""
        artist_meta = meta.get("xesam:artist")
        artist = artist_meta.value[0] if artist_meta and artist_meta.value else ""
        length_us = meta.get("mpris:length").value if meta.get("mpris:length") else 0

        position_us = int(position.value)
        length_us = int(length_us)

        app = player.replace("org.mpris.MediaPlayer2.", "")

        return NowPlaying(
            title=title,
            artist=artist,
            app=app,
            position_us=position_us,
            length_us=length_us,
        )
    except Exception:
        return None


def get_now_playing() -> Optional[NowPlaying]:
    """Return currently playing media system-wide. Sync fallback using pactl only (metadata only)."""
    # Sync fallback using pactl (metadata only, no progress)
    try:
        output = _run_pactl(["list", "sink-inputs"])
    except (RuntimeError, FileNotFoundError, subprocess.TimeoutExpired):
        return None

    blocks = []
    current_block: list[str] = []
    for line in output.splitlines():
        if line.startswith("Alıcı Girişi #") or line.startswith("Sink Input #"):
            if current_block:
                blocks.append("\n".join(current_block))
            current_block = [line]
        elif current_block:
            current_block.append(line)
    if current_block:
        blocks.append("\n".join(current_block))

    best: Optional[NowPlaying] = None

    SYSTEM_APPS = {
        "speech-dispatcher-dummy",
        "speech-dispatcher",
        "pulseaudio",
        "pipewire",
        "system sounds",
        "system-ready",
        "system-alert",
    }

    for block in blocks:
        props = _parse_properties(block)

        application_name = props.get("application.name", "")
        media_name = props.get("media.name", "")
        media_title = props.get("media.title", "")
        media_artist = props.get("media.artist", "")

        app_lower = application_name.lower()
        if app_lower in SYSTEM_APPS:
            continue
        if not media_name and not media_title and not application_name:
            continue

        title = media_title or media_name or application_name
        artist = media_artist or ""

        if media_name == "playback" and not media_title and not media_artist:
            if best is not None and best.title != "playback":
                continue

        candidate = NowPlaying(
            title=title,
            artist=artist,
            app=application_name or "Bilinmiyor",
            position_us=0,
            length_us=0,
        )

        if best is None or (media_title and not best.title):
            best = candidate
        elif best is None:
            best = candidate

    return best


def _parse_pactl_output(output: str) -> Optional[NowPlaying]:
    """Parse pactl output and return NowPlaying object with metadata only (no progress)."""
    blocks = []
    current_block: list[str] = []
    for line in output.splitlines():
        if line.startswith("Alıcı Girişi #") or line.startswith("Sink Input #"):
            if current_block:
                blocks.append("\n".join(current_block))
            current_block = [line]
        elif current_block:
            current_block.append(line)
    if current_block:
        blocks.append("\n".join(current_block))

    best: Optional[NowPlaying] = None

    SYSTEM_APPS = {
        "speech-dispatcher-dummy",
        "speech-dispatcher",
        "pulseaudio",
        "pipewire",
        "system sounds",
        "system-ready",
        "system-alert",
    }

    for block in blocks:
        props = _parse_properties(block)

        application_name = props.get("application.name", "")
        media_name = props.get("media.name", "")
        media_title = props.get("media.title", "")
        media_artist = props.get("media.artist", "")

        app_lower = application_name.lower()
        if app_lower in SYSTEM_APPS:
            continue
        if not media_name and not media_title and not application_name:
            continue

        title = media_title or media_name or application_name
        artist = media_artist or ""

        if media_name == "playback" and not media_title and not media_artist:
            if best is not None and best.title != "playback":
                continue

        candidate = NowPlaying(
            title=title,
            artist=artist,
            app=application_name or "Bilinmiyor",
            position_us=0,
            length_us=0,
        )

        if best is None or (media_title and not best.title):
            best = candidate
        elif best is None:
            best = candidate

    return best


async def get_now_playing_async() -> Optional[NowPlaying]:
    """Return currently playing media system-wide. Async version with MPRIS support on Linux."""
    # Only attempt MPRIS on Linux
    if not sys.platform.startswith("linux"):
        # Not on Linux - use pactl fallback
        try:
            output = await asyncio.to_thread(_run_pactl, ["list", "sink-inputs"])
        except (RuntimeError, FileNotFoundError, subprocess.TimeoutExpired):
            return None
        return _parse_pactl_output(output)

    # Try MPRIS with timeout
    try:
        async with asyncio.timeout(_MPRIS_TIMEOUT):
            result = await _get_mpris_info()
        if result:
            return result
    except TimeoutError:
        close_mpris()  # Timeout - fall back to pactl
    except Exception:
        pass
    except asyncio.CancelledError:
        raise
    except Exception:
        pass

    # MPRIS failed or timed out, fall back to pactl
    try:
        output = await asyncio.to_thread(_run_pactl, ["list", "sink-inputs"])
    except (RuntimeError, FileNotFoundError, subprocess.TimeoutExpired):
        return None

    return _parse_pactl_output(output)


def get_now_playing_lines() -> list[str]:
    result = get_now_playing()
    if result is None:
        return ["şu an bir şey çalmıyor"]

    return result.format_lines()