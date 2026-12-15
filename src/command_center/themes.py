"""Fixed, validated color presets for the Command Center dashboard."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from textual.theme import Theme as TextualTheme


@dataclass(frozen=True, slots=True)
class ThemePreset:
    """Immutable palette data; modules never select or override these colors."""

    id: str
    label: str
    fg: str
    bg: str
    dim: str
    light: str
    fg256: int
    bg256: int
    dim256: int
    light256: int


THEMES = (
    ThemePreset("sari", "Sarı", "#FFF176", "#0D0D00", "#7A7435", "#1A1A00", 228, 232, 101, 235),
    ThemePreset("mavi", "Mavi", "#8AB4FF", "#0A1128", "#5874AB", "#151A33", 111, 233, 67, 60),
    ThemePreset("kirmizi", "Kırmızı", "#FF8A80", "#1A0505", "#AD5A54", "#2A0A0A", 210, 232, 131, 52),
    ThemePreset("yesil", "Yeşil", "#8CF2A0", "#051A0A", "#478454", "#0A2A1A", 121, 233, 65, 58),
    ThemePreset("mor", "Mor", "#D0A8FF", "#140A22", "#8367A4", "#1E0F2E", 183, 233, 97, 61),
    ThemePreset("gri", "Gri", "#E0E0E0", "#101010", "#747474", "#1A1A1A", 254, 233, 243, 238),
)

DEFAULT_THEME = "sari"
THEME_IDS = tuple(theme.id for theme in THEMES)
THEMES_BY_ID: Mapping[str, ThemePreset] = MappingProxyType(
    {theme.id: theme for theme in THEMES}
)
_XTERM_LEVELS = (0, 95, 135, 175, 215, 255)


def find_theme(theme_id: object) -> ThemePreset | None:
    """Return a preset by its ASCII ID, or None for an unknown ID."""
    if not isinstance(theme_id, str):
        return None
    return THEMES_BY_ID.get(theme_id)


def default_theme() -> ThemePreset:
    """Return the immutable default preset."""
    return THEMES_BY_ID[DEFAULT_THEME]


def xterm_256_rgb(index: int) -> tuple[int, int, int]:
    """Return the exact xterm-256 RGB triplet for indices 16 through 255."""
    if type(index) is not int or not 16 <= index <= 255:
        raise ValueError("xterm fallback indices must be between 16 and 255")
    if index <= 231:
        offset = index - 16
        return (
            _XTERM_LEVELS[offset // 36],
            _XTERM_LEVELS[(offset // 6) % 6],
            _XTERM_LEVELS[offset % 6],
        )
    gray = 8 + 10 * (index - 232)
    return (gray, gray, gray)


def xterm_256_hex(index: int) -> str:
    """Return an xterm palette entry as a CSS hex color."""
    red, green, blue = xterm_256_rgb(index)
    return f"#{red:02X}{green:02X}{blue:02X}"


def relative_luminance(color: str) -> float:
    """Calculate WCAG 2.x relative luminance for an RGB hex color."""
    if not isinstance(color, str) or len(color) != 7 or not color.startswith("#"):
        raise ValueError("color must be a #RRGGBB hex value")
    try:
        channels = tuple(int(color[pos:pos + 2], 16) / 255 for pos in (1, 3, 5))
    except ValueError as exc:
        raise ValueError("color must be a #RRGGBB hex value") from exc

    def linearize(channel: float) -> float:
        return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4

    red, green, blue = (linearize(channel) for channel in channels)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(first: str, second: str) -> float:
    """Calculate the WCAG contrast ratio between two RGB hex colors."""
    lighter, darker = sorted(
        (relative_luminance(first), relative_luminance(second)), reverse=True
    )
    return (lighter + 0.05) / (darker + 0.05)


def to_textual_theme(
    preset: ThemePreset, color_system: object
) -> TextualTheme:
    """Build a single-hue Textual theme for the active terminal color depth.

    Rich reports truecolor as either the string "truecolor" or an enum whose
    name is "TRUECOLOR". All other modes use the preset's xterm-256 fallback.
    """
    color_name = getattr(color_system, "name", color_system)
    is_truecolor = str(color_name).lower() == "truecolor"
    if is_truecolor:
        foreground, background, muted, light = (
            preset.fg,
            preset.bg,
            preset.dim,
            preset.light,
        )
    else:
        foreground = xterm_256_hex(preset.fg256)
        background = xterm_256_hex(preset.bg256)
        muted = xterm_256_hex(preset.dim256)
        light = xterm_256_hex(preset.light256)

    return TextualTheme(
        name=preset.id,
        primary=foreground,
        secondary=muted,
        accent=foreground,
        foreground=foreground,
        background=background,
        surface=background,
        panel=background,
        boost=background,
        success=foreground,
        warning=foreground,
        error=foreground,
        dark=True,
        variables={
            "text": foreground,
            "text-muted": muted,
            "text-disabled": muted,
            # Light variant for elevated surfaces / shadows / highlights.
            "surface-light": light,
            # Focused list rows draw text in this color on the primary-colored
            # cursor bar. Use the theme background so the text stays readable.
            "block-cursor-foreground": background,
        },
    )
