"""What a Setup Turn's agent works on: the Brand sources it can read and its running state."""

from dataclasses import dataclass, field
from datetime import datetime

import httpx

from app.domain.brand import Brand
from app.domain.design_system import SourceKind
from app.learning.changes import Write
from app.readers.document import DocumentReading
from app.readers.page import ImageCandidate
from app.storage.brand_files import BrandFiles

YOU = 'you'
"""The `ref` of what the user said in the Setup chat."""


@dataclass
class Source:
    """A Brand source this Turn can read."""

    kind: SourceKind
    ref: str
    """The website URL, or the file name."""
    new: bool
    data: bytes | None = None
    """A new upload; stored ones are read from the Brand folder."""
    pages: int | None = None
    preview: str = ''
    read: bool = False
    error: str | None = None
    rejected: bool = False

    @property
    def is_website(self) -> bool:
        return self.kind == 'website'


@dataclass
class LearnState:
    brand: Brand
    """The Brand as this Turn's writes leave it; saved only when the Turn completes."""
    sources: list[Source]
    message: str
    files: BrandFiles
    http: httpx.AsyncClient
    now: datetime
    before: Brand = field(init=False)
    writes: list[Write] = field(default_factory=list)
    read_refs: dict[str, Source] = field(default_factory=dict)
    viewed: set[str] = field(default_factory=set)
    """Pages viewed beyond the homepages."""
    candidates: dict[str, tuple[str, ImageCandidate]] = field(default_factory=dict)
    """Image candidates by URL, with the page they were seen on."""
    documents: dict[str, DocumentReading] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.before = self.brand

    @property
    def changed(self) -> list[str]:
        return list(dict.fromkeys(w.path for w in self.writes))

    def source_of(self, ref: str) -> Source | None:
        return next((s for s in self.sources if s.ref == ref), None)
