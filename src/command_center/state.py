import json
import threading

from .paths import state_dir
from .storage import atomic_write


_PENDING: dict = {}
_PENDING_LOCK = threading.Lock()
_DIRTY = False


def preferences() -> dict:
    try:
        document = json.loads((state_dir() / "state.json").read_bytes())
        return document if isinstance(document, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def _stored() -> set[str] | None:
    ids = preferences().get("seen")
    if isinstance(ids, list) and all(isinstance(item, str) for item in ids):
        return set(ids)
    return None


def read_seen(current) -> set[str]:
    seen = _stored()
    if seen is None:
        seen = set(current)
        mark_seen(seen)
    return seen


def mark_seen(ids) -> None:
    save(seen=sorted((_stored() or set()).union(ids)))


def _queue_save(**values) -> None:
    global _DIRTY
    with _PENDING_LOCK:
        _PENDING.update(values)
        _DIRTY = True


def save(**values) -> None:
    """Immediate save (for mark_seen which needs to persist seen modules)."""
    data = json.dumps({**preferences(), **values}).encode()
    try:
        atomic_write(state_dir() / "state.json", data)
    except OSError:
        pass


def queue_save(**values) -> None:
    """Queue a save operation to be flushed on shutdown."""
    _queue_save(**values)


def flush() -> None:
    """Write all pending changes to disk. Call on shutdown."""
    global _DIRTY
    with _PENDING_LOCK:
        if not _DIRTY or not _PENDING:
            return
        pending = _PENDING.copy()
        _PENDING.clear()
        _DIRTY = False
    try:
        data = json.dumps({**preferences(), **pending}).encode()
        atomic_write(state_dir() / "state.json", data)
    except OSError:
        pass
