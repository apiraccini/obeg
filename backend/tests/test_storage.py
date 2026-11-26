from pathlib import Path

from app.domain.brand import Brand
from app.learning.merge import merge
from app.storage.brands import JsonBrandRepository
from tests.helpers import NOW, colour, extraction


def brand(brand_id: str, name: str) -> Brand:
    plain = Brand(id=brand_id, name=name, created_at=NOW)
    return merge(plain, extraction(colours={'primary': colour('#c8102e')}), 'website', NOW)


def test_saved_brand_reads_back_equal(tmp_path: Path) -> None:
    repo = JsonBrandRepository(tmp_path)
    saved = brand('acme', 'Acme')
    repo.save(saved)
    assert repo.get('acme') == saved
    assert repo.get('missing') is None


def test_all_is_sorted_by_name_and_saving_again_overwrites(tmp_path: Path) -> None:
    repo = JsonBrandRepository(tmp_path)
    repo.save(brand('b', 'Zeta'))
    repo.save(brand('a', 'alpha'))
    repo.save(brand('a', 'Alpha'))
    assert [b.name for b in repo.all()] == ['Alpha', 'Zeta']
    assert sorted(p.name for p in tmp_path.iterdir()) == ['a.json', 'b.json']
