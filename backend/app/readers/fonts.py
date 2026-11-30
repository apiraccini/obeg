import httpx

from app.config import get_settings
from app.domain.design_system import Font

GOOGLE_FONTS_CSS = 'https://fonts.googleapis.com/css2'


async def google_font_url(family: str, http: httpx.AsyncClient) -> str | None:
    """The Google Fonts stylesheet for `family`, if Google serves that family."""
    url = str(httpx.URL(GOOGLE_FONTS_CSS, params={'family': family, 'display': 'swap'}))
    try:
        response = await http.get(url, timeout=get_settings().fetch_timeout_seconds)
    except httpx.HTTPError:
        return None
    is_css = response.headers.get('content-type', '').startswith('text/css')
    return url if response.status_code == 200 and is_css else None


async def with_web_font(font: Font | None, http: httpx.AsyncClient) -> Font | None:
    """Always asks Google, so a stale or model-written URL never reaches the email."""
    if font is None:
        return font
    return font.model_copy(update={'web_font_url': await google_font_url(font.family, http)})
