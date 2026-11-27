from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app.domain.brand import Brand
from app.learning.merge import merge
from app.storage.brands import JsonBrandRepository
from app.storage.files import lock_for
from tests.helpers import NOW, colour, extraction


def brand(brand_id: str, name: str) -> Brand:
    plain = Brand(id=brand_id, name=name, created_at=NOW)
    return merge(plain, extraction(colours={'primary': colour('#c8102e')}), 'website', NOW)


def test_saved_brand_reads_back_equal_from_its_folder(tmp_path: Path) -> None:
    repo = JsonBrandRepository(tmp_path)
    saved = brand('acme', 'Acme')
    repo.save(saved)
    assert repo.get('acme') == saved
    assert (tmp_path / 'acme' / 'brand.json').exists()
    assert repo.folder('acme') == tmp_path / 'acme'


@pytest.mark.parametrize('brand_id', ['missing', '../acme', 'Acme', '', '-x'])
def test_unknown_or_unsafe_ids_read_as_none(tmp_path: Path, brand_id: str) -> None:
    repo = JsonBrandRepository(tmp_path)
    repo.save(brand('acme', 'Acme'))
    assert repo.get(brand_id) is None


@pytest.mark.parametrize('brand_id', ['../x', 'a/b', '.hidden'])
def test_unsafe_ids_have_no_folder(tmp_path: Path, brand_id: str) -> None:
    with pytest.raises(ValueError, match='Not a Brand id'):
        JsonBrandRepository(tmp_path).folder(brand_id)


def test_all_is_sorted_by_name_and_saving_again_overwrites(tmp_path: Path) -> None:
    repo = JsonBrandRepository(tmp_path)
    repo.save(brand('b', 'Zeta'))
    repo.save(brand('a', 'alpha'))
    repo.save(brand('a', 'Alpha'))
    assert [b.name for b in repo.all()] == ['Alpha', 'Zeta']
    assert sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob('*')) == [
        'a',
        'a/brand.json',
        'b',
        'b/brand.json',
    ]


def test_old_flat_files_move_into_their_folder(tmp_path: Path) -> None:
    old, kept = brand('old', 'Old'), brand('both', 'Both, folder copy')
    (tmp_path / 'old.json').write_text(old.model_dump_json())
    (tmp_path / 'both').mkdir()
    (tmp_path / 'both' / 'brand.json').write_text(kept.model_dump_json())
    (tmp_path / 'both.json').write_text(brand('both', 'Both, flat copy').model_dump_json())
    (tmp_path / 'Not An Id.json').write_text('{}')

    repo = JsonBrandRepository(tmp_path)

    assert repo.all() == [kept, old]
    assert not (tmp_path / 'old.json').exists()
    assert (tmp_path / 'Not An Id.json').exists()
    assert JsonBrandRepository(tmp_path).all() == [kept, old]


def test_update_is_a_read_modify_write(tmp_path: Path) -> None:
    repo = JsonBrandRepository(tmp_path)
    repo.save(Brand(id='acme', name='', created_at=NOW))

    def add_letter(stored: Brand) -> Brand:
        return stored.model_copy(update={'name': stored.name + 'x'})

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: repo.update('acme', add_letter), range(40)))

    saved = repo.get('acme')
    assert saved is not None
    assert saved.name == 'x' * 40
    assert list(tmp_path.glob('**/*.tmp')) == []


def test_update_of_an_unknown_brand_raises(tmp_path: Path) -> None:
    with pytest.raises(KeyError):
        JsonBrandRepository(tmp_path).update('missing', lambda b: b)


def test_one_lock_per_file(tmp_path: Path) -> None:
    assert lock_for(tmp_path / 'a') is lock_for(tmp_path / '.' / 'a')
    assert lock_for(tmp_path / 'a') is not lock_for(tmp_path / 'b')
