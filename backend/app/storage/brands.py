import re
from collections.abc import Callable
from pathlib import Path

from app.domain.brand import Brand
from app.storage.files import lock_for, write_atomic

BRAND_ID = re.compile(r'^[a-z0-9][a-z0-9-]*$')


class JsonBrandRepository:
    """One folder per Brand in `root`: `<id>/brand.json` plus the Brand's other files."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self._migrate()

    def _migrate(self) -> None:
        """Moves the old flat `<id>.json` files into their folder."""
        for old in self.root.glob('*.json'):
            if not BRAND_ID.fullmatch(old.stem):
                continue
            new = self.root / old.stem / 'brand.json'
            if not new.exists():
                new.parent.mkdir(exist_ok=True)
                old.replace(new)

    def folder(self, brand_id: str) -> Path:
        if not BRAND_ID.fullmatch(brand_id):
            raise ValueError(f'Not a Brand id: {brand_id!r}')
        return self.root / brand_id

    def _path(self, brand_id: str) -> Path:
        return self.folder(brand_id) / 'brand.json'

    def _read(self, path: Path) -> Brand | None:
        return Brand.model_validate_json(path.read_bytes()) if path.exists() else None

    def get(self, brand_id: str) -> Brand | None:
        if not BRAND_ID.fullmatch(brand_id):
            return None
        return self._read(self._path(brand_id))

    def all(self) -> list[Brand]:
        brands = [Brand.model_validate_json(p.read_bytes()) for p in self.root.glob('*/brand.json')]
        return sorted(brands, key=lambda b: b.name.lower())

    def save(self, brand: Brand) -> None:
        path = self._path(brand.id)
        path.parent.mkdir(exist_ok=True)
        with lock_for(path):
            write_atomic(path, brand.model_dump_json(indent=2))

    def update(self, brand_id: str, change: Callable[[Brand], Brand]) -> Brand:
        """Read-modify-write under the file lock; `KeyError` for an unknown Brand."""
        path = self._path(brand_id)
        with lock_for(path):
            if (brand := self._read(path)) is None:
                raise KeyError(brand_id)
            changed = change(brand)
            write_atomic(path, changed.model_dump_json(indent=2))
        return changed
