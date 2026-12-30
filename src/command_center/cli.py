import argparse
import asyncio
import sys
import subprocess

from . import catalog_store, state
from .config import read_order
from .version import version
from .plugins import discover, package_label, load_panel
from .rendering import line, render


def show_catalog(entries, status=None, *, mark=False, http_code=None):
    catalog = catalog_store.load_catalog()
    seen = state.read_seen(catalog.modules)
    from .updates import check_updates
    from .selfupdate import describe
    badge, detail = describe(catalog.app)
    line(f"command-center · Command Center {badge}".rstrip())
    line(f"  {detail}")
    update_status = {row.id: row.status for row in check_updates(entries, catalog)}
    for item in sorted(catalog.modules.values(), key=lambda m: (not m.featured, m.id)):
        label = "kurulu" if item.id in entries else "yeni" if item.id not in seen else ""
        if update_status.get(item.id) == "available":
            label += " · güncelleme var"
        star = "★ " if item.featured else ""
        line(f"{star}{item.id} · {item.title} · {item.kind} {label}".rstrip())
        line(f"  {item.summary}")
    for row in catalog_store.footer(catalog, status, http_code):
        line(row)
    if mark:
        state.mark_seen(catalog.modules)


COMMANDS = {
    "list": ("[--plain]", "Kurulu panelleri listele.", ("list", "list --plain")),
    "catalog": ("[--offline]", "Modül kataloğunu göster.", ("catalog", "catalog --offline")),
    "add": ("<id> [--yes]", "Bir modül kur.", ("add ornek", "add ornek --yes")),
    "remove": ("<id> [--yes]", "Bir modülü kaldır.", ("remove ornek", "remove ornek --yes")),
    "updates": ("", "Kurulu modül güncellemelerini denetle.", ("updates", "updates --help")),
    "update": ("<id> | --all [--yes]", "Bir veya tüm modülleri güncelle.", ("update ornek", "update --all")),
    "rollback": ("<id> [--yes]", "Bir modülü önceki sürüme döndür.", ("rollback ornek", "rollback ornek --yes")),
    "check": ("[id] [--isolated]", "Panel sözleşmesini denetle.", ("check", "check ornek --isolated")),
    "new": ("<id> [--dir YOL]", "Yeni bir modül projesi oluştur.", ("new ornek", "new ornek --dir ./panelim")),
    "llm": ("", "Model sağlayıcılarını ve seçimi göster.", ("llm", "llm > modeller.txt")),
    "doctor": ("", "Çevrimdışı tanılama raporu yaz.", ("doctor", "doctor > rapor.txt")),
    "uninstall": ("[--yes]", "Command Center'ı ve dosyalarını kaldır.", ("uninstall", "uninstall --yes")),
}


class Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, add_help=False, allow_abbrev=False, **kwargs)
        self.add_argument("-h", "--help", action="help")

    def format_help(self):
        rows = [f"Kullanım: {self.usage}"]
        name = self.prog.split()[-1]
        if name in COMMANDS:
            _, description, examples = COMMANDS[name]
            rows.extend((description, "", "Örnekler:"))
            rows.extend(f"  command-center {example}" for example in examples)
        else:
            from .diagnostics import paths
            from .text import clean
            rows.extend(("", "Komutlar:"))
            rows.extend(f"  {key:<9} {spec[1]}" for key, spec in COMMANDS.items())
            rows.extend(("", "--plain       Statik görünümü yaz.",
                         "-V, --version Sürümü göster.", "-h, --help    Yardımı göster.", "", "Dosyalar:"))
            rows.extend(f"  {label}: {clean(str(path))}" for label, path in paths().items())
        return "\n".join(rows) + "\n"

    def error(self, message):
        self.exit(2, "Geçersiz kullanım. Yardım için: command-center --help\n")


