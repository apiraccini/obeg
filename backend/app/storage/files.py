import threading
import uuid
from pathlib import Path

_locks: dict[Path, threading.Lock] = {}
_registry = threading.Lock()


def lock_for(path: Path) -> threading.Lock:
    """One lock per file across the process; hold it around every read-modify-write."""
    key = path.resolve()
    with _registry:
        return _locks.setdefault(key, threading.Lock())


def write_atomic(path: Path, data: str | bytes) -> None:
    """A crash or a concurrent reader never sees a half-written file."""
    tmp = path.with_name(f'{path.name}.{uuid.uuid4().hex}.tmp')
    if isinstance(data, str):
        tmp.write_text(data, encoding='utf-8')
    else:
        tmp.write_bytes(data)
    tmp.replace(path)
