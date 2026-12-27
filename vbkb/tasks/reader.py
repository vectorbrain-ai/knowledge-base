"""Reader per file format: reads the beginning or the whole text of a file.

The beginning (reading in) is truncated to `read.text_truncate` and for scans reads at most
`read.ocr_pages` pages by text recognition; the full text (deep scan) truncates only at
`read.depth_truncate` and recognizes all pages. One reader per extension: PDF via pdftotext,
pages without text via pypdfium2 (PDFium) and Tesseract; Word via python-docx, old Word via
LibreOffice; Excel via openpyxl and xlrd; mails via `email` and olefile; plain text itself. An
extension without a reader yields only the name with a warning, an empty file empty text; neither
is an error.

What the reader cannot do, it reports with the kind of failure and catches nothing:
`terms.Environment` if it is the machine (program missing, library cannot be loaded),
`terms.Timeout` after the deadline of an external program, `ToolError` with the
return value if an external program fails. Errors of the libraries and `OSError` when opening
go out unchanged; whether it is the file or the machine is decided by the caller.

Reading libraries are loaded only at the first read. PDFium is not thread-safe and never runs
in two threads at once; Tesseract may run in parallel. LibreOffice never runs twice at once,
with a fixed profile of its own in the work folder (`running\\reader\\`), which discards a hanging
or crashing LibreOffice. The page images of the text recognition lie there too, per file in
a folder of its own that disappears afterwards.
"""

import codecs
import contextlib
import dataclasses
import email
import email.policy
import email.utils
import functools
import html.parser
import importlib
import io
import os
import re
import secrets
import shutil
import struct
import sys
import threading
from collections.abc import Callable, Iterable, Iterator, Sequence
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

from vbkb import domain
from vbkb.base import checksum, clock, files, log, processes, variables
from vbkb.config import settings
from vbkb.render import wording
from vbkb.storage import text_cache

MAIL_EXTENSIONS = frozenset({"msg", "eml"})
EXTENSION_FULL = frozenset({"pdf", "docx", "xlsx", "xlsm", "xls", "doc", "txt", "csv", "md"})
EXTENSION_BEGINNING = EXTENSION_FULL | MAIL_EXTENSIONS

OCR_MODE_FULL = "alle-seiten"
OCR_DPI = 300
INCH_PER_POINT = 1 / 72
OFFICE_LOCK_FILE = "~$"
ZIP_IDENTIFIER = b"PK\x03\x04"

RUNNING = "running"
READER_FOLDER = "reader"
SOFFICE_PROFILE = "_soffice_profile"
SOFFICE_FILTER = "txt:Text (encoded):UTF8"
# On Windows an NTSTATUS error: the program crashed at start or in the middle.
FAILED_START_MASK = 0xC0000000
PROFILE_WAIT_TICKS = 20
PROFILE_WAIT_S = 0.5
PROFILE_TEMPLATE = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<oor:items xmlns:oor="http://openoffice.org/2001/registry" '
    'xmlns:xs="http://www.w3.org/2001/XMLSchema" '
    'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n'
    '<item oor:path="/org.openoffice.Office.Jobs/Jobs/'
    "org.openoffice.Office.Jobs:Job['UpdateCheck']/Arguments\">"
    '<prop oor:name="AutoCheckEnabled" oor:op="fuse"><value>false</value></prop></item>\n'
    "</oor:items>\n"
)

GAP_DOC = (
    "no text extractor for .doc - LibreOffice not available (machine.soffice); "
    "will be read once it is set up"
)
NONE_OUTPUT = "LibreOffice produced no output file"
ATTACHMENT_WITHOUT_NAMES = "reader.attachment_without_name"  # key of the wording
MAIL_WITHOUT_NAMES = "Mail"
MAIL_TOO_DEPTH = "embedded mail nested too deeply, its attachments not captured"

_log = log.logger(__name__)
_pdf_lock = threading.Lock()
_soffice_lock = threading.Lock()
_load_lock = threading.Lock()


# --- Result and error ------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True, kw_only=True)
class WasRead:
    """What the reader delivers from a file; empty means not present.

    `truncated` means: text truncated or not all pages recognized. `ocr_pages` are the pages read
    by text recognition, `dimension_inch` (width, height) the size of a plan; mail fields only for
    mails, `ocr_mode` only for the full text of a PDF. `content` is, for a mail, the attachments as
    files, as `attachment_fetch` fetches them out; `attachments` by contrast names every
    attachment of the top level as it stands in the mail.
    """

    kind: str
    text_source: str
    text: str = ""
    truncated: bool = False
    warning: str | None = None
    ocr_pages: tuple[int, ...] = ()
    dimension_inch: tuple[float, float] | None = None
    ocr_mode: str | None = None
    subject: str | None = None
    sender: str | None = None
    date_mail: datetime | None = None
    attachments: tuple[domain.Attachment, ...] = ()
    content: tuple[text_cache.ArchiveContent, ...] = ()


class ToolError(domain.UnitError):
    """An external program failed on the file; `return_value` is its return value."""

    def __init__(self, text: str, return_value: int) -> None:
        super().__init__(text)
        self.return_value = return_value


class _WithoutOutput(domain.UnitError):
    """LibreOffice ran without error but wrote no output file."""


@dataclasses.dataclass
class _SofficeState:
    """What this process knows about its LibreOffice: number of its own profile, whether it has
    already converted, whether the process stays with the default profile."""

    number: int = 0
    proven: bool = False
    default_profile: bool = False


_soffice = _SofficeState()


# --- Entry point -----------------------------------------------------------------------------


def has_reader(extension: str, depth: str = text_cache.BEGINNING) -> bool:
    """Whether there is a reader of this depth for the extension (without dot, case does not
    matter)."""
    extension = extension.lower().lstrip(".")
    return extension in (EXTENSION_FULL if depth == text_cache.FULL else EXTENSION_BEGINNING)


def truncate(text: str | None, limit: int) -> tuple[str, bool]:
    """Truncates the text to `limit` characters; plus whether it was truncated. `None` is empty
    text."""
    if text is None:
        return "", False
    if len(text) > limit:
        return text[:limit], True
    return text, False


