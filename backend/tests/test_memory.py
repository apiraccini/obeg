from pathlib import Path

import pytest

from app.domain.memory import MemoryEditError, edited
from app.storage.brands import JsonBrandRepository
from app.storage.memory import MemoryRepository
from tests.helpers import learned_brand

RULES = 'No emojis.\nAlways mention free shipping.'


@pytest.mark.parametrize(
    ('old', 'new', 'expected'),
    [
        ('', 'Short subject lines.', f'{RULES}\nShort subject lines.'),
        ('No emojis.', '', 'Always mention free shipping.'),
        ('free shipping', 'free returns', 'No emojis.\nAlways mention free returns.'),
        ('  No emojis. ', ' No emojis, ever. ', 'No emojis, ever.\nAlways mention free shipping.'),
    ],
)
def test_edits(old: str, new: str, expected: str) -> None:
    assert edited(RULES, old, new, 1500) == expected


def test_the_first_rule_has_no_blank_line_before_it() -> None:
    assert edited('', '', 'No emojis.', 1500) == 'No emojis.'


@pytest.mark.parametrize(
    ('old', 'new', 'complaint'),
    [
        ('', '', 'Give the text to replace'),
        ('Use emojis.', 'x', 'is not in the Memory'),
        ('.', 'x', 'occurs 2 times'),
        ('', 'x' * 1500, 'over the 1500 cap'),
    ],
)
def test_refused_edits_say_why(old: str, new: str, complaint: str) -> None:
    with pytest.raises(MemoryEditError, match=complaint):
        edited(RULES, old, new, 1500)


def test_memory_lives_in_the_brand_folder(tmp_path: Path) -> None:
    brands = JsonBrandRepository(tmp_path)
    brands.save(learned_brand())
    memory = MemoryRepository(brands, 40)
    assert memory.get('acme') == ''
    assert memory.of('acme').edit('', 'No emojis.') == 'No emojis.'
    assert memory.put('acme', ' Short subjects. \n') == 'Short subjects.'
    assert (tmp_path / 'acme' / 'memory.md').read_text() == 'Short subjects.'
    assert memory.of('acme').get() == 'Short subjects.'
    with pytest.raises(MemoryEditError):
        memory.put('acme', 'x' * 41)
