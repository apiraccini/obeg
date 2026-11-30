"""The Brand folder's other files: the Setup chat, uploaded Brand sources and cropped images."""

import hashlib
import re
from pathlib import Path

from app.domain.setup import SetupChat, SetupTurn
from app.storage.brands import JsonBrandRepository
from app.storage.files import lock_for, write_atomic

IMAGE_ID = re.compile(r'^img-[0-9a-f]{8}$')


class BrandFiles:
    def __init__(self, brands: JsonBrandRepository) -> None:
        self.brands = brands

    def _setup_path(self, brand_id: str) -> Path:
        return self.brands.folder(brand_id) / 'setup.json'

    def setup_chat(self, brand_id: str) -> SetupChat:
        path = self._setup_path(brand_id)
        return SetupChat.model_validate_json(path.read_bytes()) if path.exists() else SetupChat()

    def add_setup_turn(self, brand_id: str, turn: SetupTurn) -> SetupChat:
        path = self._setup_path(brand_id)
        with lock_for(path):
            chat = self.setup_chat(brand_id)
            chat = chat.model_copy(update={'turns': [*chat.turns, turn]})
            write_atomic(path, chat.model_dump_json(indent=2))
        return chat

    def _source_path(self, brand_id: str, name: str) -> Path:
        """Named by a hash, so an upload's name never becomes a path."""
        digest = hashlib.sha1(name.encode()).hexdigest()[:16]
        return self.brands.folder(brand_id) / 'sources' / f'{digest}{Path(name).suffix.lower()}'

    def save_source(self, brand_id: str, name: str, data: bytes) -> None:
        path = self._source_path(brand_id, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(path, data)

    def delete_source(self, brand_id: str, name: str) -> None:
        self._source_path(brand_id, name).unlink(missing_ok=True)

    def source(self, brand_id: str, name: str) -> bytes | None:
        path = self._source_path(brand_id, name)
        return path.read_bytes() if path.exists() else None

    def image_path(self, brand_id: str, image_id: str) -> Path:
        if not IMAGE_ID.fullmatch(image_id):
            raise ValueError(f'Not an image id: {image_id!r}')
        return self.brands.folder(brand_id) / 'images' / f'{image_id}.png'

    def save_image(self, brand_id: str, image_id: str, png: bytes) -> None:
        path = self.image_path(brand_id, image_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(path, png)

    def image(self, brand_id: str, image_id: str) -> bytes | None:
        try:
            path = self.image_path(brand_id, image_id)
        except ValueError:
            return None
        return path.read_bytes() if path.exists() else None

    def prune_images(self, brand_id: str, keep: set[str]) -> None:
        """Deletes crops no longer in the Brand, such as those of a rolled-back Turn."""
        for path in (self.brands.folder(brand_id) / 'images').glob('*.png'):
            if path.stem not in keep:
                path.unlink(missing_ok=True)