async def main(argv=()) -> int:
    parser = Parser(prog="command-center", usage="command-center [seçenekler] [komut]")
    parser.add_argument("-V", "--version", action="version", version=f"command-center {version()}")
    parser.add_argument("--plain", action="store_true")
    commands = parser.add_subparsers(dest="command")
    for name, (arguments, _, _) in COMMANDS.items():
        sub = commands.add_parser(name, usage=f"command-center {name} {arguments}")
        if name in ("llm", "doctor"):
            continue
        if name == "list":
            sub.add_argument("--plain", action="store_true")
        elif name == "new":
            sub.add_argument("id")
            sub.add_argument("--dir")
        elif name == "check":
            sub.add_argument("id", nargs="?")
            sub.add_argument("--isolated", action="store_true")
        elif name == "catalog":
            sub.add_argument("--offline", action="store_true")
        elif name == "updates":
            pass
        elif name == "uninstall":
            sub.add_argument("--yes", action="store_true")
        elif name == "update":
            sub.add_argument("id", nargs="?")
            sub.add_argument("--all", action="store_true")
            sub.add_argument("--yes", action="store_true")
        elif name == "rollback":
            sub.add_argument("id")
            sub.add_argument("--yes", action="store_true")
        else:
            sub.add_argument("id")
            sub.add_argument("--yes", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "update" and (args.all == (args.id is not None)):
        parser.error("update için bir modül kimliği veya --all gerekli")
    if args.command is None and not args.plain and sys.stdin.isatty() and sys.stdout.isatty():
        from .shell import run_dashboard
        run_dashboard()
        return 0
    if args.command == "new":
        from .scaffold import create
        return create(args.id, args.dir)
    if args.command == "llm":
        from .llm import providers
        available, selected = providers()
        if not available:
            line("Model bağlı değil")
        for key in sorted(available):
            line(f"{key} · seçili" if key == selected else key)
        return 0
    entries = discover()
    if args.command == "doctor":
        from .diagnostics import report
        return report(entries)
    if args.command == "uninstall":
        from .uninstall import uninstall
        return await uninstall(args.yes, entries)
    if args.command == "check":
        from .check import check
        return check(entries, args.id, isolated=args.isolated)
    if args.command == "catalog":
        result = (catalog_store.RefreshResult(catalog_store.Status.DISABLED) if args.offline
                  else catalog_store.refresh_result())
        show_catalog(entries, result.status, mark=True, http_code=result.http_code)
    elif args.command in ("add", "remove"):
        from .installer import manage
        if args.command == "add" and args.id not in entries:
            # The list shipped with the app can point to an older release of the module.
            result = catalog_store.refresh_result()
            if result.status not in (catalog_store.Status.UPDATED, catalog_store.Status.DISABLED):
                for row in catalog_store.footer(catalog_store.load_catalog(), result.status, result.http_code):
                    line(row)
        return await manage(args.command, args.id, args.yes, entries)
    elif args.command in ("updates", "update", "rollback"):
        from . import updates
        from .installer import Environment
        if args.command in ("updates", "update"):
            catalog_store.refresh_result()
        selected_catalog = catalog_store.load_catalog()
        rows = updates.check_updates(entries, selected_catalog)
        if args.command == "updates":
            for row in rows:
                suffix = f" · {row.installed} → {row.available}" if row.available else ""
                line(f"{row.id} · {row.status}{suffix}")
                if row.detail:
                    line(f"  {row.detail}")
            return 0
        if args.command == "rollback":
            if args.id not in entries:
                line("Bu modül kurulu değil.")
                return 1
            if not args.yes and (not sys.stdin.isatty()
                                 or input(f"{args.id} önceki sürüme döndürülsün mü? [e/H] ").strip().casefold() != "e"):
                line("İşlem iptal edildi.")
                return 0
            try:
                revision = await updates.rollback_one(args.id, python=Environment.current().target_python)
                line(f"Geri alındı: {revision}")
                return 0
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                line(f"Geri alma başarısız: {exc}")
                return 1
        targets = ([row for row in rows if row.status == "available"] if args.all
                   else [row for row in rows if row.id == args.id and row.status == "available"])
        if not targets:
            line("Güncellenebilir modül bulunamadı.")
            return 0
        names = ", ".join(row.id for row in targets)
        if not args.yes and (not sys.stdin.isatty()
                             or input(f"Güncellenecek modüller: {names}. Devam? [e/H] ").strip().casefold() != "e"):
            line("İşlem iptal edildi.")
            return 0
        failures = 0
        for row in targets:
            try:
                revision = await updates.update_one(row.id, entries[row.id],
                    selected_catalog.modules[row.id], python=Environment.current().target_python)
                line(f"{row.id} güncellendi: {revision}")
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                failures += 1
                line(f"{row.id} güncellenemedi: {exc}")
        return 1 if failures else 0
    elif args.command == "list":
        order = read_order()
        for key in sorted(entries):
            if args.plain:
                line(key, plain=True)
            else:
                visible = "gösteriliyor" if order is None or key in order else "gizli"
                line(f"{key} · {package_label(entries[key])} · {visible}")
    elif not entries:
        print("Hiç modül yüklü değil.\n")
        show_catalog(entries)
        line("Modül kurmak için: command-center add <id>")
    else:
        order = read_order()
        if order is None:
            order = sorted(entries)
        render(load_panel(entries[key]) for key in order if key in entries)
    return 0


def entrypoint() -> int:
    if len(sys.argv) == 1 and sys.stdin.isatty() and sys.stdout.isatty():
        from .shell import run_dashboard
        run_dashboard()
        return 0
    return asyncio.run(main(sys.argv[1:]))