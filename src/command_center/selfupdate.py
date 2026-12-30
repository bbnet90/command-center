"""Update Command Center itself to the release named in the signed catalog."""
from importlib import metadata
import json
import os
import shlex
import tempfile

from .catalog import AppRelease
from .installer import Environment
from .version import version

NAME = "command-center"
SOURCE = "git+https://github.com/bbnet90/command-center.git"


def _numbers(value: str) -> tuple[int, ...]:
    """'0.4.2' -> (0, 4, 2); anything else sorts first, so it counts as old."""
    parts = value.split(".")
    return tuple(map(int, parts)) if all(part.isdecimal() for part in parts) else ()


def available(release: AppRelease | None) -> bool:
    return release is not None and _numbers(release.version) > _numbers(version())


def describe(release: AppRelease | None) -> tuple[str, str]:
    """The badge and the detail line of the Command Center row in the catalog."""
    if release is None:
        return "", f"Kurulu sürüm: {version()} · güncelleme bilgisi yok"
    if available(release):
        return "güncelleme var", f"{version()} → {release.version}{release.size_label}"
    return "güncel", f"Kurulu sürüm: {version()}{release.size_label}"


def source_folder() -> str | None:
    """The folder of an editable (developer) installation, which pip must not replace."""
    try:
        direct = json.loads(metadata.distribution(NAME).read_text("direct_url.json") or "{}")
        return direct["url"].removeprefix("file://") if direct["dir_info"]["editable"] else None
    except (metadata.PackageNotFoundError, ValueError, KeyError, TypeError, AttributeError):
        return None


def command(env: Environment, release: AppRelease, *, windows=os.name == "nt") -> tuple[list[str], bool]:
    """The update command, and whether the user has to run it outside the app."""
    spec = f"{SOURCE}@{release.ref}"
    # Without --force-reinstall, packages that already satisfy the requirements are left alone.
    if env.uses_pipx:
        return ["pipx", "runpip", env.prefix.name, "install", "--upgrade", spec], windows
    blocked = env.managed and env.prefix == env.base_prefix
    options = ["--break-system-packages"] if blocked else []
    return [env.executable, "-m", "pip", "install", "--upgrade", *options, spec], windows or blocked


async def update(release, runner, emit, confirm, *, env=None) -> bool:
    if release is None:
        emit("Katalogda Command Center sürüm bilgisi yok.")
        return False
    if not available(release):
        emit(f"Command Center güncel: {version()}")
        return False
    folder = source_folder()
    if folder is not None:
        emit(f"Bu kurulum kaynak klasöründen çalışıyor. Güncellemek için: git -C {shlex.quote(folder)} pull")
        return False
    env = env or Environment.current()
    argv, manual = command(env, release)
    emit(f"Command Center: {version()} → {release.version}{release.size_label}")
    emit(shlex.join(argv))
    if manual:
        emit("Uygulama burada kendini güncelleyemiyor. Kapatıp yukarıdaki komutu çalıştır.")
        return False
    if not await confirm():
        emit("İşlem iptal edildi.")
        return False
    with tempfile.TemporaryDirectory() as workdir:
        result = await runner(argv, cwd=workdir)
        if result.returncode:
            emit("! Güncelleme başarısız. Kurulu sürüm değişmedi.")
            return False
        check = await runner([env.executable, "-m", "command_center", "--version"], cwd=workdir,
                             capture_output=True, text=True)
    if check.returncode or check.stdout.split()[-1:] != [release.version]:
        emit("! Güncelleme doğrulanamadı.")
        return False
    emit(f"Command Center {release.version} kuruldu. Kullanmak için kapatıp yeniden aç.")
    return True
