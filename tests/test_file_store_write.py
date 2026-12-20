"""Writing into the file store, only for the mobile upload: `store` puts a file
under the root, never overwriting, first as `<name>.part`, with the same checksum as the
source; `remove` moves a stored file to a folder outside the file store
(taking it back into quarantine). `tmp_path` is the file store.
"""

import errno
import hashlib
from pathlib import Path

import pytest

from vbkb import domain
from vbkb.storage import file_store

CONTENT = b"%PDF-1.4 Vertrag 4711"


def _file(path: Path, content: bytes = CONTENT) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def _total(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


@pytest.fixture
def location(tmp_path):
    """Root of the file store with the folder `Projekte/1001/Verträge`, next to it the source."""
    root = tmp_path / "server"
    (root / "Projekte" / "1001" / "Verträge").mkdir(parents=True)
    source = _file(tmp_path / "state" / "anhang.pdf")
    return root, source


# --- store -------------------------------------------------------------------------------------


def test_store_puts_the_file_and_returns_the_full_path(location):
    root, source = location
    target = Path("Projekte/1001/Verträge/vertrag.pdf")
    path = file_store.store(source, target, root=root)
    assert path == root / target
    assert path.read_bytes() == CONTENT
    assert file_store.checksum_read(path) == _total(CONTENT)
    assert source.read_bytes() == CONTENT, "die Quelle bleibt"
    assert sorted(p.name for p in path.parent.iterdir()) == ["vertrag.pdf"], "keine Teil-Datei"


def test_store_also_takes_a_full_target_under_the_root(location):
    root, source = location
    target = root / "Projekte" / "1001" / "Verträge" / "vertrag.pdf"
    assert file_store.store(source, target, root=root) == target
    assert target.read_bytes() == CONTENT


def test_store_directly_into_the_root(location):
    root, source = location
    assert file_store.store(source, Path("lose.pdf"), root=root) == root / "lose.pdf"


def test_store_never_overwrites(location):
    """Present is a fault of its own kind; the existing file stays unchanged."""
    root, source = location
    present = _file(root / "Projekte" / "1001" / "Verträge" / "vertrag.pdf", b"old")
    with pytest.raises(file_store.TargetPresent) as error:
        file_store.store(source, present, root=root)
    assert not isinstance(error.value, domain.Environment)
    assert "vertrag.pdf" in str(error.value)
    assert present.read_bytes() == b"old"
    assert sorted(p.name for p in present.parent.iterdir()) == ["vertrag.pdf"]


def test_store_existing_folder_of_the_same_name_counts_as_present(location):
    root, source = location
    with pytest.raises(file_store.TargetPresent):
        file_store.store(source, Path("Projekte/1001/Verträge"), root=root)


@pytest.mark.parametrize(
    "target",
    [
        "Projekte/1001/Fehlt/vertrag.pdf",
        "Projekte/1001/Verträge/vertrag.pdf/innen.pdf",
    ],
)
def test_store_folder_must_exist(location, target):
    """No folder is created; if it is missing (or is a file), the target is inadmissible."""
    root, source = location
    _file(root / "Projekte" / "1001" / "Verträge" / "vertrag.pdf")
    with pytest.raises(file_store.Forbidden):
        file_store.store(source, Path(target), root=root)
    assert not (root / "Projekte" / "1001" / "Fehlt").exists()


def test_store_outside_the_root_is_inadmissible(location, tmp_path):
    root, source = location
    (tmp_path / "daneben").mkdir()
    for target in (
        tmp_path / "daneben" / "a.pdf",
        Path("../daneben/b.pdf"),
        Path("Projekte/../../daneben/c.pdf"),
        Path(".."),
        Path("."),
    ):
        with pytest.raises(file_store.Forbidden):
            file_store.store(source, target, root=root)
    assert list((tmp_path / "daneben").iterdir()) == []


def test_store_beyond_a_link_is_inadmissible(location, tmp_path):
    root, source = location
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        (root / "Verweis").symlink_to(outside, target_is_directory=True)
    except OSError:  # Windows without the right to create links
        pytest.skip("Verknüpfungen hier nicht erlaubt")
    with pytest.raises(file_store.Forbidden):
        file_store.store(source, Path("Verweis/a.pdf"), root=root)
    assert list(outside.iterdir()) == []


def test_store_leftover_part_file_stays_and_is_a_fault(location):
    """A foreign `.part` is neither overwritten nor removed."""
    root, source = location
    part = _file(root / "Projekte" / "1001" / "Verträge" / "vertrag.pdf.part", b"half")
    with pytest.raises(file_store.NotWritable) as error:
        file_store.store(source, Path("Projekte/1001/Verträge/vertrag.pdf"), root=root)
    assert isinstance(error.value, domain.Environment)
    assert part.read_bytes() == b"half"
    assert not (root / "Projekte" / "1001" / "Verträge" / "vertrag.pdf").exists()


def test_store_missing_source_is_a_fault_without_leftover(location, tmp_path):
    root, _ = location
    with pytest.raises(file_store.NotWritable):
        file_store.store(tmp_path / "fehlt.pdf", Path("Projekte/a.pdf"), root=root)
    assert sorted(p.name for p in (root / "Projekte").iterdir()) == ["1001"]


def test_store_root_not_reachable_is_environment(location, tmp_path):
    _, source = location
    with pytest.raises(domain.Environment):
        file_store.store(source, Path("a.pdf"), root=tmp_path / "missing")


def test_store_unequal_checksum_clears_the_part_file(location, monkeypatch):
    """If the checksum of the written file differs from the source, nothing arises."""
    root, source = location
    real = file_store.checksum_read
    monkeypatch.setattr(
        file_store,
        "_total",
        lambda path: "0" * 64 if str(path).endswith(".part") else real(path),
    )
    with pytest.raises(file_store.NotWritable) as error:
        file_store.store(source, Path("Projekte/1001/Verträge/vertrag.pdf"), root=root)
    assert "Checksum" in str(error.value)
    assert list((root / "Projekte" / "1001" / "Verträge").iterdir()) == []


def test_store_no_write_permission_is_not_writable(location, monkeypatch):
    """If creating fails (rights of the account), that is a fault of its own kind, no leftover."""
    root, source = location

    def denied(*_arguments, **_words):
        raise PermissionError(errno.EACCES, "Zugriff verweigert")

    monkeypatch.setattr(file_store, "_create", denied)
    with pytest.raises(file_store.NotWritable) as error:
        file_store.store(source, Path("Projekte/1001/Verträge/vertrag.pdf"), root=root)
    assert "Zugriff verweigert" in str(error.value)
    assert str(error.value).startswith("File store not writable: ")
    assert list((root / "Projekte" / "1001" / "Verträge").iterdir()) == []


# --- remove ------------------------------------------------------------------------------------


@pytest.fixture
def store(location, tmp_path):
    root, source = location
    path = file_store.store(source, Path("Projekte/1001/Verträge/vertrag.pdf"), root=root)
    to = tmp_path / "log" / "mobile_upload" / "quarantine" / "2030-03-04_102030"
    to.mkdir(parents=True)
    return root, path, to


def test_remove_moves_out_of_the_file_store(store):
    root, path, to = store
    new = file_store.remove(path, to, root=root)
    assert new == to / "vertrag.pdf"
    assert new.read_bytes() == CONTENT
    assert not path.exists()
    assert list(path.parent.iterdir()) == []
    assert list(to.iterdir()) == [new]


def test_remove_never_overwrites(store):
    root, path, to = store
    old = _file(to / "vertrag.pdf", b"old")
    with pytest.raises(file_store.TargetPresent):
        file_store.remove(path, to, root=root)
    assert old.read_bytes() == b"old"
    assert path.read_bytes() == CONTENT


def test_remove_only_from_the_file_store(store, tmp_path):
    """A file outside the root, a folder or a missing file: inadmissible."""
    root, path, to = store
    foreign = _file(tmp_path / "fremd.pdf")
    for wrong in (foreign, path.parent, path.parent / "fehlt.pdf"):
        with pytest.raises(file_store.Forbidden):
            file_store.remove(wrong, to, root=root)
    assert foreign.exists()
    assert list(to.iterdir()) == []


def test_remove_only_to_the_outside_into_an_existing_folder(store, tmp_path):
    root, path, _ = store
    for to in (root / "Projekte", tmp_path / "missing"):
        with pytest.raises(file_store.Forbidden):
            file_store.remove(path, to, root=root)
    assert path.read_bytes() == CONTENT
    assert not (tmp_path / "missing").exists()


def test_remove_unequal_checksum_leaves_the_original(store, monkeypatch):
    root, path, to = store
    real = file_store.checksum_read
    monkeypatch.setattr(
        file_store,
        "_total",
        lambda rel_path: "0" * 64 if Path(rel_path).parent == to else real(rel_path),
    )
    with pytest.raises(file_store.NotWritable):
        file_store.remove(path, to, root=root)
    assert path.read_bytes() == CONTENT
    assert list(to.iterdir()) == []


def test_remove_original_not_removable_leaves_no_copy(store, monkeypatch):
    """If the account may not delete in the file store, everything stays as it was."""
    root, path, to = store

    real = file_store._remove

    def denied(rel_path):
        if Path(rel_path) == path:
            raise PermissionError(errno.EACCES, "Zugriff verweigert")
        real(rel_path)

    monkeypatch.setattr(file_store, "_remove", denied)
    with pytest.raises(file_store.NotWritable):
        file_store.remove(path, to, root=root)
    assert path.read_bytes() == CONTENT
    assert list(to.iterdir()) == []
