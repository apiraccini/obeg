from app.browser import render_html
from app.config import get_settings


async def screenshot(html: str) -> bytes:
    """The email as a PNG, as the browser shows it; raises `ReadError` if the browser fails."""
    return (await render_html(html, get_settings().email_screenshot_window)).screenshot
