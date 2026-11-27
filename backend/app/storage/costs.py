from pathlib import Path

from pydantic import ValidationError

from app.domain.cost import CostEntry
from app.storage.files import lock_for


class CostLog:
    """Append-only JSON Lines; never rewritten."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = lock_for(path)

    def append(self, entry: CostEntry) -> None:
        with self._lock, self.path.open('a', encoding='utf-8') as file:
            file.write(entry.model_dump_json() + '\n')

    def entries(
        self, *, brand_id: str | None = None, session_id: str | None = None, kind: str | None = None
    ) -> list[CostEntry]:
        if not self.path.exists():
            return []
        with self._lock:
            lines = self.path.read_text(encoding='utf-8').splitlines()
        return [
            e
            for e in map(parse, lines)
            if e is not None
            if (brand_id is None or e.brand_id == brand_id)
            and (session_id is None or e.session_id == session_id)
            and (kind is None or e.kind == kind)
        ]


def parse(line: str) -> CostEntry | None:
    """None for a torn line, e.g. from a crash mid-write."""
    try:
        return CostEntry.model_validate_json(line)
    except ValidationError:
        return None
