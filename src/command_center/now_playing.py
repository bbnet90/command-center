"""System-wide audio capture via PulseAudio/PipeWire pactl.

Tüm sistem sesini (web tarayıcıları dahil) yakalar, çalan medya
bağlantısının başlığını ve uygulama adını gösterir.
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from typing import Optional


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
        lines.append(f"   Uygulama: {self.app}")

        if self.length_ms > 0:
            pos_min = self.position_ms // 60000
            pos_sec = (self.position_ms % 60000) // 1000
            len_min = self.length_ms // 60000
            len_sec = (self.length_ms % 60000) // 1000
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


def get_now_playing() -> Optional[NowPlaying]:
    """Sistem genelinde çalan sesi döndürür (web tarayıcıları dahil)."""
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


def format_progress_bar(position_ms: int, length_ms: int, width: int = 18) -> str:
    """Unicode block karakterleriyle ilerleme çubuğu döndürür."""
    if length_ms <= 0:
        return ""
    filled = int(width * position_ms / length_ms)
    filled = max(0, min(width, filled))
    return "█" * filled + "░" * (width - filled)


def get_now_playing_lines() -> list[str]:
    result = get_now_playing()
    if result is None:
        return ["şu an bir şey çalmıyor"]
    
    lines = []
    bar = format_progress_bar(result.position_ms, result.length_ms)
    lines.append(f"♪ {result.title}")
    if result.artist:
        lines.append(f"   {result.artist}")
    if bar:
        lines.append(f"   {bar}")
    lines.append(f"   Uygulama: {result.app}")
    
    if result.length_ms > 0:
        pos_min = result.position_ms // 60000
        pos_sec = (result.position_ms % 60000) // 1000
        len_min = result.length_ms // 60000
        len_sec = (result.length_ms % 60000) // 1000
        lines.append(f"   {pos_min}:{pos_sec:02d} / {len_min}:{len_sec:02d}")
    
    return lines