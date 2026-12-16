"""Fixed messages for the Command Center dashboard.

All user-visible strings live here so they can be translated or tweaked
in one place.
"""
from __future__ import annotations

TEXT: dict[str, dict[str, str]] = {
    "tr": {
        # Window / size
        "too_small": "!! Pencere Boyutu Çok Küçük !!",

        # Dialogs
        "popup_close": "Enter/Esc · Kapat",

        # Layout screen
        "layout_title": "Yerleşim",
        "layout_empty": "Henüz modül yok.",
        "col_left": "Sol",
        "col_middle": "Orta",
        "col_right": "Sağ",
        "layout_help": "↑↓ seç · ←→ sütun · Enter onayla",

        # Preferences
        "prefs_title": "Tercihler",
        "prefs_theme": "Tema",
        "prefs_language": "Dil",
        "prefs_layout": "Yerleşim",
        "prefs_four_column": "4th row",
        "prefs_ascii_bar": "ASCII İlerleme Çubuğu",
        "prefs_quit": "Çıkış",
        "prefs_help": "↑↓ seç · Enter onayla",

        # Panel states
        "more_below": "aşağıda daha fazla",
        "not_responding": "yanıt vermiyor…",
        "unreachable": "Bu modüle ulaşılamadı",
        "empty": "Boş",

        # Panel open errors
        "open_missing": "Komut bulunamadı: {name}",
        "open_failed": "Komut açılamadı.",
        "open_unsupported": "Bu terminalde komut açılamıyor.",

        # Now playing
        "now_playing_title": "Şimdi çalıyor",
        "now_playing_unknown": "şu an bir şey çalmıyor",
        "now_playing_app": "Uygulama: {app}",
        "time_unknown": "--:--",
    },
}


LANGUAGE_NAMES: dict[str, str] = {
    "tr": "Türkçe",
    "en": "English",
}


def language() -> str:
    """Return the active language code."""
    return "tr"


def text(key: str, **kwargs) -> str:
    """Return a translated message by key, formatting with kwargs if given."""
    value = TEXT["tr"].get(key, key)
    if kwargs:
        value = value.format(**kwargs)
    return value