def read(path: Path, *, depth: str, values: settings.Settings) -> WasRead:
    """Reads the beginning (`text_cache.BEGINNING`) or the whole text (`text_cache.FULL`)."""
    if depth not in text_cache.DEPTHS:
        raise ValueError(f"not a read depth: {depth!r}")
    path = Path(path)
    extension = path.suffix[1:].lower()
    kind = _kind(extension)
    if path.name.startswith(OFFICE_LOCK_FILE):
        return WasRead(kind=kind, text_source="lock_file", warning="Office lock file - not read")
    if not has_reader(extension, depth):
        warning = f"no text extractor for .{extension}" if extension else "no text extractor"
        return WasRead(kind=kind, text_source="ohne-leser", warning=warning)
    if os.stat(files.long(path)).st_size == 0:
        return WasRead(kind=kind, text_source="leere-datei")
    if extension == "pdf":
        return _pdf(path, depth, values)
    if extension == "docx":
        return _docx(path, depth, values)
    if extension in ("xlsx", "xlsm"):
        return _xlsx(path, depth, values)
    if extension == "xls":
        return _xls(path, depth, values)
    if extension == "doc":
        return _doc(path, depth, values)
    if extension == "eml":
        return _eml(path, depth, values)
    if extension == "msg":
        return _msg(path, depth, values)
    return _plain_text(path, depth, values, extension)


def _kind(extension: str) -> str:
    if extension == "pdf":
        return "text-pdf"
    if extension == "xlsm":
        return "xlsx"
    return extension or "ohne-endung"


def _limit(depth: str, values: settings.Settings) -> int:
    key = "read.text_truncate" if depth == text_cache.BEGINNING else "read.depth_truncate"
    return values.value(key)


def _truncated(was_read: WasRead, depth: str, values: settings.Settings) -> WasRead:
    text, truncated = truncate(was_read.text, _limit(depth, values))
    return dataclasses.replace(was_read, text=text, truncated=was_read.truncated or truncated)


# --- Libraries and external programs ---------------------------------------------------------


def _library(name: str) -> ModuleType:
    """Loads a reading library; if it cannot be loaded on the machine, that is `Environment`, and
    half-loaded modules are gone again, so that the next attempt starts fresh."""
    with _load_lock:
        beforehand = set(sys.modules)
        try:
            return importlib.import_module(name)
        except (ImportError, OSError) as error:
            for new in set(sys.modules) - beforehand:
                del sys.modules[new]
            raise domain.Environment(
                f"Library {name} cannot be loaded on this computer ({error})"
            ) from error


def _program(values: settings.Settings, key: str, name: str) -> str:
    value = values.value(key)
    find = processes.program_find(value)
    if find is None:
        raise domain.Environment(
            f"{name} not found ({key}: {value or 'empty'}) — set it up on the computer"
        )
    return find


def _run(
    name: str,
    command: Sequence[str],
    deadline_s: float,
    *,
    folder: str | None = None,
    environment: dict[str, str] | None = None,
) -> processes.Result:
    """Starts an external program with a deadline; deadline and missing program as terms."""
    try:
        return processes.run_with_deadline(
            command, deadline_s=deadline_s, work_dir=folder, environment=environment
        )
    except processes.Timeout as error:
        text = f"{name}: deadline of {deadline_s:g} s exceeded"
        raise domain.Timeout(text) from error
    except FileNotFoundError as error:
        raise domain.Environment(f"{name} not found ({command[0]}) — on the computer") from error


def _failed(name: str, result: processes.Result) -> ToolError:
    notice = result.error_output.decode("utf-8", "replace").strip()[:300]
    text = f"{name} ended with return value {result.return_value}"
    return ToolError(f"{text}: {notice}" if notice else text, result.return_value)


@contextlib.contextmanager
def _workplace(values: settings.Settings) -> Iterator[Path]:
    """A folder of its own under `running\\reader\\` for page images and outputs, gone
    afterwards."""
    root = _reader_folder(values)
    os.makedirs(files.long(root), exist_ok=True)
    folder = root / f"tasks_{os.getpid()}_{secrets.token_hex(4)}"
    os.mkdir(files.long(folder))
    try:
        yield folder
    finally:
        _clean_up(folder)


def _copy(path: Path, folder: Path) -> Path:
    """Copy with a short name in `folder`, for an external program that cannot open the path of the
    file (`files.program_suitable`); it disappears with the folder."""
    copy = folder / f"source{path.suffix.lower()}"
    shutil.copyfile(files.long(path), files.long(copy))
    return copy


def _reader_folder(values: settings.Settings) -> Path:
    return Path(values.start.work_dir) / RUNNING / READER_FOLDER


def _clean_up(folder: Path) -> None:
    """Removes a folder of its own; if someone still holds it, it stays (means nothing)."""
    try:
        shutil.rmtree(files.long(folder))
    except FileNotFoundError:
        pass
    except OSError as error:
        _log.warning("Reader: %s not cleaned up (%s); left in place", folder, log.error_text(error))


# --- PDF -------------------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class _Page:
    number: int
    width_inch: float
    height_inch: float
    with_image: bool

    def large(self, limit: float) -> bool:
        return max(self.width_inch, self.height_inch) > limit

    def dimension(self) -> str:
        return wording.text("reader.dimension", width=self.width_inch, height=self.height_inch)


def _pdf(path: Path, depth: str, values: settings.Settings) -> WasRead:
    """Text via pdftotext; a scan (too little text) by text recognition, a plan not at all.

    In a typed PDF every page with too little text, but with an image, is recognized.
    """
    text = _pdftotext(path, values)
    threshold = values.value("read.scan_threshold_char")
    ocr_mode = OCR_MODE_FULL if depth == text_cache.FULL else None
    if _char(text) < threshold:
        return _truncated(_scan(path, depth, values, ocr_mode), depth, values)
    page_texts = text.split("\f")
    if page_texts and page_texts[-1] == "":
        page_texts.pop()
    arm = [n for n, t in enumerate(page_texts, start=1) if _char(t) < threshold]
    was_read = WasRead(kind="text-pdf", text_source="pdftotext", text=text, ocr_mode=ocr_mode)
    if not arm:
        return _truncated(was_read, depth, values)
    _, pages = _pdf_pages(path, arm)
    candidates = [pages[n] for n in arm if n in pages and pages[n].with_image]
    at_most = len(candidates)
    if depth == text_cache.BEGINNING:
        at_most = min(at_most, values.value("read.ocr_pages"))
    detect, warnings = _ocr(path, candidates[:at_most], values)
    for number, page_text in detect.items():
        page_texts[number - 1] = page_text
    was_read = dataclasses.replace(
        was_read,
        text="".join(f"{t}\f" for t in page_texts),
        truncated=len(candidates) > at_most,
        warning=_connection(warnings),
        ocr_pages=tuple(detect),
    )
    return _truncated(was_read, depth, values)


