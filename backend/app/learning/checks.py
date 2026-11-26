import re

import httpx

from app.config import get_settings
from app.domain.colour import contrast
from app.domain.design_system import ColourRole, DesignSystem
from app.readers.base import USER_AGENT

IMAGE_PATH = re.compile(r'\.(png|jpe?g|gif|webp)$', re.IGNORECASE)
GENERIC_TYPES = ('', 'application/octet-stream', 'binary/octet-stream')

# WCAG AA: 4.5:1 for body text, 3:1 for large or bold text such as button labels.
CONTRAST_PAIRS: list[tuple[ColourRole, ColourRole, float]] = [
    ('text', 'background', 4.5),
    ('button_text', 'button_background', 3.0),
]


def contrast_problems(before: DesignSystem, after: DesignSystem) -> list[str]:
    """Hard-to-read pairs, among those this source changed a colour of."""

    def hexes(ds: DesignSystem, roles: tuple[ColourRole, ColourRole]) -> tuple[str | None, ...]:
        return tuple(ds.colours[r].value.hex if r in ds.colours else None for r in roles)

    problems = []
    for fg, bg, minimum in CONTRAST_PAIRS:
        fg_hex, bg_hex = pair = hexes(after, (fg, bg))
        if fg_hex is None or bg_hex is None or pair == hexes(before, (fg, bg)):
            continue
        ratio = contrast(fg_hex, bg_hex)
        if ratio < minimum:
            problems.append(
                f'{fg} {fg_hex} on {bg} {bg_hex} has contrast {ratio:.1f}:1, below {minimum}:1.'
            )
    return problems


async def loads_as_image(url: str, client: httpx.AsyncClient) -> bool:
    """Some CDNs serve images as a generic binary type; the file extension decides then."""
    try:
        async with client.stream(
            'GET',
            url,
            headers={'User-Agent': USER_AGENT},
            follow_redirects=True,
            timeout=get_settings().image_check_timeout_seconds,
        ) as response:
            content_type = response.headers.get('content-type', '').split(';')[0].strip()
            is_image = content_type.startswith('image/') or (
                content_type in GENERIC_TYPES and IMAGE_PATH.search(response.url.path) is not None
            )
            return response.status_code < 400 and is_image
    except httpx.HTTPError, httpx.InvalidURL:
        return False
