from collections.abc import Callable

import httpx
import pytest

from app.readers import website
from app.readers.base import ReadError
from app.readers.browser import RenderedPage

pytestmark = pytest.mark.anyio

type Handler = Callable[[httpx.Request], httpx.Response]

RAW_HTML = '<html><head><link rel="stylesheet" href="/theme.css"></head><body></body></html>'
RENDERED_HTML = RAW_HTML.replace('<body></body>', '<body><h1>Built by JS</h1></body>')


def site(request: httpx.Request) -> httpx.Response:
    if request.url.path == '/theme.css':
        return httpx.Response(200, text=':root { --color-primary: #c8102e; }')
    if request.url.path == '/':
        return httpx.Response(301, headers={'location': 'https://shop.test/it/'})
    return httpx.Response(200, headers={'content-type': 'text/html'}, text=RAW_HTML)


async def read(
    url: str,
    render_result: RenderedPage | Exception,
    monkeypatch: pytest.MonkeyPatch,
    handler: Handler = site,
) -> website.WebsiteReading:
    async def render(url: str) -> RenderedPage:
        if isinstance(render_result, Exception):
            raise render_result
        return render_result

    monkeypatch.setattr(website, 'render_page', render)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        return await website.read_website(url, http)


async def test_rendered_html_is_preferred_and_styles_are_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rendered = RenderedPage(screenshot=b'png', html=RENDERED_HTML)
    reading = await read('shop.test', rendered, monkeypatch)
    assert reading.url == 'https://shop.test/it/'
    assert reading.text == '# Built by JS'
    assert reading.styles.colour_variables == [('--color-primary', '#c8102e')]
    assert (reading.screenshots, reading.warnings) == ([b'png'], [])


async def test_a_browser_failure_falls_back_to_the_fetched_html(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    blocked = ReadError('The browser could not load the website (blocked).')
    reading = await read('https://shop.test/it/', blocked, monkeypatch)
    assert (reading.text, reading.screenshots) == ('', [])
    assert reading.warnings == [f'{blocked} Read the page without a screenshot.']


@pytest.mark.parametrize(
    ('render_result', 'handler', 'error'),
    [
        (RenderedPage(b'png', RENDERED_HTML), lambda request: httpx.Response(404), ReadError),
        (RuntimeError('bug'), site, RuntimeError),
    ],
    ids=['fetch fails', 'browser bug'],
)
async def test_other_failures_fail_the_read(
    monkeypatch: pytest.MonkeyPatch,
    render_result: RenderedPage | Exception,
    handler: Handler,
    error: type[Exception],
) -> None:
    with pytest.raises(error):
        await read('https://shop.test/', render_result, monkeypatch, handler)
