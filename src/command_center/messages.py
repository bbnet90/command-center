"""Fixed user-facing texts of the dashboard, in Turkish (default) and English.

Every error or warning starts with "!" so it never depends on color alone.
The language is read from the saved preferences ("language": "tr" | "en");
the preferences screen that sets it arrives in a later stage.
"""

from . import state

DEFAULT_LANGUAGE = "tr"
LANGUAGE_NAMES = {"tr": "Türkçe", "en": "English"}

TEXT = {
    "tr": {
        "too_small": "!! Pencere Boyutu Çok Küçük !!",
        "empty": "Gösterilecek bir şey yok.",
        "unreachable": "! Bu modüle ulaşılamadı",
        "not_responding": "! Modül yanıt vermiyor…",
        "more_below": "↓ devamı var",
        "popup_close": "Enter / Esc · Kapat",
        "open_missing": "Komut bulunamadı: {name}",
        "open_failed": "Komut açılamadı.",
        "open_unsupported": "Bu terminalde komut açılamıyor.",
        "prefs_title": "Tercihler",
        "prefs_theme": "Tema",
        "prefs_language": "Dil",
        "prefs_quit": "Çık",
        "prefs_help": "↑↓ seç · ←→ değiştir · Enter · Esc kapat",
    },
    "en": {
        "too_small": "!! Window Size Too Small !!",
        "empty": "Nothing to show.",
        "unreachable": "! This module could not be reached",
        "not_responding": "! Module is not responding…",
        "more_below": "↓ more below",
        "popup_close": "Enter / Esc · Close",
        "open_missing": "Command not found: {name}",
        "open_failed": "The command could not be opened.",
        "open_unsupported": "This terminal cannot open commands.",
        "prefs_title": "Preferences",
        "prefs_theme": "Theme",
        "prefs_language": "Language",
        "prefs_quit": "Quit",
        "prefs_help": "↑↓ select · ←→ change · Enter · Esc close",
    },
}


def language() -> str:
    value = state.preferences().get("language")
    return value if value in TEXT else DEFAULT_LANGUAGE


def text(key: str, **values) -> str:
    return TEXT[language()][key].format(**values)
