import asyncio
import os
import shlex
import signal
import sys
import threading
from threading import current_thread, main_thread
from datetime import datetime

from rich.cells import cell_len
from rich.text import Text
from .background import background
from textual.app import App, ComposeResult, SuspendNotSupported
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Static, Checkbox

from . import state
from .command_panels import CommandLookupError, Processes, resolve_command
from .config import read_order, refresh_interval, settings
from .package_process import PackageProcess
from .plugins import discover, inspect_panel, inspect_list, list_providers
from .rendering import clipped, render_list
from .text import clean
from . import themes
from .now_playing import get_now_playing_lines


HINTS = "Tab odak · ←→ bölge · ↑↓ kaydır · wasd boyut · r yenile · [ ] taşı · t tema · m modüller · q çık"
MIN_HEIGHT = 24
MIN_WIDTH = 60
TOO_SMALL = "!! Pencere Boyutu Çok Küçük !!"


class KeyHelp(ModalScreen):
    BINDINGS = [("escape,question_mark", "dismiss", "Kapat"), ("q", "app.quit", "Çık")]

    def compose(self):
        yield Static(Text(
            "Klavye yardımı\n"
            "Tab / Shift+Tab · Sonraki / önceki odak\n"
            "← / → · Önceki / sonraki bölge\n"
            "↑ ↓ / PgUp PgDn · Bölge içinde kaydır\n"
            "w a s d · Seçili bloğun boyutunu değiştir\n"
            "r / R · Paneli / tümünü yenile\n"
            "[ / ] · Paneli yukarı / aşağı taşı\n"
            "t · Temayı değiştir\n"
            "Enter · Paneli aç\n"
            "m · Katalog: Enter kur, x kaldır, y onayla\n"
            "? · Yardım   q / Ctrl+C · Çık"
        ))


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
    BINDINGS = [("enter", "open_panel", "Aç")]

    class Loaded(Message):
        def __init__(self, generation, data, list_data=None):
            super().__init__()
            self.generation = generation
            self.data = data
            self.list_data = list_data

    def __init__(self, key, entry):
        super().__init__()
        self.key = key
        self.entry = entry
        self.data = None
        self.list_data = None
        self.caption = clean(key)
        self.rows = ["yükleniyor…"]
        self.generation = 0
        self.in_flight = 0
        self.panel_loading = False
        self.unresponsive = False
        self.last_success = None

    def compose(self):
        yield Static(Text(self.rows[0]), markup=False)

    def redraw(self):
        self.border_title = Text(("❯ " if self.app.focused is self else "") + self.caption)
        if self.is_mounted:
            self.app.update_hints()
            if self.list_data is not None:
                content = render_list(self.list_data["rows"], self.scrollable_content_region.width)
            else:
                content = clipped(self.rows, self.scrollable_content_region.width)
            self.query_one(Static).update(content)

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
                self.rows = ["yanıt vermiyor…"]
            self.app.clock()
            self.redraw()

    @background
    def fetch(self, token):
        panel_result = inspect_panel(self.entry)
        list_result = None
        try:
            if self.key in list_providers():
                list_result = inspect_list(self.entry)
        except Exception:
            pass
        self.post_message(self.Loaded(token, panel_result.panel, list_result.data if list_result else None))

    def on_section_loaded(self, event):
        token, data, list_data = event.generation, event.data, event.list_data
        self.in_flight -= 1
        if self.is_mounted and token == self.generation:
            self.panel_loading = False
            self.unresponsive = data is None
            if data is not None:
                self.last_success = datetime.now().strftime("%H:%M")
                self.border_subtitle = f"güncellendi {self.last_success}"
            elif self.last_success:
                self.border_subtitle = f"eski veri · {self.last_success}"
                data = self.data
            else:
                data = {"title": self.key, "lines": ["Bu modüle ulaşılamadı"]}
            self.set_class(self.unresponsive and bool(self.last_success), "stale")
            self.data = data
            self.list_data = list_data
            self.caption = clean(data["title"])
            if list_data is not None:
                self.rows = []
            else:
                self.rows = data["lines"]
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
                        await self.app.open_runner(self.entry.opening, env=self.entry.env)
                    else:
                        await self.app.open_runner(argv)
                except CommandLookupError as exc:
                    notice = str(exc)
                except FileNotFoundError:
                    notice = "Komut bulunamadı: " + clean(argv[0])
                except (OSError, ValueError, RuntimeError):
                    notice = "Komut açılamadı."
        except SuspendNotSupported:
            notice = "Bu terminalde komut açılamıyor."
        if notice:
            self.app.notify(notice, markup=False)
        if self.is_mounted and not self.app.shutdown_started:
            self.reload()

    on_resize = redraw
    on_focus = redraw
    on_blur = redraw


