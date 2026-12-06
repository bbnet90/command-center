"""Compare installed module revisions with the currently loaded catalog.

The checker is deliberately read-only with respect to installed packages. It
records only trustworthy installation metadata and never guesses a revision.
"""
from dataclasses import dataclass
import json
from importlib import metadata
from pathlib import Path
import re
import tomllib

from .catalog import Module
from .distributions import distribution_name, normalized
from .paths import config_dir, state_dir
from .storage import atomic_write

MANIFEST = "installations.json"
FORMAT = 1
_SHA = re.compile(r"[0-9a-f]{40,64}", re.ASCII)


@dataclass(frozen=True)
class Update:
    id: str
    status: str
    installed: str | None
    available: str | None
    detail: str = ""


def manifest_path() -> Path:
    return state_dir() / MANIFEST


def read_manifest() -> dict:
    try:
        data = json.loads(manifest_path().read_text(encoding="utf-8"))
        if (not isinstance(data, dict) or data.get("format") != FORMAT
                or not isinstance(data.get("modules"), dict)):
            return {"format": FORMAT, "modules": {}}
        return data
    except (OSError, ValueError, TypeError, RecursionError):
        return {"format": FORMAT, "modules": {}}


def write_manifest(data: dict) -> None:
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    atomic_write(manifest_path(), payload.encode("utf-8"))


def _python_revision(entry):
    """Return (source URL, immutable VCS commit, distribution version)."""
    name = distribution_name(entry)
    if not name:
        return None, None, None
    try:
        dist = metadata.distribution(name)
        version = dist.version
        raw = dist.read_text("direct_url.json")
        direct = json.loads(raw) if raw else {}
    except (metadata.PackageNotFoundError, OSError, ValueError, TypeError):
        return None, None, None
    source = direct.get("url") if isinstance(direct, dict) else None
    vcs = direct.get("vcs_info", {}) if isinstance(direct, dict) else {}
    commit = vcs.get("commit_id") if isinstance(vcs, dict) else None
    if isinstance(commit, str) and _SHA.fullmatch(commit):
        return source, commit.lower(), version
    return source if isinstance(source, str) else None, None, version


def _managed_revision(key):
    """Read the version metadata written by managed command-module installs."""
    path = config_dir() / "modules.d" / (key + ".toml")
    try:
        row = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None, None, None
    source, ref, digest = row.get("source"), row.get("ref"), row.get("sha256")
    installed = digest if isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest) else None
    if installed is None and isinstance(ref, str):
        installed = ref
    return source if isinstance(source, str) else None, installed, row.get("version")


def _installed_revision(key, entry):
    if getattr(entry, "managed", False):
        return _managed_revision(key)
    return _python_revision(entry)


def _target(module: Module):
    if module.installer == "npm-tarball":
        return module.sha256, module.source
    if module.source.startswith("git+") and module.ref:
        return module.ref.lower(), module.source.removeprefix("git+")
    return module.ref, module.source


def check_updates(entries, catalog=None) -> list[Update]:
    """Compare every installed catalog module with its pinned catalog target."""
    if catalog is None:
        from .catalog_store import load_catalog
        catalog = load_catalog()
    manifest = read_manifest()
    recorded = manifest["modules"]
    results = []
    for key, entry in sorted(entries.items()):
        module = catalog.modules.get(key)
        if module is None:
            results.append(Update(key, "not-in-catalog", None, None,
                                  "Catalog kaydı bulunamadı; kurulu modüle dokunulmadı."))
            continue
        source, installed, version = _installed_revision(key, entry)
        target, target_source = _target(module)
        saved = recorded.get(key, {})
        if not installed and isinstance(saved, dict):
            candidate = saved.get("current")
            if isinstance(candidate, dict):
                installed = candidate.get("revision")
                source = candidate.get("source")
        if not installed:
            results.append(Update(key, "unknown", None, target,
                                  "Kurulu commit veya checksum güvenilir biçimde tespit edilemedi."))
            continue
        if source and target_source and source.rstrip("/") != target_source.rstrip("/"):
            results.append(Update(key, "source-changed", installed, target,
                                  "Kaynak adresi değişmiş; otomatik güncelleme engellendi."))
        elif target and installed.casefold() == str(target).casefold():
            results.append(Update(key, "current", installed, target))
        elif target:
            results.append(Update(key, "available", installed, target))
        else:
            results.append(Update(key, "unknown", installed, None,
                                  "Catalog girdisinde karşılaştırılabilir sabit sürüm yok."))
    return results


def remember_install(module: Module, *, revision: str | None = None) -> None:
    """Persist a successful install only after its package has been verified."""
    data = read_manifest()
    modules = data["modules"]
    previous = modules.get(module.id, {})
    current_revision = revision
    if current_revision is None:
        current_revision, _ = _target(module)
    modules[module.id] = {
        "source": module.source,
        "kind": module.kind,
        "current": {
            "revision": current_revision,
            "source": module.source.removeprefix("git+"),
            "version": module.ref,
        },
        "previous": previous.get("current") if isinstance(previous, dict) else None,
    }
    write_manifest(data)