def _scan(path: Path, depth: str, values, ocr_mode: str | None) -> WasRead:
    """A scan: page 1 is measured (plan or not), the first pages are recognized."""
    beginning = depth == text_cache.BEGINNING
    window = range(1, values.value("read.ocr_pages") + 1) if beginning else None
    count, pages = _pdf_pages(path, window)
    limit = values.value("read.ocr_max_edge_inch")
    first = pages.get(1)
    if first is not None and first.large(limit):
        return WasRead(
            kind="scan-plan",
            text_source="kein-ocr-grossformat",
            dimension_inch=(first.width_inch, first.height_inch),
            warning=wording.text("reader.large_format", dimension=first.dimension()),
            ocr_mode=ocr_mode,
        )
    candidates = [page for _, page in sorted(pages.items()) if page.with_image]
    detect, warnings = _ocr(path, candidates, values)
    return WasRead(
        kind="scan-pdf",
        text_source="ocr",
        text="".join(detect.values()),
        truncated=count > len(pages),
        warning=_connection(warnings),
        ocr_pages=tuple(detect),
        ocr_mode=ocr_mode,
    )


def _pdftotext(path: Path, values: settings.Settings) -> str:
    program = _program(values, "machine.pdftotext", "pdftotext")
    if files.program_suitable(path):
        return _pdftotext_run(program, path, values)
    with _workplace(values) as folder:
        return _pdftotext_run(program, _copy(path, folder), values)


def _pdftotext_run(program: str, path: Path, values: settings.Settings) -> str:
    command = [program, "-enc", "UTF-8", files.for_program(files.long(path)), "-"]
    result = _run("pdftotext", command, values.value("read.deadline_text_s"))
    if result.return_value != 0:
        raise _failed("pdftotext", result)
    return result.output.decode("utf-8", "replace")


def _char(text: str) -> int:
    """Real characters: the words of the text with one space between each — whitespace at the
    edge does not count, whitespace between words once (golden master: "Making plans simpler"
    is a text layer with 20 characters, seven "℄" on seven lines are without text)."""
    return len(" ".join(text.split()))


@contextlib.contextmanager
def _pdf_document(path: Path) -> Iterator[tuple[ModuleType, Any]]:
    """The PDF opened by PDFium, never in two threads at once. PDFium gets the file stream, so
    long paths and umlauts go through Python as with Word."""
    pdfium = _library("pypdfium2")
    with _pdf_lock, open(files.long(path), "rb") as stream:
        document = pdfium.PdfDocument(stream)
        try:
            yield pdfium, document
        finally:
            document.close()


def _pdf_pages(path: Path, numbers: Iterable[int] | None) -> tuple[int, dict[int, _Page]]:
    """Page count and size (crop box, rotation included) including "has an image" of the named
    pages (`None` = all); a drawing (vector graphic, such as a plan) counts like an image, also
    inside a form object, only an empty page does not."""
    with _pdf_document(path) as (pdfium, document):
        drawn = (pdfium.raw.FPDF_PAGEOBJ_IMAGE, pdfium.raw.FPDF_PAGEOBJ_PATH)
        count = len(document)
        choose = range(1, count + 1) if numbers is None else numbers
        pages = {}
        for number in choose:
            if 1 <= number <= count:
                page = document[number - 1]
                try:
                    width, height = page.get_size()
                    pages[number] = _Page(
                        number=number,
                        width_inch=round(width * INCH_PER_POINT, 1),
                        height_inch=round(height * INCH_PER_POINT, 1),
                        with_image=next(page.get_objects(filter=drawn), None) is not None,
                    )
                finally:
                    page.close()
    return count, pages


def _ocr(
    path: Path, candidates: list[_Page], values: settings.Settings
) -> tuple[dict[int, str], list[str]]:
    """Recognizes the pages in turn, per page `===== Page N =====` (fixed English, the text goes
    to the AI) and its text; at most one page image lies on disk at a time. Large-format pages
    are only noted.

    Returns the recognized texts by page and the warnings.
    """
    limit = values.value("read.ocr_max_edge_inch")
    detect: dict[int, str] = {}
    warnings: list[str] = []
    too_read = []
    for page in candidates:
        if page.large(limit):
            warnings.append(
                wording.text(
                    "reader.large_format_page", page=page.number, dimension=page.dimension()
                )
            )
        else:
            too_read.append(page)
    if not too_read:
        return detect, warnings
    with _workplace(values) as folder:
        for page in too_read:
            image = folder / f"page_{page.number}.pgm"
            _page_image(path, page.number, image)
            try:
                text = _tesseract(image, values)
            finally:
                os.remove(files.long(image))
            if not text.endswith("\n"):
                text += "\n"
            detect[page.number] = f"===== Page {page.number} =====\n{text}"
    return detect, warnings


def _page_image(path: Path, number: int, image: Path) -> None:
    """The page in gray at `OCR_DPI`, form fields included, as PGM (binary, one byte per pixel):
    Tesseract reads it without a further library."""
    with _pdf_document(path) as (pdfium, document):
        document.init_forms()
        page = document[number - 1]
        try:
            bitmap = page.render(
                scale=OCR_DPI * INCH_PER_POINT,
                grayscale=True,
                force_bitmap_format=pdfium.raw.FPDFBitmap_Gray,
            )
            width, height, stride = bitmap.width, bitmap.height, bitmap.stride
            pixels = bytes(bitmap.buffer)
        finally:
            page.close()
    with open(files.long(image), "wb") as out:
        out.write(b"P5\n%d %d\n255\n" % (width, height))
        for row in range(height):
            out.write(pixels[row * stride : row * stride + width])


def _tesseract(image: Path, values: settings.Settings) -> str:
    program = _program(values, "machine.tesseract", "Tesseract")
    # The PGM carries no resolution; without it Tesseract guesses and splits tables differently.
    command = [program, "--dpi", str(OCR_DPI)]
    tessdata = values.value("machine.tessdata")
    if tessdata.strip():
        command += ["--tessdata-dir", variables.expand(tessdata.strip())]
    command += [files.for_program(files.long(image)), "stdout"]
    command += ["-l", values.value("read.ocr_language")]
    # Several pages are already recognized in parallel; with threads of its own, each Tesseract
    # process slows the others down until the deadline is exceeded.
    result = _run(
        "Tesseract",
        command,
        values.value("read.deadline_text_s"),
        environment={"OMP_THREAD_LIMIT": "1"},
    )
    if result.return_value != 0:
        raise _failed("Tesseract", result)
    return result.output.decode("utf-8", "replace")


def _connection(warnings: list[str]) -> str | None:
    return "; ".join(warnings) or None


# --- Word ------------------------------------------------------------------------------------


def _docx(path: Path, depth: str, values: settings.Settings) -> WasRead:
    """Paragraphs and tables in their order; per table row the cells separated by tab."""
    docx = _library("docx")
    with open(files.long(path), "rb") as stream:
        document = docx.Document(stream)
    lines = []
    for part in document.iter_inner_content():
        if hasattr(part, "rows"):
            lines += ["\t".join(cell.text for cell in row.cells) for row in part.rows]
        else:
            lines.append(part.text)
    was_read = WasRead(kind="docx", text_source="python-docx", text="\n".join(lines))
    return _truncated(was_read, depth, values)


# --- Tables ----------------------------------------------------------------------------------


