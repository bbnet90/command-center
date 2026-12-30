from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum, auto
from http.client import HTTPException
from importlib import resources
import os
import time
from urllib import request
from urllib.error import HTTPError
from urllib.parse import urlsplit

from .catalog import MAX_BYTES, AppRelease, Module, app_release, metadata, parse
from .config import refresh_enabled
from .paths import cache_dir, config_dir
from .signing import SIGNATURE_MAX_BYTES, verify
from .storage import atomic_write

CATALOG_URL = "https://raw.githubusercontent.com/bbnet90/command-center-catalog/main/catalog.toml"
SIGNATURE_URL = CATALOG_URL + ".sig"


class Status(Enum):
    UPDATED = auto()
    OFFLINE = auto()
    UNAVAILABLE = auto()
    INVALID = auto()
    DISABLED = auto()
    UNTRUSTED = auto()
    STALE = auto()


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class RefreshResult:
    status: Status
    http_code: int | None = None


def _bundled_sequence() -> int:
    snapshot = resources.files("command_center").joinpath("data", "catalog.toml")
    return metadata(snapshot.read_bytes())[0] or 0


def _verified_cache() -> tuple[bytes, float, int]:
    """The cached catalog, its mtime and sequence; ValueError unless the cached pair carries a trusted signature."""
    with (cache_dir() / "catalog.toml").open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
        mtime = os.fstat(stream.fileno()).st_mtime
    with (cache_dir() / "catalog.toml.sig").open("rb") as stream:
        verify(data, stream.read(SIGNATURE_MAX_BYTES + 1))
    sequence = metadata(data)[0]
    if sequence is None:
        raise ValueError("sıra numarası yok")
    return data, mtime, sequence


def _fetch(open_url, address: str, limit: int) -> bytes:
    with open_url(address, timeout=5) as response:
        if urlsplit(response.geturl()).scheme != "https":
            raise ValueError("HTTPS değil")
        return response.read(limit + 1)


def refresh(open_url=None) -> Status:
    return refresh_result(open_url).status


def refresh_result(open_url=None, clock=time.time) -> RefreshResult:
    if not refresh_enabled():
        return RefreshResult(Status.DISABLED)
    if open_url is None:
        open_url = request.build_opener(NoRedirect()).open
    try:
        data = _fetch(open_url, CATALOG_URL, MAX_BYTES)
        signature = _fetch(open_url, SIGNATURE_URL, SIGNATURE_MAX_BYTES)
        try:
            verify(data, signature)
        except ValueError:
            return RefreshResult(Status.UNTRUSTED)
        modules, _ = parse(data)
        sequence, expires = metadata(data)
        if not modules or sequence is None or expires is None:
            return RefreshResult(Status.INVALID)
        floor = _bundled_sequence()
        try:
            floor = max(floor, _verified_cache()[2])
        except (OSError, ValueError, RecursionError):
            pass
        if sequence < floor or datetime.fromtimestamp(clock(), timezone.utc).date() > expires:
            return RefreshResult(Status.STALE)
        atomic_write(cache_dir() / "catalog.toml", data)
        atomic_write(cache_dir() / "catalog.toml.sig", signature)
    except HTTPError as exc:
        exc.close()
        if 400 <= exc.code < 600:
            return RefreshResult(Status.UNAVAILABLE, exc.code)
        return RefreshResult(Status.INVALID)
    except (OSError, HTTPException):
        return RefreshResult(Status.OFFLINE)
    except (ValueError, RecursionError):
        return RefreshResult(Status.INVALID)
    return RefreshResult(Status.UPDATED)


@dataclass
class Catalog:
    modules: dict[str, Module]
    age_days: int | None
    invalid: dict[str, str] = field(default_factory=dict)
    app: AppRelease | None = None


def load_catalog(clock=time.time) -> Catalog:
    age = None
    invalid = {}
    app = None
    try:
        data, mtime, sequence = _verified_cache()
        if sequence < _bundled_sequence():
            raise ValueError("önbellek çatıyla gelen listeden eski")
        modules, _ = parse(data, "remote", invalid=invalid)
        app = app_release(data)  # Only from a signed catalog, never from a local one.
        age = max(0, int((clock() - mtime) // 86400))
    except (OSError, ValueError, RecursionError):
        snapshot = resources.files("command_center").joinpath("data", "catalog.toml")
        invalid.clear()
        modules, _ = parse(snapshot.read_bytes(), "bundled", invalid=invalid)
    try:
        with (config_dir() / "catalog.local.toml").open("rb") as stream:
            local_invalid = {}
            overrides, _ = parse(stream.read(MAX_BYTES + 1), "local", invalid=local_invalid)
        modules.update(overrides)
        invalid.update(local_invalid)
    except (OSError, ValueError, RecursionError):
        pass
    return Catalog(modules, age, {key: reason for key, reason in invalid.items() if key not in modules}, app)


def footer(catalog, status=None, http_code=None):
    if status == Status.UPDATED:
        yield "Kaynak: güncel indirme"
    elif catalog.age_days is None:
        yield "Kaynak: çatıyla gelen liste"
    else:
        yield f"Kaynak: önbellek ({catalog.age_days} gün önce)"
    if status == Status.INVALID:
        yield "Katalog dosyası geçersiz"
    if status == Status.UNTRUSTED:
        yield "Katalog imzası doğrulanamadı: indirilen liste kullanılmadı"
    if status == Status.STALE:
        yield "Katalog eski veya süresi dolmuş: indirilen liste kullanılmadı"
    if status == Status.OFFLINE:
        yield "Çevrimdışı: yenilenemedi"
    if status == Status.UNAVAILABLE:
        yield f"Katalog alınamadı (HTTP {http_code})"
