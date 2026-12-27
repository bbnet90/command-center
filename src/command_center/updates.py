"""Safe, reversible updates for pinned Python panel distributions.

Each retained revision is a locally built wheel. Updates are installed only
after both wheels have been built and their runtime dependency declarations
have been proven identical.
"""
import asyncio
from dataclasses import dataclass
from importlib import metadata
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import tomllib
import zipfile

from .catalog import Module
from .distributions import normalized
from .paths import cache_dir, config_dir, state_dir
from .plugins import distribution_name
from .storage import atomic_write

FORMAT = 1
_SHA = re.compile(r"[0-9a-f]{40,64}", re.ASCII)
_WHEEL_FILENAME = re.compile(
    r"[A-Za-z0-9_.]+-[A-Za-z0-9_.+!]+(?:-[0-9][A-Za-z0-9_]*)?-"
    r"[A-Za-z0-9_.]+-[A-Za-z0-9_.]+-[A-Za-z0-9_.]+\.whl", re.ASCII
)


@dataclass(frozen=True)
class Update:
    id: str
    status: str
    installed: str | None
    available: str | None
    detail: str = ""


def manifest_path():
    return state_dir() / "installations.json"


def wheel_dir(key):
    return cache_dir() / "module-versions" / key


def _wheel_path(key, value):
    """Accept only a PEP 427 wheel directly inside its revision directory."""
    if not isinstance(value, str):
        return None
    try:
        path = Path(value).resolve()
        root = wheel_dir(key).resolve()
    except (OSError, RuntimeError):
        return None
    if (path.parent.parent != root
            or not _SHA.fullmatch(path.parent.name)
            or not _WHEEL_FILENAME.fullmatch(path.name)):
        return None
    return path


def _retain_wheel(key, revision, source):
    """Keep the original wheel filename in a revision-specific directory."""
    destination_dir = wheel_dir(key) / revision
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / source.name
    if source.resolve() != destination.resolve():
        shutil.copy2(source, destination)
    return destination


def read_manifest():
    try:
        value = json.loads(manifest_path().read_text(encoding="utf-8"))
        if (isinstance(value, dict) and value.get("format") == FORMAT
                and isinstance(value.get("modules"), dict)):
            return value
    except (OSError, ValueError, TypeError, RecursionError):
        pass
    return {"format": FORMAT, "modules": {}}


def write_manifest(value):
    atomic_write(manifest_path(), (json.dumps(value, sort_keys=True, indent=2) + "\n").encode())


def _dist_info(entry):
    name = distribution_name(entry)
    if not name:
        return None, None, None
    try:
        dist = metadata.distribution(name)
        raw = dist.read_text("direct_url.json")
        direct = json.loads(raw) if raw else {}
    except (metadata.PackageNotFoundError, OSError, ValueError, TypeError):
        return name, None, None
    vcs = direct.get("vcs_info", {}) if isinstance(direct, dict) else {}
    commit = vcs.get("commit_id") if isinstance(vcs, dict) else None
    source = direct.get("url") if isinstance(direct, dict) else None
    if not isinstance(commit, str) or not _SHA.fullmatch(commit):
        commit = None
    return name, source if isinstance(source, str) else None, commit.lower() if commit else None


def _target(module):
    if module.kind != "panel" or module.installer is not None:
        return None, None
    if (not module.source.startswith("git+") or not module.ref
            or not _SHA.fullmatch(module.ref)):
        return None, None
    return module.source.removeprefix("git+"), module.ref.lower()


