from datetime import datetime
from typing import Literal

from pydantic import BaseModel, HttpUrl

from app.domain.design_system import DesignSystem, Sourced, SourceKind


class BrandDetails(BaseModel):
    company_name: Sourced[str] | None = None
    postal_address: Sourced[str] | None = None
    website_url: Sourced[HttpUrl] | None = None
    social_links: Sourced[list[HttpUrl]] | None = None
    footer_note: Sourced[str] | None = None
    """The footer's "You are receiving this email from…" line, in the Brand's language."""
    unsubscribe_label: Sourced[str] | None = None


class BrandImage(BaseModel):
    id: str
    url: HttpUrl
    label: str
    alt_text: str


class BrandSource(BaseModel):
    kind: SourceKind
    ref: str
    """The URL, or the uploaded file's name."""
    learned_at: datetime
    status: Literal['learned', 'failed']
    error: str | None = None


class Brand(BaseModel):
    id: str
    name: str
    created_at: datetime
    details: BrandDetails = BrandDetails()
    images: list[BrandImage] = []
    sources: list[BrandSource] = []
    design_system: DesignSystem = DesignSystem()