class SideBlock(Static):
    """A focusable block in the left or right column. Resized with w/a/s/d."""

    can_focus = True

    def __init__(self, caption, body):
        super().__init__(Text(body), markup=False)
        self.caption = caption

    def on_mount(self):
        self.border_title = self.caption

    def resize_by(self, rows=0, columns=0):
        # outer_size includes the border; size does not, and styles set the outer box.
        if rows:
            self.styles.height = max(3, self.outer_size.height + rows)
        if columns and self.parent is not None:
            self.parent.styles.width = max(12, self.parent.outer_size.width + columns)


class NowPlayingBlock(SideBlock):
    """Right-column block that shows the currently playing MPRIS track."""

    def __init__(self):
        super().__init__("Şimdi çalıyor", "Henüz bağlı değil.")
        self._refresh_task = None

    async def on_mount(self):
        SideBlock.on_mount(self)
        self._refresh_task = asyncio.create_task(self._refresh_loop())

    async def _refresh_loop(self):
        while True:
            try:
                lines = get_now_playing_lines()
                text = "\n".join(lines)
                self.update(Text(text))
            except Exception:
                self.update(Text("şu an bir şey çalmıyor"))
            await asyncio.sleep(5)

    def resize_by(self, rows=0, columns=0):
        # outer_size includes the border; size does not, and styles set the outer box.
        if rows:
            self.styles.height = max(3, self.outer_size.height + rows)
        if columns and self.parent is not None:
            self.parent.styles.width = max(12, self.parent.outer_size.width + columns)


class PanelBody(VerticalScroll):
    def on_resize(self, event):
        self.app.size_sections(self, event.size.height)
        self.app.update_hints()


