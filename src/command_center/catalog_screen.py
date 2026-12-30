import asyncio

from rich.text import Text
from textual.screen import ModalScreen
from textual.widgets import OptionList, RichLog, Static
from textual.widgets.option_list import Option

from . import catalog_store, installer, selfupdate, state, updates
from .text import clean

APP = "@app"  # The Command Center row. Never a module ID: those cannot contain "@".


class Confirmation(ModalScreen):
    def __init__(self, rows, prompt="Onaylamak için y · diğer tuşlar iptal"):
        super().__init__()
        self.rows = rows
        self.prompt = prompt

    def compose(self):
        yield Static(Text("\n".join([*self.rows, self.prompt])))

    def on_key(self, event):
        event.stop()
        event.prevent_default()
        self.dismiss(event.key == "y")


class CatalogScreen(ModalScreen):
    BINDINGS = [("q", "app.quit", "Çık"), ("ctrl+c", "app.quit", "Çık"),
                ("escape", "close", "Kapat"), ("x", "remove", "Kaldır"), ("u", "update", "Güncelle"), ("b", "rollback", "Geri al")]
    CSS = """
    CatalogScreen { padding: 1; background: $surface; }
    CatalogScreen RichLog { height: 1fr; border: round $secondary; }
    CatalogScreen OptionList { height: 2fr; border: round $secondary; }
    CatalogScreen OptionList:focus { border: round $accent; }
    CatalogScreen OptionList > .option-list--separator { color: $secondary; }
    Confirmation { align: center middle; background: $background 85%; }
    Confirmation Static { width: 90%; height: auto; border: round $accent; }
    """

    def __init__(self, entries, runner=None):
        super().__init__()
        self.entries = entries
        self.runner = runner
        self.busy = False
        self.shown = set()

    def compose(self):
        yield Static(id="catalog-heading")
        yield OptionList()
        yield Static(id="source")
        yield RichLog(max_lines=1000, markup=False, highlight=False, wrap=True)
        yield Static("Enter kur · u güncelle · b geri al · x kaldır · Esc kapat")

    async def on_mount(self):
        self.catalog = catalog_store.load_catalog()
        self.seen = state.read_seen(self.catalog.modules)
        self.update_rows = {row.id: row for row in updates.check_updates(self.entries, self.catalog)}
        self.result = catalog_store.RefreshResult(catalog_store.Status.DISABLED)
        self.populate()
        await self.refresh_catalog()

    def populate(self):
        self.shown.update(self.catalog.modules)
        self.query_one("#catalog-heading", Static).update(
            "Modüller" if self.entries else "Henüz modül yok. Başlamak için bir modül seç.")
        options = self.query_one(OptionList)
        selected = self.selection()
        options.clear_options()
        badge, detail = selfupdate.describe(self.catalog.app)
        options.add_option(Option(Text(f"command-center · Command Center {badge}".rstrip() + f"\n{detail}"), id=APP))
        for item in sorted(self.catalog.modules.values(), key=lambda m: (not m.featured, m.id)):
            badge = "kurulu" if item.id in self.entries else "yeni" if item.id not in self.seen else ""
            if self.update_rows.get(item.id) and self.update_rows[item.id].status == "available":
                badge += " · güncelleme var"
            star = "★ " if item.featured else ""
            options.add_option(None)  # A line between modules, so the list reads like a table.
            options.add_option(Option(Text(f"{star}{item.id} · {item.title} {badge}\n{item.summary}"),
                                      id=item.id))
        if selected == APP or selected in self.catalog.modules:
            options.highlighted = options.get_option_index(selected)
        elif options.option_count:
            options.highlighted = min(1, options.option_count - 1)  # The first module.
        # The first footer line names the source; every further line is a problem note.
        lines = list(catalog_store.footer(self.catalog, self.result.status, self.result.http_code))
        lines[1:] = ["! " + line for line in lines[1:]]
        self.query_one("#source", Static).update(Text("\n".join(lines)))

    async def refresh_catalog(self):
        try:
            result = catalog_store.refresh_result()
            catalog = catalog_store.load_catalog()
        except Exception:
            result = catalog_store.RefreshResult(catalog_store.Status.OFFLINE)
            catalog = self.catalog
        self.refreshed(result, catalog)

    def refreshed(self, result, catalog):
        self.result, self.catalog = result, catalog
        self.update_rows = {row.id: row for row in updates.check_updates(self.entries, self.catalog)}
        self.populate()

    def selection(self):
        options = self.query_one(OptionList)
        if options.highlighted is not None and options.highlighted < options.option_count:
            return options.get_option_at_index(options.highlighted).id
        return None

    def action_close(self):
        if not self.busy:
            self.dismiss()

    def on_unmount(self):
        state.mark_seen(self.shown)

    def on_option_list_option_selected(self, event):
        key = event.option.id
        if key == APP:
            asyncio.create_task(self.start("self-update", key))
        elif key not in self.entries:
            asyncio.create_task(self.start("add", key))

    def action_remove(self):
        key = self.selection()
        if key in self.entries:
            asyncio.create_task(self.start("remove", key))

    def action_update(self):
        key = self.selection()
        if key == APP:
            asyncio.create_task(self.start("self-update", key))
            return
        row = self.update_rows.get(key)
        if row and row.status == "available":
            asyncio.create_task(self.start("update", key))

    def action_rollback(self):
        key = self.selection()
        if key not in self.entries:
            return
        record = updates.read_manifest()["modules"].get(key, {})
        if isinstance(record, dict) and isinstance(record.get("previous"), dict):
            asyncio.create_task(self.start("rollback", key))

    async def start(self, action, key):
        if not self.busy:
            self.busy = True
            self.query_one(RichLog).clear()
            await self.operation(action, key, self.catalog)

    async def operation(self, action, key, catalog):
        rows = []
        confirmed = False

        def emit(value, **kwargs):
            text = clean(value)
            if not confirmed:
                rows.append(text)
            self.query_one(RichLog).write(Text(text))

        async def confirm():
            nonlocal confirmed
            loop = asyncio.get_event_loop()
            result_future = loop.create_future()

            def decided(value):
                nonlocal confirmed
                confirmed = bool(value)
                if not result_future.done():
                    result_future.set_result(value)

            self.app.push_screen(Confirmation(rows.copy()), decided)
            await result_future
            return confirmed

        async def run(argv, **kwargs):
            return await self.runner(argv, emit=emit, **kwargs)

        try:
            if action == "self-update":
                if await selfupdate.update(catalog.app, run, emit, confirm):
                    self.populate()
            elif action in ("update", "rollback"):
                if action == "update":
                    row = self.update_rows.get(key)
                    if row is None or row.status != "available":
                        emit("Bu modül için güncelleme bulunamadı.")
                        return
                    emit(f"{key}: {row.installed} → {row.available}")
                    emit("Güncelleme öncesi ve sonrası wheel hazırlanacak; bağımlılıklar değişirse işlem durdurulacak.")
                else:
                    emit(f"{key} önceki sürüme döndürülecek.")
                if not await confirm():
                    emit("İşlem iptal edildi.")
                    return
                from .installer import Environment
                if action == "update":
                    await updates.update_one(key, self.entries[key], catalog.modules[key],
                                             python=Environment.current().target_python, emit=emit)
                else:
                    await updates.rollback_one(key, python=Environment.current().target_python, emit=emit)
                await self.installed()
            else:
                code = await installer.manage(action, key, False, self.entries, runner=run,
                                              emit=emit, confirm=confirm, catalog=catalog)
                if confirmed and code == 0:
                    await self.installed()
        except Exception:
            emit("Paket işlemi gerçekleştirilemedi.")
        finally:
            self.busy = False

    async def installed(self):
        await self.app.sync_sections()
        self.entries = self.app.entries
        self.update_rows = {row.id: row for row in updates.check_updates(self.entries, self.catalog)}
        self.populate()