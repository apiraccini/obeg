"""Corrections by form: the user sets Design system fields (or Brand details) directly."""

from datetime import datetime
from typing import Any, get_args

from pydantic import ValidationError

from app.domain.brand import Brand, BrandDetails
from app.domain.design_system import ColourRole, DesignSystem, Voice

FONT_PATHS = ('heading_font', 'body_font')
SINGLE_FIELDS = {
    name for name in DesignSystem.model_fields if name not in ('colours', 'extra_colours', 'voice')
}
GROUPS: dict[str, set[str] | None] = {
    'colours': set(get_args(ColourRole.__value__)),
    'extra_colours': None,
    'voice': set(Voice.model_fields),
    'details': set(BrandDetails.model_fields),
}


class CorrectionError(ValueError):
    pass


def corrected(
    brand: Brand, changes: dict[str, Any], now: datetime, web_fonts: dict[str, str | None]
) -> Brand:
    """`changes` maps dotted paths (`colours.primary`, `voice.tone_words`, `details.postal_address`,
    `heading_font`...) to new values, each stamped as a Correction; a corrected font gets its
    family's URL from `web_fonts`, never one from the request."""
    if not changes:
        raise CorrectionError('No changes given.')
    ds = brand.design_system.model_dump(mode='json')
    details = brand.details.model_dump(mode='json')
    for path, value in changes.items():
        if value is None:
            raise CorrectionError(f'{path}: a Correction needs a value.')
        if path in FONT_PATHS and isinstance(value, dict):
            family = value.get('family', '')
            value = {
                **value,
                'web_font_url': web_fonts.get(family) if isinstance(family, str) else None,
            }
        stamped = {'value': value, 'source': 'correction', 'ref': 'you', 'updated_at': now}
        group, _, key = path.partition('.')
        keys = GROUPS.get(group, set())
        if not key and group in SINGLE_FIELDS:
            ds[group] = stamped
        elif key and group in GROUPS and (keys is None or key in keys):
            (details if group == 'details' else ds[group])[key] = stamped
        else:
            raise CorrectionError(f'{path}: not a field that can be corrected.')
    if (logo := changes.get('logo')) is not None and logo not in {i.id for i in brand.images}:
        raise CorrectionError(f'logo: "{logo}" is not a Brand image id.')
    try:
        return brand.model_copy(
            update={
                'design_system': DesignSystem.model_validate(ds),
                'details': BrandDetails.model_validate(details),
            }
        )
    except ValidationError as e:
        problems = [f'{".".join(map(str, err["loc"]))}: {err["msg"]}' for err in e.errors()]
        raise CorrectionError(' '.join(problems)) from None
