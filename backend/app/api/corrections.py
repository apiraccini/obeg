from datetime import UTC, datetime
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.api.brands import BUSY, get_brand
from app.api.deps import BrandsDep
from app.domain.brand import Brand
from app.learning.checks import contrast_problems
from app.learning.corrections import FONT_PATHS, CorrectionError, corrected
from app.learning.service import is_learning
from app.readers.fonts import google_font_url

router = APIRouter(prefix='/api/brands', tags=['brands'])


class Corrections(BaseModel):
    changes: dict[str, Any] = Field(
        description='New values by dotted path, e.g. {"colours.primary": {"hex": "#c8102e", '
        '"usage_note": "..."}, "voice.tone_words": ["bold"]}.'
    )


class Corrected(BaseModel):
    brand: Brand
    warnings: list[str]
    """Contrast problems the Correction introduced; it is saved anyway."""


@router.patch('/{brand_id}/design-system')
async def correct(
    new: Corrections, brand: Annotated[Brand, Depends(get_brand)], repo: BrandsDep
) -> Corrected:
    if is_learning(brand.id):
        raise HTTPException(status.HTTP_409_CONFLICT, BUSY)
    now = datetime.now(UTC)
    families = {
        family
        for path in FONT_PATHS
        if isinstance(value := new.changes.get(path), dict)
        and isinstance(family := value.get('family'), str)
    }
    async with httpx.AsyncClient() as http:
        web_fonts = {family: await google_font_url(family, http) for family in families}
    if is_learning(brand.id):
        raise HTTPException(status.HTTP_409_CONFLICT, BUSY)
    try:
        saved = repo.update(brand.id, lambda stored: corrected(stored, new.changes, now, web_fonts))
    except CorrectionError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
    return Corrected(
        brand=saved, warnings=contrast_problems(brand.design_system, saved.design_system)
    )
