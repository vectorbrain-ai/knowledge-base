"""Docs into the memory: the folder `docs` of the code folder, whole, to the fixed place in
the memory.

The docs have a single source, the folder `docs` next to the package. For the workstations
a copy lies in a fixed folder directly in the root of the memory; its name is fixed in
English (`FOLDER`, like all names in the memory), it is never asked for. It is stored only on
command (setup and package update), never by itself at start.

The folder is always replaced whole, never mixed: the copy is first created next to the target,
then it takes its place in one step, and the old state is removed. If renaming fails, the old
state stays where it was. Everything outside the folder stays untouched.
"""

import os
import shutil
from pathlib import Path

from vbkb import domain
from vbkb.base import files
from vbkb.render import wording

SOURCE = Path(__file__).resolve().parents[2] / "docs"
# Name of the folder in the root of the memory, fixed in English like all names there.
FOLDER = "Knowledge-Base-Docs"


def store(memory: Path, source: Path | None = None) -> Path:
    """Stores the docs from `source` (otherwise `SOURCE`) as a fixed folder in the root of the
    memory and replaces an existing one completely; returns the folder. If source
    or memory are missing, storing is impossible, and nothing is created."""
    source = SOURCE if source is None else source
    if not os.path.isdir(files.long(source)):
        raise domain.RunImpossible(wording.text("docs.missing", source=source))
    if not os.path.isdir(files.long(memory)):
        raise domain.RunImpossible(wording.text("docs.memory_missing", memory=memory))
    name = FOLDER
    target = memory / name
    new = memory / f"{name}.{os.getpid()}.new"
    old = memory / f"{name}.{os.getpid()}.old"
    aside = put = False
    try:
        shutil.copytree(files.long(source), files.long(new))
        if os.path.lexists(files.long(target)):
            os.rename(files.long(target), files.long(old))
            aside = True
        os.rename(files.long(new), files.long(target))
        put = True
    finally:
        if aside and not put:
            os.rename(files.long(old), files.long(target))
        if os.path.lexists(files.long(new)):
            shutil.rmtree(files.long(new))
    if aside:
        shutil.rmtree(files.long(old))
    return target
