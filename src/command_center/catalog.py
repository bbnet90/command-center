from dataclasses import dataclass
from datetime import date
import re
import tomllib
from urllib.parse import unquote, urlsplit

from .paths import is_android
from .text import clean

MAX_BYTES = 256 * 1024
ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
PROJECT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,63}")
COMMIT = re.compile(r"[0-9a-f]{40}")
# A repository on this computer; accepted only in catalog.local.toml.
LOCAL_REPO = re.compile(r"git\+file:///[^\s?#@\\]+")


@dataclass(frozen=True)
class Module:
    id: str
    title: str
    description: str
    kind: str
    source: str
    ref: str | None = None
    featured: bool = False
    origin: str = "local"
    installer: str | None = None
    sha256: str | None = None
    executable: str | None = None
    data_file_env: str | None = None
    size: int | None = None  # Download size in bytes, for display only.
    unsupported: tuple[str, ...] = ()  # Systems the module does not run on.

    @property
    def blocked(self) -> str:
        """Why this module cannot be installed on this system, or an empty string."""
        return "Android'de uyumlu değil" if "android" in self.unsupported and is_android() else ""

    @property
    def summary(self) -> str:
        """Description with the download size and, where it applies, the compatibility warning."""
        return self.description + self.size_label + (f" | ! {self.blocked}" if self.blocked else "")

    @property
    def size_label(self) -> str:
        return f" | {format_size(self.size)}" if self.size else ""


def format_size(size: int) -> str:
    """1234567 -> '1.2 MB'. Decimal units, as download pages show them."""
    value = size / 1000
    for unit in ("KB", "MB", "GB"):
        if round(value, 1) < 1000 or unit == "GB":
            return f"{max(value, 0.1):.1f} {unit}"
        value /= 1000


def valid_source(source: str) -> bool:
    if not source.isascii() or not unquote(source).isascii():
        return False
    if PROJECT.fullmatch(source):
        return True
    if not source.startswith("git+https://"):
        return False
    decoded = unquote(source)
    if clean(decoded) != decoded or any(c.isspace() for c in decoded):
        return False
    # An inline @revision or #fragment changes pip's interpretation of a URL.
    if any(c in decoded for c in "?#@\\"):
        return False
    try:
        url = urlsplit(source)
        _ = url.port  # Access validates the port.
        return bool(url.hostname and url.path.strip("/"))
    except ValueError:
        return False


def _entry(row: dict, origin: str) -> Module:
    if not isinstance(row, dict):
        raise ValueError("girdi bir tablo olmalı")
    panel_id, title, description, kind, source = (
        row.get(key) for key in ("id", "title", "description", "kind", "source")
    )
    ref = row.get("ref")
    featured = row.get("featured", False)
    if not all(isinstance(v, str) for v in (panel_id, title, description, kind, source)):
        raise ValueError("id, title, description, kind ve source metin olmalı")
    title, description = clean(title).strip(), clean(description).strip()
    if not (ID.fullmatch(panel_id) and 0 < len(title) <= 60 and 0 < len(description) <= 200):
        raise ValueError("kimlik, başlık veya açıklama geçersiz")
    if kind not in ("panel", "command", "llm", "manifest"):
        raise ValueError("kind geçersiz")
    installer = row.get("installer")
    digest, executable, variable = (row.get(k) for k in ("sha256", "executable", "data_file_env"))
    if installer is not None:
        if installer not in ("npm-tarball", "pip-wheel") or kind != "command" or ref is not None:
            raise ValueError("installer, kind veya ref geçersiz")
        extension = "tgz" if installer == "npm-tarball" else "whl"
        if not re.fullmatch(
                rf"https://github[.]com/[\w.-]+/[\w.-]+/releases/download/[\w.-]+/[\w.-]+[.]{extension}",
                source, re.ASCII):
            raise ValueError("kaynak HTTPS GitHub release adresi olmalı")
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("sha256 64 küçük onaltılık karakter olmalı")
        if not isinstance(executable, str) or not ID.fullmatch(executable):
            raise ValueError("executable geçerli komut adı olmalı")
        if variable is not None and (not isinstance(variable, str)
                                     or not re.fullmatch(r"[A-Z][A-Z0-9_]*_DATA_FILE", variable)):
            raise ValueError("data_file_env geçersiz")
    elif kind == "manifest":
        local = origin == "local" and LOCAL_REPO.fullmatch(source)
        if not local and not (source.startswith("git+") and valid_source(source)):
            raise ValueError("kaynak git+https:// ile başlamalı")
        if not isinstance(ref, str) or not COMMIT.fullmatch(ref):
            raise ValueError("ref 40 karakterlik tam commit kimliği olmalı")
    elif not valid_source(source):
        raise ValueError("kaynak geçersiz")
    if ref is not None and not (isinstance(ref, str) and REF.fullmatch(ref)):
        raise ValueError("ref geçersiz")
    if not isinstance(featured, bool):
        raise ValueError("featured doğru veya yanlış olmalı")
    size = row.get("size")
    if type(size) is not int or size <= 0:
        size = None  # Only shown to the user, so a bad value does not hide the module.
    unsupported = row.get("unsupported", [])
    if not isinstance(unsupported, list) or not all(isinstance(name, str) for name in unsupported):
        raise ValueError("unsupported metin listesi olmalı")
    return Module(panel_id, title, description, kind, source, ref, featured, origin, installer, digest, executable,
                  variable, size, tuple(unsupported))


def parse(data: bytes, origin: str = "local", *, invalid: dict[str, str] | None = None) -> tuple[dict[str, Module], int]:
    if len(data) > MAX_BYTES:
        raise ValueError("Catalog too large")
    document = tomllib.loads(data.decode("utf-8"))
    if type(document.get("format")) is not int or document["format"] != 1:
        raise ValueError("Unsupported format")
    rows = document.get("module", [])
    if not isinstance(rows, list) or len(rows) > 500:
        raise ValueError("Invalid module list")
    modules = {}
    for row in rows:
        try:
            item = _entry(row, origin)
        except ValueError as exc:
            key = row.get("id") if isinstance(row, dict) else None
            if invalid is not None and isinstance(key, str) and ID.fullmatch(key):
                invalid.setdefault(key, str(exc))
            continue
        modules.setdefault(item.id, item)
    if invalid is not None:
        for key in modules:
            invalid.pop(key, None)
    return modules, len(rows) - len(modules)


@dataclass(frozen=True)
class AppRelease:
    """The Command Center release that a signed catalog offers."""
    version: str
    ref: str
    size: int | None = None

    @property
    def size_label(self) -> str:
        return f" | {format_size(self.size)}" if self.size else ""


def app_release(data: bytes) -> AppRelease | None:
    """The optional [app] table; None when missing or malformed."""
    row = tomllib.loads(data.decode("utf-8")).get("app")
    if not isinstance(row, dict):
        return None
    version, ref, size = row.get("version"), row.get("ref"), row.get("size")
    if (not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,4}([.][0-9]{1,4}){1,3}", version)
            or not isinstance(ref, str) or not COMMIT.fullmatch(ref)):
        return None
    return AppRelease(version, ref, size if type(size) is int and size > 0 else None)


def metadata(data: bytes) -> tuple[int | None, date | None]:
    """Sequence number and expiry date a signed catalog carries; None when missing or malformed."""
    document = tomllib.loads(data.decode("utf-8"))
    sequence, expires = document.get("sequence"), document.get("expires")
    return (sequence if type(sequence) is int and sequence >= 1 else None,
            expires if type(expires) is date else None)
