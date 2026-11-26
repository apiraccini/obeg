import asyncio
from dataclasses import dataclass, field

import httpx

from app.readers.base import ReadError
from app.readers.browser import render_page
from app.readers.fetch import fetch_page, fetch_stylesheets, normalise_url
from app.readers.page import ParsedPage, parse_page
from app.readers.styles import StyleHints, extract_style_hints


@dataclass(frozen=True)
class WebsiteReading:
    url: str
    """The final URL after redirects."""
    page: ParsedPage
    styles: StyleHints
    screenshot: bytes | None
    warnings: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return self.page.text

    @property
    def screenshots(self) -> list[bytes]:
        return [self.screenshot] if self.screenshot else []


async def read_website(url: str, http: httpx.AsyncClient) -> WebsiteReading:
    """The HTTP fetch must succeed; when Chrome fails, the fetched HTML is read instead."""
    url = normalise_url(url)
    fetched, rendered = await asyncio.gather(
        fetch_page(url, http), render_page(url), return_exceptions=True
    )
    if isinstance(fetched, BaseException):
        raise fetched
    warnings: list[str] = []
    if isinstance(rendered, ReadError):
        warnings.append(f'{rendered} Read the page without a screenshot.')
        rendered = None
    elif isinstance(rendered, BaseException):
        raise rendered

    html = rendered.html if rendered else fetched.html
    page = await asyncio.to_thread(parse_page, html, fetched.url)
    stylesheets = await fetch_stylesheets(page.stylesheet_urls, http)
    styles = await asyncio.to_thread(
        extract_style_hints, page.inline_css + stylesheets, page.stylesheet_urls, page.theme_color
    )
    return WebsiteReading(
        url=fetched.url,
        page=page,
        styles=styles,
        screenshot=rendered.screenshot if rendered else None,
        warnings=warnings,
    )
