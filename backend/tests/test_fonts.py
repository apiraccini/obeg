import httpx
import pytest

from app.domain.design_system import Font
from app.readers import fonts
from app.readers.fonts import google_font_url, with_web_font

pytestmark = pytest.mark.anyio

CSS_URL = 'https://fonts.googleapis.com/css2?family=Bebas+Neue&display=swap'


@pytest.mark.parametrize(
    ('status', 'content_type', 'expected'),
    [(200, 'text/css; charset=utf-8', CSS_URL), (400, 'text/html', None), (200, 'text/html', None)],
)
async def test_a_family_google_serves_gets_its_stylesheet(
    status: int, content_type: str, expected: str | None
) -> None:
    def google(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == CSS_URL
        return httpx.Response(status, headers={'content-type': content_type})

    async with httpx.AsyncClient(transport=httpx.MockTransport(google)) as http:
        assert await google_font_url('Bebas Neue', http) == expected


async def test_an_unreachable_google_means_no_stylesheet() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError('down')

    async with httpx.AsyncClient(transport=httpx.MockTransport(down)) as http:
        assert await google_font_url('Bebas Neue', http) is None


async def test_fonts_get_their_stylesheet_only_from_google(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def lookup(family: str, http: object) -> str | None:
        return CSS_URL if family == 'Bebas Neue' else None

    monkeypatch.setattr(fonts, 'google_font_url', lookup)
    injected = Font(family='Acumin Pro', fallback='Arial', web_font_url='https://x.test/a.css')
    async with httpx.AsyncClient() as http:
        google = await with_web_font(Font(family='Bebas Neue', fallback='Arial'), http)
        other = await with_web_font(injected, http)
    assert google and google.web_font_url == CSS_URL
    assert other and other.web_font_url is None


def test_the_model_never_sees_the_stylesheet_field() -> None:
    assert 'web_font_url' not in Font.model_json_schema()['properties']
