"""Docs into the memory: the folder `docs` of the code folder, whole, to the fixed place in
the memory.

The docs have a single source, the folder `docs` next to the package. For the workstations
a copy lies in a fixed folder directly in the root of the memory; its name is fixed in
English (`FOLDER`, like all names in the memory), it is never asked for. It is stored only on
command (setup and package update), never by itself at start.

The folder is always replaced whole, never mixed: the copy is first created next to the target,
then it takes its place in one step, and the old state is removed. If renaming fails, the old
state stays where it was. Everything outside the folder stays untouched.

Besides the docs of the core, the docs of the hung-in modules go along: every package (a folder
with `__init__.py`) in the given folders of the mount point that has a subfolder `docs` is
copied to `addons/<package name>/` inside the new copy, before the single renaming, so the
exchange still happens wholly or not at all. A module is never loaded for this; the core names
none.
"""

import os
import shutil
from collections.abc import Sequence
from pathlib import Path

from vbkb import domain
from vbkb.base import files
from vbkb.config import module_directory
from vbkb.render import wording

SOURCE = Path(__file__).resolve().parents[2] / "docs"
# Name of the folder in the root of the memory, fixed in English like all names there.
FOLDER = "Knowledge-Base-Docs"
# Subfolder of the stored docs that holds the docs of the hung-in modules, one folder each.
ADDONS = "addons"


def store(memory: Path, source: Path | None = None, mount_folders: Sequence[Path] = ()) -> Path:
    """Stores the docs from `source` (otherwise `SOURCE`) as a fixed folder in the root of the
    memory and replaces an existing one completely; returns the folder. If source
    or memory are missing, storing is impossible, and nothing is created. The `docs` of every
    package in `mount_folders` (the valid folders of the mount point) go along to
    `addons/<package name>/`, inside the new copy, so a failing copy leaves the old state whole."""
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
        for package, docs_folder in module_directory.addon_docs(mount_folders).items():
            shutil.copytree(files.long(docs_folder), files.long(new / ADDONS / package))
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
