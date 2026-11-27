import pytest

from app.browser import RenderedPage
from app.config import Settings
from app.domain.brand import Brand
from app.domain.email import Email
from app.rendering import screenshot as module
from app.rendering.render import render_email
from tests.helpers import NOW, real_browser

pytestmark = pytest.mark.anyio


async def test_the_email_is_shot_at_the_configured_size(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    seen: list[tuple[str, tuple[int, int]]] = []

    async def render(html: str, window: tuple[int, int]) -> RenderedPage:
        seen.append((html, window))
        return RenderedPage(screenshot=b'png', html='')

    monkeypatch.setattr(module, 'render_html', render)
    assert await module.screenshot('<p>Hi</p>') == b'png'
    assert seen == [('<p>Hi</p>', settings.email_screenshot_window)]


@real_browser
async def test_real_browser_shoots_a_rendered_email() -> None:
    html = render_email(Email(), Brand(id='acme', name='Acme', created_at=NOW), preview=False)
    assert (await module.screenshot(html)).startswith(b'\x89PNG')
