import tempfile
from pathlib import Path

from app.config import get_settings
from app.readers.browser import render_page


async def screenshot(html: str) -> bytes:
    """The email as a PNG, as Chrome shows it; raises `ReadError` if Chrome fails."""
    with tempfile.TemporaryDirectory(prefix='obeg-view-') as tmp:
        path = Path(tmp) / 'email.html'
        path.write_text(html, encoding='utf-8')
        page = await render_page(path.as_uri(), get_settings().email_screenshot_window)
    return page.screenshot
