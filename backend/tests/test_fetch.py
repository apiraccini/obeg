from collections.abc import Callable

import httpx
import pytest

from app.readers.base import ReadError
from app.readers.fetch import MAX_PAGE_BYTES, fetch_page, normalise_url

pytestmark = pytest.mark.anyio

type Handler = Callable[[httpx.Request], httpx.Response]

HTML = {'content-type': 'text/html; charset=utf-8'}


async def fetch(url: str, handler: Handler) -> tuple[str, str]:
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        page = await fetch_page(url, client)
    return page.url, page.html


@pytest.mark.parametrize(
    ('typed', 'url'),
    [('  allbirds.com ', 'https://allbirds.com'), ('http://shop.test/it', 'http://shop.test/it')],
)
def test_typed_urls_are_normalised(typed: str, url: str) -> None:
    assert normalise_url(typed) == url


@pytest.mark.parametrize(
    'url', ['file:///etc/passwd', 'ftp://example.com', 'https://', 'http://[::1']
)
def test_non_web_urls_are_rejected(url: str) -> None:
    with pytest.raises(ReadError, match='is not a website address'):
        normalise_url(url)


async def test_follows_redirects_and_keeps_the_final_url() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/':
            return httpx.Response(301, headers={'location': 'https://shop.test/it/'})
        assert request.headers['user-agent'].startswith('Mozilla/5.0')
        return httpx.Response(200, headers=HTML, text='<h1>Ciao</h1>')

    assert await fetch('https://shop.test/', handler) == ('https://shop.test/it/', '<h1>Ciao</h1>')


@pytest.mark.parametrize(('charset', 'encoding'), [('latin-1', 'latin-1'), ('klingon', 'utf-8')])
async def test_the_declared_charset_is_used_when_known(charset: str, encoding: str) -> None:
    body = '<p>Caffè</p>'.encode(encoding)
    response = httpx.Response(200, headers={'content-type': f'text/html; charset={charset}'})
    response = httpx.Response(200, headers=response.headers, content=body)
    assert await fetch('https://shop.test/', lambda request: response) == (
        'https://shop.test/',
        '<p>Caffè</p>',
    )


@pytest.mark.parametrize(
    ('response', 'message'),
    [
        (httpx.Response(403, headers=HTML), 'error 403'),
        (httpx.Response(200, headers={'content-type': 'application/pdf'}), 'not a web page'),
        (httpx.Response(200, headers=HTML, content=b'x' * (MAX_PAGE_BYTES + 1)), 'over 5 MB'),
        (httpx.Response(301, headers={'location': 'https://shop.test/'}), 'redirects in a loop'),
    ],
)
async def test_bad_responses_raise_read_error(response: httpx.Response, message: str) -> None:
    with pytest.raises(ReadError, match=message):
        await fetch('https://shop.test/', lambda request: response)


@pytest.mark.parametrize(
    ('error', 'message'),
    [
        (httpx.ConnectTimeout('slow'), 'more than 15 s'),
        (httpx.ConnectError('dns'), r'Could not reach the website \(ConnectError\)'),
    ],
)
async def test_network_errors_raise_read_error(error: httpx.HTTPError, message: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise error

    with pytest.raises(ReadError, match=message):
        await fetch('https://shop.test/', handler)
