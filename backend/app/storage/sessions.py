import re
import uuid
from collections.abc import Callable
from pathlib import Path

from app.domain.session import Session, SessionSummary
from app.storage.files import lock_for, write_atomic

SESSION_ID = re.compile(r'^[0-9a-f]{12}$')


class JsonSessionRepository:
    """One JSON file per Session in `root`."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def new_id() -> str:
        return uuid.uuid4().hex[:12]

    def _path(self, session_id: str) -> Path:
        if not SESSION_ID.match(session_id):
            raise ValueError(f'Not a Session id: {session_id!r}')
        return self.root / f'{session_id}.json'

    def get(self, session_id: str) -> Session | None:
        if not SESSION_ID.match(session_id):
            return None
        path = self._path(session_id)
        return Session.model_validate_json(path.read_bytes()) if path.exists() else None

    def for_brand(self, brand_id: str, user_id: str) -> list[SessionSummary]:
        sessions = [Session.model_validate_json(p.read_bytes()) for p in self.root.glob('*.json')]
        return [
            SessionSummary(
                id=s.id,
                brand_id=s.brand_id,
                user_id=s.user_id,
                title=s.title,
                created_at=s.created_at,
                turns=len(s.turns),
            )
            for s in sorted(sessions, key=lambda s: s.created_at, reverse=True)
            if s.brand_id == brand_id and s.user_id == user_id
        ]

    def save(self, session: Session) -> None:
        path = self._path(session.id)
        with lock_for(path):
            write_atomic(path, session.model_dump_json(indent=2))

    def update(self, session_id: str, change: Callable[[Session], Session]) -> Session:
        """Read-modify-write under the file lock; `KeyError` for an unknown Session."""
        path = self._path(session_id)
        with lock_for(path):
            if not path.exists():
                raise KeyError(session_id)
            changed = change(Session.model_validate_json(path.read_bytes()))
            write_atomic(path, changed.model_dump_json(indent=2))
        return changed