def _xlsx(path: Path, depth: str, values: settings.Settings) -> WasRead:
    """Last saved cell values, no formulas."""
    with open(files.long(path), "rb") as stream:
        return _xlsx_stream(stream, "xlsx", depth, values)


def _xlsx_stream(stream: Any, kind: str, depth: str, values: settings.Settings) -> WasRead:
    openpyxl = _library("openpyxl")
    cap = values.value("read.xlsx_max_lines")
    workbook = openpyxl.load_workbook(stream, read_only=True, data_only=True)
    try:
        sheets = (
            (sheet.title, sheet.iter_rows(min_row=1, min_col=1, values_only=True))
            for sheet in workbook.worksheets
        )
        lines, overall = _table_lines(sheets, cap)
    finally:
        workbook.close()
    return _table(kind, "openpyxl", lines, overall, cap, depth, values)


def _xls(path: Path, depth: str, values: settings.Settings) -> WasRead:
    """Old Excel; date and time as for xlsx as date text, whole numbers without `.0`.

    If the content is an XLSX (ZIP signature), openpyxl reads it; the type stays `xls`."""
    with open(files.long(path), "rb") as stream:
        data = stream.read()
    if data.startswith(ZIP_IDENTIFIER):
        return _xlsx_stream(io.BytesIO(data), "xls", depth, values)
    xlrd = _library("xlrd")
    cap = values.value("read.xlsx_max_lines")
    workbook = xlrd.open_workbook(file_contents=data, on_demand=True)
    try:
        sheets = (
            (workbook.sheet_by_index(n).name, _xls_rows(xlrd, workbook, n))
            for n in range(workbook.nsheets)
        )
        lines, overall = _table_lines(sheets, cap)
    finally:
        workbook.release_resources()
    return _table("xls", "xlrd", lines, overall, cap, depth, values)


def _xls_rows(xlrd: ModuleType, workbook: Any, number: int) -> Iterator[list[Any]]:
    sheet = workbook.sheet_by_index(number)
    for row in range(sheet.nrows):
        cells = []
        for cell in sheet.row(row):
            if cell.ctype == xlrd.XL_CELL_DATE:
                cells.append(_xls_date(xlrd, cell.value, workbook.datemode))
            elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                cells.append(bool(cell.value))
            elif cell.ctype in (xlrd.XL_CELL_TEXT, xlrd.XL_CELL_NUMBER):
                cells.append(cell.value)
            else:
                cells.append(None)
        yield cells


def _xls_date(xlrd: ModuleType, value: float, date_type: int) -> datetime | time | float:
    try:
        moment = xlrd.xldate_as_datetime(value, date_type)
    except xlrd.XLDateError:
        return value
    return moment.time() if 0 <= value < 1 else moment


def _table_lines(
    sheets: Iterable[tuple[str, Iterable[Sequence[Any]]]], cap: int
) -> tuple[list[str], int]:
    """Rows with content as text, per sheet with header; at most `cap` collected, all counted."""
    lines: list[str] = []
    overall = 0
    for name, rows in sheets:
        header = False
        for row in rows:
            cells = [_cell(value) for value in row]
            while cells and not cells[-1].strip():
                cells.pop()
            if not cells:
                continue
            overall += 1
            if overall <= cap:
                if not header:
                    lines.append(f"=== Blatt: {name} ===")
                    header = True
                lines.append("\t".join(cells))
    return lines, overall


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, (datetime, date, time, bool)):
        return str(value)
    return " ".join(str(value).splitlines())


def _table(
    kind: str,
    source: str,
    lines: list[str],
    overall: int,
    cap: int,
    depth: str,
    values: settings.Settings,
) -> WasRead:
    if overall > cap:
        return WasRead(
            kind=f"{kind}-massendaten",
            text_source=source,
            warning=(f"bulk data table ({overall} rows with content) - not dumped; only noted"),
        )
    return _truncated(WasRead(kind=kind, text_source=source, text="\n".join(lines)), depth, values)


# --- Plain text ------------------------------------------------------------------------------


def _header(path: Path, largest: int) -> tuple[bytes, bool]:
    """At most `largest` bytes from the beginning, never the whole file; plus whether it is
    longer."""
    with open(files.long(path), "rb") as stream:
        data = stream.read(largest + 1)
    return data[:largest], len(data) > largest


def _decipher(data: bytes, truncate: bool) -> tuple[str, str]:
    """Text and character set: UTF-8 (BOM allowed), UTF-16 with BOM, otherwise cp1252. A character
    cut off at the end is dropped."""
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        decoder, charset = codecs.getincrementaldecoder("utf-16")("replace"), "utf-16"
    elif data.startswith(codecs.BOM_UTF8):
        decoder, charset = codecs.getincrementaldecoder("utf-8-sig")(), "utf-8"
    else:
        decoder, charset = codecs.getincrementaldecoder("utf-8")(), "utf-8"
    try:
        text = decoder.decode(data, final=not truncate)
    except UnicodeDecodeError:
        text, charset = data.decode("cp1252", "replace"), "cp1252"
    return _line_ends(text), charset


