import asyncio
from dataclasses import dataclass, field

import httpx

from app.browser import Box, view_page
from app.readers.base import ReadError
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
    box: Box | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return self.page.text

    @property
    def screenshots(self) -> list[bytes]:
        return [self.screenshot] if self.screenshot else []


async def read_website(
    url: str,
    http: httpx.AsyncClient,
    *,
    scroll_to: int | None = None,
    selector: str | None = None,
) -> WebsiteReading:
    """When the browser fails (bot protection), the fetched HTML is read without a screenshot."""
    url = normalise_url(url)
    warnings: list[str] = []
    try:
        rendered = await view_page(url, scroll_to=scroll_to, selector=selector)
        html, final_url, box = rendered.html, rendered.url, rendered.box
        screenshot: bytes | None = rendered.screenshot
        if rendered.note:
            warnings.append(rendered.note)
    except ReadError as e:
        fetched = await fetch_page(url, http)
        html, final_url, screenshot, box = fetched.html, fetched.url, None, None
        warnings.append(f'{e} Read the page without a screenshot.')

    page = await asyncio.to_thread(parse_page, html, final_url or url)
    stylesheets = await fetch_stylesheets(page.stylesheet_urls, http)
    styles = await asyncio.to_thread(
        extract_style_hints, page.inline_css + stylesheets, page.stylesheet_urls, page.theme_color
    )
    return WebsiteReading(
        url=final_url or url,
        page=page,
        styles=styles,
        screenshot=screenshot,
        box=box,
        warnings=warnings,
    )
