"""System-wide audio capture via PulseAudio/PipeWire pactl.

Tüm sistem sesini (web tarayıcıları dahil) yakalar, çalan medya
bağlantısının başlığını ve uygulama adını gösterir.
"""
from __future__ import annotations

import asyncio
import subprocess
from dataclasses import dataclass
from typing import Optional

from dbus_next.aio import MessageBus
from dbus_next import BusType

from . import state


@dataclass
class NowPlaying:
    title: str
    artist: str
    app: str
    position_ms: int
    length_ms: int

    def format_lines(self, ascii_mode: bool = False) -> list[str]:
        if not self.title:
            return ["şu an bir şey çalmıyor"]

        lines = [f"♪ {self.title}"]
        if self.artist:
            lines.append(f"   {self.artist}")
        bar = format_progress_bar(self.position_ms, self.length_ms, ascii_mode=ascii_mode)
        if bar:
            lines.append(f"   {bar}")
        lines.append(f"   Uygulama: {self.app}")

        if self.length_ms > 0:
            pos_min = self.position_ms // 60000000
            pos_sec = (self.position_ms % 60000000) // 1000000
            len_min = self.length_ms // 60000000
            len_sec = (self.length_ms % 60000000) // 1000000
            lines.append(f"   {pos_min}:{pos_sec:02d} / {len_min}:{len_sec:02d}")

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


def format_progress_bar(position_ms: int, length_ms: int, width: int = 18, ascii_mode: bool = False) -> str:
    """Unicode block karakterleriyle ilerleme çubuğu döndürür."""
    if length_ms <= 0:
        return "░" * width if not ascii_mode else " " * width
    filled = int(width * position_ms / length_ms)
    filled = max(0, min(width, filled))
    if ascii_mode:
        return "=" * filled + " " * (width - filled)
    return "█" * filled + "░" * (width - filled)


async def _get_mpris_info() -> Optional[NowPlaying]:
    """MPRIS üzerinden oynatıcı bilgilerini al."""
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

    # İlk MPRIS oynatıcısını seç (en eski)
    player = players[0]

    try:
        player_proxy = bus.get_proxy_object(
            player,
            "/org/mpris/MediaPlayer2",
            await bus.introspect(player, "/org/mpris/MediaPlayer2"),
        )
        props_iface = player_proxy.get_interface("org.freedesktop.DBus.Properties")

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


def get_now_playing() -> Optional[NowPlaying]:
    """Sistem genelinde çalan sesi döndürür (web tarayıcıları dahil)."""
    # Önce MPRIS dene (Masaüstü oynatıcılar için)
    try:
        result = asyncio.run(_get_mpris_info())
        if result and result.title:
            return result
    except Exception:
        pass

    # MPRIS başarısız olursa PulseAudio/PipeWire pactl dene (Web tarayıcıları için)
    try:
        output = _run_pactl(["list", "sink-inputs"])
    except (RuntimeError, FileNotFoundError, subprocess.TimeoutExpired):
        return None

    # Pactl output is split into blocks per sink-input.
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

    # Sistem sesleri / dummy cihazlar için bilinen uygulama isimleri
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

        # Skip muted or corked inputs
        if props.get("pulse.corked") == "true":
            continue
        if props.get("stream.is-live") == "false":
            continue

        application_name = props.get("application.name", "")
        media_name = props.get("media.name", "")
        media_title = props.get("media.title", "")
        media_artist = props.get("media.artist", "")

        # Skip system sounds / dummy / empty
        app_lower = application_name.lower()
        if app_lower in SYSTEM_APPS:
            continue
        if not media_name and not media_title and not application_name:
            continue

        title = media_title or media_name or application_name
        artist = media_artist or ""

        # Prefer inputs with real media metadata over generic "playback"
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

        # Prefer inputs that have real title info
        if best is None or (media_title and not best.title):
            best = candidate
        elif best is None:
            best = candidate

    return best


def get_now_playing_lines() -> list[str]:
    result = get_now_playing()
    if result is None:
        return ["şu an bir şey çalmıyor"]

    prefs = state.preferences()
    ascii_mode = prefs.get("ascii_progress", False)

    return result.format_lines(ascii_mode=ascii_mode)