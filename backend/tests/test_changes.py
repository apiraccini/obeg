from typing import Any

import pytest
from pydantic import ValidationError

from app.domain.brand import BrandImage
from app.domain.design_system import SourceTag
from app.learning.changes import (
    DesignSystemChanges,
    Entry,
    Write,
    apply_writes,
    current,
    entries,
    outranks,
)
from tests.helpers import NOW, colour, new_brand, written

HOME = 'https://acme.test/'


@pytest.mark.parametrize(
    ('changes', 'expected'),
    [
        ({'theme': {'value': 'dark', 'ref': HOME}}, [Entry('theme', 'dark', HOME)]),
        (
            {'colours': {'primary': {'hex': '#C8102E', 'usage_note': 'CTA', 'ref': ' you '}}},
            [Entry('colours.primary', {'hex': '#c8102e', 'usage_note': 'CTA'}, 'you')],
        ),
        (
            {
                'extra_colours': [
                    {'name': 'Sale. Yellow', 'hex': '#f8c51b', 'usage_note': '', 'ref': HOME}
                ]
            },
            [Entry('extra_colours.sale yellow', {'hex': '#f8c51b', 'usage_note': ''}, HOME)],
        ),
        (
            {'heading_font': {'family': 'Lora', 'fallback': 'Georgia, serif', 'ref': HOME}},
            [Entry('heading_font', {'family': 'Lora', 'fallback': 'Georgia, serif'}, HOME)],
        ),
        (
            {
                'voice': {
                    'dos': {'value': ['Be brief.'], 'ref': HOME},
                    'donts': {'value': [], 'ref': HOME},
                }
            },
            [Entry('voice.dos', ['Be brief.'], HOME)],
        ),
        (
            {
                'details': {
                    'company_name': {'value': ' ', 'ref': HOME},
                    'footer_note': {'value': 'Ciao', 'ref': HOME},
                }
            },
            [Entry('details.company_name', ' ', HOME), Entry('details.footer_note', 'Ciao', HOME)],
        ),
        ({'imagery_note': {'value': '', 'ref': HOME}}, []),
    ],
    ids=[
        'theme',
        'role colour',
        'extra colour',
        'font',
        'empty list left out',
        'details',
        'empty text left out',
    ],
)
def test_changes_flatten_to_entries_by_path(changes: dict[str, Any], expected: list[Entry]) -> None:
    assert entries(DesignSystemChanges.model_validate(changes)) == expected


@pytest.mark.parametrize(
    ('new', 'old', 'wins'),
    [
        ('website', 'document', True),
        ('website', 'website', True),
        ('website', 'brand_guideline', False),
        ('brand_guideline', 'correction', False),
        ('correction', 'correction', True),
    ],
)
def test_precedence(new: SourceTag, old: SourceTag, wins: bool) -> None:
    assert outranks(new, old) is wins


def test_writes_set_sourced_values_with_their_ref_and_images_by_id() -> None:
    logo = BrandImage(id='img-1', url='https://acme.test/logo.png', label='logo', alt_text='Acme')
    old = new_brand().model_copy(update={'images': [logo]})
    writes = [
        Write('colours.primary', colour('#c8102e'), 'brand_guideline', 'guide.pdf p.2'),
        Write('voice.language', 'it', 'website', HOME),
        Write('details.company_name', 'Acme S.r.l.', 'correction', 'you'),
        Write('images.img-1', None, 'correction', 'you'),
        Write(
            'images.img-2',
            {'id': 'img-2', 'origin': 'crop', 'label': 'logo', 'alt_text': ''},
            'website',
            HOME,
        ),
        Write('logo', 'img-2', 'website', HOME),
    ]
    brand = apply_writes(old, writes, NOW)
    primary = brand.design_system.colours['primary']
    assert (primary.value.hex, primary.source, primary.ref) == (
        '#c8102e',
        'brand_guideline',
        'guide.pdf p.2',
    )
    assert brand.design_system.voice.language and brand.design_system.voice.language.value == 'it'
    assert current(brand, 'details.company_name') == {
        'value': 'Acme S.r.l.',
        'source': 'correction',
        'ref': 'you',
        'updated_at': NOW.isoformat().replace('+00:00', 'Z'),
    }
    assert [(i.id, i.origin, i.url) for i in brand.images] == [('img-2', 'crop', None)]
    assert brand.design_system.logo and brand.design_system.logo.value == 'img-2'


@pytest.mark.parametrize(
    'path', ['colours.text', 'voice.tone_words', 'details.postal_address', 'logo']
)
def test_nothing_is_current_where_nothing_was_written(path: str) -> None:
    brand = written(new_brand(), {'colours.primary': colour('#000000')})
    assert current(brand, path) is None


def test_a_value_that_does_not_fit_raises() -> None:
    with pytest.raises(ValidationError):
        apply_writes(new_brand(), [Write('theme', 'sepia', 'website', HOME)], NOW)