class PreferencesScreen(ModalScreen):
    """Tercihler ekranı: tema, dil, yerleşim, çıkış."""

    def __init__(self, app):
        super().__init__()
        self._app = app

    def compose(self):
        from textual.widgets import Checkbox, Button, Static
        from textual.containers import Vertical
        saved = state.preferences()
        four_column = bool(saved.get("four_column", False))
        with Vertical(id="prefs-vertical"):
            yield Static("Tercihler", id="prefs-title", classes="title")
            yield Checkbox("4. Sütun", value=four_column, id="cb-four-column", classes="prefs-checkbox")
            yield Button("Kaydet ve Kapat", id="btn-save", variant="primary")
            yield Button("İptal", id="btn-cancel")

    def on_button_pressed(self, event):
        from textual.widgets import Button
        if event.button.id == "btn-save":
            cb = self.query_one("#cb-four-column", Checkbox)
            state.queue_save(four_column=cb.value)
            self.dismiss(True)
        elif event.button.id == "btn-cancel":
            self.dismiss(False)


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
    SideBlock { border: round $surface-light; height: 1fr; padding: 0 1; }
    SideBlock:focus { border: round $accent; }
    Section { border: round $surface-light; height: auto; min-height: 3; max-height: 12; padding: 0 1; }
    Section.stale { border-subtitle-color: $warning; }
    Section:focus { border: round $accent; }
    KeyHelp { align: center middle; background: $background 85%; }
    KeyHelp Static { width: auto; max-width: 100%; height: auto; border: round $accent; }
    #hints { height: 1; width: 100%; border-top: none; background: $boost; }
    #too-small { display: none; width: 100%; height: 100%; content-align: center middle; text-style: bold; }
    Screen.too-small #topbar, Screen.too-small #main, Screen.too-small #hints { display: none; }
    Screen.too-small #too-small { display: block; }
    #btn-save { width: 1fr; height: 3; margin: 1 0; background: $accent; color: $background; }
    #btn-cancel { width: 1fr; height: 3; margin: 1 0; background: $surface-light; color: $text; }
    #btn-save:focus, #btn-cancel:focus { border: round $warning; }
    #prefs-vertical { width: 60; height: auto; border: round $accent; padding: 1 2; }
    #prefs-title { text-align: center; text-style: bold; color: $accent; margin-bottom: 1; }
    .prefs-checkbox { margin: 1 0; color: $text; }
    """
    BINDINGS = [
        ("question_mark", "help", "Yardım"),
        ("m", "modules", "Modüller"),
        ("o", "preferences", "Tercihler"),
        ("left_square_bracket", "move(-1)", "Yukarı"),
        ("right_square_bracket", "move(1)", "Aşağı"),
        ("t", "cycle_theme", "Tema"),
        ("r", "refresh", "Yenile"),
        ("R", "refresh_all", "Tümünü yenile"),
        ("w", "resize(1, 0)", "Yükselt"),
        ("s", "resize(-1, 0)", "Alçalt"),
        ("d", "resize(0, 1)", "Genişlet"),
        ("a", "resize(0, -1)", "Daralt"),
        Binding("left", "region(-1)", "Önceki bölge", priority=True),
        Binding("right", "region(1)", "Sonraki bölge", priority=True),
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
        self.sections = [Section(k, self.entries[k]) for k in self.visible(order, saved)]

    async def shutdown(self):
        if self.shutdown_started:
            return
        self.shutdown_started = True
        state.flush()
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
        return not self.too_small()

    def compose(self) -> ComposeResult:
        with Vertical(id="topbar"):
            yield Static(id="greeting")
        with Horizontal(id="main"):
            if self.four_column:
                with Vertical(id="far-left"):
                    yield SideBlock("Ek sütun", "Boş.")
            with Vertical(id="left"):
                yield SideBlock("Sabitlenmiş modül", "Henüz modül tutturulmadı.\nKatalog için m.")
            with PanelBody(id="middle", can_focus=False):
                yield Static(id="empty")
                with Container(id="sections"):
                    yield from self.sections
            with Vertical(id="right"):
                yield NowPlayingBlock()
                yield SideBlock("Yapay zeka", "henüz yapay zeka desteği eklenmedi")
        yield Static(TOO_SMALL, id="too-small")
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
        self.apply_size(self.size)
        for section in self.sections:
            section.reload()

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
        rows = max(1, len(self.sections))
        limit = max(3, min(int(height * .6), height // rows))
        for section in self.sections:
            section.styles.max_height = limit

    def action_region(self, delta):
        columns = [self.base_screen.query_one(f"#{name}") for name in ("left", "middle", "right")]
        index = 1
        if self.focused is not None:
            for position, column in enumerate(columns):
                if column in self.focused.ancestors_with_self:
                    index = position
                    break
        target = index + delta
        if not 0 <= target < len(columns):
            return
        column = columns[target]
        if column.id == "middle":
            destination = self.sections[0] if self.sections else None
        else:
            destination = next(iter(column.query(SideBlock)), None)
        if destination is not None:
            destination.focus()

    def action_resize(self, rows, columns):
        if isinstance(self.focused, SideBlock):
            self.focused.resize_by(rows, columns)
            self.update_hints()

    def action_help(self):
        if self.screen is self.base_screen:
            self.push_screen(KeyHelp())

    def action_cycle_theme(self):
        index = themes.THEME_IDS.index(self.theme)
        self.theme = themes.THEME_IDS[(index + 1) % len(themes.THEME_IDS)]
        state.queue_save(theme=self.theme)

    def action_preferences(self):
        if self.screen is self.base_screen:
            self.push_screen(PreferencesScreen(self), self._preferences_result)

    def _preferences_result(self, saved):
        if saved:
            self.four_column = bool(state.preferences().get("four_column", False))
            if self.four_column:
                self.base_screen.set_class(True, "four-column")
            else:
                self.base_screen.set_class(False, "four-column")

    def action_move(self, delta):
        section = self.focused
        if section not in self.sections:
            return
        index = self.sections.index(section)
        target = index + delta
        if 0 <= target < len(self.sections):
            neighbor = self.sections[target]
            section.parent.move_child(section, before=neighbor if delta < 0 else None,
                                      after=neighbor if delta > 0 else None)
            self.sections[index], self.sections[target] = neighbor, section
            state.queue_save(order=[s.key for s in self.sections])

    def action_modules(self):
        from .catalog_screen import CatalogScreen
        if self.screen is self.base_screen:
            self.push_screen(CatalogScreen(self.entries, runner=self.runner))

    async def sync_sections(self):
        self.entries = discover(self.commands)
        grid = self.base_screen.query_one("#sections")
        await grid.remove_children()
        self.sections = [Section(k, self.entries[k]) for k in self.visible(read_order(), state.preferences())]
        await grid.mount(*self.sections)
        self.size_sections(self.base_screen.query_one(PanelBody))
        self.update_empty()
        for section in self.sections:
            section.reload()
        self.clock()

    async def run_open(self, argv, *, env=None):
        proc = await asyncio.create_subprocess_exec(*resolve_command(argv, env), env=env)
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
    # Third-party code can explicitly create a non-daemon thread. The terminal
    # and signal handlers are restored before bypassing its interpreter join.
    if any(not thread.daemon and thread not in original_threads
           for thread in threading.enumerate()):
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(0)