def _line_ends(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _plain_text(path: Path, depth: str, values, extension: str) -> WasRead:
    """Up to `read.plain_text_max_bytes`; for the beginning only as much as the truncation needs (a
    character has at most 4 bytes)."""
    largest = values.value("read.plain_text_max_bytes")
    if depth == text_cache.BEGINNING:
        largest = min(largest, 4 * _limit(depth, values) + 4)
    data, truncate = _header(path, largest)
    text, charset = _decipher(data, truncate)
    was_read = WasRead(
        kind=extension, text_source=f"klartext-{charset}", text=text, truncated=truncate
    )
    return _truncated(was_read, depth, values)


# --- Mails -----------------------------------------------------------------------------------


def _eml(path: Path, depth: str, values: settings.Settings) -> WasRead:
    message = _eml_message(path)
    sender = None
    header = message["from"]
    if header is not None and getattr(header, "addresses", None):
        address = header.addresses[0]
        sender = _sender(address.display_name, address.addr_spec)
    text = _eml_text(message)
    attachments = []
    for part in _eml_files(message, resolve=False):
        attachments.append(
            domain.Attachment(
                name=part.get_filename() or wording.text(ATTACHMENT_WITHOUT_NAMES),
                checksum=checksum.from_bytes(_eml_bytes(part)),
            )
        )
    was_read = WasRead(
        kind="eml",
        text_source="email",
        text=text,
        subject=str(message["subject"] or "").strip() or None,
        sender=sender,
        date_mail=_mail_date(message["date"]),
        attachments=tuple(attachments),
    )
    layer = functools.partial(_eml_layer, message)
    was_read = _with_content(was_read, _enumerate(message, layer, values), path)
    return _truncated(was_read, depth, values)


def _eml_message(path: Path) -> Any:
    with open(files.long(path), "rb") as stream:
        return email.message_from_binary_file(stream, policy=email.policy.default)


def _eml_bytes(part: Any) -> bytes:
    data = part.get_payload(decode=True)
    if data is not None:
        return data
    try:
        return part.as_bytes()
    except UnicodeError:  # raw characters in the header lines of an attached mail
        return part.as_string().encode("utf-8", "surrogateescape")


def _eml_text(message: Any) -> str:
    """All visible text parts in order, one that is an attachment as well with its name in front;
    one part alone stays exactly as it is."""
    shown = _eml_shown(message)
    texts = [_eml_part_text(part) for part in shown]
    trunk = message.get_body(preferencelist=("plain", "html"))
    if trunk is not None and (trunk in shown[:1] or all(text is None for text in texts)):
        trunk.get_content()  # if the mail text itself is unreadable, the error goes out
    if len(shown) == 1 and texts[0] is not None:
        return texts[0]
    attached = _eml_files(message, resolve=True)
    return "\n\n".join(
        (f"[{part.get_filename()}]\n" if part in attached else "") + text.strip("\n")
        for part, text in zip(shown, texts, strict=True)
        if text and text.strip()
    )


def _eml_part_text(part: Any) -> str | None:
    """The text of a part, HTML without markup; `None` for an unknown character set."""
    try:
        content = part.get_content()
    except (LookupError, ValueError):
        return None
    return _line_ends(_without_tags(content) if part.get_content_subtype() == "html" else content)


def _eml_shown(part: Any, bodies: list[Any] | None = None) -> list[Any]:
    """The visible text parts, not into attached mails; of a `multipart/alternative` one version:
    plain text before HTML, an empty one only if no other has text. `bodies` collects the first
    text of every version: it is the mail text, no file, even with a name."""
    if part.is_attachment():
        return []
    if part.get_content_type() in ("text/plain", "text/html"):
        return [part]
    if part.get_content_maintype() != "multipart":
        return []
    others = list(part.iter_attachments()) if part.get_content_subtype() == "related" else []
    inside = [_eml_shown(p, bodies) for p in part.iter_parts() if p not in others]
    if part.get_content_subtype() != "alternative":
        return [p for parts in inside for p in parts]
    if bodies is not None:
        bodies += [version[0] for version in inside if version]
    versions = sorted(filter(None, inside), key=lambda v: v[0].get_content_subtype() == "html")
    filled = (v for v in versions if any((_eml_part_text(p) or "").strip() for p in v))
    return next(filled, versions[0] if versions else [])


def _eml_files(message: Any, *, resolve: bool, is_read: bool = True) -> list[Any]:
    """The attachments for both lists: what `iter_attachments` names, without the unnamed parts
    shown in the text (`is_read`); then the named text parts and the files in a
    `multipart/alternative`."""
    bodies: list[Any] = []
    shown = _eml_shown(message, bodies)
    in_text = [
        part
        for part in shown
        if (part in bodies or not part.get_filename()) and _eml_part_text(part) is not None
    ]
    listed = _eml_listed(message, resolve)
    files = [part for part in listed if not (is_read and part in in_text)]
    more = [part for part in shown if part not in in_text] if len(shown) > 1 else []
    html_text = _eml_html(message)
    for part in _eml_version_files(message, bodies):
        identifier = str(part["Content-ID"] or "")
        if not _embedded_image(_Part(name="", identifier=identifier), html_text):
            more.append(part)
    seen = {(part.get_filename(), _eml_bytes(part)) for part in files} if more else set()
    for part in more:
        key = (part.get_filename(), _eml_bytes(part))
        if key not in seen:
            seen.add(key)
            files.append(part)
    return files


def _eml_listed(message: Any, resolve: bool) -> Iterator[Any]:
    for part in message.iter_attachments():
        if part.get_content_type() == "multipart/alternative" and _eml_shown(part):
            continue
        if resolve and part.get_content_maintype() == "multipart" and part.is_multipart():
            yield from _eml_listed(part, resolve)
        else:
            yield part


def _eml_version_files(part: Any, bodies: list[Any], inside: bool = False) -> Iterator[Any]:
    """The files in the versions of a `multipart/alternative` (so builds Apple Mail); embedded
    images, style sheets and the calendar of an invitation are none."""
    if part.get_content_maintype() == "multipart":
        inside = inside or part.get_content_subtype() == "alternative"
        for p in part.iter_parts():
            yield from _eml_version_files(p, bodies, inside)
    elif inside and (
        part.is_attachment()
        or part.get_content_type() == "message/rfc822"
        or (
            part.get_filename()
            and part not in bodies
            and part.get_content_type() in ("text/plain", "text/csv")
        )
        or (
            part.get_filename()
            and part.get_content_maintype() != "text"
            and not (part.get_content_maintype() == "image" and part["Content-ID"])
        )
    ):
        yield part


def _mail_date(header: Any) -> datetime | None:
    if header is None:
        return None
    try:
        moment = email.utils.parsedate_to_datetime(str(header))
    except (TypeError, ValueError):
        return None
    return _local_time(moment)


def _local_time(moment: datetime) -> datetime:
    """Local time without zone and without fraction, as time values are stored."""
    if moment.tzinfo is not None:
        moment = moment.astimezone().replace(tzinfo=None)
    return moment.replace(microsecond=0)


def _sender(name: str | None, address: str | None) -> str | None:
    name = (name or "").strip()
    address = (address or "").strip()
    if name and address and name != address:
        return f"{name} <{address}>"
    return address or name or None


class _WithoutTags(html.parser.HTMLParser):
    """Text of an HTML mail: paragraphs and line breaks as lines, table cells apart,
    without scripts and styles."""

    LINES = frozenset({"br", "p", "div", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6"})
    CELLS = frozenset({"td", "th"})
    SILENT = frozenset({"script", "style", "head", "title"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._silent = 0

    def handle_starttag(self, day, attrs):
        if day in self.SILENT:
            self._silent += 1
        elif day in self.LINES:
            self.parts.append("\n")
        elif day in self.CELLS:
            self.parts.append(" ")

    def handle_endtag(self, day):
        if day in self.SILENT:
            self._silent = max(0, self._silent - 1)
        elif day in self.LINES:
            self.parts.append("\n")
        elif day in self.CELLS:
            self.parts.append(" ")

    def handle_data(self, data):
        if not self._silent:
            self.parts.append(data)


def _without_tags(text: str) -> str:
    reader = _WithoutTags()
    reader.feed(text)
    reader.close()
    lines = (" ".join(line.split()) for line in "".join(reader.parts).splitlines())
    return "\n".join(line for line in lines if line)


# Properties of an Outlook mail (MS-OXMSG): identifier of the property per field.
_MSG_SUBJECT = 0x0037
_MSG_SENDER_NAME = 0x0C1A
_MSG_SENDER_ADDRESS = 0x0C1F
_MSG_SENDER_SMTP = 0x5D01
_MSG_TEXT = 0x1000
_MSG_HTML = 0x1013
_MSG_SENT = 0x0039
_MSG_DELIVERED = 0x0E06
_MSG_ATTACHMENT_LONG_NAME = 0x3707
_MSG_ATTACHMENT_NAME = 0x3704
_MSG_ATTACHMENT_DISPLAY = 0x3001
_MSG_ATTACHMENT_DATA = 0x3701
_MSG_ATTACHMENT_IDENTIFIER = 0x3712
_MSG_HIDDEN = 0x7FFE
_PT_BOOL = 0x000B
_MSG_ATTACHMENT_HEADER_BYTES = 8
_MSG_EMBEDDED = f"__substg1.0_{_MSG_ATTACHMENT_DATA:04X}000D"
_MSG_ATTACHMENT = "__attach_version1.0_#"
_MSG_PROPERTIES = "__properties_version1.0"
_MSG_HEADER_BYTES = 32
_PT_SYSTIME = 0x0040
_FILETIME_NULL = datetime(1601, 1, 1, tzinfo=UTC)


def _msg(path: Path, depth: str, values: settings.Settings) -> WasRead:
    olefile = _library("olefile")
    with open(files.long(path), "rb") as stream:
        storage = olefile.OleFileIO(stream)
        try:
            was_read = _msg_read(storage)
            enumerate_ = _enumerate("", functools.partial(_msg_layer, storage), values)
        finally:
            storage.close()
    return _truncated(_with_content(was_read, enumerate_, path), depth, values)


def _msg_read(storage: Any) -> WasRead:
    address = _mapi_text(storage, "", _MSG_SENDER_SMTP)
    if not address or "@" not in address:
        address = _mapi_text(storage, "", _MSG_SENDER_ADDRESS)
        address = address if address and "@" in address else None
    text = _mapi_text(storage, "", _MSG_TEXT)
    if not text:
        html_text = _msg_html(storage, "")
        text = _without_tags(html_text) if html_text else ""
    attachments = []
    for folder in sorted({parts[0] for parts in storage.listdir(streams=False, storages=True)}):
        if not folder.startswith(_MSG_ATTACHMENT):
            continue
        data = _mapi_bytes(storage, f"{folder}/__substg1.0_{_MSG_ATTACHMENT_DATA:04X}0102")
        if data is None:
            continue
        name = _msg_attachment_name(storage, folder)
        attachments.append(domain.Attachment(name=name, checksum=checksum.from_bytes(data)))
    return WasRead(
        kind="msg",
        text_source="olefile",
        text=_line_ends(text),
        subject=(_mapi_text(storage, "", _MSG_SUBJECT) or "").strip() or None,
        sender=_sender(_mapi_text(storage, "", _MSG_SENDER_NAME), address),
        date_mail=_mapi_time(storage, _MSG_SENT) or _mapi_time(storage, _MSG_DELIVERED),
        attachments=tuple(attachments),
    )


def _mapi_bytes(storage: Any, name: str) -> bytes | None:
    if not storage.exists(name):
        return None
    return storage.openstream(name).read()


def _mapi_text(storage: Any, folder: str, identifier: int) -> str | None:
    """Text of a property: Unicode (001F) or 8-bit (001E, cp1252)."""
    front = f"{folder}/" if folder else ""
    data = _mapi_bytes(storage, f"{front}__substg1.0_{identifier:04X}001F")
    if data is not None:
        return data.decode("utf-16-le", "replace").rstrip("\x00")
    data = _mapi_bytes(storage, f"{front}__substg1.0_{identifier:04X}001E")
    if data is not None:
        return data.decode("cp1252", "replace").rstrip("\x00")
    return None


def _mapi_time(storage: Any, identifier: int) -> datetime | None:
    """A time from the property stream: per entry 16 bytes, identifier, flags, FILETIME."""
    data = _mapi_bytes(storage, _MSG_PROPERTIES)
    if data is None:
        return None
    search = (identifier << 16) | _PT_SYSTIME
    for place in range(_MSG_HEADER_BYTES, len(data) - 15, 16):
        mark, _, value = struct.unpack_from("<IIQ", data, place)
        if mark == search and value:
            return _local_time(_FILETIME_NULL + timedelta(microseconds=value // 10))
    return None


def _msg_hidden(storage: Any, attachment: str) -> bool:
    """Whether Outlook marks the attachment as hidden (shown in the text of the mail, such as a
    logo): property stream of the attachment, header 8 bytes, per entry 16 bytes."""
    data = _mapi_bytes(storage, f"{attachment}/{_MSG_PROPERTIES}")
    if data is None:
        return False
    search = (_MSG_HIDDEN << 16) | _PT_BOOL
    for place in range(_MSG_ATTACHMENT_HEADER_BYTES, len(data) - 15, 16):
        mark, _, value = struct.unpack_from("<IIQ", data, place)
        if mark == search:
            return bool(value & 0xFF)
    return False


def _as_text(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def _msg_html(storage: Any, folder: str) -> str:
    """The HTML text of a mail or of the embedded one in `folder`; empty if it has none."""
    html_text = _mapi_text(storage, folder, _MSG_HTML)
    if html_text is None:
        front = f"{folder}/" if folder else ""
        raw = _mapi_bytes(storage, f"{front}__substg1.0_{_MSG_HTML:04X}0102")
        html_text = None if raw is None else _as_text(raw)
    return html_text or ""


def _msg_attachment_name(storage: Any, folder: str) -> str:
    return (
        _mapi_text(storage, folder, _MSG_ATTACHMENT_LONG_NAME)
        or _mapi_text(storage, folder, _MSG_ATTACHMENT_NAME)
        or _mapi_text(storage, folder, _MSG_ATTACHMENT_DISPLAY)
        or wording.text(ATTACHMENT_WITHOUT_NAMES)
    )


def _msg_subfolder(storage: Any, folder: str) -> list[str]:
    """The substorages directly under `folder` (empty: top level), ordered by name."""
    front = folder.split("/") if folder else []
    level = len(front)
    names = {
        parts[level]
        for parts in storage.listdir(streams=False, storages=True)
        if len(parts) > level and list(parts[:level]) == front
    }
    return sorted(names)


# --- Attachments of a mail as content --------------------------------------------------------
#
# One rule for both formats: per level the format supplies its attachments — files or
# embedded mails — and the HTML text; listing (`content`) and fetching out enumerate the same
# files in the same order.


@dataclasses.dataclass(frozen=True, kw_only=True)
class _Part:
    """An attachment of a level: a file (`data`) or an embedded mail (`mail`, the level below);
    `identifier` is the Content-ID, `hidden` the mail program's marking that the part is shown in
    the text of the mail."""

    name: str
    data: bytes | None = None
    identifier: str | None = None
    hidden: bool = False
    mail: Any = None


@dataclasses.dataclass
class _Enumerate:
    files: list[tuple[str, bytes]] = dataclasses.field(default_factory=list)
    too_depth: bool = False


_Layer = Callable[[Any], tuple[str, list[_Part]]]
_FORBIDDEN_IN_FILE_NAMES = re.compile(r'[\x00-\x1f<>:"/\\|?*]')


def attachment_fetch(
    path: Path, rel_paths: Sequence[str], target: Path, *, values: settings.Settings
) -> dict[str, Path]:
    """Puts the requested attachments of a mail (paths as in `content`) down under `target`, each
    in a subfolder of its own under its name; the ones found are returned. What is missing in the
    mail is missing in the result. Errors when opening go out as when reading."""
    path, target = Path(path), Path(target)
    present = dict(_attachment_file(path, values).files)
    fetched = {}
    for number, rel_path in enumerate(dict.fromkeys(rel_paths)):
        if rel_path in present:
            fetched[rel_path] = _attachment_store(present[rel_path], target, number, rel_path)
    return fetched


def _attachment_file(path: Path, values: settings.Settings) -> _Enumerate:
    extension = path.suffix[1:].lower()
    if extension == "eml":
        message = _eml_message(path)
        return _enumerate(message, functools.partial(_eml_layer, message), values)
    if extension == "msg":
        olefile = _library("olefile")
        with open(files.long(path), "rb") as stream:
            storage = olefile.OleFileIO(stream)
            try:
                return _enumerate("", functools.partial(_msg_layer, storage), values)
            finally:
                storage.close()
    return _Enumerate()


def _with_content(was_read: WasRead, enumerate_: _Enumerate, path: Path) -> WasRead:
    """`content` with the mail date, without a mail date the file date of the mail."""
    date = was_read.date_mail or _file_date(path)
    content = tuple(
        text_cache.ArchiveContent(
            path=rel_path, size=len(data), date=date, checksum=checksum.from_bytes(data)
        )
        for rel_path, data in enumerate_.files
    )
    warning = was_read.warning or (MAIL_TOO_DEPTH if enumerate_.too_depth else None)
    return dataclasses.replace(was_read, content=content, warning=warning)


def _file_date(path: Path) -> datetime:
    """Modification time in local time to the second."""
    seconds = os.stat(files.long(path)).st_mtime_ns // 1_000_000_000
    return datetime.fromtimestamp(max(seconds, 0))


def _enumerate(mail: Any, layer: _Layer, values: settings.Settings) -> _Enumerate:
    """The files of a mail with a unique path; embedded mails are resolved, down to
    `features.archives.depth` (the mail itself is the first level)."""
    enumerate_ = _Enumerate()
    _layer_enumerate(mail, layer, values.value("features.archives.depth"), 1, "", enumerate_)
    return enumerate_


def _layer_enumerate(
    mail: Any, layer: _Layer, limit: int, level: int, front: str, enumerate_: _Enumerate
) -> None:
    html_text, parts = layer(mail)
    parts = [t for t in parts if not _embedded_image(t, html_text)]
    for part, name in zip(parts, _unique([_name(t.name) for t in parts]), strict=True):
        rel_path = f"{front}{name}"
        if part.data is not None:
            enumerate_.files.append((rel_path, part.data))
        elif level < limit:
            _layer_enumerate(part.mail, layer, limit, level + 1, f"{rel_path}/", enumerate_)
        else:
            enumerate_.too_depth = True


def _embedded_image(part: _Part, html_text: str) -> bool:
    """A part with Content-ID (such as a logo) that the HTML text of the mail uses as `cid:`
    or that the mail program marks as hidden — Outlook often writes only RTF, no
    HTML text, then only the marking remains."""
    identifier = (part.identifier or "").strip().strip("<>").strip()
    if not identifier:
        return False
    return part.hidden or f"cid:{identifier}".casefold() in html_text.casefold()


def _name(name: str) -> str:
    """`/` separates the levels in the path; in the name itself it becomes `_` like `\\`."""
    name = name.replace("/", "_").replace("\\", "_").strip()
    return name or wording.text(ATTACHMENT_WITHOUT_NAMES)


def _unique(names: list[str]) -> list[str]:
    """Makes equal names unique in a fixed order: `Stamm (2).endung`, the extension stays."""
    allocate: set[str] = set()
    result = []
    for name in names:
        stem, point, extension = name.rpartition(".")
        if not stem:
            stem, point, extension = name, "", ""
        candidate, number = name, 2
        while candidate in allocate:
            candidate = f"{stem} ({number}){point}{extension}"
            number += 1
        allocate.add(candidate)
        result.append(candidate)
    return result


def _attachment_store(data: bytes, target: Path, number: int, rel_path: str) -> Path:
    """An attachment into a subfolder of its own, under the last part of its path; characters that
    no file name can carry become `_` (the extension stays)."""
    folder = target / str(number)
    os.mkdir(files.long(folder))
    name = _FORBIDDEN_IN_FILE_NAMES.sub("_", rel_path.rpartition("/")[2]).strip().rstrip(".")
    file = folder / (name if name not in ("", "..") else wording.text(ATTACHMENT_WITHOUT_NAMES))
    with open(files.long(file), "wb") as disabled:
        disabled.write(data)
    return file


def _eml_layer(top: Any, message: Any) -> tuple[str, list[_Part]]:
    """For a signed mail only the signed content counts, the signature is no attachment. Only the
    text of the mail itself (`top`) is read, not that of an attached one."""
    is_read = message is top
    while message.get_content_type() == "multipart/signed" and message.is_multipart():
        message = message.get_payload(0)
    return _eml_html(message), list(_eml_parts(message, is_read))


def _eml_html(message: Any) -> str:
    try:
        trunk = message.get_body(preferencelist=("html",))
        return trunk.get_content() if trunk is not None else ""
    # Unknown character set, or a damaged `multipart/related` (`email` fails on it): without HTML.
    except (LookupError, UnicodeError, AttributeError):
        return ""


def _eml_parts(message: Any, is_read: bool) -> Iterator[_Part]:
    for part in _eml_files(message, resolve=True, is_read=is_read):
        if part.get_content_type() == "message/rfc822":
            inside = part.get_payload(0) if part.is_multipart() else None
            if inside is None:
                continue
            name = part.get_filename() or str(inside["subject"] or "").strip()
            yield _Part(name=name or MAIL_WITHOUT_NAMES, mail=inside)
        elif not part.is_multipart():
            yield _Part(
                name=part.get_filename() or wording.text(ATTACHMENT_WITHOUT_NAMES),
                data=part.get_payload(decode=True) or b"",
                identifier=str(part["Content-ID"] or "") or None,
            )


def _msg_layer(storage: Any, folder: str) -> tuple[str, list[_Part]]:
    """An embedded mail lies as substorage `…3701000D` in the attachment; olefile cannot
    write it as a file, so it is resolved instead of fetched out."""
    front = f"{folder}/" if folder else ""
    parts = []
    for name in _msg_subfolder(storage, folder):
        if not name.startswith(_MSG_ATTACHMENT):
            continue
        attachment = f"{front}{name}"
        data = _mapi_bytes(storage, f"{attachment}/__substg1.0_{_MSG_ATTACHMENT_DATA:04X}0102")
        if data is not None:
            identifier = _mapi_text(storage, attachment, _MSG_ATTACHMENT_IDENTIFIER)
            parts.append(
                _Part(
                    name=_msg_attachment_name(storage, attachment),
                    data=data,
                    identifier=identifier,
                    hidden=_msg_hidden(storage, attachment),
                )
            )
            continue
        inside = [
            n for n in _msg_subfolder(storage, attachment) if n.upper() == _MSG_EMBEDDED.upper()
        ]
        if inside:
            mail = f"{attachment}/{inside[0]}"
            title = _mapi_text(storage, attachment, _MSG_ATTACHMENT_DISPLAY) or _mapi_text(
                storage, mail, _MSG_SUBJECT
            )
            parts.append(_Part(name=title or MAIL_WITHOUT_NAMES, mail=mail))
    return _msg_html(storage, folder), parts


# --- Old Word via LibreOffice ----------------------------------------------------------------


def _doc(path: Path, depth: str, values: settings.Settings) -> WasRead:
    text = doc_convert(path, values)
    if text is None:
        raise domain.Environment(GAP_DOC)
    return _truncated(WasRead(kind="doc", text_source="libreoffice", text=text), depth, values)


def doc_convert(path: Path, values: settings.Settings) -> str | None:
    """Text of an old Word file via LibreOffice; `None` if LibreOffice is not there.

    Never two LibreOffices at once. If the own profile never delivers anything but the default
    profile does, the process stays with the default profile; if the own one has already
    converted, a failure lies with the file.
    """
    program = _soffice_program(values)
    if program is None:
        return None
    with _soffice_lock, _workplace(values) as folder:
        path = Path(path)
        if not files.program_suitable(path):
            path = _copy(path, folder)
        if _soffice.default_profile:
            return _soffice_attempts(program, path, folder, None, values)
        try:
            return _soffice_attempts(program, path, folder, _profile(values), values)
        except _WithoutOutput:
            if _soffice.proven:
                raise
        text = _soffice_attempts(program, path, folder, None, values)
        _soffice.default_profile = True
        _log.warning(
            "LibreOffice: the own profile yields nothing, the default profile does; "
            "this process stays with the default profile"
        )
        return text


def _soffice_program(values: settings.Settings) -> str | None:
    """The configured LibreOffice; `soffice.com` instead of `soffice.exe` if it lies beside it,
    because it waits for the end of the conversion."""
    find = processes.program_find(values.value("machine.soffice"))
    if find is None:
        return None
    program = Path(find)
    com = program.with_suffix(".com")
    if program.suffix.lower() == ".exe" and os.path.isfile(com):
        return str(com)
    return find


def _profile(values: settings.Settings) -> Path:
    name = SOFFICE_PROFILE if _soffice.number == 0 else f"{SOFFICE_PROFILE}_{_soffice.number}"
    return _reader_folder(values) / name


def _soffice_attempts(program: str, path: Path, folder: Path, profile: Path | None, values) -> str:
    """Up to two starts: after a false start at once, after "return 0 without file" (the
    profile was only just set up) after waiting for the profile lock."""
    command = [program]
    if profile is not None:
        _profile_prepare(profile)
        command.append(f"-env:UserInstallation={Path(files.for_program(profile)).as_uri()}")
    output_folder = files.for_program(files.long(folder))
    command += ["--headless", "--norestore", "--convert-to", SOFFICE_FILTER]
    command += ["--outdir", output_folder, files.for_program(files.long(path))]
    output = folder / f"{path.stem}.txt"
    deadline = values.value("read.deadline_soffice_s")
    for attempt in (1, 2):
        try:
            result = _run("LibreOffice", command, deadline, folder=output_folder)
        except domain.Timeout:
            if profile is not None:
                _profile_discard(profile)
            raise
        return_value = result.return_value & 0xFFFFFFFF
        if return_value == 0:
            data = files.read_bytes(output)
            if data is not None:
                if profile is not None:
                    _soffice.proven = True
                return _line_ends(data.decode("utf-8-sig", "replace"))
            if attempt == 2:
                raise _WithoutOutput(NONE_OUTPUT)
            if profile is not None:
                _on_release_wait(profile)
        elif return_value & FAILED_START_MASK == FAILED_START_MASK:
            if attempt == 2:
                if profile is not None:
                    _profile_discard(profile)
                raise ToolError(
                    f"LibreOffice failed to start twice (return value 0x{return_value:08X})",
                    return_value,
                )
        else:
            raise _failed("LibreOffice", result)
    raise AssertionError("unreachable")


def _profile_prepare(profile: Path) -> None:
    """Creates the template (without update check); a profile already in use stays as it is."""
    user = profile / "user"
    os.makedirs(files.long(user), exist_ok=True)
    files.create(user / "registrymodifications.xcu", PROFILE_TEMPLATE)


def _on_release_wait(profile: Path) -> None:
    """Waits until a trailing LibreOffice has released the profile lock, with an upper limit."""
    lock = profile / "user" / ".lock"
    for _ in range(PROFILE_WAIT_TICKS):
        if not os.path.exists(files.long(lock)):
            return
        clock.sleep(PROFILE_WAIT_S)
    _log.warning(
        "LibreOffice: profile lock %s still there after %g s; second start anyway",
        lock,
        PROFILE_WAIT_TICKS * PROFILE_WAIT_S,
    )


def _profile_discard(profile: Path) -> None:
    """A hanging or crashing LibreOffice leaves a half-set-up profile: rename and clear it away.
    If someone still holds it, it goes on with the next profile."""
    _soffice.proven = False
    target = profile.with_name(f"{profile.name}.discard_{os.getpid()}_{secrets.token_hex(4)}")
    try:
        os.rename(files.long(profile), files.long(target))
    except FileNotFoundError:
        return
    except OSError as error:
        _soffice.number += 1
        _log.warning(
            "LibreOffice: profile %s is still held (%s); continuing with %s",
            profile,
            log.error_text(error),
            profile.with_name(f"{SOFFICE_PROFILE}_{_soffice.number}").name,
        )
        return
    _clean_up(target)
