"""The heartbeat `<inbox>\\_pulse.json`: always the whole file, atomic, without a lock.

There is one writer (the tick of the service), hence no blocks and no lock: whatever it
passes replaces the file completely, even a broken one. The content is computed elsewhere; here
it is only written. If writing fails, the file stays as it was (and a missing one stays
missing): `OSError` to the caller. The inbox itself is not created.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from vbkb.base import files

FILE = "_pulse.json"


def path(inbox: Path) -> Path:
    """Where the heartbeat lies in the inbox."""
    return Path(inbox) / FILE


def write(inbox: Path, content: Mapping[str, Any]) -> None:
    """Replaces `_pulse.json` completely with `content` (indented JSON)."""
    files.write_json(path(inbox), dict(content))
