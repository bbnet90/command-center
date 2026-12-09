import pytest

from command_center.themes import (
    DEFAULT_THEME,
    THEMES,
    THEMES_BY_ID,
    THEME_IDS,
    contrast_ratio,
    default_theme,
    find_theme,
    to_textual_theme,
    xterm_256_hex,
    xterm_256_rgb,
)


@pytest.mark.parametrize("preset", THEMES, ids=lambda item: item.id)
def test_truecolor_contrast_meets_wcag_thresholds(preset):
    assert contrast_ratio(preset.fg, preset.bg) >= 4.5
    assert contrast_ratio(preset.dim, preset.bg) >= 3.0


@pytest.mark.parametrize("preset", THEMES, ids=lambda item: item.id)
def test_256_fallback_contrast_meets_wcag_thresholds(preset):
    assert contrast_ratio(xterm_256_hex(preset.fg256), xterm_256_hex(preset.bg256)) >= 4.5
    assert contrast_ratio(xterm_256_hex(preset.dim256), xterm_256_hex(preset.bg256)) >= 3.0


def test_theme_ids_are_unique_ascii_and_fallback_indices_are_in_range():
    assert len(THEME_IDS) == len(set(THEME_IDS)) == 6
    assert all(theme.id.isascii() for theme in THEMES)
    assert all(
        16 <= index <= 255
        for theme in THEMES
        for index in (theme.fg256, theme.bg256, theme.dim256)
    )


def test_palette_lookup_unknown_and_default():
    assert find_theme("sari") is THEMES_BY_ID["sari"]
    assert find_theme("unknown") is None
    assert find_theme(None) is None
    assert default_theme().id == DEFAULT_THEME == "sari"


def test_theme_data_is_immutable():
    with pytest.raises((AttributeError, TypeError)):
        THEMES[0].fg = "#000000"
    with pytest.raises(TypeError):
        THEMES_BY_ID["other"] = THEMES[0]


@pytest.mark.parametrize(
    ("index", "expected"),
    [(16, (0, 0, 0)), (21, (0, 0, 255)), (231, (255, 255, 255)),
     (232, (8, 8, 8)), (255, (238, 238, 238))],
)
def test_xterm_256_palette_rgb(index, expected):
    assert xterm_256_rgb(index) == expected


@pytest.mark.parametrize("index", [0, 15, 256, -1, True])
def test_xterm_256_rejects_non_fallback_indices(index):
    with pytest.raises(ValueError):
        xterm_256_rgb(index)


def test_textual_theme_uses_truecolor_or_256_palette():
    preset = find_theme("sari")
    truecolor = to_textual_theme(preset, "truecolor")
    fallback = to_textual_theme(preset, "256")

    assert truecolor.name == fallback.name == "sari"
    assert truecolor.primary.hex == preset.fg
    assert truecolor.background.hex == preset.bg
    assert truecolor.secondary.hex == preset.dim
    assert fallback.primary.hex == xterm_256_hex(preset.fg256)
    assert fallback.background.hex == xterm_256_hex(preset.bg256)
    assert fallback.secondary.hex == xterm_256_hex(preset.dim256)
    assert truecolor.success.hex == truecolor.warning.hex == truecolor.error.hex
    assert truecolor.success.hex == truecolor.primary.hex
    assert truecolor.surface.hex == truecolor.panel.hex == truecolor.boost.hex
    assert truecolor.surface.hex == truecolor.background.hex
    assert truecolor.variables["text-muted"] == preset.dim
