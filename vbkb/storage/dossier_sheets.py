"""Dossier and free-folder folders in the memory and the generated sheets in them.

Creates the folders (never the memory itself), renames them or moves them to another
type, and writes or deletes the sheets that the program generates: page, web page,
document index, parties and the list of logs and images (name configurable, `_<…>.md`).
Only these sheets are written — what humans write belongs to `human_task` —, always
whole and atomic, and only if the text changes. The page of a new dossier is created
exclusively. Of the page only the header is read (for the lists), never back into the
parts.
"""

import contextlib
import errno
import json
import os
import re
import shutil
from collections.abc import Callable, Collection, Iterable
from pathlib import Path
from typing import Any

from vbkb.base import files, rel_path_text
from vbkb.storage import dossier_key, dossier_parts, human_task

PAGE = "_Project.md"
WEB_PAGE = "_Project.html"
DOCUMENT_INDEX = "_Document_Index.md"
PARTIES = "_Parties.md"
SHEETS = (PAGE, WEB_PAGE, DOCUMENT_INDEX, PARTIES)

_LIST = re.compile(r"_[^<>:\"/\\|?*\x00-\x1f]+\.md")
_HUMAN = frozenset(n.lower() for n in (human_task.NOTES, human_task.PLACEHOLDER))


# --- Folders ----------------------------------------------------------------------------------


def dossier(dossier_folder: Path, dossier_name: str) -> Path:
    """The folder of a dossier: `<dossier folder of the type>\\<dossier name>`, flat, name as
    stored."""
    return Path(dossier_folder) / _name(dossier_name)


def dossier_create(dossier_folder: Path, dossier_name: str) -> Path:
    """Creates the folder of a dossier (and the dossier folder of the type if it is missing)."""
    folder = dossier(dossier_folder, dossier_name)
    _create(Path(dossier_folder).parent, folder)
    return folder


def unit(root: Path, rel_path: str) -> Path:
    """The folder for a path from the server below `root`, each name in it cleaned: a subfolder
    below the folder of its case, or a free folder (`free_folder`)."""
    return Path(root).joinpath(*_parts(rel_path))


def free_folder(root: Path, rel_path: str) -> Path:
    """The folder of a free folder: its full path below the root, mirrored as on the server. If its
    source had cases before, the dossier of the same name is its folder; that name is not cleaned
    (`dossier`)."""
    folder = unit(root, rel_path)
    stored = Path(root) / rel_path
    if stored == folder or "/" in rel_path or not is_there(stored):
        return folder
    return stored


def is_there(folder: Path) -> bool:
    """Whether this folder is there under exactly this name."""
    if not _opens(folder) or not os.path.isdir(files.long(folder)):
        return False
    # Every system carries a cleaned name; only for others the listing is worth its price.
    return unit(folder.parent, folder.name) == folder or folder.name in _names(folder.parent)


def _opens(folder: Path) -> bool:
    """Whether the path leads to this folder. Windows drops a dot or a space at the end and opens
    another one, even if the listing has both."""
    return os.path.basename(files.long(folder)) == folder.name


def free_folder_create(root: Path, rel_path: str) -> Path:
    """Creates the folder of a free folder (and the root if it is missing)."""
    folder = free_folder(root, rel_path)
    _create(Path(root).parent, folder)
    return folder


def subfolder_create(dossier_folder: Path, rel_paths: Iterable[str], placeholder_text: str) -> None:
    """Creates, per subfolder of the case, a folder in the dossier, with a placeholder if it
    is missing. `placeholder_text` comes from the caller (its language file).

    A subfolder that vanishes on the server stays.
    """
    for subfolder in [unit(dossier_folder, rel_path) for rel_path in rel_paths]:
        _create(Path(dossier_folder), subfolder)
        human_task.placeholder_create(subfolder, placeholder_text)


def rename(old: Path, new: Path) -> None:
    """Renames a dossier or free-folder folder or moves it to another type.

    An existing target is never overwritten (`FileExistsError`); it creates the dossier
    folder of the new
    type if it is missing.
    """
    _name(Path(new).name)
    if os.path.lexists(files.long(new)):
        raise FileExistsError(errno.EEXIST, "target already exists", os.fspath(new))
    _create(Path(new).parent.parent, Path(new).parent)
    os.rename(files.long(old), files.long(new))


