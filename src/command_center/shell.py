import asyncio
import os
import shlex
import signal
import sys
import threading
from contextlib import suppress
from threading import current_thread, main_thread
from datetime import datetime

from rich.cells import cell_len
from rich.console import Console
from rich.text import Text
from .background import background
from textual.app import App, ComposeResult, SuspendNotSupported
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Static

from . import llm, messages, state
from .now_playing import Unavailable, close_mpris, get_now_playing_async
from .command_panels import CommandLookupError, Processes, resolve_command
from .config import read_order, refresh_interval, settings
from .package_process import PackageProcess
from .paths import is_android
from .plugins import discover, inspect_list, inspect_panel, list_entry
from .rendering import clipped, list_lines
from .text import clean
from . import themes


HINTS = "Tab/Shift+Tab odak · ←/→ sütun · ↑/↓ blok · w/a/s/d boyut · r/R yenile · t tema · o tercih · m modüller · q çık"
MIN_HEIGHT = 24
MIN_WIDTH = 60
COLUMNS = ("left", "middle", "right")
TOO_SMALL = messages.TEXT["tr"]["too_small"]


class KeyHelp(ModalScreen):
    BINDINGS = [("escape,question_mark", "dismiss", "Kapat"), ("q", "app.quit", "Çık")]

    def compose(self):
        yield Static(Text(
            "Klavye yardımı\n"
            "Tab / Shift+Tab · Sonraki / önceki odak\n"
            "← / → · Önceki / sonraki sütun\n"
            "↑ / ↓ · Blok içinde kaydır, sınırda önceki / sonraki blok\n"
            "PgUp / PgDn · Blok içinde sayfa kaydır\n"
            "w a s d · Seçili bloğun boyutunu değiştir\n"
            "r / R · Paneli / tümünü yenile\n"
            "+ · Paneli bir aşağı taşı (en alttaysa başa)\n"
            "t · Temayı değiştir\n"
            "o · Tercihler (tema, dil, çıkış)\n"
            "Enter · Paneli aç\n"
            "m · Katalog: Enter kur, x kaldır, y onayla\n"
            "? · Yardım   q / Ctrl+C · Çık"
        ))


class ErrorPopup(ModalScreen):
    """App-level error: a centered popup that closes with Enter or Esc."""

    BINDINGS = [("enter,escape", "dismiss", "Kapat"), ("q", "app.quit", "Çık")]

    def __init__(self, message):
        super().__init__()
        message = clean(message).strip()
        self.message = message if message.startswith("!") else "! " + message

    def compose(self):
        yield Static(Text(self.message + "\n\n" + messages.text("popup_close")))


def resize_block(widget, rows=0, columns=0):
    # outer_size includes the border; size does not, and styles set the outer box.
    if rows:
        widget.styles.height = max(3, widget.outer_size.height + rows)
    if columns and widget.parent is not None:
        widget.parent.styles.width = max(12, widget.parent.outer_size.width + columns)


class LayoutScreen(ModalScreen):
    """Module placement (opened from preferences): put each module in the left, middle or right column."""

    BINDINGS = [("escape,enter", "dismiss", "Geri"), ("q", "app.quit", "Çık"),
                ("up", "move(-1)", "Yukarı"), ("down", "move(1)", "Aşağı"),
                ("left", "shift(-1)", "Sola"), ("right", "shift(1)", "Sağa")]

    def __init__(self):
        super().__init__()
        self.index = 0

    def compose(self):
        yield Static(id="layout")

    def on_mount(self):
        self.redraw()

    def modules(self):
        return [(section.key, section.column) for section in self.app.sections]

    def redraw(self):
        lines = [messages.text("layout_title"), ""]
        modules = self.modules()
        self.index = min(self.index, max(0, len(modules) - 1))
        if not modules:
            lines.append(messages.text("layout_empty"))
        for position, (key, column) in enumerate(modules):
            cells = "".join(f"[{messages.text('col_' + name)}]" if name == column
                            else f" {messages.text('col_' + name)} " for name in COLUMNS)
            lines.append(f"{'❯ ' if position == self.index else '  '}{clean(key)[:16]:<16} {cells}")
        lines += ["", messages.text("layout_help")]
        self.query_one("#layout", Static).update(Text("\n".join(lines)))

    def action_move(self, delta):
        modules = self.modules()
        if modules:
            self.index = (self.index + delta) % len(modules)
            self.redraw()

    async def action_shift(self, delta):
        modules = self.modules()
        if not modules:
            return
        key, column = modules[self.index]
        target = min(max(COLUMNS.index(column) + delta, 0), len(COLUMNS) - 1)
        if COLUMNS[target] != column:
            state.save(placements={**self.app.placements(), key: COLUMNS[target]})
            await self.app.rebuild_sections()
        self.redraw()


