import re
from datetime import UTC, datetime
from pathlib import Path

from app.domain.user import DEMO_USER_ID, User
from app.storage.files import lock_for, write_atomic

USER_ID = re.compile(r'^[a-z0-9][a-z0-9-]*$')


class UserExistsError(Exception):
    pass


class JsonUserRepository:
    """One JSON file per User in `root`; the Demo User always exists."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        if self.get(DEMO_USER_ID) is None:
            self._write(User(id=DEMO_USER_ID, name='Demo', created_at=datetime.now(UTC)))

    def get(self, user_id: str) -> User | None:
        if not USER_ID.fullmatch(user_id):
            return None
        path = self.root / f'{user_id}.json'
        return User.model_validate_json(path.read_bytes()) if path.exists() else None

    def all(self) -> list[User]:
        users = [User.model_validate_json(p.read_bytes()) for p in self.root.glob('*.json')]
        return sorted(users, key=lambda u: u.name.lower())

    def create(self, name: str) -> User:
        """The id is the name as a slug; `UserExistsError` if that User exists."""
        user_id = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-') or 'user'
        with lock_for(self.root / f'{user_id}.json'):
            if self.get(user_id) is not None:
                raise UserExistsError(user_id)
            user = User(id=user_id, name=name, created_at=datetime.now(UTC))
            self._write(user)
        return user

    def _write(self, user: User) -> None:
        write_atomic(self.root / f'{user.id}.json', user.model_dump_json(indent=2))
