from datetime import timedelta
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from app.domain.brand import Brand, BrandDetails, BrandImage
from app.domain.colour import contrast
from app.domain.design_system import ButtonStyle, DesignSystem, Font
from app.domain.email import Email
from app.rendering.look import NEAR_BLACK, NEAR_WHITE, fingerprint, look_for
from app.rendering.render import render_email, render_section, social_name
from app.storage.brand_files import BrandFiles
from app.storage.brands import JsonBrandRepository
from tests.helpers import NOW, VALID, colour, learned_brand, section, style

LOGO = BrandImage(id='img-logo', url='https://acme.test/logo.png', label='logo', alt_text='Acme')
HERO = BrandImage(id='img-hero', url='https://acme.test/hero.jpg', label='hero', alt_text='Run')


def sourced(value: Any) -> dict[str, Any]:
    return {'value': value, 'source': 'website', 'updated_at': NOW}


def brand(
    theme: str | None = 'light', logo: bool = True, colours: dict[str, str] | None = None
) -> Brand:
    ds: dict[str, Any] = {
        'colours': {
            role: sourced(colour(hex_value)) for role, hex_value in (colours or {}).items()
        },
        'extra_colours': {'sale yellow': sourced(colour('#f8c51b'))},
    }
    if theme:
        ds['theme'] = sourced(theme)
    if logo:
        ds['logo'] = sourced(LOGO.id)
    return Brand(
        id='acme',
        name='Acme',
        created_at=NOW,
        images=[LOGO, HERO],
        design_system=DesignSystem.model_validate(ds),
        details=BrandDetails.model_validate(
            {
                'company_name': sourced('Acme Ltd'),
                'postal_address': sourced('1 Road, Bologna'),
                'website_url': sourced('https://acme.test/'),
                'social_links': sourced(['https://www.instagram.com/acme']),
            }
        ),
    )


LIGHT = {'background': '#ffffff', 'text': '#222222', 'primary': '#c8102e'}


@pytest.mark.parametrize(
    ('ds_theme', 'colours', 'wanted', 'background', 'text'),
    [
        ('light', LIGHT, None, '#ffffff', '#222222'),
        ('light', LIGHT, 'dark', '#222222', '#ffffff'),
        ('dark', LIGHT, 'light', '#ffffff', '#222222'),
        ('light', {'background': '#ffffff', 'text': '#bbbbbb'}, None, '#ffffff', NEAR_BLACK),
        ('light', {'background': '#ffffff', 'text': '#bbbbbb'}, 'dark', '#bbbbbb', NEAR_BLACK),
        (None, {}, None, '#ffffff', '#222222'),
        ('dark', {}, None, NEAR_BLACK, NEAR_WHITE),
        ('dark', {}, 'light', NEAR_WHITE, NEAR_BLACK),
        ('light', {'background': '#aaaaaa', 'text': '#000000'}, None, '#aaaaaa', '#000000'),
    ],
)
def test_the_other_theme_swaps_background_and_text_and_stays_readable(
    ds_theme: str | None,
    colours: dict[str, str],
    wanted: Any,
    background: str,
    text: str,
) -> None:
    look = look_for(brand(ds_theme, colours=colours), style(theme=wanted))
    assert (look.background, look.text) == (background, text)
    assert contrast(look.text, look.background) >= 4.5


@pytest.mark.parametrize(
    ('ds_theme', 'colours', 'button_background', 'button_text'),
    [
        ('light', LIGHT, '#c8102e', NEAR_WHITE),
        (
            'light',
            {**LIGHT, 'button_background': '#f8c51b', 'button_text': '#000000'},
            '#f8c51b',
            '#000000',
        ),
        (
            'dark',
            {'background': '#000000', 'text': '#ffffff', 'primary': '#000000'},
            '#ffffff',
            NEAR_BLACK,
        ),
    ],
)
def test_buttons_are_visible_and_readable(
    ds_theme: str, colours: dict[str, str], button_background: str, button_text: str
) -> None:
    look = look_for(brand(ds_theme, colours=colours))
    assert (look.colours['button_background'], look.colours['button_text']) == (
        button_background,
        button_text,
    )