class PreferencesScreen(ModalScreen):
    """Centered preferences window (key `o`): theme, language, module layout, assistant, quit."""

    ROWS = ("theme", "language", "layout", "four_column", "ai", "quit")
    BINDINGS = [("escape,o", "dismiss", "Kapat"), ("q", "app.quit", "Çık"),
                ("up", "move(-1)", "Yukarı"), ("down", "move(1)", "Aşağı"),
                ("left", "change(-1)", "Geri"), ("right", "change(1)", "İleri"),
                ("enter", "activate", "Seç")]

    def __init__(self):
        super().__init__()
        self.index = 0

    def compose(self):
        yield Static(id="prefs")

    def on_mount(self):
        self.redraw()

    def row_text(self, row):
        if row == "theme":
            return messages.text("prefs_theme"), f"‹ {self.app.theme} ›"
        if row == "language":
            return messages.text("prefs_language"), f"‹ {messages.LANGUAGE_NAMES[messages.language()]} ›"
        if row == "layout":
            return messages.text("prefs_layout"), ""
        if row == "four_column":
            return messages.text("prefs_four_column"), f"‹ {'Açık' if self.app.four_column else 'Kapalı'} ›"
        if row == "ai":
            value = f"‹ {messages.text('on' if self.app.ai_enabled else 'off')} ›"
            missing = "" if llm.providers()[1] else f" ({messages.text('ai_missing')})"
            return messages.text("prefs_ai"), value + missing
        if row == "quit":
            return messages.text("prefs_quit"), ""
        raise ValueError(f"Unknown preferences row: {row}")

    def redraw(self):
        lines = [messages.text("prefs_title"), ""]
        for position, row in enumerate(self.ROWS):
            label, value = self.row_text(row)
            lines.append(f"{'❯ ' if position == self.index else '  '}{label:<12}{value}".rstrip())
        lines += ["", messages.text("prefs_help")]
        self.query_one("#prefs", Static).update(Text("\n".join(lines)))

    def action_move(self, delta):
        self.index = (self.index + delta) % len(self.ROWS)
        self.redraw()

    def action_change(self, delta):
        row = self.ROWS[self.index]
        if row == "theme":
            self.app.step_theme(delta)
        elif row == "language":
            self.app.step_language(delta)
        elif row == "ai":
            self.app.ai_enabled = not self.app.ai_enabled
            state.save(ai=self.app.ai_enabled)
            self.app.update_assistant()
        elif row == "four_column":
            self.app.four_column = not self.app.four_column
            state.save(four_column=self.app.four_column)
            self.app.base_screen.set_class(self.app.four_column, "four-column")
            self.redraw()
        self.redraw()

    async def action_activate(self):
        row = self.ROWS[self.index]
        if row == "quit":
            self.dismiss()
            await self.app.action_quit()
        elif row == "layout":
            self.app.push_screen(LayoutScreen())
        elif row == "four_column":
            self.app.four_column = not self.app.four_column
            state.save(four_column=self.app.four_column)
            self.app.base_screen.set_class(self.app.four_column, "four-column")
            self.redraw()
        else:
            self.action_change(1)


