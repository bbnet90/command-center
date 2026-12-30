"""Fixed user-facing texts of the dashboard, in Turkish (default) and English.

Every error or warning starts with "!" so it never depends on color alone.
The language is read from the saved preferences ("language": "tr" | "en")
and is changed in the preferences window (key `o`).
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
        "prefs_ai": "Yapay zeka",
        "on": "Açık",
        "off": "Kapalı",
        "ai_missing": "bağlı değil",
        "ai_connected": "Bağlı: {name}",
        "now_playing_no_api": "! Termux:API gerekli\npkg install termux-api",
        "now_playing_no_access": "! Termux:API yanıt vermiyor\nUygulamasını kur ve\nbildirim erişimi ver",
        "prefs_help": "↑↓ seç · ←→ değiştir · Enter · Esc kapat",
        "prefs_layout": "Yerleşim",
        "prefs_four_column": "4th row",
        "layout_title": "Modül yerleşimi",
        "layout_help": "↑↓ modül · ←→ sütun · Esc geri",
        "layout_empty": "Henüz kurulu modül yok.",
        "col_left": "Sol",
        "col_middle": "Orta",
        "col_right": "Sağ",
        "now_playing_title": "Şimdi çalıyor",
        "now_playing_unknown": "şu an bir şey çalmıyor",
        "now_playing_app": "Uygulama: {app}",
        "time_unknown": "--:--",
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
        "prefs_ai": "Assistant",
        "on": "On",
        "off": "Off",
        "ai_missing": "not connected",
        "ai_connected": "Connected: {name}",
        "now_playing_no_api": "! Termux:API needed\npkg install termux-api",
        "now_playing_no_access": "! No answer from Termux:API\nInstall its app and give it\nnotification access",
        "prefs_help": "↑↓ select · ←→ change · Enter · Esc close",
        "prefs_layout": "Layout",
        "prefs_four_column": "4th row",
        "layout_title": "Module placement",
        "layout_help": "↑↓ module · ←→ column · Esc back",
        "layout_empty": "No modules installed yet.",
        "col_left": "Left",
        "col_middle": "Middle",
        "col_right": "Right",
        "now_playing_title": "Now Playing",
        "now_playing_unknown": "nothing playing",
        "now_playing_app": "App: {app}",
        "time_unknown": "--:--",
    },
}


def language() -> str:
    value = state.preferences().get("language")
    return value if value in TEXT else DEFAULT_LANGUAGE


def text(key: str, **values) -> str:
    return TEXT[language()][key].format(**values)