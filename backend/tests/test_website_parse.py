from pathlib import Path

import pytest

from app.readers.page import (
    MAX_TEXT_CHARS,
    ImageCandidate,
    Organization,
    ParsedPage,
    parse_page,
)

FIXTURE = Path(__file__).parent / 'fixtures' / 'shop.html'


@pytest.fixture(scope='module')
def page() -> ParsedPage:
    return parse_page(FIXTURE.read_text(), 'https://caffelento.test/it/')


def test_metadata(page: ParsedPage) -> None:
    assert page.title == 'Caffè Lento | Torrefazione'
    assert page.description == 'Caffè tostato lentamente a Bologna.'
    assert page.language == 'it'
    assert page.site_name == 'Caffè Lento'


def test_organization_from_json_ld(page: ParsedPage) -> None:
    assert page.organization == Organization(
        name='Caffè Lento S.r.l.',
        logo_url='https://caffelento.test/cdn/logo.png',
        address='Via Roma 1, 40121, Bologna, IT',
        same_as=['https://www.instagram.com/caffelento/'],
    )


def test_social_links_are_profiles_without_duplicates(page: ParsedPage) -> None:
    assert page.social_links == [
        'https://instagram.com/caffelento',
        'https://tiktok.com/@caffelento',
    ]


def test_text_keeps_reading_order_headings_and_buttons(page: ParsedPage) -> None:
    assert page.text == '\n'.join(
        [
            'Negozio Chi siamo',
            '# Il caffè, con calma.',
            'Tostiamo in piccoli lotti,',
            'ogni martedì.',
            '[Scopri le miscele]',
            '[Iscriviti]',
            'Condividi',
        ]
    )


def test_footer_text_is_kept_apart(page: ParsedPage) -> None:
    assert page.footer_text == 'Caffè Lento S.r.l. · Via Roma 1, Bologna\nInstagram TikTok Video'


def test_page_without_metadata() -> None:
    page = parse_page('<p>Hello</p>', 'https://x.test/')
    assert (page.title, page.language, page.organization) == (None, None, Organization())
    assert page.text == 'Hello'


def test_text_is_capped() -> None:
    html = ''.join(f'<p>line {i} {"x" * 50}</p>' for i in range(1000))
    assert len(parse_page(html, 'https://x.test/').text) == MAX_TEXT_CHARS


def test_images_logo_first_deduped_and_sendable(page: ParsedPage) -> None:
    assert page.images == [
        ImageCandidate('https://caffelento.test/cdn/logo.png', '', 'logo'),
        ImageCandidate('https://caffelento.test/cdn/wordmark.png?width=400', '', 'logo', 400),
        ImageCandidate('https://caffelento.test/cdn/share.jpg', '', 'og:image'),
        ImageCandidate(
            'https://caffelento.test/cdn/hero.jpg?width=1200',
            'Lotti di caffè tostato',
            'body',
            1200,
        ),
        ImageCandidate('https://caffelento.test/cdn/beans.webp', 'Chicchi', 'body'),
        ImageCandidate(
            'https://caffelento.test/cdn/catalogo/menu-promo.jpg', 'Promo', 'header', 300
        ),
        ImageCandidate(
            'https://caffelento.test/cdn/payments.png', 'Visa, Mastercard', 'footer', 200
        ),
    ]


def test_css_sources(page: ParsedPage) -> None:
    assert page.theme_color == '#3b2a20'
    assert page.inline_css == ['body { color: #222; }', 'color: #3b2a20', 'display: none']
    assert page.stylesheet_urls == [
        'https://caffelento.test/cdn/theme.css',
        'https://fonts.googleapis.com/css2?family=Lora',
    ]


def test_malformed_urls_are_skipped_not_fatal() -> None:
    html = (
        '<link rel="stylesheet" href="http://[bad">'
        '<a href="http://[oops">Broken</a>'
        '<img src="https://[object Object]/x.png" alt="">'
        '<img src="/ok.png" alt="Ok">'
    )
    page = parse_page(html, 'https://shop.test/')
    assert page.stylesheet_urls == []
    assert [image.url for image in page.images] == ['https://shop.test/ok.png']


def test_size_variants_collapse_but_query_addressed_images_stay_apart() -> None:
    html = ''.join(
        f'<img src="{src}" alt="">'
        for src in [
            '/_next/image?url=%2Fhero.jpg&w=640&q=75',
            '/_next/image?url=%2Fhero.jpg&w=1080&q=75',
            '/_next/image?url=%2Fshoe.jpg&w=640&q=75',
            '/cdn/bag.jpg?v=12&width=400',
            '/cdn/bag.jpg?v=12&width=800',
            f'/cdn/{"x" * 2000}.jpg',
        ]
    )
    page = parse_page(html, 'https://shop.test/')
    assert [image.url for image in page.images] == [
        'https://shop.test/_next/image?url=%2Fhero.jpg&w=640&q=75',
        'https://shop.test/_next/image?url=%2Fshoe.jpg&w=640&q=75',
        'https://shop.test/cdn/bag.jpg?v=12&width=400',
    ]


def test_social_profiles_are_kept_whatever_their_name() -> None:
    hrefs = [
        'https://www.instagram.com/swatch/',
        'https://www.facebook.com/sharewell',
        'https://www.facebook.com/sharer/sharer.php?u=https://shop.test',
        'https://x.com/intent/tweet?text=hi',
        'https://www.youtube.com/watch?v=abc',
        'https://www.youtube.com/@swatch',
        'https://example.com/swatch',
    ]
    page = parse_page(''.join(f'<a href="{href}">x</a>' for href in hrefs), 'https://shop.test/')
    assert page.social_links == [
        'https://instagram.com/swatch',
        'https://facebook.com/sharewell',
        'https://youtube.com/@swatch',
    ]


@pytest.mark.parametrize(
    ('address', 'formatted'),
    [
        ('"Via Roma 1, Bologna"', 'Via Roma 1, Bologna'),
        ('{"streetAddress": "1 Road", "addressCountry": {"name": "UK"}}', '1 Road, UK'),
        ('42', None),
    ],
)
def test_organization_address_and_broken_json_ld(address: str, formatted: str | None) -> None:
    html = (
        '<script type="application/ld+json">{not json</script>'
        '<script type="application/ld+json">'
        f'{{"@type": ["Store"], "name": "Acme", "address": {address}}}'
        '</script>'
    )
    organization = parse_page(html, 'https://shop.test/').organization
    assert (organization.name, organization.address) == ('Acme', formatted)