def greeting(hour):
    if 6 <= hour < 12:
        return "Günaydın"
    if 12 <= hour < 18:
        return "İyi günler"
    if 18 <= hour < 22:
        return "İyi akşamlar"
    return "İyi geceler"


class Section(VerticalScroll):
    can_focus = True
    # up/down replace the scroll-only bindings inherited from VerticalScroll.
    BINDINGS = [("enter", "open_panel", "Aç"),
                ("up", "app.step(-1)", "Yukarı"), ("down", "app.step(1)", "Aşağı")]

    class Loaded(Message):
        def __init__(self, generation, data, items=None):
            super().__init__()
            self.generation = generation
            self.data = data
            self.items = items

    def __init__(self, key, entry, column="middle"):
        super().__init__()
        self.key = key
        self.entry = entry
        self.column = column
        self.set_class(column != "middle", "pinned")
        self.data = None
        self.caption = clean(key)
        self.rows = ["yükleniyor…"]
        self.generation = 0
        self.in_flight = 0
        self.panel_loading = False
        self.unresponsive = False
        self.last_success = None
        self.note = ""
        self.items = None

    def compose(self):
        yield Static(Text(self.rows[0]), markup=False)

    def subtitle(self):
        parts = [self.note] if self.note else []
        if self.max_scroll_y > 0:
            parts.append(messages.text("more_below"))
        return " · ".join(parts)

    def redraw(self):
        self.border_title = Text(("❯ " if self.app.focused is self else "") + self.caption)
        self.border_subtitle = self.subtitle()
        if self.is_mounted:
            self.app.update_hints()
            width = self.scrollable_content_region.width
            # Side columns show list rows; the middle column, and an empty or missing list, show self.rows.
            if self.column != "middle" and self.items:
                lines = list_lines(self.items, width)
            else:
                lines = self.rows
            self.query_one(Static).update(clipped(lines, width))

    def reload(self):
        self.generation += 1
        token = self.generation
        self.in_flight += 1
        self.panel_loading = True
        if self.last_success is None:
            self.rows = ["yükleniyor…"]
        self.redraw()
        self.set_timer(10, lambda: self.slow(token))
        self.fetch(token)

    def slow(self, token):
        if self.generation == token and self.panel_loading:
            self.unresponsive = True
            if self.last_success is None:
                self.rows = [messages.text("not_responding")]
            self.app.clock()
            self.redraw()

    @background
    def fetch(self, token):
        data = inspect_panel(self.entry).panel
        items = None
        if data is not None:
            # A list that cannot be found or read falls back to the block lines; the
            # panel must always report back, so nothing here may raise.
            try:
                provider = list_entry(self.key, self.entry)
                if provider is not None:
                    items = (inspect_list(provider).data or {}).get("rows")
            except Exception:
                items = None
        self.post_message(self.Loaded(token, data, items))

    def on_section_loaded(self, event):
        token, data, items = event.generation, event.data, event.items
        self.in_flight -= 1
        if self.is_mounted and token == self.generation:
            self.panel_loading = False
            self.unresponsive = data is None
            if data is not None:
                self.last_success = datetime.now().strftime("%H:%M")
                self.note = f"güncellendi {self.last_success}"
            elif self.last_success:
                self.note = f"eski veri · {self.last_success}"
                data = self.data
            else:
                self.note = ""
                data = {"title": self.key, "lines": [messages.text("unreachable")]}
            self.set_class(self.unresponsive and bool(self.last_success), "stale")
            self.data = data
            if event.data is not None:
                self.items = items
            self.caption = clean(data["title"])
            # Also shown in side columns when the list is empty: the lines may say how to start.
            self.rows = data["lines"] or [messages.text("empty")]
        self.app.clock()
        self.redraw()

    async def action_open_panel(self):
        argv = (self.data or {}).get("open")
        if not argv:
            return
        notice = None
        try:
            with self.app.suspend():
                # Leave the context normally so the terminal is always restored.
                try:
                    if getattr(self.entry, "managed", False):
                        where = {"cwd": self.entry.cwd} if self.entry.cwd else {}
                        await self.app.open_runner(self.entry.opening, env=self.entry.env, **where)
                    else:
                        await self.app.open_runner(argv)
                except CommandLookupError as exc:
                    notice = str(exc)
                except FileNotFoundError:
                    notice = messages.text("open_missing", name=clean(argv[0]))
                except (OSError, ValueError, RuntimeError):
                    notice = messages.text("open_failed")
        except SuspendNotSupported:
            notice = messages.text("open_unsupported")
        if notice:
            self.app.show_error(notice)
        if self.is_mounted and not self.app.shutdown_started:
            self.reload()

    def scroll_step(self, delta):
        """Scroll one line up or down. Return False when already at that edge."""
        # The target, not the animated position, keeps held-down keys accurate.
        if delta < 0 and self.scroll_target_y > 0:
            self.scroll_up()
        elif delta > 0 and self.scroll_target_y < self.max_scroll_y:
            self.scroll_down()
        else:
            return False
        return True

    def resize_by(self, rows=0, columns=0):
        resize_block(self, rows, columns)

    on_resize = redraw
    on_focus = redraw
    on_blur = redraw


