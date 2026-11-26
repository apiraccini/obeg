import re
import uuid
from pathlib import Path

from app.domain.session import Session, SessionSummary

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

    def for_brand(self, brand_id: str) -> list[SessionSummary]:
        sessions = [Session.model_validate_json(p.read_bytes()) for p in self.root.glob('*.json')]
        return [
            SessionSummary(
                id=s.id,
                brand_id=s.brand_id,
                title=s.title,
                created_at=s.created_at,
                turns=len(s.turns),
            )
            for s in sorted(sessions, key=lambda s: s.created_at, reverse=True)
            if s.brand_id == brand_id
        ]

    def save(self, session: Session) -> None:
        """Atomic: a crash or a concurrent save never leaves a half-written file."""
        tmp = self._path(session.id).with_suffix(f'.{uuid.uuid4().hex}.tmp')
        tmp.write_text(session.model_dump_json(indent=2))
        tmp.replace(self._path(session.id))
