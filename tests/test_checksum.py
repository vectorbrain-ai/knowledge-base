"""Tests for `base.checksum`: SHA-256 of the content, 64 characters lowercase hex."""

import hashlib
import io
import re

import pytest

from tests.environment import places
from vbkb.base import checksum

EMPTY = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


def test_sha256_as_lowercase_hex_characters():
    """Both sides of a transfer calculate the same: SHA-256, 64 characters lowercase hex."""
    assert checksum.from_bytes(b"") == EMPTY
    total = checksum.from_bytes(b"Sendung")
    assert re.fullmatch(r"[0-9a-f]{64}", total)
    assert total == hashlib.sha256(b"Sendung").hexdigest()


def test_same_content_same_sum_other_content_other():
    """Basis for duplicate and "Prüfsumme übernehmen"."""
    assert checksum.from_bytes(b"Bauvertrag") == checksum.from_bytes(b"Bauvertrag")
    assert checksum.from_bytes(b"Bauvertrag") != checksum.from_bytes(b"Bauvertrag ")


def test_file_and_stream_like_bytes(tmp_path):
    content = bytes(range(256)) * 9000
    file = tmp_path / "plan.pdf"
    file.write_bytes(content)
    expected = checksum.from_bytes(content)
    assert checksum.from_file(file) == expected
    assert checksum.from_stream(io.BytesIO(content)) == expected
    copy = tmp_path / "kopie.pdf"
    copy.write_bytes(content)
    assert checksum.from_file(copy) == expected
    copy.write_bytes(content[:-1] + b"\x00")
    assert checksum.from_file(copy) != expected


def test_file_is_read_once_completely(tmp_path, monkeypatch):
    file = tmp_path / "plan.pdf"
    file.write_bytes(b"x" * 100)
    place = places.with_write(monkeypatch, "vbkb.base.checksum.from_stream")
    checksum.from_file(file)
    assert len(place.calls) == 1


def test_missing_file_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        checksum.from_file(tmp_path / "fehlt.pdf")
