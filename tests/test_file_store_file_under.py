"""Purely supplementary function `storage.file_store.file_under`: a single file of the file store
with date and size, only if it really lies under the named volume — without reading
content. Basis for sending originals (step B), which checks paths from the AI's answer
without the AI.
"""

import os
from datetime import datetime
from pathlib import Path

import pytest

from vbkb import domain
from vbkb.storage import file_store

TIME = datetime(2030, 3, 4, 10, 20, 30)


def _file(path: Path, content: bytes = b"%PDF-1.4 Vertrag") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    os.utime(path, (TIME.timestamp(), TIME.timestamp()))
    return path


def test_file_under_the_volume_with_path_date_and_size(tmp_path):
    volume = tmp_path / "Projekte"
    path = _file(volume / "1001_Halle" / "Verträge" / "vertrag.pdf")
    assert file_store.file_under(volume, path) == file_store.File(
        rel_path="1001_Halle/Verträge/vertrag.pdf", name="vertrag.pdf", date=TIME, size=16
    )


@pytest.mark.parametrize("rel_path", ["1001_Halle/fehlt.pdf", "1001_Halle", "fehlt/ordner/a.pdf"])
def test_missing_file_or_folder_is_none(tmp_path, rel_path):
    """If the file is missing, the path is a folder or a folder before it is already missing:
    no file, no fault — that is no hit, no fault."""
    volume = tmp_path / "Projekte"
    (volume / "1001_Halle").mkdir(parents=True)
    assert file_store.file_under(volume, volume / rel_path) is None


def test_file_outside_the_volume_is_none(tmp_path):
    """Even an existing file next to the volume or reached via `..` does not count."""
    volume = tmp_path / "Projekte"
    volume.mkdir()
    secret = _file(tmp_path / "geheim.pdf")
    assert file_store.file_under(volume, secret) is None
    assert file_store.file_under(volume, volume / ".." / "geheim.pdf") is None


def test_unreachable_volume_is_an_environment(tmp_path):
    """If the volume itself is not there (network gone), that is no "not found" but a
    fault of the environment — otherwise a failed file store would mean "no file"."""
    volume = tmp_path / "Projekte"
    with pytest.raises(domain.Environment, match="File store unreadable"):
        file_store.file_under(volume, volume / "a.pdf")


def test_invalid_name_is_no_file(tmp_path):
    """A name the file system does not know at all (e.g. with a null character) is no file."""
    volume = tmp_path / "Projekte"
    volume.mkdir()
    assert file_store.file_under(volume, volume / "a\x00b.pdf") is None


@pytest.mark.parametrize("network_error", [59, 64, 121])
def test_network_error_as_einval_is_an_environment(tmp_path, monkeypatch, network_error):
    """Windows reports SMB errors 59/64/121 as EINVAL; the file
    is then not accessible (environment), not "missing"."""
    volume = tmp_path / "Projekte"
    path = _file(volume / "a.pdf")
    real = os.stat

    def stat(rel_path, *args, **kwargs):
        if os.fspath(rel_path).endswith("a.pdf"):
            raise OSError(0, "Netzwerkfehler", os.fspath(rel_path), network_error)
        return real(rel_path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", stat)
    with pytest.raises(domain.Environment):
        file_store.file_under(volume, path)


def test_reads_no_content_and_writes_nothing(tmp_path):
    volume = tmp_path / "Projekte"
    path = _file(volume / "a.pdf")
    beforehand = sorted((p, p.stat().st_mtime_ns) for p in tmp_path.rglob("*"))
    file_store.file_under(volume, path)
    assert sorted((p, p.stat().st_mtime_ns) for p in tmp_path.rglob("*")) == beforehand
