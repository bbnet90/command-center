"""Remove Command Center itself: the program, its modules and its own files.

Data that modules keep is never touched. Only files that this app
is known to write are deleted; anything else in its folders is left in place and reported.
"""
from dataclasses import dataclass
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile

from .command_panels import CommandPanel
from .distributions import normalized
from .installer import Environment, _default_runner
from .managed import exclusive
from .paths import cache_dir, config_dir, data_dir, state_dir
from .plugins import distribution_name
from .rendering import line

NAME = "command-center"


@dataclass(frozen=True)
class Program:
    argv: list[str]
    manual: bool  # The running program cannot remove itself here; the user runs argv afterwards.
    venv: Path | None = None  # A plain virtual environment that stays behind.


def owned():
    """Every path the app itself writes, as (folder, names)."""
    return ((config_dir(), ("config.toml", "catalog.local.toml", "modules.d")),
            (cache_dir(), ("catalog.toml", "catalog.toml.sig", "module-versions")),
            (state_dir(), ("state.json", "installations.json")),
            (data_dir(), ("packages", "modules.lock")))


def existing():
    return [folder / name for folder, names in owned() for name in names if os.path.lexists(folder / name)]


def program(env, dists, *, windows=os.name == "nt"):
    if env.uses_pipx:
        return Program(["pipx", "uninstall", env.prefix.name], windows)
    argv = [env.executable, "-m", "pip", "uninstall", "-y"]
    venv = env.prefix if env.prefix != env.base_prefix else None
    blocked = env.managed and venv is None
    if blocked:
        argv.append("--break-system-packages")
    return Program([*argv, NAME, *dists], windows or blocked, venv)


def delete(path):
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def delete_files(emit):
    """Delete the app's own files. Return False if something could not be deleted."""
    done = True
    for path in existing():
        try:
            delete(path)
        except OSError as exc:
            done = False
            emit(f"! Silinemedi: {path} ({exc.strerror or exc})", plain=True)
    for folder, _ in owned():
        try:
            if folder.is_dir() and not folder.is_symlink():
                if any(folder.iterdir()):
                    emit(f"Korundu: {folder}", plain=True)
                else:
                    folder.rmdir()
        except OSError:
            pass
    return done


async def uninstall(yes, entries, *, env=None, runner=None, emit=line) -> int:
    env = env or Environment.current()
    runner = runner or _default_runner
    dists = sorted({normalized(name) for entry in entries.values()
                    if not isinstance(entry, CommandPanel) and (name := distribution_name(entry))} - {NAME})
    target = program(env, dists)
    emit("Command Center kaldırılacak.")
    modules = sorted(key for key, entry in entries.items()
                     if not isinstance(entry, CommandPanel) or entry.managed)
    if modules:
        emit("Birlikte kaldırılacak modüller: " + ", ".join(modules))
    emit("Silinecek dosyalar:")
    for path in existing():
        emit(f"  {path}", plain=True)
    emit("Modüllerin kendi kayıtları korunur.")
    emit("Program şu komutla kaldırılır:")
    emit(shlex.join(target.argv), plain=True)
    try:
        if not yes:
            if not sys.stdin.isatty():
                emit("Etkileşimsiz kullanım için --yes gerekli.")
                return 1
            if input("Devam edilsin mi? [e/H] ").strip().casefold() != "e":
                emit("İşlem iptal edildi.")
                return 0
        with exclusive():
            # The program goes first: if that fails, nothing has been deleted yet.
            if not target.manual:
                with tempfile.TemporaryDirectory() as workdir:
                    result = await runner(target.argv, cwd=workdir)
                if result.returncode:
                    for row in (result.stdout or "").splitlines()[-5:]:
                        emit(row, plain=True)
                    emit("! Program kaldırılamadı. Hiçbir dosya silinmedi.")
                    return 1
    except (EOFError, KeyboardInterrupt):
        emit("İşlem kesildi.")
        return 1
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        emit(f"! Program kaldırılamadı: {exc}")
        return 1
    done = delete_files(emit)
    if target.manual:
        emit("Dosyalar silindi. Son adım olarak bu komutu çalıştır:" if done else "Kalan adım:")
        emit(shlex.join(target.argv), plain=True)
    elif done:
        emit("Command Center kaldırıldı.")
    if target.venv is not None:
        emit(f"Sanal ortam klasörü duruyor, başka işin yoksa silebilirsin: {target.venv}", plain=True)
    return 0 if done else 1
