"""System-wide audio capture via MPRIS (D-Bus) and PulseAudio/PipeWire (pactl).

MPRIS provides position/length for native players (Spotify, VLC, mpv, browsers with extension).
pactl provides metadata only (no progress) for browsers without extension.
"""
from __future__ import annotations

import asyncio
import subprocess
from dataclasses import dataclass
from typing import Optional

from dbus_next.aio import MessageBus
from dbus_next import BusType


@dataclass
class NowPlaying:
    title: str
    artist: str
    app: str
    position_ms: int
    length_ms: int

    def format_lines(self) -> list[str]:
        if not self.title:
            return ["şu an bir şey çalmıyor"]

        lines = [f"♪ {self.title}"]
        if self.artist:
            lines.append(f"   {self.artist}")
        bar = format_progress_bar(self.position_ms, self.length_ms)
        lines.append(f"   {bar}")
        lines.append(f"   Uygulama: {self.app}")

        pos = format_time(self.position_ms)
        length = format_time(self.length_ms)
        lines.append(f"   {pos} / {length}")

        return lines


def _run_pactl(args: list[str]) -> str:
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


def format_progress_bar(position_ms: int, length_ms: int, width: int = 20) -> str:
    """ASCII progress bar. 20 chars, each = 5%. '=' filled, '-' empty."""
    if length_ms <= 0:
        return "[" + "-" * width + "]"
    filled = int(width * position_ms / length_ms)
    filled = max(0, min(width, filled))
    return "[" + "=" * filled + "-" * (width - filled) + "]"


def format_time(ms: int) -> str:
    """Format microseconds as M:SS, or --:-- if unknown."""
    if ms <= 0:
        return "--:--"
    total_sec = ms // 1000000
    return f"{total_sec // 60}:{total_sec % 60:02d}"


async def _get_mpris_info() -> Optional[NowPlaying]:
    """Get player info via MPRIS D-Bus. Prefers a player with status 'Playing'."""
    try:
        bus = await MessageBus(bus_type=BusType.SESSION).connect()
    except Exception:
        return None

    try:
        proxy = bus.get_proxy_object(
            "org.freedesktop.DBus",
            "/org/freedesktop/DBus",
            await bus.introspect("org.freedesktop.DBus", "/org/freedesktop/DBus"),
        )
        dbus_iface = proxy.get_interface("org.freedesktop.DBus")
        names = await dbus_iface.call_list_names()
    except Exception:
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

        title = str(title)
        artist = str(artist)
        position_ms = int(position.value)
        length_ms = int(length_us)

        app = player.replace("org.mpris.MediaPlayer2.", "")

        return NowPlaying(
            title=title,
            artist=artist,
            app=app,
            position_ms=position_ms,
            length_ms=length_ms,
        )
    except Exception:
        return None


def _dbus_session_available() -> bool:
    """Sync check if D-Bus session bus is reachable."""
    try:
        result = subprocess.run(
            ["dbus-send", "--session", "--dest=org.freedesktop.DBus",
             "--type=method_call", "/org/freedesktop/DBus",
             "org.freedesktop.DBus.ListNames"],
            capture_output=True,
            timeout=2,
        )
        return result.returncode == 0
    except Exception:
        return False


def get_now_playing() -> Optional[NowPlaying]:
    """Return currently playing media system-wide. Prefers MPRIS (with progress), falls back to pactl (metadata only)."""
    # Try MPRIS first (native players, browsers with extension)
    # Only attempt if D-Bus session bus is available
    if _dbus_session_available():
        # Check for running event loop BEFORE creating coroutine
        # to avoid "coroutine never awaited" warning when asyncio.run fails
        try:
            asyncio.get_running_loop()
            # Running in existing loop (tests) - skip MPRIS to avoid warning
            pass
        except RuntimeError:
            # No running loop - safe to create and await coroutine
            try:
                return asyncio.run(_get_mpris_info())
            except Exception:
                pass

    # Fallback to pactl (browsers without extension - metadata only, no progress)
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

    # Fallback to pactl (browsers without extension - metadata only, no progress)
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
            position_ms=0,
            length_ms=0,
        )

        if best is None or (media_title and not best.title):
            best = candidate
        elif best is None:
            best = candidate

    return best


def get_now_playing_lines() -> list[str]:
    result = get_now_playing()
    if result is None:
        return ["şu an bir şey çalmıyor"]

    return result.format_lines()