def free_folder_remove(root: Path, rel_path: str) -> bool:
    """Deletes the folder of a free folder completely and then the empty intermediate folders
    above it, up to the
    root (which stays). `False` if the folder was not there."""
    folder = free_folder(root, rel_path)
    if not os.path.isdir(files.long(folder)):
        return False
    shutil.rmtree(files.long(folder))
    above = folder.parent
    while above != Path(root) and _is_empty(above):
        os.rmdir(files.long(above))
        above = above.parent
    return True


def is_dossier(folder: Path) -> bool:
    """Whether this folder is a dossier: it holds the page, the key or the state; no free folder
    gets one of them. Only the names count, so a broken key is no obstacle. A folder that cannot
    be listed is an `OSError`, never "no"."""
    names = _names(folder)
    return PAGE in names or (
        dossier_parts.PARTS in names
        and not _names(dossier_parts.parts_folder(folder)).isdisjoint(
            {dossier_key.FILE, dossier_parts.STATE}
        )
    )


def _names(folder: Path) -> set[str]:
    try:
        with os.scandir(files.long(folder)) as entries:
            return {e.name for e in entries}
    except FileNotFoundError:
        return set()


def free_folder_foreign(
    folder: Path,
    known: Iterable[Path],
    placeholder_texts: Collection[str],
    *,
    ignore: Iterable[str] = (),
) -> bool:
    """Whether the folder of a free folder holds a file the program did not write: neither the
    document index nor the web page nor one of `known` (the analyses) nor an unchanged placeholder
    (one of `placeholder_texts`). `ignore` are file names (lower case) that do not count.
    Yes also if something in it is not readable."""
    long = files.long(folder)
    if not os.path.isdir(long):
        return False
    own = {Path(DOCUMENT_INDEX), Path(WEB_PAGE)}
    own |= {Path(path).relative_to(folder) for path in known}
    placeholders = _placeholders(placeholder_texts)

    def fail(error: OSError) -> None:
        raise error

    try:
        for above, _, names in os.walk(long, onerror=fail):
            for name in names:
                file = Path(above, name).relative_to(long)
                if file in own or name.lower() in ignore:
                    continue
                if (
                    name != human_task.PLACEHOLDER
                    or files.read_text(folder / file) not in placeholders
                ):
                    return True
    except OSError:
        return True
    return False


def empty_subfolder_remove(
    dossier_folder: Path, abandon: Callable[[str], bool], placeholder_texts: Collection[str]
) -> tuple[str, ...]:
    """Deletes subfolders of the dossier for which `abandon(rel_path)` applies and which are
    empty.

    Empty means: nothing in it except the placeholder `_Folder.md` in its original form
    (one of `placeholder_texts`, all the caller may have written)
    and empty subfolders. What a human put in or changed in the placeholder
    stays. `_Parts` is never entered. Result: the paths (with `/`) of the deleted folders.
    """
    remove: list[str] = []
    _empty_remove(Path(dossier_folder), "", abandon, remove, _placeholders(placeholder_texts))
    return tuple(remove)


def _empty_remove(
    folder: Path,
    rel_path: str,
    abandon: Callable[[str], bool],
    remove: list[str],
    placeholders: Collection[str],
) -> None:
    for name in _subfolder_names(folder):
        if not rel_path and name == dossier_parts.PARTS:
            continue
        mobile = f"{rel_path}/{name}" if rel_path else name
        _empty_remove(folder / name, mobile, abandon, remove, placeholders)
        under = folder / name
        if abandon(mobile) and _is_empty(under, placeholders):
            with contextlib.suppress(FileNotFoundError):
                os.remove(files.long(under / human_task.PLACEHOLDER))
            os.rmdir(files.long(under))
            remove.append(mobile)


def _subfolder_names(folder: Path) -> list[str]:
    with os.scandir(files.long(folder)) as entries:
        names = sorted(e.name for e in entries if e.is_dir(follow_symlinks=False))
    return [name for name in names if _opens(folder / name)]


def _placeholders(texts: Iterable[str]) -> set[str]:
    return {human_task.placeholder_content(text) for text in texts}


