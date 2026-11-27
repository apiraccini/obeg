"""One headless Chromium shared by the app, started with it; every use gets a fresh context."""

import asyncio
import logging
import re
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace

from playwright.async_api import Browser, Page, Playwright, async_playwright
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeout

from app.config import get_settings
from app.readers.base import USER_AGENT, ReadError

MAX_DOM_BYTES = 5_000_000

log = logging.getLogger('obeg.browser')


# Clicks consent and close buttons, then hides what still covers the page and unlocks scrolling.
DISMISS_OVERLAYS = r"""() => {
  const words = new RegExp('^(' + [
    'accept( all)?( cookies)?', 'allow( all)?( cookies)?', 'i? ?agree', 'ok', 'got it',
    'accetta( tutti)?', 'accetto', '(tout )?accepter', '(alle )?akzeptieren', 'aceptar( todo)?',
    'close', 'chiudi', 'fermer', 'schlie(ss|\\u00df)en', '\\u00d7', '\\u2715', 'x',
  ].join('|') + ')$', 'i');
  let clicked = 0;
  for (const el of document.querySelectorAll('button, [role=button]')) {
    const label = (el.innerText || el.getAttribute('aria-label') || '').trim();
    if (label.length <= 30 && words.test(label) && el.offsetParent !== null) {
      el.click();
      clicked++;
    }
  }
  const area = innerWidth * innerHeight;
  for (const el of document.querySelectorAll('body *')) {
    const style = getComputedStyle(el);
    if (style.position !== 'fixed' && style.position !== 'sticky') continue;
    const box = el.getBoundingClientRect();
    if (box.width * box.height > area * 0.25 && !el.matches('header, nav, header *, nav *')) {
      el.style.setProperty('display', 'none', 'important');
    }
  }
  for (const el of [document.documentElement, document.body]) {
    el.style.setProperty('overflow', 'auto', 'important');
  }
  return clicked;
}"""


@dataclass(frozen=True)
class Box:
    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True)
class RenderedPage:
    screenshot: bytes
    html: str
    """The DOM after scripts ran."""
    url: str = ''
    """The final URL after redirects."""
    box: Box | None = None
    """The element shot, in page coordinates."""
    note: str | None = None


class SharedBrowser:
    """Launched on first use if the app did not start it; relaunched if it crashed."""

    def __init__(self) -> None:
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._lock = asyncio.Lock()

    async def __aenter__(self) -> SharedBrowser:
        try:
            await self.start()
        except ReadError as e:
            log.warning('%s', e)
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.stop()

    async def start(self) -> Browser:
        async with self._lock:
            if self._browser is not None and self._browser.is_connected():
                return self._browser
            try:
                if self._playwright is None:
                    self._playwright = await async_playwright().start()
                self._browser = await self._playwright.chromium.launch()
            except PlaywrightError as e:
                log.warning('browser launch failed: %s', e)
                raise ReadError('The browser could not start.') from e
            return self._browser

    async def stop(self) -> None:
        async with self._lock:
            try:
                if self._browser is not None:
                    await self._browser.close()
            finally:
                try:
                    if self._playwright is not None:
                        await self._playwright.stop()
                finally:
                    self._browser = self._playwright = None

    @asynccontextmanager
    async def page(
        self, window: tuple[int, int], *, javascript: bool = True
    ) -> AsyncGenerator[Page]:
        browser = await self.start()
        context = await browser.new_context(
            viewport={'width': window[0], 'height': window[1]},
            user_agent=USER_AGENT,
            java_script_enabled=javascript,
        )
        context.set_default_timeout(get_settings().browser_timeout_seconds * 1000)
        try:
            yield await context.new_page()
        finally:
            await context.close()


shared = SharedBrowser()


def load_error(error: PlaywrightError) -> ReadError:
    if isinstance(error, PlaywrightTimeout):
        timeout = get_settings().browser_timeout_seconds
        return ReadError(f'The website did not load within {timeout:g} s.')
    reason = re.search(r'net::\S+', error.message)
    return ReadError(
        f'The browser could not load the website ({reason.group(0) if reason else "error"}).'
    )


async def goto(page: Page, url: str) -> None:
    """Raises `ReadError` when the page fails to load or answers with an HTTP error."""
    try:
        response = await page.goto(url, wait_until='load')
    except PlaywrightError as e:
        raise load_error(e) from e
    if response is not None and response.status >= 400:
        raise ReadError(f'The browser could not load the website (HTTP {response.status}).')


async def snapshot(page: Page) -> RenderedPage:
    try:
        shot = await page.screenshot()
        html = await page.content()
    except PlaywrightError as e:
        raise load_error(e) from e
    return RenderedPage(screenshot=shot, html=html[:MAX_DOM_BYTES], url=page.url)


async def render_page(url: str, window: tuple[int, int] | None = None) -> RenderedPage:
    """The viewport at the load event, and the DOM after scripts ran."""
    async with shared.page(window or get_settings().website_window) as page:
        await goto(page, url)
        return await snapshot(page)


async def view_page(
    url: str, *, scroll_to: int | None = None, selector: str | None = None
) -> RenderedPage:
    """The page with overlays dismissed: the viewport, scrolled by `scroll_to` pixels, or the
    first element matching `selector`; a selector that matches nothing shows the viewport."""
    try:
        async with shared.page(get_settings().website_window) as page:
            await goto(page, url)
            try:
                await page.evaluate(DISMISS_OVERLAYS)
                await page.wait_for_timeout(300)
            except PlaywrightError as e:
                log.info('overlays not dismissed on %s: %s', url, e.message)
            if selector:
                try:
                    shot, box = await shoot_element(page, selector, transparent=False)
                except PlaywrightError, ReadError:
                    note = f'No visible element matches {selector!r}; this is the viewport.'
                    rendered = await snapshot(page)
                    return replace(rendered, note=note)
                html = await page.content()
                return RenderedPage(shot, html[:MAX_DOM_BYTES], url=page.url, box=box)
            if scroll_to:
                await page.evaluate('y => window.scrollTo(0, y)', scroll_to)
                await page.wait_for_timeout(300)
            return await snapshot(page)
    except PlaywrightError as e:
        raise load_error(e) from e


async def crop(url: str, selector: str) -> bytes:
    """A PNG of the first element matching `selector`, with a transparent background."""
    async with shared.page(get_settings().website_window) as page:
        await goto(page, url)
        try:
            await page.evaluate(DISMISS_OVERLAYS)
            shot, _ = await shoot_element(page, selector, transparent=True)
        except PlaywrightError as e:
            raise ReadError(f'No visible element matches {selector!r} on {url}.') from e
        return shot


async def shoot_element(page: Page, selector: str, *, transparent: bool) -> tuple[bytes, Box]:
    element = page.locator(selector).first
    timeout = 5000
    await element.scroll_into_view_if_needed(timeout=timeout)
    shot = await element.screenshot(timeout=timeout, omit_background=transparent)
    found = await element.bounding_box()
    if found is None or not found['width'] or not found['height']:
        raise ReadError(f'{selector!r} is not visible.')
    scroll_y = await page.evaluate('window.scrollY')
    box = Box(
        x=round(found['x']),
        y=round(found['y'] + scroll_y),
        width=round(found['width']),
        height=round(found['height']),
    )
    return shot, box


async def render_html(html: str, window: tuple[int, int]) -> RenderedPage:
    """Static HTML such as an email, with scripts off."""
    async with shared.page(window, javascript=False) as page:
        try:
            await page.set_content(html, wait_until='load')
        except PlaywrightError as e:
            raise load_error(e) from e
        return await snapshot(page)
