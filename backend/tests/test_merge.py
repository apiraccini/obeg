import itertools
from datetime import timedelta
from typing import get_args

import pytest

from app.domain.brand import BrandDetails, BrandImage
from app.domain.design_system import ColourRole, DesignSystem, Sourced, SourceTag, Voice
from app.learning.merge import merge
from app.learning.schema import RoleColours, VoiceExtraction
from tests.helpers import NOW, colour, extraction, full_extraction, new_brand

LATER = NOW + timedelta(hours=1)
PRECEDENCE: list[SourceTag] = ['document', 'website', 'brand_guideline', 'correction']
LOGO = BrandImage(id='img-1', url='https://acme.test/logo.png', label='logo', alt_text='Acme')
HERO = BrandImage(id='img-2', url='https://acme.test/hero.jpg', label='hero', alt_text='')


@pytest.mark.parametrize(('old', 'new'), list(itertools.product(PRECEDENCE, PRECEDENCE)))
def test_a_value_is_replaced_only_by_a_source_ranked_the_same_or_higher(
    old: SourceTag, new: SourceTag
) -> None:
    brand = merge(new_brand(), extraction(theme='light'), old, NOW)
    brand = merge(brand, extraction(theme='dark'), new, LATER)
    replaced = PRECEDENCE.index(new) >= PRECEDENCE.index(old)
    assert brand.design_system.theme == Sourced(
        value='dark' if replaced else 'light',
        source=new if replaced else old,
        updated_at=LATER if replaced else NOW,
    )


def test_a_lower_source_still_fills_what_is_missing() -> None:
    website = extraction(colours={'primary': colour('#c42424')})
    document = extraction(colours={'primary': colour('#000000'), 'accent': colour('#f8c51b')})
    brand = merge(merge(new_brand(), website, 'website', NOW), document, 'document', LATER)
    colours = brand.design_system.colours
    assert (colours['primary'].value.hex, colours['primary'].source) == ('#c42424', 'website')
    assert (colours['accent'].value.hex, colours['accent'].source) == ('#f8c51b', 'document')


def test_every_design_system_value_and_brand_detail_can_be_learned() -> None:
    assert set(RoleColours.model_fields) == set(get_args(ColourRole.__value__))
    assert set(VoiceExtraction.model_fields) == set(Voice.model_fields)
    brand = merge(
        new_brand(),
        full_extraction(),
        'website',
        NOW,
        website_url='https://acme.test/',
        social_links=['https://instagram.com/acme'],
        images=[LOGO],
        logo_id=LOGO.id,
    )
    ds = brand.design_system
    assert [name for name in DesignSystem.model_fields if not getattr(ds, name)] == []
    assert set(ds.colours) == set(RoleColours.model_fields)
    assert [name for name in Voice.model_fields if getattr(ds.voice, name) is None] == []
    details = brand.details
    assert [name for name in BrandDetails.model_fields if getattr(details, name) is None] == []


def test_blank_values_do_not_replace_learned_ones() -> None:
    learned = extraction(imagery_note='Studio shots.', voice={'dos': ['Be brief.']})
    brand = merge(new_brand(), learned, 'document', NOW)
    brand = merge(brand, extraction(imagery_note='  ', voice={'dos': []}), 'website', LATER)
    ds = brand.design_system
    assert ds.imagery_note is not None and ds.imagery_note.value == 'Studio shots.'
    assert ds.voice.dos is not None and ds.voice.dos.value == ['Be brief.']


def test_extra_colours_are_keyed_by_their_normalised_name() -> None:
    named = {'name': ' Sale Yellow', 'hex': '#f8c51b', 'usage_note': ''}
    brand = merge(new_brand(), extraction(extra_colours=[named]), 'website', NOW)
    renamed = named | {'name': 'sale yellow', 'hex': '#ffd000'}
    brand = merge(brand, extraction(extra_colours=[renamed]), 'website', LATER)
    assert {k: v.value.hex for k, v in brand.design_system.extra_colours.items()} == {
        'sale yellow': '#ffd000'
    }


def test_images_are_replaced_only_when_given() -> None:
    brand = merge(new_brand(), extraction(), 'website', NOW, images=[LOGO], logo_id=LOGO.id)
    brand = merge(brand, extraction(), 'document', LATER)
    assert brand.images == [LOGO]
    assert brand.design_system.logo is not None and brand.design_system.logo.value == LOGO.id


def test_a_logo_whose_image_is_gone_is_cleared() -> None:
    brand = merge(new_brand(), extraction(), 'website', NOW, images=[LOGO], logo_id=LOGO.id)
    brand = merge(brand, extraction(), 'website', LATER, images=[HERO])
    assert (brand.images, brand.design_system.logo) == ([HERO], None)


def test_a_corrected_logo_keeps_its_image() -> None:
    brand = new_brand().model_copy(update={'images': [LOGO]})
    brand = merge(brand, extraction(), 'correction', NOW, logo_id=LOGO.id)
    brand = merge(brand, extraction(), 'website', LATER, images=[HERO])
    assert brand.images == [HERO, LOGO]
    assert brand.design_system.logo is not None
    assert (brand.design_system.logo.value, brand.design_system.logo.source) == (
        LOGO.id,
        'correction',
    )
