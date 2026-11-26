import uuid
from pathlib import Path
from typing import Protocol

from app.domain.brand import Brand


class BrandRepository(Protocol):
    def get(self, brand_id: str) -> Brand | None: ...

    def all(self) -> list[Brand]: ...

    def save(self, brand: Brand) -> None: ...


class JsonBrandRepository:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, brand_id: str) -> Path:
        return self.root / f'{brand_id}.json'

    def get(self, brand_id: str) -> Brand | None:
        path = self._path(brand_id)
        return Brand.model_validate_json(path.read_bytes()) if path.exists() else None

    def all(self) -> list[Brand]:
        brands = [Brand.model_validate_json(p.read_bytes()) for p in self.root.glob('*.json')]
        return sorted(brands, key=lambda b: b.name.lower())

    def save(self, brand: Brand) -> None:
        """Atomic: a crash or a concurrent save never leaves a half-written file."""
        tmp = self._path(brand.id).with_suffix(f'.{uuid.uuid4().hex}.tmp')
        tmp.write_text(brand.model_dump_json(indent=2))
        tmp.replace(self._path(brand.id))
