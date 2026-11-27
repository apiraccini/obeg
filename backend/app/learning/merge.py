"""Apply one source's extraction to a Brand by source precedence (ADR 0003)."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.domain.brand import Brand, BrandDetails, BrandImage
from app.domain.design_system import Colour, DesignSystem, SourceTag
from app.learning.schema import Extraction, RoleColours, VoiceExtraction

RANK: dict[SourceTag, int] = {'document': 0, 'website': 1, 'brand_guideline': 2, 'correction': 3}


def outranks(new: SourceTag, old: SourceTag) -> bool:
    return RANK[new] >= RANK[old]


def merge(
    brand: Brand,
    extraction: Extraction,
    source: SourceTag,
    now: datetime,
    *,
    website_url: str | None = None,
    social_links: list[str] | None = None,
    images: list[BrandImage] | None = None,
    logo_id: str | None = None,
) -> Brand:
    """`images`, when given, replace the Brand images; a corrected logo keeps its image."""

    def put(current: dict[str, Any] | None, value: Any) -> dict[str, Any] | None:
        if value is None or value == [] or (isinstance(value, str) and not value.strip()):
            return current
        if current is not None and not outranks(source, current['source']):
            return current
        if isinstance(value, BaseModel):
            value = value.model_dump()
        return {'value': value, 'source': source, 'updated_at': now}

    ds = brand.design_system.model_dump()
    ds['theme'] = put(ds['theme'], extraction.theme)
    for role in RoleColours.model_fields:
        if new := put(ds['colours'].get(role), getattr(extraction.colours, role)):
            ds['colours'][role] = new
    for named in extraction.extra_colours:
        key = named.name.strip().lower()
        colour = Colour(hex=named.hex, usage_note=named.usage_note)
        if new := put(ds['extra_colours'].get(key), colour):
            ds['extra_colours'][key] = new
    for name in ('heading_font', 'body_font', 'button_style', 'imagery_note'):
        ds[name] = put(ds[name], getattr(extraction, name))
    for name in VoiceExtraction.model_fields:
        ds['voice'][name] = put(ds['voice'][name], getattr(extraction.voice, name))

    ds['logo'] = put(ds['logo'], logo_id)
    images = brand.images if images is None else images
    if ds['logo'] and ds['logo']['value'] not in {image.id for image in images}:
        logo_image = next((i for i in brand.images if i.id == ds['logo']['value']), None)
        if ds['logo']['source'] == 'correction' and logo_image:
            images = [*images, logo_image]
        else:
            ds['logo'] = None

    details = brand.details.model_dump()
    details['company_name'] = put(details['company_name'], extraction.company_name)
    details['postal_address'] = put(details['postal_address'], extraction.postal_address)
    details['footer_note'] = put(details['footer_note'], extraction.footer_note)
    details['unsubscribe_label'] = put(details['unsubscribe_label'], extraction.unsubscribe_label)
    details['website_url'] = put(details['website_url'], website_url)
    details['social_links'] = put(details['social_links'], social_links)

    return brand.model_copy(
        update={
            'design_system': DesignSystem.model_validate(ds),
            'details': BrandDetails.model_validate(details),
            'images': images,
        }
    )