def check_updates(entries, catalog=None):
    if catalog is None:
        from .catalog_store import load_catalog
        catalog = load_catalog()
    saved = read_manifest()["modules"]
    result = []
    for key, entry in sorted(entries.items()):
        module = catalog.modules.get(key)
        if module is None:
            result.append(Update(key, "not-in-catalog", None, None,
                                 "Katalog kaydı yok; kurulu modül korunuyor."))
            continue
        if module.installer == "npm-tarball":
            from .managed import same_release_source
            try:
                managed_row = tomllib.loads((config_dir() / "modules.d" / (key + ".toml")).read_text(encoding="utf-8"))
                installed = managed_row.get("sha256")
                installed_source = managed_row.get("source")
            except (OSError, ValueError, TypeError):
                installed = installed_source = None
            target = module.sha256
            if not isinstance(installed, str) or not re.fullmatch(r"[0-9a-f]{64}", installed):
                result.append(Update(key, "unknown", None, target,
                                     "Kurulu paket checksum kaydı yok; sürüm tahmin edilmiyor."))
            elif not same_release_source(installed_source, module.source):
                result.append(Update(key, "source-changed", installed, target,
                                     "Kaynak adresi değişmiş; otomatik güncelleme engellendi."))
            elif installed == target:
                result.append(Update(key, "current", installed, target))
            else:
                result.append(Update(key, "available", installed, target))
            continue
        source, target = _target(module)
        if target is None:
            result.append(Update(key, "unsupported", None, None,
                                 "Bu modül türü için güvenli güncelleme henüz desteklenmiyor."))
            continue
        name, installed_source, installed = _dist_info(entry)
        record = saved.get(key, {})
        current = record.get("current") if isinstance(record, dict) else None
        if (installed and isinstance(current, dict)
                and isinstance(current.get("revision"), str)
                and installed != current["revision"]):
            result.append(Update(key, "state-mismatch", installed, target,
                                 "Kurulu VCS sürümü saklanan kayıtla uyuşmuyor; elle inceleme gerekli."))
            continue
        if not installed and isinstance(current, dict):
            installed = current.get("revision")
            installed_source = current.get("source")
        if (not isinstance(installed, str) or not _SHA.fullmatch(installed)
                or not isinstance(installed_source, str) or not installed_source):
            result.append(Update(key, "unknown", installed if isinstance(installed, str) else None, target,
                                 "Kurulu commit veya kaynak güvenilir biçimde belirlenemedi."))
        elif installed_source.rstrip("/").removesuffix(".git") != source.rstrip("/").removesuffix(".git"):
            result.append(Update(key, "source-changed", installed, target,
                                 "Kaynak adresi değişmiş; otomatik güncelleme engellendi."))
        elif installed == target:
            result.append(Update(key, "current", installed, target))
        else:
            result.append(Update(key, "available", installed, target))
    return result


def _wheel_metadata(path):
    with zipfile.ZipFile(path) as archive:
        names = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
        if len(names) != 1:
            raise ValueError("Wheel metadata is invalid")
        from email.parser import Parser
        metadata_text = archive.read(names[0]).decode("utf-8")
    parsed = Parser().parsestr(metadata_text)
    return parsed.get("Name"), parsed.get("Version"), tuple(sorted(parsed.get_all("Requires-Dist", [])))