class SideBlock(Static):
    """A focusable block in the left or right column. Resized with w/a/s/d."""

    can_focus = True

    def __init__(self, caption, body, id=None):
        super().__init__(Text(body), markup=False, id=id)
        self.caption = caption

    def on_mount(self):
        self.mark_focus()

    def mark_focus(self):
        # The same marker as Section, so focus is visible without relying on color.
        self.border_title = Text(("❯ " if self.app.focused is self else "") + self.caption)

    on_focus = mark_focus
    on_blur = mark_focus

    def resize_by(self, rows=0, columns=0):
        resize_block(self, rows, columns)


class NowPlayingBlock(SideBlock):
    """Right-column block that shows the currently playing track with progress."""

    def __init__(self):
        super().__init__("Şimdi çalıyor", "şu an bir şey çalmıyor")
        self._refresh_task = None

    async def on_mount(self):
        SideBlock.on_mount(self)
        if not is_android():  # There the first answer can take many seconds.
            await self._refresh()
        self._refresh_task = asyncio.create_task(self._refresh_loop())

    async def on_unmount(self):
        if self._refresh_task is not None:
            self._refresh_task.cancel()
            # wait() never hangs the quit, even if a library swallows the cancellation.
            await asyncio.wait([self._refresh_task], timeout=1)
            self._refresh_task = None
        close_mpris()

    async def _refresh_loop(self):
        # On Android every refresh starts a program, so do it less often.
        android = is_android()
        await asyncio.sleep(0 if android else 1)
        while True:
            await self._refresh()
            await asyncio.sleep(5 if android else 1)

    async def _refresh(self):
        try:
            result = await get_now_playing_async()
            bar_width = max(5, min(20, self.content_size.width - 5))
            lines = result.format_lines(bar_width) if result else ["şu an bir şey çalmıyor"]
            text = "\n".join(lines)
            self.update(Text(text))
        except Unavailable as exc:
            self.update(Text(messages.text(str(exc))))
        except Exception:
            self.update(Text("[!!!!!!!!!!!!!!!!!!!!]"))


class PanelBody(VerticalScroll):
    def on_resize(self, event):
        self.app.size_sections(self, event.size.height)
        self.app.update_hints()


