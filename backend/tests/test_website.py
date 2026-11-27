from collections.abc import Callable

import httpx
import pytest

from app.browser import Box, RenderedPage
from app.readers import website
from app.readers.base import ReadError

pytestmark = pytest.mark.anyio

type Handler = Callable[[httpx.Request], httpx.Response]

RAW_HTML = '<html><head><link rel="stylesheet" href="/theme.css"></head><body></body></html>'
RENDERED_HTML = RAW_HTML.replace('<body></body>', '<body><h1>Built by JS</h1></body>')
BLOCKED = ReadError('The browser could not load the website (HTTP 403).')


def site(request: httpx.Request) -> httpx.Response:
    if request.url.path == '/theme.css':
        return httpx.Response(200, text=':root { --color-primary: #c8102e; }')
    if request.url.path == '/':
        return httpx.Response(301, headers={'location': 'https://shop.test/it/'})
    return httpx.Response(200, headers={'content-type': 'text/html'}, text=RAW_HTML)


async def read(
    url: str,
    viewed: RenderedPage | Exception,
    monkeypatch: pytest.MonkeyPatch,
    handler: Handler = site,
) -> website.WebsiteReading:
    async def view_page(
        url: str, *, scroll_to: int | None = None, selector: str | None = None
    ) -> RenderedPage:
        if isinstance(viewed, Exception):
            raise viewed
        return viewed

    monkeypatch.setattr(website, 'view_page', view_page)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        return await website.read_website(url, http, selector='#logo')


async def test_the_browser_view_is_read_with_its_styles(monkeypatch: pytest.MonkeyPatch) -> None:
    box = Box(x=0, y=10, width=100, height=40)
    viewed = RenderedPage(b'png', RENDERED_HTML, url='https://shop.test/it/', box=box, note='No.')
    reading = await read('shop.test', viewed, monkeypatch)
    assert (reading.url, reading.text, reading.box) == (
        'https://shop.test/it/',
        '# Built by JS',
        box,
    )
    assert reading.styles.colour_variables == [('--color-primary', '#c8102e')]
    assert (reading.screenshots, reading.warnings) == ([b'png'], ['No.'])


async def test_a_browser_failure_falls_back_to_the_fetched_html(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reading = await read('https://shop.test/', BLOCKED, monkeypatch)
    assert (reading.url, reading.text, reading.screenshots) == ('https://shop.test/it/', '', [])
    assert reading.warnings == [f'{BLOCKED} Read the page without a screenshot.']


@pytest.mark.parametrize(
    ('viewed', 'handler', 'error'),
    [
        (BLOCKED, lambda request: httpx.Response(404), ReadError),
        (RuntimeError('bug'), site, RuntimeError),
    ],
    ids=['both fail', 'browser bug'],
)
async def test_other_failures_fail_the_read(
    monkeypatch: pytest.MonkeyPatch,
    viewed: Exception,
    handler: Handler,
    error: type[Exception],
) -> None:
    with pytest.raises(error):
        await read('https://shop.test/', viewed, monkeypatch, handler)
