"""Whether a sent file may be stored — without AI, by extension, size and content.

- **Never:** Office with macros (by the extension, e.g. `.docm`, or by the content: a part
  `vbaProject.bin` in the Zip format, a storage `Macros` or `_VBA_PROJECT` in the old
  compound format) and executables (by the extension or by the header `MZ` of a Windows
  program) — even if the list of file types names them.
- **Only the positive list** `mobile_upload.file_type` (extension without dot, case does not
  matter); a file without an extension never counts.
- **Size** up to `mobile_upload.max_mb` MB.
- **ZIP** is never unpacked: an archive is a file like any other. Only the table of contents of
  an Office document in the Zip format is read.

No virus check: that is a matter for the file store and the workstations. The file still
lies with the channel (not in the file store); it is only read.
"""

import zipfile
from collections.abc import Iterable
from pathlib import Path

from vbkb.addons.mobile_upload import wording

MB = 1_000_000

MACRO_EXTENSIONS = frozenset(
    {"docm", "dotm", "xlsm", "xltm", "xlam", "xlsb", "pptm", "potm", "ppsm", "ppam", "sldm"}
)
EXECUTABLE = frozenset(
    {
        "exe",
        "com",
        "bat",
        "cmd",
        "ps1",
        "psm1",
        "vbs",
        "vbe",
        "js",
        "jse",
        "wsf",
        "wsh",
        "msi",
        "msp",
        "scr",
        "pif",
        "cpl",
        "dll",
        "jar",
        "hta",
        "lnk",
        "reg",
        "sh",
        "appx",
        "msix",
        "application",
        "gadget",
        "inf",
        "scf",
        "iso",
        "img",
        "vhd",
        "vhdx",
    }
)
# Office in the Zip format: macros sit in the part `vbaProject.bin`.
ZIP_OFFICE = frozenset({"docx", "dotx", "xlsx", "xltx", "pptx", "potx", "ppsx"})
# Old Office in the compound format: macros sit in storages of these names (UTF-16 in the dir).
UNION_OFFICE = frozenset({"doc", "dot", "xls", "xlt", "ppt", "pot", "pps"})

_PROGRAM_HEADER = b"MZ"
_UNION_HEADER = bytes.fromhex("d0cf11e0a1b11ae1")
_ZIP_HEADER = b"PK"
_MACRO_PART = "vbaproject.bin"
_MACRO_CACHE = tuple(name.encode("utf-16-le") for name in ("_VBA_PROJECT", "Macros"))


def extension(name: str) -> str:
    """The extension of the name, lowercase, without dot; empty if it has none."""
    return Path(name).suffix.lower().lstrip(".")


def allowed(file_type: Iterable[str]) -> frozenset[str]:
    """The extensions of the list, lowercase, without dot and whitespace."""
    return frozenset(e for e in (kind.strip().lower().lstrip(".") for kind in file_type) if e)


def reason(file: Path, file_type: Iterable[str], max_mb: int) -> str:
    """Why the file is not stored; empty if it may be. Reads at most the file itself
    (not readable: `OSError`)."""
    file = Path(file)
    kind = extension(file.name)
    if kind in MACRO_EXTENSIONS:
        return wording.text("mobile_upload.reason.macro")
    if kind in EXECUTABLE:
        return wording.text("mobile_upload.reason.executable")
    if not kind:
        return wording.text("mobile_upload.reason.none_extension")
    if kind not in allowed(file_type):
        return wording.text("mobile_upload.reason.extension", extension=kind)
    if file.stat().st_size > max_mb * MB:
        return wording.text("mobile_upload.reason.too_large", limit=max_mb)
    with open(file, "rb") as stream:
        header = stream.read(len(_UNION_HEADER))
    if header.startswith(_PROGRAM_HEADER):
        return wording.text("mobile_upload.reason.executable")
    if kind in ZIP_OFFICE or header.startswith(_ZIP_HEADER):
        return _zip_office(file, office=kind in ZIP_OFFICE | UNION_OFFICE)
    if kind in UNION_OFFICE and header == _UNION_HEADER:
        content = file.read_bytes()
        if any(name in content for name in _MACRO_CACHE):
            return wording.text("mobile_upload.reason.macro")
    return ""


def _zip_office(file: Path, *, office: bool) -> str:
    """A file in the Zip format, whatever its extension: only read the table of contents,
    unpack nothing; with a part `vbaProject.bin` never. If the directory is
    not readable (also a name that is not in the given character set), it is not a
    valid Zip: rejected under an Office extension, otherwise like any other file."""
    try:
        with zipfile.ZipFile(file) as archive:
            names = archive.namelist()
    except (zipfile.BadZipFile, UnicodeDecodeError, ValueError, EOFError):
        return wording.text("mobile_upload.reason.none_office") if office else ""
    if any(name.lower().rsplit("/", 1)[-1] == _MACRO_PART for name in names):
        return wording.text("mobile_upload.reason.macro")
    return ""
