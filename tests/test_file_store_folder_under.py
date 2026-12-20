"""`storage.file_store.folder_under`: whether a folder really lies under a volume — for the
target of the mobile upload, purely supplementary. Only reads, never creates
anything."""

import os

import pytest

from vbkb import domain
from vbkb.storage import file_store


@pytest.fixture
def volume(tmp_path):
    root = tmp_path / "Projekte"
    (root / "1001" / "Verträge").mkdir(parents=True)
    (root / "1001" / "brief.pdf").write_bytes(b"%PDF")
    (tmp_path / "outside").mkdir()
    return root


def test_existing_folder_under_the_volume(volume):
    assert file_store.folder_under(volume, volume / "1001" / "Verträge")
    assert file_store.folder_under(volume, volume / "1001")


def test_the_volume_itself_counts(volume):
    assert file_store.folder_under(volume, volume)


def test_missing_folder_and_file_do_not_count_and_nothing_is_created(volume):
    assert not file_store.folder_under(volume, volume / "1001" / "Neu")
    assert not file_store.folder_under(volume, volume / "1001" / "brief.pdf")
    assert not file_store.folder_under(volume, volume / "1001" / "brief.pdf" / "x")
    assert not (volume / "1001" / "Neu").exists()


def test_outside_does_not_count_also_via_dots(volume, tmp_path):
    assert not file_store.folder_under(volume, tmp_path / "outside")
    assert not file_store.folder_under(volume, volume / ".." / "outside")
    assert not file_store.folder_under(volume, volume / "1001" / ".." / "..")


def test_link_to_the_outside_does_not_count(volume, tmp_path):
    try:
        os.symlink(tmp_path / "outside", volume / "1001" / "link", target_is_directory=True)
    except OSError:
        pytest.skip("Verknüpfungen sind auf diesem Rechner nicht erlaubt")
    assert not file_store.folder_under(volume, volume / "1001" / "link")


def test_volume_not_reachable_is_environment(tmp_path):
    with pytest.raises(domain.Environment):
        file_store.folder_under(tmp_path / "missing", tmp_path / "missing" / "1001")


@pytest.mark.parametrize("network_error", [59, 64, 121])
def test_network_error_as_einval_is_environment(volume, monkeypatch, network_error):
    """SMB errors 59/64/121 (EINVAL on Windows) are the
    environment, not "missing"."""
    real = os.stat

    def stat(rel_path, *args, **kwargs):
        if os.fspath(rel_path).endswith("Verträge"):
            raise OSError(0, "Netzwerkfehler", os.fspath(rel_path), network_error)
        return real(rel_path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", stat)
    with pytest.raises(domain.Environment):
        file_store.folder_under(volume, volume / "1001" / "Verträge")
