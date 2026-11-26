import asyncio
from dataclasses import dataclass

import httpx

from app.config import get_settings
from app.readers.base import USER_AGENT, ReadError

MAX_PAGE_BYTES = 5_000_000
MAX_STYLESHEETS = 5
MAX_STYLESHEET_BYTES = 500_000
HTML_TYPES = ('text/html', 'application/xhtml+xml')


@dataclass(frozen=True)
class FetchedPage:
    url: str
    """The final URL after redirects."""
    html: str


class TooLargeError(Exception):
    pass


def normalise_url(url: str) -> str:
    url = url.strip()
    if '://' not in url:
        url = f'https://{url}'
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL:
        parsed = None
    if parsed is None or parsed.scheme not in ('http', 'https') or not parsed.host:
        raise ReadError(f'"{url}" is not a website address; use one starting with https://.')
    return url


def decode(body: bytes, charset: str | None) -> str:
    try:
        return body.decode(charset or 'utf-8', 'replace')
    except LookupError:
        return body.decode('utf-8', 'replace')


async def read_body(response: httpx.Response, max_bytes: int) -> str:
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body += chunk
        if len(body) > max_bytes:
            raise TooLargeError
    return decode(bytes(body), response.charset_encoding)


async def fetch_page(url: str, client: httpx.AsyncClient) -> FetchedPage:
    url = normalise_url(url)
    try:
        async with client.stream(
            'GET',
            url,
            headers={'User-Agent': USER_AGENT, 'Accept': 'text/html,*/*;q=0.8'},
            follow_redirects=True,
            timeout=get_settings().fetch_timeout_seconds,
        ) as response:
            if response.status_code >= 400:
                raise ReadError(f'The website answered with error {response.status_code}.')
            content_type = response.headers.get('content-type', '').split(';')[0].strip()
            if content_type not in HTML_TYPES:
                raise ReadError(f'The address is not a web page (it returned {content_type}).')
            html = await read_body(response, MAX_PAGE_BYTES)
            return FetchedPage(url=str(response.url), html=html)
    except TooLargeError as e:
        raise ReadError(f'The page is over {MAX_PAGE_BYTES // 1_000_000} MB.') from e
    except httpx.TimeoutException as e:
        seconds = get_settings().fetch_timeout_seconds
        raise ReadError(f'The website took more than {seconds:g} s to answer.') from e
    except httpx.TooManyRedirects as e:
        raise ReadError('The website redirects in a loop.') from e
    except httpx.HTTPError as e:
        raise ReadError(f'Could not reach the website ({type(e).__name__}).') from e


async def fetch_stylesheets(urls: list[str], client: httpx.AsyncClient) -> list[str]:
    """Google Fonts links are skipped: their family names are read from the URL itself."""
    urls = [url for url in urls if 'fonts.googleapis.com' not in url][:MAX_STYLESHEETS]
    results = await asyncio.gather(*(fetch_stylesheet(url, client) for url in urls))
    return [css for css in results if css]


async def fetch_stylesheet(url: str, client: httpx.AsyncClient) -> str | None:
    try:
        async with client.stream(
            'GET',
            url,
            headers={'User-Agent': USER_AGENT},
            follow_redirects=True,
            timeout=get_settings().fetch_timeout_seconds,
        ) as response:
            if response.status_code >= 400:
                return None
            return await read_body(response, MAX_STYLESHEET_BYTES)
    except TooLargeError, httpx.HTTPError:
        return None