@pytest.mark.parametrize(
    ('ref', 'expected'),
    [
        ('primary', '#c8102e'),
        ('Sale Yellow', '#f8c51b'),
        ('#ABCDEF', '#abcdef'),
        ('banana', '#ffffff'),
        (None, '#ffffff'),
    ],
)
def test_colour_refs_resolve_to_hex(ref: object, expected: str) -> None:
    assert look_for(brand(colours=LIGHT), None).colour(ref, 'background') == expected


@pytest.mark.parametrize('kind', VALID)
@pytest.mark.parametrize(
    'fields',
    [{}, {'headline': 'Sum', 'body': 'Hel', 'label': 'Sh', 'url': 'javascr', 'colour': '#ab'}],
)
def test_partial_sections_render_without_errors(kind: Any, fields: dict[str, Any]) -> None:
    render_section(look_for(brand(colours=LIGHT), None), 'x', kind, fields, preview=True)


def test_a_partial_hero_shows_what_has_arrived() -> None:
    html = render_section(
        look_for(brand(colours=LIGHT), None), 'h1', 'hero', {'headline': 'Run sl'}, preview=True
    )
    assert 'Run sl' in html and 'data-section-id="h1"' in html and '<img' not in html


EMAIL = Email(
    sections=[
        section('subject', 's', text='Spring <sale>'),
        section('preheader', 'p', text='Ends [END DATE]'),
        section('hero', 'h', image_id=HERO.id, button_url=None),
        section(
            'text',
            't',
            body='**Bold** <script>x</script> [safe](https://a.test/?a=1&b=2) [bad](javascript:x)'
            '\n\nSecond line',
        ),
        section('offer', 'o', code='[CODE]'),
        section('image', 'i', image_id='img-unknown'),
    ]
)


@pytest.mark.parametrize(
    ('preview', 'present', 'absent'),
    [
        (
            True,
            ['data-section-id="h"', 'id="obeg-sections"', '<mark class="obeg-placeholder"'],
            [],
        ),
        (False, ['[CODE]'], ['data-section-id', 'obeg-sections', '<mark', '<style>']),
    ],
)
def test_preview_marks_sections_and_placeholders_send_mode_does_not(
    preview: bool, present: list[str], absent: list[str]
) -> None:
    html = render_email(EMAIL, brand(colours=LIGHT), preview=preview)
    assert all(text in html for text in present)
    assert not any(text in html for text in absent)


@pytest.mark.parametrize(
    'expected',
    [
        '<title>Spring &lt;sale&gt;</title>',
        'Ends [END DATE]</div>',
        f'src="{LOGO.url}"',
        f'src="{HERO.url}"',
        'href="{{unsubscribe_url}}"',
        'Acme Ltd · 1 Road, Bologna',
        '>Instagram</a>',
        '<strong>Bold</strong>',
        '&lt;script&gt;',
        'href="https://a.test/?a=1&amp;b=2"',
        '>Second line</p>',
        'href="https://acme.test/"',
    ],
)
def test_the_sent_email_has_the_frame_and_safe_rich_text(expected: str) -> None:
    assert expected in render_email(EMAIL, brand(colours=LIGHT), preview=False)


def test_an_all_caps_link_label_stays_a_link_in_the_preview() -> None:
    email = Email(sections=[section('text', 't', body='[SHOP NOW](https://a.test/) by [DATE]')])
    html = render_email(email, brand(colours=LIGHT), preview=True)
    assert '>SHOP NOW</a>' in html
    assert '[DATE]</mark>' in html


@pytest.mark.parametrize('unexpected', ['javascript:', '<script>', 'img-unknown'])
def test_the_sent_email_drops_unsafe_or_unknown_content(unexpected: str) -> None:
    assert unexpected not in render_email(EMAIL, brand(colours=LIGHT), preview=False)


