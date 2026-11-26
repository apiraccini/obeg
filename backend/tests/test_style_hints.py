import httpx
import pytest

from app.readers.fetch import MAX_STYLESHEET_BYTES, fetch_stylesheets
from app.readers.styles import StyleHints, extract_style_hints, first_family, to_hex

THEME_CSS = """
:root {
  --color-base-text: 18, 18, 18;
  --color-button: #C8102E;
  --brand-accent: rgb(102 38 179);
  --color-overlay: rgba(0, 0, 0, 0.3);
  --color-link: var(--color-button);
  --spacing-unit: 8px;
  --tw-ring-color: #3b82f6;
  --font-heading-weight: 400;
  --font-heading-style: italic;
  --font-heading-family: "Bebas Neue", sans-serif;
  --font-body-family: var(--font-fallback);
}
@font-face { font-family: 'Bio Sans'; src: url(/fonts/bio.woff2); }
h1, h2 { font-family: "Bebas Neue", Arial, sans-serif; color: #c8102e; }
body { font-family: 'Bio Sans', Roboto, sans-serif; color: #2d2926; background: #FFF; }
.btn { font-family: inherit; background: #c8102e; border-color: #c8102e80; }
.card { font-family: 'Bio Sans' !important; }
code { font-family: SFMono-Regular, Menlo, monospace; }
.icon { font-family: 'swiper-icons'; }
"""


def test_extracts_colours_and_fonts_from_css() -> None:
    hints = extract_style_hints(
        [THEME_CSS, 'color: #2d2926'],
        ['https://fonts.googleapis.com/css2?family=Inter:wght@400;700&family=Space+Mono'],
        theme_color='#C8102E',
    )
    assert hints == StyleHints(
        theme_color='#c8102e',
        colour_variables=[
            ('--color-base-text', '#121212'),
            ('--color-button', '#c8102e'),
            ('--brand-accent', '#6626b3'),
        ],
        font_variables=[('--font-heading-family', 'Bebas Neue')],
        colours=[('#c8102e', 4), ('#2d2926', 2), ('#3b82f6', 1), ('#ffffff', 1), ('#6626b3', 1)],
        fonts=[('Bio Sans', 2), ('Bebas Neue', 1)],
        font_faces=['Bio Sans', 'Inter', 'Space Mono'],
    )


@pytest.mark.parametrize(
    ('value', 'expected'),
    [
        ('#ABC', '#aabbcc'),
        ('#aabbccff', '#aabbcc'),
        ('#aabbcc10', None),
        ('rgb(255, 0, 0)', '#ff0000'),
        ('rgba(255,0,0,.9)', '#ff0000'),
        ('rgb(255 0 0 / 20%)', None),
        ('255, 255, 255', '#ffffff'),
        ('300, 0, 0', None),
        ('red', None),
    ],
)
def test_to_hex(value: str, expected: str | None) -> None:
    assert to_hex(value) == expected


def test_first_family_skips_generic_and_variables() -> None:
    assert first_family(' "Playfair Display" , Georgia, serif') == 'Playfair Display'
    assert first_family('var(--font), sans-serif') is None
    assert first_family('-apple-system, Helvetica') == 'Helvetica'
    assert first_family('"Apple Color Emoji"') is None
    assert first_family('400') is None
    assert first_family('clamp(0.8rem, 1vw, 1rem)') is None


@pytest.mark.anyio
async def test_fetch_stylesheets_skips_failures_and_google_fonts() -> None:
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request.url.path)
        match request.url.path:
            case '/ok.css':
                return httpx.Response(200, text='a { color: #000 }')
            case '/huge.css':
                return httpx.Response(200, content=b'x' * (MAX_STYLESHEET_BYTES + 1))
            case '/down.css':
                raise httpx.ConnectError('down')
            case _:
                return httpx.Response(404)

    urls = [
        'https://fonts.googleapis.com/css2?family=Inter',
        *(f'https://shop.test/{name}.css' for name in ['ok', 'missing', 'huge', 'down', 'a', 'b']),
    ]
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        assert await fetch_stylesheets(urls, client) == ['a { color: #000 }']
    assert sorted(requested) == ['/a.css', '/down.css', '/huge.css', '/missing.css', '/ok.css']
