import httpx
import pytest

from app.domain.colour import contrast
from app.learning.checks import contrast_problems, loads_as_image
from app.learning.merge import merge
from tests.helpers import NOW, colour, extraction, new_brand

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(
    ('a', 'b', 'ratio'),
    [('#000000', '#ffffff', 21.0), ('#ffffff', '#c42424', 5.79), ('#767676', '#ffffff', 4.54)],
)
def test_contrast_is_the_wcag_ratio_in_either_order(a: str, b: str, ratio: float) -> None:
    assert round(contrast(a, b), 2) == round(contrast(b, a), 2) == ratio


def test_contrast_problems_only_for_pairs_this_source_changed() -> None:
    grey_on_white = {'text': colour('#999999'), 'background': colour('#ffffff')}
    grey = merge(new_brand(), extraction(colours=grey_on_white), 'document', NOW)
    assert contrast_problems(new_brand().design_system, grey.design_system) == [
        'text #999999 on background #ffffff has contrast 2.8:1, below 4.5:1.'
    ]
    red = merge(grey, extraction(colours={'primary': colour('#c8102e')}), 'website', NOW)
    assert contrast_problems(grey.design_system, red.design_system) == []
    again = merge(grey, extraction(colours=grey_on_white), 'document', NOW)
    assert contrast_problems(grey.design_system, again.design_system) == []


@pytest.mark.parametrize(('fill', 'problem'), [('#e8590c', False), ('#ff6a00', True)])
def test_button_labels_need_3_to_1(fill: str, problem: bool) -> None:
    buttons = {'button_text': colour('#ffffff'), 'button_background': colour(fill)}
    brand = merge(new_brand(), extraction(colours=buttons), 'website', NOW)
    assert bool(contrast_problems(new_brand().design_system, brand.design_system)) is problem


@pytest.mark.parametrize(
    ('status', 'content_type', 'path', 'loads'),
    [
        (200, 'image/png', '/logo', True),
        (200, 'application/octet-stream', '/logo.JPG', True),
        (200, 'application/octet-stream', '/logo', False),
        (200, 'text/html; charset=utf-8', '/logo.png', False),
        (404, 'image/png', '/logo.png', False),
    ],
)
async def test_loads_as_image(status: int, content_type: str, path: str, loads: bool) -> None:
    response = httpx.Response(status, headers={'content-type': content_type})
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: response)) as http:
        assert await loads_as_image(f'https://cdn.test{path}', http) is loads


async def test_unreachable_image_does_not_load() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError('down')

    async with httpx.AsyncClient(transport=httpx.MockTransport(refuse)) as http:
        assert await loads_as_image('https://cdn.test/logo.png', http) is False
