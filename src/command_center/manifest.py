"""Install modules described by a command-center.toml file (see docs/module-manifest.md)."""
import asyncio
import json
from pathlib import Path
import shutil
import sys
import tempfile
import tomllib
from uuid import uuid4

from .command_panels import CommandPanel, Processes
from .contract import valid_argv, validate
from .text import clean

FILENAME = "command-center.toml"
MAX_BYTES = 64 * 1024
RUNTIMES = ("python", "node")
MODULE_KEYS = {"id", "title", "version"}
COMMAND_KEYS = {"panel", "open", "list", "timeout"}


def _known(table, allowed, label):
    if not isinstance(table, dict):
        raise ValueError(f"{FILENAME}: {label} tablosu eksik.")
    if unknown := sorted(set(table) - allowed):
        raise ValueError(f"{FILENAME}: {label} içinde bilinmeyen alan: {', '.join(unknown)}")


def _check_commands(commands):
    """Validate the fields shared by the manifest and the installed record."""
    for name in ("panel", "open", "list"):
        if name not in commands and name != "panel":
            continue
        argv = commands.get(name)
        if not valid_argv(argv) or argv[0] not in RUNTIMES:
            raise ValueError(f"{name} komutu {' veya '.join(RUNTIMES)} ile başlayan bir liste olmalı.")
    seconds = commands.get("timeout", 10)
    if type(seconds) is not int or not 1 <= seconds <= 30:
        raise ValueError("timeout 1 ile 30 arasında tam sayı olmalı.")


def parse(data: bytes, key: str) -> dict:
    """Return the flat record fields of a manifest, or raise ValueError saying what is wrong."""
    if len(data) > MAX_BYTES:
        raise ValueError(f"{FILENAME} çok büyük.")
    try:
        document = tomllib.loads(data.decode("utf-8"))
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"{FILENAME} okunamadı: {exc}") from exc
    if type(document.get("manifest_version")) is not int or document["manifest_version"] != 1:
        raise ValueError(f"{FILENAME}: manifest_version 1 olmalı.")
    _known(document, {"manifest_version", "module", "commands"}, "dosya")
    module, commands = document.get("module"), document.get("commands")
    _known(module, MODULE_KEYS, "[module]")
    _known(commands, COMMAND_KEYS, "[commands]")
    if module.get("id") != key:
        raise ValueError(f"{FILENAME}: id katalogdaki '{key}' ile aynı olmalı.")
    title, version = module.get("title"), module.get("version")
    if not isinstance(title, str) or not 0 < len(clean(title).strip()) <= 60:
        raise ValueError(f"{FILENAME}: title 1-60 karakter olmalı.")
    if not isinstance(version, str) or not 0 < len(clean(version).strip()) <= 40:
        raise ValueError(f"{FILENAME}: version 1-40 karakterlik metin olmalı.")
    _check_commands(commands)
    return {"title": clean(title).strip(), "version": clean(version).strip(), **commands}


def entry_from(row, key, prefix, processes) -> CommandPanel:
    """Build the dashboard entry of an installed record. Commands run inside the module folder."""
    _check_commands(row)
    if not isinstance(row["title"], str) or not clean(row["title"]).strip():
        raise ValueError("Geçersiz başlık.")

    def command(name):
        argv = row.get(name)
        # "python" is the interpreter running Command Center, so it always exists.
        return argv and [sys.executable if argv[0] == "python" else argv[0], *argv[1:]]

    return CommandPanel(key, command("panel"), row["title"], command("open"), row.get("timeout", 10),
                        processes, managed=True, list_argv=command("list"), cwd=str(prefix))


async def _fetch(item, folder, runner, emit):
    """Check out exactly the pinned commit into folder."""
    git = shutil.which("git")
    if not git:
        raise ValueError("git PATH üzerinde bulunmalı.")

    async def run(*args):
        # An empty askPass answer makes a private or missing repository fail instead of prompting.
        result = await runner([git, "-c", "core.askPass=true", "-c", "http.lowSpeedLimit=1000",
                               "-c", "http.lowSpeedTime=30", *args],
                              cwd=str(folder), capture_output=True, text=True)
        if result.returncode:
            raise ValueError(f"git {args[0]} başarısız: {clean(result.stderr or '').strip()[-300:]}")
        return result.stdout.strip()

    if emit:
        emit("Depo indiriliyor...")
    await run("init", "--quiet")
    await run("fetch", "--quiet", "--depth", "1", "--no-tags", item.source.removeprefix("git+"), item.ref)
    await run("checkout", "--quiet", "--detach", "FETCH_HEAD")
    if await run("rev-parse", "HEAD") != item.ref:
        raise ValueError("İndirilen commit katalogla uyuşmuyor.")


async def install(item, runner, emit=None):
    """Download, verify and try out a manifest module; register it only if everything works."""
    from .managed import exclusive, prefixes, record, remove_empty_prefix
    from .storage import atomic_write
    path = record(item.id)
    with exclusive():
        if path.exists():
            raise ValueError("Modül kaydı zaten var.")
        token = uuid4().hex
        prefix = prefixes(item.id) / token
        prefix.parent.mkdir(parents=True, exist_ok=True)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                await _fetch(item, Path(tmp), runner, emit)
                source = Path(tmp) / FILENAME
                if not source.is_file():
                    raise ValueError(f"Depoda {FILENAME} yok.")
                with source.open("rb") as stream:
                    fields = parse(stream.read(MAX_BYTES + 1), item.id)
                shutil.copytree(tmp, prefix, symlinks=True, ignore=shutil.ignore_patterns(".git"))
            row = dict(kind="manifest", installation=token, source=item.source, ref=item.ref, **fields)
            entry = entry_from(row, item.id, prefix, Processes())
            if emit:
                emit("Panel komutu deneniyor...")
            validate(await asyncio.to_thread(entry.read))
            if entry.list_argv:
                await asyncio.to_thread(entry.read_list)
            content = "".join(f"{k} = {json.dumps(v, ensure_ascii=False)}\n" for k, v in row.items())
            atomic_write(path, content.encode())
        except BaseException:
            shutil.rmtree(prefix, ignore_errors=True)
            remove_empty_prefix(prefix.parent)
            raise