async def _build_wheel(python, source, commit, destination, runner):
    """Build a wheel asynchronously."""
    destination.mkdir(parents=True, exist_ok=True)
    spec = f"git+{source}@{commit}"
    await asyncio.to_thread(runner, [python, "-m", "pip", "wheel", "--no-deps", "--wheel-dir", str(destination), spec],
                           check=True, capture_output=True, text=True)
    wheels = sorted(destination.glob("*.whl"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not wheels:
        raise ValueError("Wheel build produced no artifact")
    return wheels[0]


async def _install(python, wheel, runner):
    """Install a wheel asynchronously."""
    await asyncio.to_thread(runner, [python, "-m", "pip", "install", "--no-deps", "--force-reinstall", "--no-index",
                  str(wheel)], check=True, capture_output=True, text=True)


async def update_one(key, entry, module, *, python, runner=subprocess.run, emit=None):
    """Build, validate, and install one update; restore the old wheel on failure."""
    if emit:
        emit("Güncelleme denetleniyor...")
    if module.installer == "npm-tarball":
        from .managed import prefixes, update as update_managed
        if runner is subprocess.run:  # the npm install awaits its runner
            from .installer import _default_runner as runner
        old_row, new_row = await update_managed(module, entry.argv[0], runner, emit=emit)
        manifest = read_manifest()
        previous_record = manifest["modules"].get(key, {})
        previous_previous = previous_record.get("previous") if isinstance(previous_record, dict) else None
        manifest["modules"][key] = {
            "kind": "managed",
            "current": {"revision": new_row["sha256"], "source": new_row["source"],
                        "managed_row": new_row},
            "previous": {"revision": old_row["sha256"], "source": old_row["source"],
                         "managed_row": old_row},
        }
        try:
            write_manifest(manifest)
        except BaseException:
            from .managed import restore_record
            restore_record(key, old_row)
            shutil.rmtree(prefixes(key) / new_row["installation"], ignore_errors=True)
            raise
        if isinstance(previous_previous, dict):
            old_row_data = previous_previous.get("managed_row")
            if (isinstance(old_row_data, dict)
                    and isinstance(old_row_data.get("installation"), str)
                    and re.fullmatch(r"[0-9a-f]{32}", old_row_data["installation"])):
                shutil.rmtree(prefixes(key) / old_row_data["installation"], ignore_errors=True)
        if emit:
            emit("Güncelleme tamamlandı.")
        return new_row["sha256"]
    from .installer import Environment
    environment = Environment.current()
    if (environment.managed and environment.prefix == environment.base_prefix
            and not environment.uses_pipx):
        raise ValueError("Sistem Python ortamı yönetiliyor; güncelleme için Command Center'ı pipx veya sanal ortamda çalıştırın.")
    source, target = _target(module)
    if target is None:
        raise ValueError("Bu modül güvenli biçimde güncellenemiyor.")
    name, direct_source, direct_revision = await asyncio.to_thread(_dist_info, entry)
    manifest = read_manifest()
    record = manifest["modules"].get(key, {})
    saved_current = record.get("current") if isinstance(record, dict) else None
    if isinstance(saved_current, dict) and direct_revision:
        if saved_current.get("revision") != direct_revision:
            raise ValueError("Kurulu paket ile saklanan sürüm kaydı uyuşmuyor; güncelleme durduruldu.")
        recorded_source = saved_current.get("source")
        if (direct_source and isinstance(recorded_source, str)
                and direct_source.rstrip("/").removesuffix(".git")
                != recorded_source.rstrip("/").removesuffix(".git")):
            raise ValueError("Kurulu paketin kaynak adresi değişmiş; güncelleme engellendi.")
    installed = (saved_current.get("revision") if isinstance(saved_current, dict)
                 else direct_revision)
    installed_source = (saved_current.get("source") if isinstance(saved_current, dict)
                        else direct_source)
    if (not name or not isinstance(installed, str) or not _SHA.fullmatch(installed)
            or not isinstance(installed_source, str) or not installed_source):
        raise ValueError("Kurulu commit veya kaynak doğrulanamadı; güncelleme durduruldu.")
    if installed_source.rstrip("/").removesuffix(".git") != source.rstrip("/").removesuffix(".git"):
        raise ValueError("Kaynak adresi değişmiş; güncelleme engellendi.")
    base = wheel_dir(key)
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cc-update-") as temporary:
        temp = Path(temporary)
        saved_wheel = saved_current.get("wheel") if isinstance(saved_current, dict) else None
        retained_wheel = _wheel_path(key, saved_wheel)
        if retained_wheel is not None and retained_wheel.is_file():
            old_wheel = retained_wheel
        else:
            if emit:
                emit("Eski sürüm wheel hazırlanıyor...")
            old_wheel = await _build_wheel(python, installed_source, installed, temp / "old", runner)
        if emit:
            emit("Yeni sürüm wheel hazırlanıyor...")
        new_wheel = await _build_wheel(python, source, target, temp / "new", runner)
        old_meta, new_meta = await asyncio.to_thread(_wheel_metadata, old_wheel), await asyncio.to_thread(_wheel_metadata, new_wheel)
        if (normalized(old_meta[0] or "") != normalized(name)
                or normalized(new_meta[0] or "") != normalized(name)):
            raise ValueError("Paket kimliği değişmiş; güncelleme engellendi.")
        if old_meta[2] != new_meta[2]:
            raise ValueError("Bağımlılıklar değişmiş; güvenli geri alma garanti edilemiyor.")
        current_path = _retain_wheel(key, installed, old_wheel)
        previous_path = _retain_wheel(key, target, new_wheel)
        try:
            if emit:
                emit("Yeni sürüm kuruluyor...")
            await _install(python, previous_path, runner)
        except BaseException:
            try:
                await _install(python, current_path, runner)
            finally:
                try:
                    previous_path.unlink(missing_ok=True)
                except OSError:
                    pass
            raise
    prior_previous = record.get("previous") if isinstance(record, dict) else None
    manifest["modules"][key] = {
        "source": source,
        "current": {"revision": target, "source": source, "wheel": str(previous_path)},
        "previous": {"revision": installed, "source": installed_source, "wheel": str(current_path)},
    }
    try:
        write_manifest(manifest)
    except BaseException:
        try:
            await _install(python, current_path, runner)
        finally:
            try:
                previous_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise
    if isinstance(prior_previous, dict):
        old_path = _wheel_path(key, prior_previous.get("wheel"))
        if old_path is not None and old_path not in (current_path, previous_path):
            try:
                old_path.unlink(missing_ok=True)
            except OSError:
                pass
    if emit:
        emit("Güncelleme tamamlandı.")
    return target


async def rollback_one(key, *, python, runner=subprocess.run, emit=None):
    """Rollback a module to its previous version."""
    if emit:
        emit("Geri alma denetleniyor...")
    manifest = read_manifest()
    record = manifest["modules"].get(key)
    if not isinstance(record, dict):
        raise ValueError("Geri alınabilecek sürüm kaydı yok.")
    current, previous = record.get("current"), record.get("previous")
    if not isinstance(current, dict) or not isinstance(previous, dict):
        raise ValueError("Geri alınabilecek önceki sürüm yok.")
    if record.get("kind") == "managed":
        old_row, new_row = current.get("managed_row"), previous.get("managed_row")
        if not isinstance(old_row, dict) or not isinstance(new_row, dict):
            raise ValueError("Önceki komut modülü kaydı eksik.")
        from .managed import restore_record
        restore_record(key, new_row)
        record["current"], record["previous"] = previous, current
        try:
            write_manifest(manifest)
        except BaseException:
            restore_record(key, old_row)
            raise
        if emit:
            emit("Geri alma tamamlandı.")
        return previous.get("revision")
    from .installer import Environment
    environment = Environment.current()
    if (environment.managed and environment.prefix == environment.base_prefix
            and not environment.uses_pipx):
        raise ValueError("Sistem Python ortamı yönetiliyor; geri alma için Command Center'ı pipx veya sanal ortamda çalıştırın.")
    current_path = _wheel_path(key, current.get("wheel"))
    previous_path = _wheel_path(key, previous.get("wheel"))
    if not all(p is not None and p.is_file() for p in (current_path, previous_path)):
        raise ValueError("Saklanan wheel dosyası eksik veya geçersiz; kurulum değiştirilmedi.")
    if emit:
        emit("Önceki sürüm geri yükleniyor...")
    await _install(python, previous_path, runner)
    record["current"], record["previous"] = previous, current
    try:
        write_manifest(manifest)
    except BaseException:
        await _install(python, current_path, runner)
        raise
    if emit:
        emit("Geri alma tamamlandı.")
    return previous.get("revision")


def forget(key):
    """Discard retained binaries after a module is explicitly removed; keep user data."""
    manifest = read_manifest()
    record = manifest["modules"].pop(key, None)
    if record is None:
        return
    try:
        write_manifest(manifest)
    except OSError:
        return
    if isinstance(record, dict):
        for slot in ("current", "previous"):
            version = record.get(slot)
            if not isinstance(version, dict):
                continue
            wheel = _wheel_path(key, version.get("wheel"))
            if wheel is not None:
                try:
                    wheel.unlink(missing_ok=True)
                except OSError:
                    pass
            row = version.get("managed_row")
            if (isinstance(row, dict) and isinstance(row.get("installation"), str)
                    and re.fullmatch(r"[0-9a-f]{32}", row["installation"])):
                from .managed import prefixes
                shutil.rmtree(prefixes(key) / row["installation"], ignore_errors=True)
    shutil.rmtree(wheel_dir(key), ignore_errors=True)