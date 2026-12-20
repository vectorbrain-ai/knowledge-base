"""Checksum of a content: SHA-256, 64 characters lowercase hex.

A file is read completely exactly once for this.
"""

import hashlib
from typing import BinaryIO

from vbkb.base import files


def from_bytes(data: bytes) -> str:
    """Checksum of a content in memory."""
    return hashlib.sha256(data).hexdigest()


def from_stream(stream: BinaryIO) -> str:
    """Checksum of an opened binary stream, from the current position to the end."""
    return hashlib.file_digest(stream, "sha256").hexdigest()


def from_file(path: files.PathLike) -> str:
    """Checksum of a file; a missing or locked file is an `OSError`."""
    with open(files.long(path), "rb") as stream:
        return from_stream(stream)