def test_a_hero_button_on_its_own_colour_takes_a_readable_fill() -> None:
    look = look_for(brand(colours=LIGHT), None)
    fields = VALID['hero'] | {'background': 'button_background'}
    html = render_section(look, 'h', 'hero', fields, preview=False)
    assert f'background-color:{look.text_on("#c8102e")}' in html


LOBSTER = 'https://fonts.googleapis.com/css2?family=Lobster'


def test_the_email_style_overrides_the_design_system() -> None:
    overrides = style(
        heading_font=Font(family='Lobster', fallback='cursive', web_font_url=LOBSTER),
        button=ButtonStyle(corner='pill', fill='solid', text_case='uppercase'),
        show_logo=False,
        footer_note='Ricevi questa email da Acme.',
        unsubscribe_label='Annulla iscrizione',
    )
    email = Email(style=overrides, sections=EMAIL.sections)
    html = render_email(email, brand(colours=LIGHT), preview=False)
    for expected in [
        'font-family:&#39;Lobster&#39;, cursive',
        'border-radius:999px',
        f'<link rel="stylesheet" href="{LOBSTER}">',
        'text-transform:uppercase',
        'Ricevi questa email da Acme. <a',
        '>Annulla iscrizione</a>',
    ]:
        assert expected in html
    assert f'src="{LOGO.url}"' not in html and 'receiving this email' not in html


def test_without_a_logo_the_header_shows_the_name() -> None:
    html = render_email(Email(), brand(logo=False, colours=LIGHT), preview=False)
    assert '<img' not in html and '>Acme Ltd</span>' in html


@pytest.mark.parametrize(
    ('url', 'name'),
    [
        ('https://www.instagram.com/acme', 'Instagram'),
        ('https://twitter.com/acme', 'X'),
        ('https://mastodon.social/@acme', 'Mastodon'),
    ],
)
def test_social_links_are_named_by_host(url: str, name: str) -> None:
    assert social_name(url) == name


def test_the_fingerprint_follows_the_look_not_when_it_was_learned() -> None:
    brand = learned_brand()
    later = brand.design_system.colours['primary'].model_copy(
        update={'updated_at': NOW + timedelta(days=1)}
    )
    relearned = brand.model_copy(
        update={
            'design_system': brand.design_system.model_copy(update={'colours': {'primary': later}})
        }
    )
    assert fingerprint(relearned) == fingerprint(brand)
    assert fingerprint(learned_brand(primary='#0000aa')) != fingerprint(brand)


def test_the_footer_speaks_the_brands_language() -> None:
    italian = brand(colours=LIGHT)
    details = BrandDetails.model_validate(
        italian.details.model_dump()
        | {
            'footer_note': sourced('Ricevi questa email da Acme.'),
            'unsubscribe_label': sourced('Annulla iscrizione'),
        }
    )
    html = render_email(EMAIL, italian.model_copy(update={'details': details}), preview=False)
    assert 'Ricevi questa email da Acme. <a' in html and '>Annulla iscrizione</a>' in html


@pytest.mark.parametrize(
    ('inline', 'stored', 'src'),
    [
        (False, True, '/api/brands/acme/images/img-0000c0de.png'),
        (True, True, 'data:image/png;base64,cG5n'),
        (True, False, None),
    ],
    ids=['preview serves it', 'sent inlines it', 'file gone'],
)
def test_crops_are_served_in_the_preview_and_inlined_when_sent(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, inline: bool, stored: bool, src: str | None
) -> None:
    files = BrandFiles(JsonBrandRepository(tmp_path))
    if stored:
        files.save_image('acme', 'img-0000c0de', b'png')
    crop = BrandImage(id='img-0000c0de', origin='crop', label='logo', alt_text='Acme')
    found = look_for(
        learned_brand().model_copy(update={'images': [crop]}),
        inline_crops=partial(files.image, 'acme') if inline else None,
    )
    assert (found.images['img-0000c0de'].url if src else found.images) == (src or {})
