"""System-wide audio capture via MPRIS (D-Bus) and PulseAudio/PipeWire (pactl).

MPRIS provides position/length for native players (Spotify, VLC, mpv, browsers with extension).
pactl provides metadata only (no progress) for browsers without extension.
On Android the title comes from the music app's notification, through Termux:API.
"""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import sys
from contextlib import suppress
from dataclasses import dataclass
from typing import Optional

from .command_panels import kill_group
from .paths import is_android
from .text import clean

# Platform check at module level
_IS_LINUX = sys.platform.startswith("linux")

_MPRIS_TIMEOUT = 3.0
_TERMUX_TIMEOUT = 20.0  # Termux:API itself waits up to 15 seconds for the notification access.
# Android does not say which notifications belong to a player, so go by the package name.
_MUSIC_APP = re.compile(r"music(?!ally)|player|audio|podcast|spotify|soundcloud|deezer|tidal|fizy|muud|vlc|musify|mediacenter")
# Also posts notifications about new videos, so it only counts when no music app does.
_VIDEO_APP = re.compile(r"[.]youtube$")
_APP_NAMES = {"com.spotify.music": "Spotify", "com.google.android.apps.youtube.music": "YouTube Music",
              "org.videolan.vlc": "VLC", "com.sec.android.app.music": "Samsung Music",
              "com.huawei.music": "Huawei Müzik", "com.android.mediacenter": "Huawei Müzik",
              "com.gokadzev.musify": "Musify", "com.gokadzev.musify.fdroid": "Musify",
              "com.google.android.youtube": "YouTube"}
# One session-bus connection, reused across refreshes, and the event loop that owns it.
_bus = None
_bus_loop = None


class Unavailable(Exception):
    """Now Playing needs something from the user; the argument is a messages key."""


@dataclass
class NowPlaying:
    title: str
    artist: str
    app: str
    position_us: int
    length_us: int

    def format_lines(self, bar_width: int = 20) -> list[str]:
        if not self.title:
            return ["şu an bir şey çalmıyor"]

        lines = [f"♪ {self.title}"]
        if self.artist:
            lines.append(f"   {self.artist}")
        if self.length_us > 0:  # Without a length there is no progress to show.
            lines.append(f"   {format_progress_bar(self.position_us, self.length_us, bar_width)}")
            lines.append(f"   {format_time(self.position_us)} / {format_time(self.length_us)}")
        lines.append(f"   Uygulama: {self.app}")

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
    """Disconnect and release the descriptor. Never raises.

    dbus_next's disconnect() only shuts the socket down and leaves closing it to
    the garbage collector, so this also closes private fields (see the version pin
    in pyproject.toml). Without those fields, the plain disconnect() is all it does.
    """
    with suppress(Exception):
        bus.disconnect()
    with suppress(Exception):
        # A dropped connection leaves its error here; read it so asyncio does not print it.
        lost = bus._disconnect_future
        if lost.done() and not lost.cancelled():
            lost.exception()
    with suppress(Exception):
        # Look all three up first, so a missing one leaves the others untouched.
        sock, stream, loop = bus._sock, bus._stream, bus._loop
        fd = sock.fileno()
        if fd != -1 and not loop.is_closed():
            loop.remove_reader(fd)
            loop.remove_writer(fd)
        with suppress(Exception):
            stream.close()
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


def _parse_notifications(output: str) -> Optional[NowPlaying]:
    """Find a music app in the output of termux-notification-list."""
    try:
        rows = json.loads(output)
    except ValueError:
        rows = None
    if not isinstance(rows, list):  # Termux:API answers with an API_ERROR object without the access.
        raise Unavailable("now_playing_no_access")
    found = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("packageName"), str):
            continue
        package = row["packageName"]
        title, content = (" ".join(clean(value).split()) if isinstance(value, str) else ""
                          for value in (row.get("title"), row.get("content")))
        music = _MUSIC_APP.search(package.lower())
        if not music and not (title and _VIDEO_APP.search(package.lower())):
            continue
        if not title:  # Some players draw their own notification, which carries no text.
            title, content = content or "şarkı adı alınamıyor", ""
            rank = 1
        else:
            rank = 0 if music else 2
        found.append((rank, NowPlaying(title=title, artist=content, app=_APP_NAMES.get(package, clean(package)),
                                       position_us=0, length_us=0)))
    return min(found, key=lambda item: item[0])[1] if found else None


async def _get_android_info() -> Optional[NowPlaying]:
    program = shutil.which("termux-notification-list")
    if program is None:
        raise Unavailable("now_playing_no_api")
    # Not a thread: a waiting call must be cancellable, or it would hold up quitting.
    proc = await asyncio.create_subprocess_exec(program, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                                stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        async with asyncio.timeout(_TERMUX_TIMEOUT):
            output, _ = await proc.communicate()
    except TimeoutError:
        raise Unavailable("now_playing_no_access") from None
    finally:
        if proc.returncode is None:
            kill_group(proc)
    return _parse_notifications(output.decode("utf-8", errors="replace"))


async def get_now_playing_async() -> Optional[NowPlaying]:
    """Return currently playing media system-wide. Async version with MPRIS support on Linux."""
    if is_android():
        return await _get_android_info()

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
