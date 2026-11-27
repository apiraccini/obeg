import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeout

from app import browser
from app.readers.base import ReadError
from tests.helpers import real_browser

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(
    ('error', 'message'),
    [
        (PlaywrightTimeout('Timeout 30000ms exceeded.'), 'did not load within 30 s'),
        (
            PlaywrightError('net::ERR_NAME_NOT_RESOLVED at https://x.test/'),
            '(net::ERR_NAME_NOT_RESOLVED)',
        ),
        (PlaywrightError('Target page, context or browser has been closed'), '(error)'),
    ],
    ids=['timeout', 'network', 'other'],
)
def test_load_errors_are_worded_for_the_user(error: PlaywrightError, message: str) -> None:
    assert message in str(browser.load_error(error))


async def test_a_browser_that_cannot_launch_is_a_read_error_and_the_app_still_starts() -> None:
    async with browser.shared:
        with pytest.raises(ReadError, match='could not start'):
            await browser.render_page('https://acme.test/')


class Site(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        status = 404 if self.path == '/missing' else 200
        self.send_response(status)
        self.send_header('content-type', 'text/html')
        self.end_headers()
        self.wfile.write(b'<p>Not here</p>' if status == 404 else b'<p>Hi</p>')

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def site() -> Iterator[str]:
    server = ThreadingHTTPServer(('127.0.0.1', 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{server.server_port}'
    server.shutdown()


@real_browser
async def test_real_browser_renders_the_window_and_the_dom_after_scripts(tmp_path: Path) -> None:
    page = tmp_path / 'page.html'
    page.write_text('<p id="p">static</p><script>p.textContent = "ran" + "-js"</script>')
    rendered = await browser.render_page(page.as_uri(), window=(400, 300))
    assert rendered.screenshot[16:24] == (400).to_bytes(4) + (300).to_bytes(4)
    assert 'ran-js' in rendered.html


@real_browser
async def test_real_browser_renders_html_without_scripts() -> None:
    html = '<p id="p">static</p><script>p.textContent = "ran" + "-js"</script>'
    rendered = await browser.render_html(html, window=(320, 200))
    assert rendered.screenshot.startswith(b'\x89PNG')
    assert '<p id="p">static</p>' in rendered.html


@real_browser
@pytest.mark.parametrize(
    ('path', 'reason'),
    [('/missing', 'HTTP 404'), (None, 'net::ERR_')],
    ids=['http error', 'network error'],
)
async def test_real_browser_load_failures_say_why(site: str, path: str | None, reason: str) -> None:
    url = f'{site}{path}' if path else 'http://127.0.0.1:9/'
    with pytest.raises(ReadError, match=reason):
        await browser.render_page(url)


OVERLAID = """<html><body style="margin:0">
<header><svg id="logo" width="120" height="40">
<rect width="120" height="40" fill="#c8102e"/></svg></header>
<div style="height:3000px"><p>Content</p></div>
<div id="consent" style="position:fixed;inset:0;background:#000"><button>Accept all</button></div>
<script>const consent = document.querySelector('#consent');
consent.querySelector('button').onclick = () => consent.remove()</script>
</body></html>"""


@real_browser
async def test_real_browser_views_an_element_with_overlays_dismissed(tmp_path: Path) -> None:
    page = tmp_path / 'page.html'
    page.write_text(OVERLAID)
    viewed = await browser.view_page(page.as_uri(), selector='#logo')
    assert viewed.box == browser.Box(x=0, y=0, width=120, height=40)
    assert 'id="consent"' not in viewed.html
    missing = await browser.view_page(page.as_uri(), selector='#nope')
    assert missing.note == "No visible element matches '#nope'; this is the viewport."
    scrolled = await browser.view_page(page.as_uri(), scroll_to=1000)
    assert scrolled.screenshot.startswith(b'\x89PNG')


@real_browser
async def test_real_browser_crops_an_element_or_says_it_is_missing(tmp_path: Path) -> None:
    page = tmp_path / 'page.html'
    page.write_text(OVERLAID)
    png = await browser.crop(page.as_uri(), '#logo')
    assert png[16:24] == (120).to_bytes(4) + (40).to_bytes(4)
    with pytest.raises(ReadError, match='No visible element'):
        await browser.crop(page.as_uri(), '#nope')
