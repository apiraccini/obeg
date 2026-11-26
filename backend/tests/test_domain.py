import pytest
from pydantic import ValidationError

from app.domain.brand import BrandDetails
from app.domain.design_system import Colour, DesignSystem, Sourced, Voice, sourced_values
from tests.helpers import NOW


@pytest.mark.parametrize(('given', 'stored'), [('#C8102E', '#c8102e'), ('#ffffff', '#ffffff')])
def test_hex_is_stored_lowercase(given: str, stored: str) -> None:
    assert Colour(hex=given, usage_note='').hex == stored


@pytest.mark.parametrize('bad', ['red', '#fff', '#FFFFFFF', 'c8102e'])
def test_hex_must_be_six_digits(bad: str) -> None:
    with pytest.raises(ValidationError):
        Colour(hex=bad, usage_note='')


def test_sourced_values_lists_every_tagged_value_by_path() -> None:
    red = Sourced(value=Colour(hex='#c8102e', usage_note=''), source='website', updated_at=NOW)
    language = Sourced(value='it', source='brand_guideline', updated_at=NOW)
    design_system = DesignSystem(colours={'primary': red}, voice=Voice(language=language))
    details = BrandDetails(company_name=Sourced(value='Acme', source='website', updated_at=NOW))

    values = sourced_values(design_system)
    assert list(values) == ['colours.primary', 'voice.language']
    assert values['colours.primary']['value'] == {'hex': '#c8102e', 'usage_note': ''}
    assert list(sourced_values(details, 'details')) == ['details.company_name']
    assert sourced_values(DesignSystem()) == {}
