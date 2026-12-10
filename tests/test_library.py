import pytest

from dinodedupe import library
from dinodedupe.store import Store


def test_register_and_find(photo_folder):
    lib, created = library.get_or_create(photo_folder)
    assert created
    again, created = library.get_or_create(photo_folder)
    assert not created and again.id == lib.id
    assert library.find(photo_folder).id == lib.id
    assert not library.find(photo_folder / "2024")              # a sub-folder is not the same library


def test_nothing_written_into_photo_folder(photo_folder, isolated_data_dir):
    before = sorted(p.name for p in photo_folder.rglob("*"))
    lib, _ = library.get_or_create(photo_folder)
    Store(lib.db_path).close()
    assert sorted(p.name for p in photo_folder.rglob("*")) == before
    assert lib.db_path.is_file() and isolated_data_dir in lib.db_path.parents


def test_get_unprocessed_folder_raises(photo_folder):
    with pytest.raises(library.LibraryError, match="has not been processed"):
        library.get(photo_folder)


def test_relink_after_move(photo_folder, tmp_path):
    lib, _ = library.get_or_create(photo_folder)
    moved = tmp_path / "MovedPhotos"
    photo_folder.rename(moved)
    assert not library.find(moved)
    relinked = library.relink(photo_folder, moved)
    assert relinked.id == lib.id and library.find(moved).id == lib.id
    assert not library.find(photo_folder)


def test_relink_onto_other_library_refused(photo_folder, tmp_path):
    other = tmp_path / "Other"
    other.mkdir()
    library.get_or_create(photo_folder)
    library.get_or_create(other)
    with pytest.raises(library.LibraryError, match="already registered"):
        library.relink(photo_folder, other)


def test_overlapping(photo_folder):
    library.get_or_create(photo_folder)
    assert [l.root for l in library.overlapping(photo_folder / "2024")] == [photo_folder.resolve()]
    assert library.overlapping(photo_folder) == []


def test_unregister_deletes_database(photo_folder):
    lib, _ = library.get_or_create(photo_folder)
    Store(lib.db_path).close()
    library.unregister(photo_folder)
    assert not lib.db_path.exists() and not library.find(photo_folder)
    assert photo_folder.is_dir()