class Dashboard(App):
    CSS = """
    Screen { layout: vertical; }
    #topbar { height: 3; border-bottom: solid $accent; align-horizontal: center; }
    #greeting { width: 100%; text-align: center; }
    #main { height: 1fr; }
    #far-left { width: 1fr; height: 100%; display: none; }
    Screen.four-column #far-left { display: block; }
    #left, #right { width: 1fr; height: 100%; }
    #middle { width: 2fr; height: 100%; }
    #sections { layout: grid; grid-size: 1; grid-rows: auto; height: auto; }
    #empty { height: auto; padding: 1 2; color: $text-muted; }
    SideBlock { border: round $secondary; height: 1fr; padding: 0 1; }
    /* As tall as its text plus one empty line above and below. */
    NowPlayingBlock { height: auto; max-height: 9; padding: 1 1; text-wrap: nowrap; text-overflow: ellipsis; }
    SideBlock:focus { border: round $accent; }
    Section { border: round $secondary; height: auto; min-height: 3; max-height: 12; padding: 0 1; }
    Section.pinned { height: 1fr; max-height: 100%; }
    Section.stale { border-subtitle-color: $warning; }
    Section:focus { border: round $accent; }
    KeyHelp, ErrorPopup, PreferencesScreen, LayoutScreen { align: center middle; background: $background 85%; }
    PreferencesScreen Static, LayoutScreen Static { width: 56; height: auto; border: round $accent; padding: 0 2; }
    KeyHelp Static { width: auto; max-width: 100%; height: auto; border: round $accent; }
    ErrorPopup Static { width: auto; min-width: 30; max-width: 80%; height: auto; border: round $accent; padding: 0 2; }
    #hints { height: 1; width: 100%; border-top: none; background: $boost; }
    #too-small { display: none; width: 100%; height: 100%; content-align: center middle; text-style: bold; }
    Screen.too-small #topbar, Screen.too-small #main, Screen.too-small #hints { display: none; }
    Screen.too-small #too-small { display: block; }
    """
    BINDINGS = [
        ("question_mark", "help", "Yardım"),
        ("m", "modules", "Modüller"),
        ("plus", "move_down", "Aşağı taşı"),
        ("t", "cycle_theme", "Tema"),
        ("o", "preferences", "Tercihler"),
        ("r", "refresh", "Yenile"),
        ("R", "refresh_all", "Tümünü yenile"),
        ("w", "resize(1, 0)", "Yükselt"),
        ("s", "resize(-1, 0)", "Alçalt"),
        ("d", "resize(0, 1)", "Genişlet"),
        ("a", "resize(0, -1)", "Daralt"),
        Binding("left", "region(-1)", "Önceki sütun", priority=True),
        Binding("right", "region(1)", "Sonraki sütun", priority=True),
        ("up", "step(-1)", "Yukarı"),
        ("down", "step(1)", "Aşağı"),
        ("q", "quit", "Çık"),
        Binding("ctrl+c", "quit", "Çık", priority=True),
    ]

    def __init__(self, *, runner=None, open_runner=None):
        super().__init__()
        self.commands = Processes()
        self.open_child = None
        self.open_runner = open_runner or self.run_open
        self.packages = PackageProcess()
        self.runner = runner or self.packages.run
        self.shutdown_started = False
        self.quit_prompt = False
        self.last_blocks = {}  # column id -> the block that last had focus there
        self.entries = discover(self.commands)
        order = read_order()
        saved = state.preferences()
        defaults = settings()
        self.refresh_seconds = refresh_interval(defaults.get("refresh_seconds"))
        # Restrict the dashboard to its six supported presets. Textual registers
        # built-in themes during App initialization, so remove those before adding ours.
        for theme_id in tuple(self.available_themes):
            self.unregister_theme(theme_id)
        for preset in themes.THEMES:
            self.register_theme(themes.to_textual_theme(preset, self.console.color_system))

        if "theme" in saved:
            selected_theme = saved.get("theme")
        else:
            selected_theme = defaults.get("theme")
        if themes.find_theme(selected_theme) is None:
            selected_theme = themes.DEFAULT_THEME
        self.theme = selected_theme
        self.four_column = bool(saved.get("four_column", False))
        self.ai_enabled = saved.get("ai") is True
        self.sections = self.make_sections(order, saved)

    def placements(self, saved=None):
        value = (state.preferences() if saved is None else saved).get("placements")
        if not isinstance(value, dict):
            return {}
        return {k: v for k, v in value.items() if isinstance(k, str) and v in COLUMNS}

    def make_sections(self, order=None, saved=None):
        order = read_order() if order is None else order
        saved = state.preferences() if saved is None else saved
        placed = self.placements(saved)
        return [Section(k, self.entries[k], placed.get(k, "middle")) for k in self.visible(order, saved)]

    def column_sections(self, column):
        return [s for s in self.sections if s.column == column]

    async def shutdown(self):
        if self.shutdown_started:
            return
        self.shutdown_started = True
        self.commands.close()
        if self.open_child and self.open_child.returncode is None:
            try:
                self.open_child.kill()
            except ProcessLookupError:
                pass
        await self.packages.shutdown()
        self.exit()

    async def action_quit(self):
        if self.packages.child is not None:
            if not self.quit_prompt:
                from .catalog_screen import Confirmation
                self.quit_prompt = True
                self.push_screen(Confirmation([], prompt="Kurulum sürüyor, çıkılsın mı? (y/n)"),
                                 self.quit_decided)
            return
        await self.shutdown()

    async def quit_decided(self, confirmed):
        self.quit_prompt = False
        if confirmed:
            await self.shutdown()

    def visible(self, order, saved):
        visible = sorted(self.entries) if order is None else order
        saved_order = saved.get("order")
        if isinstance(saved_order, list):
            visible = list(dict.fromkeys([k for k in saved_order if k in visible] + visible))
        return [k for k in visible if k in self.entries]

    def too_small(self):
        return self.size.height < MIN_HEIGHT or self.size.width < MIN_WIDTH

    def check_action(self, action, parameters):
        # Below the minimum size every function stops; only quitting stays available.
        if action == "quit" or not hasattr(self, "base_screen"):
            return True
        # Arrow keys belong to the open window, not to dashboard regions.
        if action in ("region", "step") and self.screen is not self.base_screen:
            return False
        return not self.too_small()

    def compose(self) -> ComposeResult:
        with Vertical(id="topbar"):
            yield Static(id="greeting")
        with Horizontal(id="main"):
            with Vertical(id="far-left"):
                yield SideBlock("Ek sütun", "Boş.", id="far-left-block")
            with Vertical(id="left"):
                yield from self.column_sections("left")
                yield SideBlock("Sabitlenmiş modül", "Henüz modül tutturulmadı. Katalog için m.", id="left-empty")
            with PanelBody(id="middle", can_focus=False):
                yield Static(id="empty")
                with Container(id="sections"):
                    yield from self.column_sections("middle")
            with Vertical(id="right"):
                yield from self.column_sections("right")
                yield NowPlayingBlock()
                yield SideBlock("Yapay zeka", "", id="assistant")
        yield Static(messages.text("too_small"), id="too-small")
        yield Static(Text(HINTS, no_wrap=True), id="hints")

    def on_resize(self, event):
        self.apply_size(event.size)

    def apply_size(self, size):
        if not hasattr(self, "base_screen"):
            return
        self.base_screen.set_class(size.height < MIN_HEIGHT or size.width < MIN_WIDTH, "too-small")
        self.update_hints()

    def on_mount(self):
        self.base_screen = self.screen
        if self.four_column:
            self.base_screen.set_class(True, "four-column")
        if not self.entries:
            self.call_after_refresh(self.action_modules)
        self.clock()
        self.set_interval(60, self.clock)
        if self.refresh_seconds:
            self.set_interval(self.refresh_seconds, self.auto_refresh)
        self.update_empty()
        self.update_placeholders()
        self.update_assistant()
        self.apply_size(self.size)
        for section in self.sections:
            section.reload()

    def update_placeholders(self):
        has_left = bool(self.column_sections("left"))
        self.base_screen.query_one("#left-empty").display = not has_left

    def update_assistant(self):
        """Show the assistant block only when it is switched on and a model is connected."""
        block = self.base_screen.query_one("#assistant")
        selected = llm.providers()[1] if self.ai_enabled else None
        block.display = selected is not None
        if selected is not None:
            block.update(Text(messages.text("ai_connected", name=clean(selected))))

    def update_empty(self):
        hint = self.base_screen.query_one("#empty", Static)
        hint.display = not self.sections
        if self.sections:
            return
        if not self.entries:
            text = "Henüz kurulu panel yok.\nKataloğu açmak için m tuşuna bas."
        else:
            text = ("Gösterilecek panel seçilmedi.\nconfig.toml içindeki panels listesini kontrol et. "
                    "Kurulu paneller için: command-center list")
        hint.update(Text(text))

    def size_sections(self, body, height=None):
        height = height or body.size.height
        middle = self.column_sections("middle")
        limit = max(3, min(int(height * .6), height // max(1, len(middle))))
        for section in middle:
            section.styles.max_height = limit

    def column_blocks(self):
        """Visible columns that have focusable blocks: (column id, blocks from top to bottom)."""
        result = []
        for name in ("far-left", *COLUMNS):
            column = self.base_screen.query_one(f"#{name}")
            blocks = [w for w in column.query("Section, SideBlock") if w.display] if column.display else []
            if blocks:
                result.append((name, blocks))
        return result

    def on_descendant_focus(self, event):
        for name, blocks in self.column_blocks():
            if event.widget in blocks:
                self.last_blocks[name] = event.widget

    def focus_column(self, name, blocks):
        last = self.last_blocks.get(name)
        (last if last in blocks else blocks[0]).focus()

    def focused_column(self, columns):
        return next((i for i, (_, blocks) in enumerate(columns) if self.focused in blocks), None)

    def focus_default(self, columns):
        """Nothing has focus: start in the middle column, or the first one that has blocks."""
        if columns:
            self.focus_column(*next((c for c in columns if c[0] == "middle"), columns[0]))

    def action_region(self, delta):
        columns = self.column_blocks()
        index = self.focused_column(columns)
        if index is None:
            self.focus_default(columns)
        elif 0 <= index + delta < len(columns):
            self.focus_column(*columns[index + delta])

    def action_step(self, delta):
        """Scroll inside the focused block; at its edge, move to the neighboring block."""
        columns = self.column_blocks()
        index = self.focused_column(columns)
        if index is None:
            self.focus_default(columns)
            return
        if isinstance(self.focused, Section) and self.focused.scroll_step(delta):
            return
        blocks = columns[index][1]
        target = blocks.index(self.focused) + delta
        if 0 <= target < len(blocks):
            blocks[target].focus()

    def action_resize(self, rows, columns):
        focused = self.focused
        if isinstance(focused, SideBlock) or (isinstance(focused, Section) and focused.column != "middle"):
            focused.resize_by(rows, columns)
            self.update_hints()

    def show_error(self, message):
        """App-level errors are shown as a centered popup (Enter/Esc closes it)."""
        if not self.shutdown_started:
            self.push_screen(ErrorPopup(message))

    def action_help(self):
        if self.screen is self.base_screen:
            self.push_screen(KeyHelp())

    def action_cycle_theme(self):
        self.step_theme(1)

    def step_theme(self, delta):
        index = themes.THEME_IDS.index(self.theme)
        self.theme = themes.THEME_IDS[(index + delta) % len(themes.THEME_IDS)]
        state.save(theme=self.theme, four_column=self.four_column)

    def step_language(self, delta):
        codes = list(messages.TEXT)
        code = codes[(codes.index(messages.language()) + delta) % len(codes)]
        state.save(language=code, four_column=self.four_column)
        self.base_screen.query_one("#too-small", Static).update(messages.text("too_small"))

    def action_preferences(self):
        if self.screen is self.base_screen:
            self.push_screen(PreferencesScreen())

    def action_move_down(self):
        """Swap the focused module with the one below it; from the bottom it goes to the top."""
        section = self.focused
        if section not in self.sections:
            return
        group = self.column_sections(section.column)
        if len(group) < 2:
            return
        places = [self.sections.index(s) for s in group]
        index = group.index(section)
        if index + 1 < len(group):
            section.parent.move_child(section, after=group[index + 1])
            group[index], group[index + 1] = group[index + 1], section
        else:
            section.parent.move_child(section, before=group[0])
            group.insert(0, group.pop())
        for place, moved in zip(places, group):  # The other columns keep their order.
            self.sections[place] = moved
        state.save(order=[s.key for s in self.sections])
        self.call_after_refresh(section.scroll_visible)

    def action_modules(self):
        from .catalog_screen import CatalogScreen
        if self.screen is self.base_screen:
            self.push_screen(CatalogScreen(self.entries, runner=self.runner))

    async def sync_sections(self):
        self.entries = discover(self.commands)
        await self.rebuild_sections()
        self.update_assistant()

    async def rebuild_sections(self):
        """Recreate every panel block in its saved column (after installs or placement changes)."""
        focused = self.base_screen.focused
        focused_key = focused.key if isinstance(focused, Section) else None
        last_keys = {name: w.key for name, w in self.last_blocks.items() if isinstance(w, Section)}
        await self.base_screen.query(Section).remove()
        self.sections = self.make_sections()
        for name in ("left", "right"):
            pinned = self.column_sections(name)
            if pinned:
                await self.base_screen.query_one(f"#{name}").mount(*pinned, before=0)
        middle = self.column_sections("middle")
        if middle:
            await self.base_screen.query_one("#sections").mount(*middle)
        self.size_sections(self.base_screen.query_one(PanelBody))
        self.update_empty()
        self.update_placeholders()
        # The blocks are new widgets, so carry focus and the remembered blocks over by module.
        by_key = {s.key: s for s in self.sections}
        for name, key in last_keys.items():
            if key in by_key:
                self.last_blocks[name] = by_key[key]
            else:
                self.last_blocks.pop(name, None)
        if focused_key in by_key:
            self.base_screen.set_focus(by_key[focused_key])
        for section in self.sections:
            section.reload()
        self.clock()

    async def run_open(self, argv, *, env=None, cwd=None):
        proc = await asyncio.create_subprocess_exec(*resolve_command(argv, env), env=env, cwd=cwd)
        self.open_child = proc
        try:
            await proc.wait()
        finally:
            self.open_child = None

    def update_hints(self):
        if not hasattr(self, "base_screen"):
            return
        section = self.focused
        argv = (section.data or {}).get("open") if isinstance(section, Section) else None
        hint = "Enter → " + clean(shlex.join(argv)) + " · " if argv else ""
        full = hint + HINTS
        short = hint + "? yardım · q çık"
        self.base_screen.query_one("#hints", Static).update(
            Text(full if cell_len(full) <= self.size.width else short, no_wrap=True))

    def action_refresh(self):
        if isinstance(self.focused, Section):
            self.focused.reload()

    def auto_refresh(self):
        if self.screen is self.base_screen and not self.shutdown_started and self.open_child is None:
            for section in self.sections:
                if not section.in_flight:
                    section.reload()

    def action_refresh_all(self):
        for section in self.sections:
            section.reload()

    def clock(self):
        now = datetime.now()
        count = sum(s.unresponsive for s in self.sections)
        warning = f" · {count} panel yanıt vermiyor" if count else ""
        self.base_screen.query_one("#greeting", Static).update(Text(
            f"{greeting(now.hour)} · {now:%d.%m.%Y %H:%M} · {len(self.entries)} panel yüklü{warning}"))


def run_dashboard():
    original_threads = set(threading.enumerate())
    app = Dashboard()
    previous = {}

    def stop(signum, frame):
        app.call_later(app.shutdown)

    try:
        if current_thread() is main_thread():
            for name in ("SIGINT", "SIGTERM", "SIGHUP"):
                if hasattr(signal, name):
                    sig = getattr(signal, name)
                    previous[sig] = signal.signal(sig, stop)
        app.run()
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    if not app.return_code:  # After a crash the error stays readable.
        with suppress(OSError):  # The terminal itself may be gone (SIGHUP).
            Console().clear()  # Does nothing when the output is not a terminal.
    # Third-party code can explicitly create a non-daemon thread. The terminal
    # and signal handlers are restored before bypassing its interpreter join.
    if any(not thread.daemon and thread not in original_threads
           for thread in threading.enumerate()):
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(0)
