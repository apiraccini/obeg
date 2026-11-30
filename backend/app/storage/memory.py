from dataclasses import dataclass
from pathlib import Path

from app.config import get_settings
from app.domain.memory import capped, edited
from app.storage.brands import JsonBrandRepository
from app.storage.files import lock_for, write_atomic


class MemoryRepository:
    """Each Brand's Memory as `memory.md` in its folder."""

    def __init__(self, brands: JsonBrandRepository, max_chars: int) -> None:
        self.brands = brands
        self.max_chars = max_chars

    def _path(self, brand_id: str) -> Path:
        return self.brands.folder(brand_id) / 'memory.md'

    def get(self, brand_id: str) -> str:
        path = self._path(brand_id)
        return path.read_text(encoding='utf-8') if path.exists() else ''

    def put(self, brand_id: str, text: str) -> str:
        path = self._path(brand_id)
        text = capped(text, self.max_chars)
        with lock_for(path):
            write_atomic(path, text)
        return text

    def edit(self, brand_id: str, old: str, new: str) -> str:
        path = self._path(brand_id)
        with lock_for(path):
            text = edited(self.get(brand_id), old, new, self.max_chars)
            write_atomic(path, text)
        return text

    def of(self, brand_id: str) -> BrandMemory:
        return BrandMemory(self, brand_id)


@dataclass
class BrandMemory:
    repo: MemoryRepository
    brand_id: str

    def get(self) -> str:
        return self.repo.get(self.brand_id)

    def edit(self, old: str, new: str) -> str:
        return self.repo.edit(self.brand_id, old, new)


def memories_of(brands: JsonBrandRepository) -> MemoryRepository:
    return MemoryRepository(brands, get_settings().memory_max_chars)