def _is_empty(folder: Path, placeholders: Collection[str] = ()) -> bool:
    with os.scandir(files.long(folder)) as entries:
        names = [e.name for e in entries]
    if placeholders and human_task.PLACEHOLDER in names:
        if files.read_text(folder / human_task.PLACEHOLDER) in placeholders:
            names.remove(human_task.PLACEHOLDER)
    return not names


def _create(must_present_be: Path, folder: Path) -> None:
    if not os.path.isdir(files.long(must_present_be)):
        raise FileNotFoundError(errno.ENOENT, "Folder missing", os.fspath(must_present_be))
    os.makedirs(files.long(folder), exist_ok=True)


def _name(name: str) -> str:
    if (
        not isinstance(name, str)
        or not name.strip()
        or name in (".", "..")
        or rel_path_text.FORBIDDEN_IN_FILE_NAMES.search(name)
    ):
        raise ValueError(f"not a folder name: {name!r}")
    return name


def _parts(rel_path: str) -> list[str]:
    """The folder names in the memory for a path from the server with `/`. A name that Linux allows
    and Windows does not is cleaned like that of a file (`own_name`), each by itself."""
    parts = rel_path.split("/")
    if rel_path_text.absolute(f"{rel_path}/") or not {"", ".", ".."}.isdisjoint(parts):
        raise ValueError(f"not a path below the folder: {rel_path!r}")
    # The `_` in front keeps a space at the beginning: Windows allows it there.
    return [rel_path_text.own_name(f"_{part}", part)[1:] for part in parts]


# --- Sheets -----------------------------------------------------------------------------------


def page(dossier_folder: Path) -> Path:
    """Location of the page of a dossier."""
    return Path(dossier_folder) / PAGE


def page_create(dossier_folder: Path, text: str) -> bool:
    """Creates the page of a new dossier if it is missing; an existing one stays (`False`)."""
    return files.create(page(dossier_folder), text)


def write(dossier_folder: Path, sheet: str, text: str) -> bool:
    """Writes a generated sheet completely anew if the text changes; `True` if written.

    Allowed are `SHEETS` and the list `_<…>.md`; the folder must be there.
    """
    location = Path(dossier_folder) / _sheet(sheet)
    data = text.encode("utf-8", "backslashreplace")
    if files.read_bytes(location) == data:
        return False
    files.write_bytes(location, data)
    return True


def delete(dossier_folder: Path, sheet: str) -> bool:
    """Deletes a generated sheet; `False` if it was not there."""
    location = Path(dossier_folder) / _sheet(sheet)
    with contextlib.suppress(FileNotFoundError):
        os.remove(files.long(location))
        return True
    return False


def _sheet(sheet: str) -> str:
    if sheet in SHEETS:
        return sheet
    if isinstance(sheet, str) and _LIST.fullmatch(sheet) and sheet.lower() not in _HUMAN:
        return sheet
    raise ValueError(f"not a generated sheet of the dossier: {sheet!r}")


# --- Header of the page -----------------------------------------------------------------------


def header_read(dossier_folder: Path) -> dict[str, Any] | None:
    """The fields in the header of the page (between `---` at the very top); `None` without a
    page, `{}` without a header.

    Values: `"…"` and `'…'` without quotes, `[a, b]` as a list, `null` and empty as `None`,
    everything else as text.
    """
    text = files.read_text(page(dossier_folder))
    if text is None:
        return None
    lines = text.split("\n")
    if not lines or lines[0].rstrip() != "---":
        return {}
    header: dict[str, Any] = {}
    for line in lines[1:]:
        if line.rstrip() == "---":
            return header
        name, separator, value = line.partition(":")
        if separator and name.strip() and not line[:1].isspace():
            header[name.strip()] = _value(value.strip())
    return {}


def _value(text: str) -> Any:
    if text in ("", "null", "~"):
        return None
    if len(text) >= 2 and text[0] == text[-1] == '"':
        try:
            return json.loads(text)
        except ValueError:
            return text[1:-1]
    if len(text) >= 2 and text[0] == text[-1] == "'":
        return text[1:-1].replace("''", "'")
    if text.startswith("[") and text.endswith("]"):
        return [_value(part.strip()) for part in text[1:-1].split(",") if part.strip()]
    return text
