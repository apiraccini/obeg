import pytest

from app.config import Settings
from app.domain.brand import Brand
from app.domain.email import Email
from app.readers.browser import RenderedPage
from app.rendering import screenshot as module
from app.rendering.render import render_email
from tests.helpers import NOW, real_chrome

pytestmark = pytest.mark.anyio


async def test_the_email_is_shot_from_a_file_at_the_configured_size(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    seen: list[tuple[str, tuple[int, int] | None]] = []

    async def render(url: str, window: tuple[int, int] | None = None) -> RenderedPage:
        seen.append((url, window))
        return RenderedPage(screenshot=b'png', html='')

    monkeypatch.setattr(module, 'render_page', render)
    assert await module.screenshot('<p>Hi</p>') == b'png'
    [(url, window)] = seen
    assert url.startswith('file://') and url.endswith('email.html')
    assert window == settings.email_screenshot_window


@real_chrome
async def test_real_chrome_shoots_a_rendered_email() -> None:
    html = render_email(Email(), Brand(id='acme', name='Acme', created_at=NOW), preview=False)
    assert (await module.screenshot(html)).startswith(b'\x89PNG')
