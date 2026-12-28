"""Tests for `tasks.reader`: per file format read the beginning or the whole text.

External programs (pdftotext, Tesseract, LibreOffice) are mostly replaced by `Programs` at the
place `processes.run_with_deadline`; a few cases run with the real program if it is on the
machine. PDF, Word and Excel files are created in the test with the real libraries; `.msg` is
read by the reader through olefile, which gets a rebuilt store in the test (olefile cannot
write).
"""

import email.message
import email.policy
import io
import logging
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import types
import zlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

import docx
import openpyxl
import pypdfium2
import pytest
import xlwt
from openpyxl.styles import PatternFill

from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from tests.environment.replace_program import Answer, ReplaceProgram
from vbkb import domain
from vbkb.base import checksum, clock, files, processes
from vbkb.config import settings
from vbkb.render import wording
from vbkb.storage import text_cache
from vbkb.tasks import reader

ONLY_WINDOWS = pytest.mark.skipif(os.name != "nt", reason="Windows-Verhalten")

TEXT = "Leistungsverzeichnis Abschnitt mit Aufbau und Wasserhaltung"
A4 = (595, 842)
A0 = (2384, 3370)  # 33.1 × 46.8 inch
FAILED_START = 0xC0000143
CRASH = 0xC0000409


@pytest.fixture(autouse=True)
def _fresh_libreoffice(monkeypatch):
    """Every test starts like a fresh process: own profile number 0, nothing proven."""
    monkeypatch.setattr(reader, "_soffice", reader._SofficeState())


# --- Helpers ---------------------------------------------------------------------------------


class Programs:
    """Replacement for `processes.run_with_deadline`: one behavior per program (name without
    extension), every call recorded. The defaults do what the real program would do."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir()
        self.calls: list[dict] = []
        self._lock = threading.Lock()
        self.behavior = {
            "pdftotext": self.pdftotext,
            "tesseract": self.tesseract,
            "soffice": self.soffice,
        }

    def path(self, name: str, extension: str = ".exe") -> Path:
        program = self.folder / f"{name}{extension}"
        program.touch(exist_ok=True)
        return program

    def config(self) -> dict:
        return {"machine": {n: str(self.path(n)) for n in ("pdftotext", "tesseract", "soffice")}}

    def __call__(self, command, *, deadline_s, input_=None, work_dir=None, environment=None):
        command = [os.fspath(part) for part in command]
        name = Path(command[0]).stem
        call = {"name": name, "command": command, "deadline_s": deadline_s, "folder": work_dir}
        with self._lock:
            self.calls.append(call)
        return self.behavior[name](command, None if work_dir is None else Path(work_dir))

    def from_(self, name: str) -> list[dict]:
        return [a for a in self.calls if a["name"] == name]

    @staticmethod
    def pdftotext(command, _folder):
        document = pypdfium2.PdfDocument(Path(command[-2]).read_bytes())
        text = "".join(page.get_textpage().get_text_range() + "\f" for page in document)
        document.close()
        return processes.Result(0, text.encode("utf-8"), b"")

    @staticmethod
    def tesseract(command, _folder):
        image = Path(command[command.index("stdout") - 1])
        return processes.Result(0, f"Erkannt {image.stem}\n".encode(), b"")

    @staticmethod
    def soffice(command, folder):
        source = Path(command[-1])
        (folder / f"{source.stem}.txt").write_bytes("\ufeffText aus LibreOffice\n".encode())
        return processes.Result(0, b"", b"")


def _ocr_pages(was_read: reader.WasRead) -> tuple[int, ...]:
    """The pages read by text recognition, by their marks in the text."""
    return tuple(int(n) for n in re.findall(r"===== Page (\d+) =====$", was_read.text, re.M))


def _values(tmp_path: Path, **config) -> settings.Settings:
    """Fresh locations including config; every call gets its own locations."""
    number = 0
    while (tmp_path / f"locations{number}").exists():
        number += 1
    test = test_locations.fresh_locations(
        tmp_path / f"locations{number}", config=config, example=False
    )
    return settings.for_round(settings.start(test.config))


def _mix(*parts: dict) -> dict:
    result: dict = {}
    for part in parts:
        for key, value in part.items():
            if isinstance(value, dict):
                result[key] = _mix(result.get(key, {}), value)
            else:
                result[key] = value
    return result


@pytest.fixture
def environment(tmp_path, monkeypatch):
    """`environment(**config)` → (settings, programs); the programs are put in place."""
    programs = Programs(tmp_path / "bin")
    monkeypatch.setattr(processes, "run_with_deadline", programs)

    def build(**config):
        return _values(tmp_path, **_mix(programs.config(), config)), programs

    return build


def _file(tmp_path: Path, name: str, content: str | bytes) -> Path:
    path = tmp_path / "case" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
    return path


GRAY_SQUARE = (20, 20, bytes([180]) * 400)  # width, height, gray pixels


def _page(
    text: str = "",
    image: bool = False,
    size: tuple[int, int] = A4,
    *,
    drawing: bool = False,
    scan: tuple[int, int, bytes] | None = None,
    font_size: int = 11,
) -> dict:
    """One page: `text` at the top left, `image` a gray square, `drawing` a rectangle and a line
    (vector graphic), `scan` a gray image (width, height, pixels) over the whole page."""
    return {
        "text": text,
        "image": image,
        "size": size,
        "drawing": drawing,
        "scan": scan,
        "font_size": font_size,
    }


def _pdf_bytes(pages: tuple[dict, ...]) -> bytes:
    """A PDF written by hand, without a PDF library: Helvetica text, gray images, paths."""
    objects = [b"", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    def stream(head: bytes, data: bytes) -> bytes:
        return b"<< %s /Length %d >>\nstream\n%s\nendstream" % (head, len(data), data)

    kids = []
    for fact in pages:
        width, height = fact["size"]
        content, images = [], []
        for pixels, placed in (
            (GRAY_SQUARE if fact["image"] else None, (250, 250, 50, height - 350)),
            (fact["scan"], (width, height, 0, 0)),
        ):
            if pixels is None:
                continue
            pixel_width, pixel_height, gray = pixels
            head = b"/Type /XObject /Subtype /Image /Width %d /Height %d " % (
                pixel_width,
                pixel_height,
            )
            head += b"/ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode"
            images.append(add(stream(head, zlib.compress(gray))))
            content.append(b"q %d 0 0 %d %d %d cm /Im%d Do Q" % (*placed, len(images)))
        if fact["drawing"]:
            content.append(b"50 %d 250 250 re S 50 %d m 300 %d l S" % (height - 350, 100, 350))
        if fact["text"]:
            text = fact["text"].encode("latin-1")
            text = text.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
            size = fact["font_size"]
            content.append(b"BT /F1 %d Tf 50 %d Td (%s) Tj ET" % (size, height - 72, text))
        contents = add(stream(b"", b"\n".join(content)))
        xobjects = b" ".join(b"/Im%d %d 0 R" % (n, i) for n, i in enumerate(images, 1))
        kids.append(
            add(
                b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Contents %d 0 R "
                b"/Resources << /Font << /F1 3 0 R >> /XObject << %s >> >> >>"
                % (width, height, contents, xobjects)
            )
        )
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(b"%d 0 R" % k for k in kids),
        len(kids),
    )
    out = bytearray(b"%PDF-1.7\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return bytes(out)


def _pdf(tmp_path: Path, name: str, *pages: dict) -> Path:
    path = tmp_path / "case" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_pdf_bytes(pages))
    return path


def _scan(tmp_path: Path, name: str, pages: int) -> Path:
    return _pdf(tmp_path, name, *[_page(image=True) for _ in range(pages)])


def _reader_folder(values) -> Path:
    return values.start.work_dir / "running" / "reader"


def _content(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


# --- Truncation and extensions ---------------------------------------------------------------


def test_text_truncation():
    assert reader.truncate("abcdef", 3) == ("abc", True)
    assert reader.truncate("abc", 3) == ("abc", False)
    assert reader.truncate(None, 3) == ("", False)


def test_extensions_with_reader():
    for extension in ("pdf", "msg", "eml", "docx", "xlsx", "xlsm", "xls", "txt", "csv", "doc"):
        assert reader.has_reader(extension), extension
    for extension in ("PDF", "DOCX"):
        assert reader.has_reader(extension), extension
    for extension in ("jpg", "png", "dwg", "mp4", "p20", "zip", "pptx", "x83", "d81", ""):
        assert not reader.has_reader(extension), extension


def test_unknown_extension_gives_name_only(tmp_path, environment):
    values, programs = environment()
    was_read = reader.read(_file(tmp_path, "Plan.dwg", b"AC1027"), values=values)
    assert was_read.text == "" and not was_read.truncated
    assert was_read.kind == "dwg"
    assert was_read.warning == "no text extractor for .dwg"
    assert programs.calls == []


@pytest.mark.parametrize("name", ["leer.pdf", "leer.docx", "leer.xlsx", "leer.doc", "leer.msg"])
def test_empty_file_is_no_error(tmp_path, environment, name):
    values, programs = environment()
    was_read = reader.read(_file(tmp_path, name, b""), values=values)
    assert was_read.text == ""
    assert programs.calls == []


def test_office_lock_file_is_not_read(tmp_path, environment):
    values, programs = environment()
    was_read = reader.read(_file(tmp_path, "~$Brief.doc", b"\x00" * 162), values=values)
    assert was_read.text == ""
    assert "lock file" in was_read.warning
    assert programs.calls == []


# --- PDF -------------------------------------------------------------------------------------


def test_text_pdf(tmp_path, environment):
    values, programs = environment(read={"text_max_char": 30})
    path = _pdf(tmp_path, "LV.pdf", _page(TEXT))
    was_read = reader.read(path, values=values)
    assert was_read.kind == "text-pdf" and was_read.text_source == "pdftotext"
    assert was_read.text == TEXT[:30] and was_read.truncated
    assert _ocr_pages(was_read) == ()
    assert programs.from_("tesseract") == []


def test_text_pdf_not_truncated(tmp_path, environment):
    values, _ = environment()
    path = _pdf(tmp_path, "LV.pdf", _page(TEXT))
    was_read = reader.read(path, values=values)
    assert was_read.text.startswith(TEXT) and not was_read.truncated
    assert was_read.ocr_limit is None


def test_scan_pdf_falls_back_to_ocr(tmp_path, environment):
    values, programs = environment()
    was_read = reader.read(_scan(tmp_path, "Scan.pdf", 1), values=values)
    assert was_read.kind == "scan-pdf" and was_read.text_source == "ocr"
    assert _ocr_pages(was_read) == (1,)
    assert was_read.text == "===== Page 1 =====\nErkannt page_1\n"
    assert not was_read.truncated
    assert len(programs.from_("tesseract")) == 1


def test_large_format_scan_gets_no_ocr(tmp_path, environment):
    values, programs = environment()
    path = _pdf(tmp_path, "Bewehrung.pdf", _page(image=True, size=A0))
    was_read = reader.read(path, values=values)
    assert was_read.kind == "scan-plan" and was_read.text_source == "kein-ocr-grossformat"
    assert was_read.text == ""
    assert was_read.warning == "großformatiger Scan (33.1×46.8 Zoll) - kein OCR"
    assert programs.from_("tesseract") == []


def test_scan_stops_at_the_page_limit(tmp_path, environment):
    values, programs = environment(read={"ocr_pages": 3})
    was_read = reader.read(_scan(tmp_path, "Scan.pdf", 5), values=values)
    assert _ocr_pages(was_read) == (1, 2, 3) and len(programs.from_("tesseract")) == 3
    assert was_read.truncated and was_read.ocr_limit == 3 and not was_read.pages_failed
    assert was_read.warning == (
        "Nur die ersten 3 von 5 gescannten Seiten gelesen (Einstellung „Seiten je Scan“)"
    )


def test_scan_as_long_as_the_limit_is_whole(tmp_path, environment):
    values, _ = environment(read={"ocr_pages": 3})
    was_read = reader.read(_scan(tmp_path, "Scan.pdf", 3), values=values)
    assert _ocr_pages(was_read) == (1, 2, 3) and was_read.warning is None
    assert not was_read.truncated and was_read.ocr_limit is None


def test_large_format_pages_do_not_count_towards_the_limit(tmp_path, environment):
    """They cost no text recognition and have their own note."""
    values, _ = environment(read={"ocr_pages": 2})
    scan = _page(image=True)
    path = _pdf(tmp_path, "Scan.pdf", scan, _page(image=True, size=A0), scan, scan)
    was_read = reader.read(path, values=values)
    assert _ocr_pages(was_read) == (1, 3) and was_read.ocr_limit == 2
    assert was_read.warning == (
        "Seite 2 großformatiger Scan (33.1×46.8 Zoll) - kein OCR; "
        "Nur die ersten 2 von 3 gescannten Seiten gelesen (Einstellung „Seiten je Scan“)"
    )


def test_no_limit_with_zero(tmp_path, environment):
    values, programs = environment(read={"ocr_pages": 0})
    was_read = reader.read(_scan(tmp_path, "Scan.pdf", 5), values=values)
    assert _ocr_pages(was_read) == (1, 2, 3, 4, 5)
    assert not was_read.truncated and was_read.ocr_limit is None
    assert "===== Page 5 =====\nErkannt page_5" in was_read.text
    assert len(programs.from_("tesseract")) == 5


def test_pure_scan_does_not_render_a_later_large_format_page(tmp_path, environment, monkeypatch):
    values, programs = environment()
    path = _pdf(tmp_path, "Scan.pdf", _page(image=True), _page(image=True, size=A0))
    rendered: list[int] = []
    real = reader._page_image

    def remember(path, number, image):
        rendered.append(number)
        return real(path, number, image)

    monkeypatch.setattr(reader, "_page_image", remember)
    was_read = reader.read(path, values=values)
    assert was_read.kind == "scan-pdf"
    assert rendered == [1] and _ocr_pages(was_read) == (1,)
    assert was_read.warning == "Seite 2 großformatiger Scan (33.1×46.8 Zoll) - kein OCR"
    assert len(programs.from_("tesseract")) == 1


def test_scanned_page_in_a_typed_pdf_is_read_by_ocr(tmp_path, environment):
    values, programs = environment()
    path = _pdf(tmp_path, "Brief.pdf", _page(TEXT), _page(image=True))
    was_read = reader.read(path, values=values)
    assert was_read.kind == "text-pdf" and was_read.text_source == "pdftotext"
    assert _ocr_pages(was_read) == (2,)
    assert was_read.text.startswith(TEXT)
    assert "===== Page 2 =====\nErkannt page_2" in was_read.text
    assert len(programs.from_("tesseract")) == 1


def test_empty_page_without_image_costs_no_ocr(tmp_path, environment):
    values, programs = environment()
    typed = _pdf(tmp_path, "getippt.pdf", _page(TEXT), _page())
    assert _ocr_pages(reader.read(typed, values=values)) == ()
    empty = _pdf(tmp_path, "leer.pdf", _page())
    was_read = reader.read(empty, values=values)
    assert was_read.kind == "scan-pdf" and was_read.text == "" and _ocr_pages(was_read) == ()
    assert programs.from_("tesseract") == []


def test_page_with_only_a_drawing_is_recognized(tmp_path, environment):
    """Golden Master (a filing plan PDF, plans as vector graphics): a page without
    a text layer and without an embedded image, but with a drawing, is not empty — it is
    recognized like a scan, also in the typed PDF."""
    values, programs = environment()
    path = _pdf(tmp_path, "Gezeichnet.pdf", _page(drawing=True))
    was_read = reader.read(path, values=values)
    assert was_read.kind == "scan-pdf" and _ocr_pages(was_read) == (1,)
    typed = _pdf(tmp_path, "Brief.pdf", _page(TEXT), _page(drawing=True))
    assert _ocr_pages(reader.read(typed, values=values)) == (2,)
    assert len(programs.from_("tesseract")) == 2


def test_large_format_scan_page_in_a_typed_pdf_gets_a_note(tmp_path, environment):
    values, programs = environment()
    path = _pdf(tmp_path, "Brief.pdf", _page(TEXT), _page(image=True, size=A0))
    was_read = reader.read(path, values=values)
    assert was_read.kind == "text-pdf" and _ocr_pages(was_read) == ()
    assert was_read.warning == "Seite 2 großformatiger Scan (33.1×46.8 Zoll) - kein OCR"
    assert programs.from_("tesseract") == []


def test_page_limit_counts_only_pages_without_text_of_their_own(tmp_path, environment):
    typed, scan = _page(TEXT), _page(image=True)
    path = _pdf(tmp_path, "Brief.pdf", typed, typed, scan, typed, scan, scan, typed)
    values, _ = environment(read={"ocr_pages": 3})
    was_read = reader.read(path, values=values)
    assert _ocr_pages(was_read) == (3, 5, 6)
    assert not was_read.truncated and was_read.ocr_limit is None and was_read.warning is None
    values, _ = environment(read={"ocr_pages": 2})
    was_read = reader.read(path, values=values)
    assert was_read.kind == "text-pdf" and _ocr_pages(was_read) == (3, 5)
    assert was_read.text.count(TEXT) == 4
    assert was_read.truncated and was_read.ocr_limit == 2
    assert was_read.warning == (
        "Nur die ersten 2 von 3 gescannten Seiten gelesen (Einstellung „Seiten je Scan“)"
    )


def _tesseract_fails(programs: Programs, how: dict[int, Exception | int]) -> list[int]:
    """Tesseract raises or ends with the return value named per page; returns the pages tried."""
    tried: list[int] = []

    def tesseract(command, folder):
        number = int(Path(command[command.index("stdout") - 1]).stem.removeprefix("page_"))
        tried.append(number)
        failure = how.get(number)
        if isinstance(failure, Exception):
            raise failure
        if failure is not None:
            return processes.Result(failure, b"", f"broken {number}".encode())
        return Programs.tesseract(command, folder)

    programs.behavior["tesseract"] = tesseract
    return tried


def test_pages_tesseract_fails_on_are_named_and_the_others_stay(tmp_path, environment):
    values, programs = environment()
    tried = _tesseract_fails(programs, {1: 1, 3: processes.Timeout(["tesseract"], 600)})
    was_read = reader.read(_scan(tmp_path, "Scan.pdf", 4), values=values)
    assert tried == [1, 2, 3, 4]  # one attempt per page
    assert _ocr_pages(was_read) == (2, 4)
    assert was_read.warning == (
        "Seiten nicht gelesen, weil die Zeit nicht reichte: 3 "
        "(Einstellung „Zeitlimit je gescannter Seite“); Wegen Fehlern nicht gelesene Seiten: 1"
    )
    assert was_read.truncated and was_read.pages_failed and was_read.ocr_limit is None
    assert _content(_reader_folder(values)) == []


def _load_page_fails(monkeypatch, number: int, action=lambda: None) -> None:
    """PDFium cannot load the page for the page image; it could still be measured."""
    real = reader._page_image

    def page_image(path, page, image):
        with monkeypatch.context() as patch:
            if page == number:

                def fail(document, index):
                    action()
                    raise pypdfium2.PdfiumError("Failed to load page.")

                patch.setattr(pypdfium2.PdfDocument, "get_page", fail)
            real(path, page, image)

    monkeypatch.setattr(reader, "_page_image", page_image)


def test_page_that_cannot_be_rendered_is_named_and_the_others_stay(
    tmp_path, environment, monkeypatch
):
    values, _ = environment()
    _load_page_fails(monkeypatch, 2)
    path = _pdf(tmp_path, "Brief.pdf", _page(TEXT), _page(image=True), _page(image=True))
    was_read = reader.read(path, values=values)
    assert was_read.text.startswith(TEXT) and _ocr_pages(was_read) == (3,)
    assert was_read.warning == "Wegen Fehlern nicht gelesene Seiten: 2"


def test_page_that_fails_because_the_file_is_gone_aborts(tmp_path, environment, monkeypatch):
    """PDFium swallows a read error of the file store and only says that the page is broken."""
    values, _ = environment()
    path = _scan(tmp_path, "Scan.pdf", 2)
    gone = []
    real_open = open

    def open_(file, *args, **kwargs):
        if gone and str(file).endswith("Scan.pdf"):
            raise OSError(5, "E/A-Fehler")
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(reader, "open", open_, raising=False)
    _load_page_fails(monkeypatch, 2, lambda: gone.append(True))
    with pytest.raises(OSError, match="E/A-Fehler"):
        reader.read(path, values=values)


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (OSError(28, "No space left on device"), OSError),
        (MemoryError(), MemoryError),
        (FileNotFoundError(2, "tesseract"), domain.Environment),
        (0xC000013A, reader.ToolError),
        (-9, reader.ToolError),
        (KeyError("bug"), KeyError),
    ],
    ids=["disk_full", "memory", "program_missing", "ctrl_c", "signal", "bug"],
)
def test_error_of_the_machine_on_a_page_aborts(tmp_path, environment, failure, expected):
    values, programs = environment()
    tried = _tesseract_fails(programs, {2: failure})
    with pytest.raises(expected):
        reader.read(_scan(tmp_path, "Scan.pdf", 3), values=values)
    assert tried == [1, 2]


@pytest.mark.parametrize(("pages", "expected"), [(2, [1, 2]), (5, [1, 2, 3])])
def test_without_a_recognized_page_the_first_error_goes_out(tmp_path, environment, pages, expected):
    """After three failed pages at once: each may use up the whole deadline."""
    values, programs = environment()
    tried = _tesseract_fails(programs, dict.fromkeys(range(1, 6), 1))
    with pytest.raises(reader.ToolError, match="broken 1"):
        reader.read(_scan(tmp_path, "Scan.pdf", pages), values=values)
    assert tried == expected


def test_no_early_stop_once_a_page_was_recognized(tmp_path, environment):
    values, programs = environment()
    _tesseract_fails(programs, dict.fromkeys((1, 2, 4, 5, 6), 1))
    was_read = reader.read(_scan(tmp_path, "Scan.pdf", 7), values=values)
    assert _ocr_pages(was_read) == (3, 7)
    assert was_read.warning == "Wegen Fehlern nicht gelesene Seiten: 1, 2, 4, 5, 6"


def test_failed_page_counts_towards_the_page_limit(tmp_path, environment):
    values, programs = environment(read={"ocr_pages": 3})
    tried = _tesseract_fails(programs, {2: 1})
    was_read = reader.read(_scan(tmp_path, "Scan.pdf", 5), values=values)
    assert tried == [1, 2, 3] and _ocr_pages(was_read) == (1, 3)
    assert was_read.truncated and was_read.ocr_limit == 3
    assert was_read.warning == (
        "Nur die ersten 3 von 5 gescannten Seiten gelesen (Einstellung „Seiten je Scan“); "
        "Wegen Fehlern nicht gelesene Seiten: 2"
    )


def _broken_pages(
    tmp_path: Path, programs: Programs, pages: tuple[dict, ...], broken: set[int], texts=None
) -> Path:
    """A PDF whose pages `broken` PDFium cannot load at all; pdftotext delivers `texts`."""
    data = _pdf_bytes(pages)
    kids = re.findall(rb"(\d+) 0 R", re.search(rb"/Kids \[(.*?)\]", data).group(1))
    for number in broken:
        head = b"\n%s 0 obj\n" % kids[number - 1]
        assert head + b"<<" in data
        data = data.replace(head + b"<<", head + b"55")
    output = "".join(f"{text}\f" for text in texts or [""] * len(pages)).encode()
    programs.behavior["pdftotext"] = lambda command, folder: processes.Result(0, output, b"")
    return _file(tmp_path, "Scan.pdf", data)


@pytest.mark.parametrize("broken", [1, 2])
def test_page_that_cannot_be_loaded_is_named_and_the_others_stay(tmp_path, environment, broken):
    """Also page 1: then no other page decides whether it is a plan, the rest is recognized."""
    values, programs = environment()
    path = _broken_pages(tmp_path, programs, (_page(image=True),) * 3, {broken})
    was_read = reader.read(path, values=values)
    assert was_read.kind == "scan-pdf"
    assert _ocr_pages(was_read) == tuple(n for n in (1, 2, 3) if n != broken)
    assert was_read.warning == f"Wegen Fehlern nicht gelesene Seiten: {broken}"
    assert was_read.truncated


def test_unloadable_and_unrecognized_pages_stand_in_one_note(tmp_path, environment):
    values, programs = environment()
    _tesseract_fails(programs, {3: 1})
    path = _broken_pages(tmp_path, programs, (_page(image=True),) * 4, {2})
    was_read = reader.read(path, values=values)
    assert _ocr_pages(was_read) == (1, 4)
    assert was_read.warning == "Wegen Fehlern nicht gelesene Seiten: 2, 3"


def test_three_unloadable_pages_at_the_start_abort(tmp_path, environment):
    values, programs = environment()
    path = _broken_pages(tmp_path, programs, (_page(image=True),) * 5, {1, 2, 3})
    with pytest.raises(domain.UnitError, match="PdfiumError: Failed to load page"):
        reader.read(path, values=values)
    assert programs.from_("tesseract") == []


def test_unloadable_page_with_a_text_of_its_own_has_not_failed(tmp_path, environment):
    """Whatever pdftotext delivers for it stays, also a short text."""
    values, programs = environment()
    pages = (_page(TEXT), _page("Anlage 2"), _page(image=True), _page(image=True))
    texts = [TEXT, "Anlage 2", "", ""]
    path = _broken_pages(tmp_path, programs, pages, {1, 2}, texts)
    was_read = reader.read(path, values=values)
    assert was_read.text.startswith(f"{TEXT}\fAnlage 2\f") and _ocr_pages(was_read) == (3, 4)
    assert was_read.warning is None and not was_read.truncated
    path = _broken_pages(tmp_path, programs, pages, {1, 2, 3}, texts)
    was_read = reader.read(path, values=values)
    assert _ocr_pages(was_read) == (4,)
    assert was_read.warning == "Wegen Fehlern nicht gelesene Seiten: 3"


@pytest.mark.parametrize(("scans", "tried"), [(1, [2]), (3, [2, 3, 4]), (5, [2, 3, 4])])
def test_typed_text_stays_even_if_no_scanned_page_is_recognized(
    tmp_path, environment, scans, tried
):
    """After three failed pages at the start the rest is not tried, but named too."""
    values, programs = environment()
    attempts = _tesseract_fails(programs, dict.fromkeys(range(2, 7), 1))
    path = _pdf(tmp_path, "Brief.pdf", _page(TEXT), *[_page(image=True)] * scans)
    was_read = reader.read(path, values=values)
    assert attempts == tried
    assert was_read.kind == "text-pdf" and was_read.text.startswith(TEXT)
    assert _ocr_pages(was_read) == () and was_read.truncated and was_read.ocr_limit is None
    named = ", ".join(str(n) for n in range(2, 2 + scans))
    assert was_read.warning == f"Wegen Fehlern nicht gelesene Seiten: {named}"


def test_pages_not_tried_share_the_reason_of_the_last_failure(tmp_path, environment):
    values, programs = environment()
    late = processes.Timeout(["tesseract"], 60)
    _tesseract_fails(programs, {2: 1, 3: late, 4: late})
    path = _pdf(tmp_path, "Brief.pdf", _page(TEXT), *[_page(image=True)] * 5)
    assert reader.read(path, values=values).warning == (
        "Seiten nicht gelesen, weil die Zeit nicht reichte: 3, 4, 5, 6 "
        "(Einstellung „Zeitlimit je gescannter Seite“); Wegen Fehlern nicht gelesene Seiten: 2"
    )


def test_typed_text_stays_if_its_only_scanned_page_cannot_be_loaded(tmp_path, environment):
    values, programs = environment()
    pages = (_page(TEXT), _page(image=True))
    path = _broken_pages(tmp_path, programs, pages, {2}, [TEXT, ""])
    was_read = reader.read(path, values=values)
    assert was_read.text.startswith(TEXT)
    assert was_read.warning == "Wegen Fehlern nicht gelesene Seiten: 2"


def test_typed_pdf_with_failed_pages_keeps_the_page_limit(tmp_path, environment):
    values, programs = environment(read={"ocr_pages": 4})
    _tesseract_fails(programs, dict.fromkeys(range(2, 7), 1))
    path = _pdf(tmp_path, "Brief.pdf", _page(TEXT), *[_page(image=True)] * 5)
    was_read = reader.read(path, values=values)
    assert was_read.text.startswith(TEXT) and was_read.ocr_limit == 4
    assert was_read.warning == (
        "Nur die ersten 4 von 5 gescannten Seiten gelesen (Einstellung „Seiten je Scan“); "
        "Wegen Fehlern nicht gelesene Seiten: 2, 3, 4, 5"
    )


def test_error_of_the_machine_aborts_a_typed_pdf_too(tmp_path, environment):
    values, programs = environment()
    _tesseract_fails(programs, {2: OSError(28, "No space left on device")})
    path = _pdf(tmp_path, "Brief.pdf", _page(TEXT), _page(image=True))
    with pytest.raises(OSError, match="No space left"):
        reader.read(path, values=values)


def _unopenable(tmp_path: Path, programs: Programs, *texts: str) -> Path:
    """A PDF that PDFium cannot open; pdftotext delivers `texts`."""
    output = "".join(f"{text}\f" for text in texts).encode()
    programs.behavior["pdftotext"] = lambda command, folder: processes.Result(0, output, b"")
    return _file(tmp_path, "Brief.pdf", b"%PDF-1.7\nbroken")


def test_typed_text_stays_if_pdfium_cannot_open_the_file(tmp_path, environment):
    values, programs = environment()
    path = _unopenable(tmp_path, programs, TEXT, "", "Anlage 2", TEXT)
    was_read = reader.read(path, values=values)
    assert was_read.kind == "text-pdf" and was_read.text == f"{TEXT}\f\fAnlage 2\f{TEXT}\f"
    assert was_read.truncated and was_read.pages_failed and was_read.ocr_limit is None
    assert was_read.warning == (
        "Gescannte Seiten konnten nicht gelesen werden (möglicherweise betroffen: 2, 3)"
    )
    assert programs.from_("tesseract") == []


def test_scan_that_pdfium_cannot_open_fails(tmp_path, environment):
    values, programs = environment()
    with pytest.raises(domain.UnitError, match="PdfiumError: Failed to load document"):
        reader.read(_unopenable(tmp_path, programs, "", ""), values=values)


def test_error_of_the_machine_when_pdfium_opens_a_typed_pdf_aborts(
    tmp_path, environment, monkeypatch
):
    """PDFium swallows the read error of the file store here too."""
    values, programs = environment()
    path = _unopenable(tmp_path, programs, TEXT, "")
    real_open, opened = open, []

    def open_(file, *args, **kwargs):
        if str(file).endswith("Brief.pdf"):
            opened.append(file)
            if len(opened) > 1:
                raise OSError(5, "E/A-Fehler")
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(reader, "open", open_, raising=False)
    with pytest.raises(OSError, match="E/A-Fehler"):
        reader.read(path, values=values)


@pytest.mark.parametrize("program", ["tesseract", "pdftotext"])
def test_only_the_deadline_per_page_is_named_in_the_error(tmp_path, environment, program):
    values, programs = environment()

    def late(command, folder):
        raise processes.Timeout([program], 60)

    programs.behavior[program] = late
    with pytest.raises(domain.Timeout) as error:
        reader.read(_scan(tmp_path, "Scan.pdf", 2), values=values)
    assert ("read.deadline_page_s" in str(error.value)) is (program == "tesseract")


def test_scan_threshold_counts_spaces_in_the_text(tmp_path, environment):
    """Golden Master: a CAD plan with only the footer „Making plans simpler“ (20 characters
    with the spaces, 18 without) is a `text-pdf`; line and page breaks at the edge do not
    count."""
    values, programs = environment()
    path = _pdf(tmp_path, "Plan.pdf", _page("Making plans simpler", image=True, size=A0))
    was_read = reader.read(path, values=values)
    assert was_read.kind == "text-pdf" and was_read.text.startswith("Making plans simpler")
    tight = _pdf(tmp_path, "Knapp.pdf", _page("Making plans simple", image=True, size=A0))
    assert reader.read(tight, values=values).kind == "scan-plan"
    assert programs.from_("tesseract") == []


def test_scan_threshold_counts_whitespace_between_words_once(tmp_path, environment):
    """Golden Master: isometric drawings whose text layer has only seven „℄“ on lines with
    blank lines in between (25 characters including line breaks, 13 as words with one space each)
    are large-format scans without text."""
    values, programs = environment()
    text = "℄ ℄\r\n\r\n℄\r\n\r\n℄\r\n\r\n℄\r\n\r\n℄ ℄\r\n\r\n\f"
    programs.behavior["pdftotext"] = lambda command, folder: processes.Result(
        0, text.encode("utf-8"), b""
    )
    path = _pdf(tmp_path, "Isometrie.pdf", _page(image=True, size=A0))
    was_read = reader.read(path, values=values)
    assert was_read.kind == "scan-plan" and was_read.text == ""


def test_scan_threshold_decides_between_plan_and_text_pdf(tmp_path, environment):
    path = _pdf(tmp_path, "Plan.pdf", _page("Plan 1", image=True, size=A0))
    values, _ = environment()
    assert reader.read(path, values=values).kind == "scan-plan"
    values, _ = environment(read={"scan_threshold_char": 5})
    assert reader.read(path, values=values).kind == "text-pdf"


def test_pdf_library_never_runs_while_tesseract_runs_in_parallel(
    tmp_path, environment, monkeypatch
):
    values, programs = environment()
    paths = [_scan(tmp_path, f"Scan{n}.pdf", 2) for n in range(3)]
    counter = {"active": 0, "at_most": 0}
    counter_lock = threading.Lock()

    class Counted(pypdfium2.PdfDocument):
        def __init__(self, *args, **kwargs):
            with counter_lock:
                counter["active"] += 1
                counter["at_most"] = max(counter["at_most"], counter["active"])
            super().__init__(*args, **kwargs)
            time.sleep(0.02)

        def close(self):
            super().close()
            with counter_lock:
                counter["active"] -= 1

    monkeypatch.setattr(pypdfium2, "PdfDocument", Counted)
    programs.behavior["pdftotext"] = lambda command, folder: processes.Result(0, b"\f\f", b"")
    meet = threading.Barrier(3, timeout=10)

    def tesseract(command, folder):
        meet.wait()  # only possible if three Tesseract calls run at the same time
        return Programs.tesseract(command, folder)

    programs.behavior["tesseract"] = tesseract
    results: dict[int, reader.WasRead] = {}

    def read(number):
        results[number] = reader.read(paths[number], values=values)

    threads = [threading.Thread(target=read, args=(n,)) for n in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert counter["at_most"] == 1
    assert all(_ocr_pages(results[n]) == (1, 2) for n in range(3))


def test_at_most_one_page_image_on_disk(tmp_path, environment):
    values, programs = environment()
    image_per_call: list[int] = []

    def tesseract(command, folder):
        image = Path(command[command.index("stdout") - 1])
        image_per_call.append(len(list(image.parent.glob("*.pgm"))))
        return Programs.tesseract(command, folder)

    programs.behavior["tesseract"] = tesseract
    was_read = reader.read(_scan(tmp_path, "Scan.pdf", 6), values=values)
    assert _ocr_pages(was_read) == (1, 2, 3, 4, 5, 6)
    assert image_per_call == [1] * 6
    assert _content(_reader_folder(values)) == []


def test_page_image_is_a_gray_pgm_with_its_resolution_named(tmp_path, environment):
    """A PGM carries no resolution; without `--dpi` Tesseract guesses it and splits tables
    differently than from a PNG with 300 dpi — with it the text is the same."""
    values, programs = environment()
    seen: list[tuple[bytes, list[str]]] = []

    def tesseract(command, folder):
        image = Path(command[command.index("stdout") - 1])
        seen.append((image.read_bytes(), command))
        return Programs.tesseract(command, folder)

    programs.behavior["tesseract"] = tesseract
    reader.read(_scan(tmp_path, "Scan.pdf", 1), values=values)
    ((image, command),) = seen
    head = b"P5\n2480 3509\n255\n"  # A4 at 300 dpi
    assert image.startswith(head) and len(image) == len(head) + 2480 * 3509  # one byte per pixel
    assert command[1:3] == ["--dpi", "300"]


def test_pdftotext_and_tesseract_take_deadline_and_language_from_the_config(tmp_path, environment):
    values, programs = environment()
    reader.read(_scan(tmp_path, "Scan.pdf", 1), values=values)
    assert programs.from_("pdftotext")[0]["deadline_s"] == 600
    tesseract = programs.from_("tesseract")[0]
    assert tesseract["deadline_s"] == 60
    assert tesseract["command"][-2:] == ["-l", "eng"]

    tessdata = tmp_path / "tessdata"
    config = {"read": {"ocr_language": "deu+pol", "deadline_text_s": 120, "deadline_page_s": 30}}
    values, programs = environment(machine={"tessdata": str(tessdata)}, **config)
    reader.read(_scan(tmp_path, "Scan2.pdf", 1), values=values)
    assert programs.from_("pdftotext")[-1]["deadline_s"] == 120
    tesseract = programs.from_("tesseract")[-1]
    assert tesseract["deadline_s"] == 30
    assert tesseract["command"][-2:] == ["-l", "deu+pol"]
    assert tesseract["command"][3:5] == ["--tessdata-dir", str(tessdata)]


RUN_WITH_DEADLINE = processes.run_with_deadline  # the real one, before a test replaces it


def test_only_tesseract_is_limited_to_one_thread(tmp_path, environment, monkeypatch):
    """Several Tesseract processes run at once; each with several threads of its own they slow
    each other down until the deadline. A real child process per program shows what it inherits."""
    values, programs = environment()
    monkeypatch.delenv("OMP_THREAD_LIMIT", raising=False)
    monkeypatch.setenv("VBKB_TEST_INHERITED", "kept")
    script = (
        "import os; print(os.environ.get('OMP_THREAD_LIMIT', '-'), "
        "os.environ.get('VBKB_TEST_INHERITED', '-'), end='')"
    )
    seen: dict[str, bytes] = {}

    def run(command, **options):
        child = RUN_WITH_DEADLINE([sys.executable, "-c", script], **options)
        seen[Path(command[0]).stem] = child.output
        return programs(command, **options)

    monkeypatch.setattr(processes, "run_with_deadline", run)
    before = dict(os.environ)
    reader.read(_scan(tmp_path, "Scan.pdf", 1), values=values)
    assert seen == {"pdftotext": b"- kept", "tesseract": b"1 kept"}
    assert dict(os.environ) == before


def test_pdftotext_gets_the_path_without_long_path_prefix(tmp_path, environment):
    values, programs = environment()
    path = _pdf(tmp_path, "LV.pdf", _page(TEXT))
    programs.behavior["pdftotext"] = lambda command, folder: processes.Result(
        0, b"Leistungsverzeichnis \xff Aufbau und Wasserhaltung\f", b""
    )
    was_read = reader.read(Path(files.long(path)), values=values)
    command = programs.from_("pdftotext")[0]["command"]
    assert command[-2] == str(path) and not command[-2].startswith("\\\\?\\")
    assert command[1:3] == ["-enc", "UTF-8"] and command[-1] == "-"
    assert "\ufffd" in was_read.text


def _long_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "case"
    while len(str(folder)) < 280:
        folder = folder / ("Unterordner_mit_langem_Namen_" + "x" * 20)
    os.makedirs(files.long(folder))
    return folder


@ONLY_WINDOWS
def test_pdftotext_gets_a_short_copy_for_a_long_path(tmp_path, environment):
    """pdftotext does not open a path of 260 characters or more; it reads a copy in the work dir,
    which disappears afterwards."""
    values, programs = environment()
    path = _long_folder(tmp_path) / "Prüfbericht.pdf"
    shutil.copyfile(_pdf(tmp_path, "LV.pdf", _page(TEXT)), files.long(path))
    was_read = reader.read(path, values=values)
    rel_path = programs.from_("pdftotext")[0]["command"][-2]
    assert files.program_suitable(rel_path)
    assert Path(rel_path).parent.parent == _reader_folder(values)
    assert TEXT in was_read.text and was_read.text_source == "pdftotext"
    assert _content(_reader_folder(values)) == []


@ONLY_WINDOWS
def test_pdftotext_gets_a_copy_for_characters_outside_the_charset(tmp_path, environment):
    values, programs = environment()
    path = _pdf(tmp_path, "Gdańsk.pdf", _page(TEXT))
    was_read = reader.read(path, values=values)
    rel_path = programs.from_("pdftotext")[0]["command"][-2]
    assert rel_path != str(path) and files.program_suitable(rel_path)
    assert TEXT in was_read.text


def test_pdftotext_nonzero_return_is_an_error(tmp_path, environment):
    values, programs = environment()
    programs.behavior["pdftotext"] = lambda command, folder: processes.Result(
        1, b"", b"Syntax Error: Couldn't read xref table"
    )
    with pytest.raises(reader.ToolError) as error:
        reader.read(_pdf(tmp_path, "kaputt.pdf", _page(TEXT)), values=values)
    assert isinstance(error.value, domain.UnitError)
    assert error.value.return_value == 1
    assert "return value 1" in str(error.value) and "xref" in str(error.value)
    assert programs.from_("tesseract") == []


def test_time_limit_is_a_timeout(tmp_path, environment):
    values, programs = environment()

    def stuck(command, folder):
        raise processes.Timeout(command, 600)

    programs.behavior["pdftotext"] = stuck
    with pytest.raises(domain.Timeout):
        reader.read(_pdf(tmp_path, "LV.pdf", _page(TEXT)), values=values)
    programs.behavior["pdftotext"] = Programs.pdftotext
    programs.behavior["tesseract"] = stuck
    with pytest.raises(domain.Timeout):
        reader.read(_scan(tmp_path, "Scan.pdf", 1), values=values)


def test_missing_program_is_environment(tmp_path, environment):
    values, _ = environment(machine={"pdftotext": str(tmp_path / "missing" / "pdftotext.exe")})
    with pytest.raises(domain.Environment, match="pdftotext"):
        reader.read(_pdf(tmp_path, "LV.pdf", _page(TEXT)), values=values)
    values, _ = environment(machine={"tesseract": ""})
    with pytest.raises(domain.Environment, match="on the computer"):
        reader.read(_scan(tmp_path, "Scan.pdf", 1), values=values)


def test_program_vanishing_at_start_is_environment(tmp_path, environment):
    values, programs = environment()

    def rel_path(command, folder):
        raise FileNotFoundError(2, "Das System kann die Datei nicht finden", command[0])

    programs.behavior["pdftotext"] = rel_path
    with pytest.raises(domain.Environment):
        reader.read(_pdf(tmp_path, "LV.pdf", _page(TEXT)), values=values)


@pytest.mark.skipif(shutil.which("pdftotext") is None, reason="pdftotext nicht auf dem Rechner")
def test_real_pdftotext_reads_a_text_pdf_under_a_long_path(tmp_path):
    values = _values(tmp_path)
    folder = tmp_path / ("Ordner mit langem Namen " * 3).strip() / "Unterlagen"
    path = _pdf(folder, "Leistungsverzeichnis.pdf", _page(TEXT))
    was_read = reader.read(Path(files.long(path)), values=values)
    assert was_read.kind == "text-pdf"
    assert TEXT in was_read.text


LINUX_TESSDATA_ROOTS = (
    Path("/usr/share/tesseract-ocr"),
    Path("/usr/share"),
    Path("/usr/local/share"),
)


def _tessdata_folders(
    program: str, environ: dict[str, str], roots: tuple[Path, ...] = LINUX_TESSDATA_ROOTS
) -> list[Path]:
    """Candidate language-data folders: next to the program, TESSDATA_PREFIX, Linux locations."""
    folders = [Path(program).parent / "tessdata"]
    prefix = environ.get("TESSDATA_PREFIX", "").strip()
    if prefix:
        folders += [Path(prefix), Path(prefix) / "tessdata"]
    for root in roots:  # e.g. /usr/share/tesseract-ocr/5/tessdata, /usr/share/tessdata
        folders.append(root / "tessdata")
        if root.is_dir():
            folders += sorted(root.glob("*/tessdata"), reverse=True)
    return folders


def _find_language(
    program: str, environ: dict[str, str], roots: tuple[Path, ...] = LINUX_TESSDATA_ROOTS
) -> tuple[str, Path] | None:
    """An existing language (deu before eng) and its folder."""
    for folder in _tessdata_folders(program, environ, roots):
        for language in ("deu", "eng"):
            if (folder / f"{language}.traineddata").is_file():
                return language, folder
    return None


def _real_tesseract() -> tuple[str, str, Path] | None:
    """Program, an existing language (deu before eng) and the folder holding it."""
    for candidate in (shutil.which("tesseract"), r"C:\Program Files\Tesseract-OCR\tesseract.exe"):
        if candidate and os.path.isfile(candidate):
            found = _find_language(candidate, dict(os.environ))
            if found:
                return candidate, found[0], found[1]
    return None


def test_tessdata_is_found_in_a_linux_style_layout(tmp_path):
    folder = tmp_path / "share" / "tesseract-ocr" / "5" / "tessdata"
    folder.mkdir(parents=True)
    (folder / "deu.traineddata").write_bytes(b"")
    found = _find_language("/nowhere/bin/tesseract", {}, (tmp_path / "share" / "tesseract-ocr",))
    assert found == ("deu", folder)


def test_tessdata_prefix_is_honoured(tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    (folder / "eng.traineddata").write_bytes(b"")
    found = _find_language("/nowhere/bin/tesseract", {"TESSDATA_PREFIX": str(folder)}, ())
    assert found == ("eng", folder)


@pytest.mark.skipif(shutil.which("pdftotext") is None, reason="pdftotext nicht auf dem Rechner")
@pytest.mark.skipif(_real_tesseract() is None, reason="Tesseract nicht auf dem Rechner")
def test_real_text_recognition_of_a_scan(tmp_path):
    program, language, tessdata = _real_tesseract()
    values = _values(
        tmp_path,
        machine={"tesseract": program, "tessdata": str(tessdata)},
        read={"ocr_language": language},
    )
    template = pypdfium2.PdfDocument(_pdf_bytes((_page("Abschnitt Wasserhaltung", font_size=36),)))
    bitmap = template[0].render(
        scale=150 / 72, grayscale=True, force_bitmap_format=pypdfium2.raw.FPDFBitmap_Gray
    )
    width, height, stride = bitmap.width, bitmap.height, bitmap.stride
    buffer = bytes(bitmap.buffer)
    gray = b"".join(buffer[y * stride : y * stride + width] for y in range(height))
    template.close()
    path = _pdf(tmp_path, "Scan.pdf", _page(scan=(width, height, gray)))
    was_read = reader.read(path, values=values)
    assert was_read.kind == "scan-pdf" and _ocr_pages(was_read) == (1,)
    assert "Abschnitt" in was_read.text


# --- Word (docx) -----------------------------------------------------------------------------


def _docx(tmp_path: Path, name: str = "Vertrag.docx") -> Path:
    document = docx.Document()
    document.add_paragraph("Bauvertrag zwischen den Parteien")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Position"
    table.cell(0, 1).text = "Menge"
    table.cell(1, 0).text = "Aufbau"
    table.cell(1, 1).text = "120 m²"
    document.add_paragraph("Ende des Vertrags")
    path = tmp_path / "case" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    document.save(path)
    return path


def test_docx_full(tmp_path, environment):
    values, _ = environment()
    was_read = reader.read(_docx(tmp_path), values=values)
    assert was_read.kind == "docx" and was_read.text_source == "python-docx"
    assert was_read.text == (
        "Bauvertrag zwischen den Parteien\nPosition\tMenge\nAufbau\t120 m²\nEnde des Vertrags"
    )
    assert not was_read.truncated


def test_docx_truncated_at_the_limit(tmp_path, environment):
    values, _ = environment(read={"text_max_char": 20})
    was_read = reader.read(_docx(tmp_path), values=values)
    assert was_read.text == "Bauvertrag zwischen " and was_read.truncated
    assert was_read.ocr_limit is None


# --- Excel (xlsx, xlsm, xls) -----------------------------------------------------------------


def _xlsx(tmp_path: Path, name: str = "Kalkulation.xlsx") -> Path:
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Kalkulation"
    sheet.append(["Position", "Menge", "Datum"])
    sheet.append(["Aufbau", 12.0, datetime(2024, 5, 13)])
    sheet.append([None, None, None])
    sheet.append(["Summe", "=B2*2", None])
    second = workbook.create_sheet("Leer")
    second["A1"].fill = PatternFill("solid", fgColor="FFFF00")
    third = workbook.create_sheet("Notizen")
    third["B2"] = "Rückfrage Auftraggeber"
    path = tmp_path / "case" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)
    return path


XLSX_TEXT = (
    "=== Blatt: Kalkulation ===\n"
    "Position\tMenge\tDatum\n"
    "Aufbau\t12\t2024-05-13 00:00:00\n"
    "Summe\n"
    "=== Blatt: Notizen ===\n"
    "\tRückfrage Auftraggeber"
)


def test_xlsx_sheets_and_rows(tmp_path, environment):
    """Only rows with content, sheet name as head, the last saved value (a formula that was never
    calculated in Excel has none)."""
    values, _ = environment()
    was_read = reader.read(_xlsx(tmp_path), values=values)
    assert was_read.kind == "xlsx" and was_read.text_source == "openpyxl"
    assert was_read.text == XLSX_TEXT
    assert was_read.warning is None


def test_xlsm_like_xlsx(tmp_path, environment):
    values, _ = environment()
    was_read = reader.read(_xlsx(tmp_path, "Makros.xlsm"), values=values)
    assert was_read.kind == "xlsx" and was_read.text == XLSX_TEXT


def test_xlsx_row_limit_comes_from_the_config(tmp_path, environment):
    path = _xlsx(tmp_path)  # four rows with content
    values, _ = environment(read={"xlsx_max_lines": 4})
    assert reader.read(path, values=values).kind == "xlsx"
    values, _ = environment(read={"xlsx_max_lines": 3})
    was_read = reader.read(path, values=values)
    assert was_read.kind == "xlsx-massendaten" and was_read.text == ""
    assert was_read.warning == "bulk data table (4 rows with content) - not dumped; only noted"


def test_xlsx_bulk_data_gives_only_a_note(tmp_path, environment):
    workbook = openpyxl.Workbook(write_only=True)
    sheet = workbook.create_sheet("Messwerte")
    for line in range(50_000):
        sheet.append([line, line * 0.5])
    path = tmp_path / "case" / "Messwerte.xlsx"
    path.parent.mkdir(parents=True)
    workbook.save(path)
    values, _ = environment()
    was_read = reader.read(path, values=values)
    assert was_read.kind == "xlsx-massendaten" and was_read.text == ""
    assert "(50000 rows with content)" in was_read.warning


def test_formatted_empty_rows_are_not_bulk_data(tmp_path, environment):
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Vorlage"
    for line in range(1, 10_001):
        sheet.cell(row=line, column=1).fill = PatternFill("solid", fgColor="DDDDDD")
    sheet["A1"] = "Kalkulation"
    sheet["A2"] = "Pos 1"
    sheet["A3"] = "Pos 2"
    path = tmp_path / "case" / "Vorlage.xlsx"
    path.parent.mkdir(parents=True)
    workbook.save(path)
    values, _ = environment()
    was_read = reader.read(path, values=values)
    assert was_read.kind == "xlsx"
    assert was_read.text == "=== Blatt: Vorlage ===\nKalkulation\nPos 1\nPos 2"


def test_table_counts_all_rows_across_the_sheets(tmp_path, environment):
    """The collection is capped, the total over all sheets stays complete."""
    workbook = openpyxl.Workbook()
    workbook.active.title = "Eins"
    for line in range(6):
        workbook.active.append([f"a{line}"])
    second = workbook.create_sheet("Zwei")
    for line in range(4):
        second.append([f"b{line}"])
    path = tmp_path / "case" / "Zwei.xlsx"
    path.parent.mkdir(parents=True)
    workbook.save(path)
    values, _ = environment(read={"xlsx_max_lines": 3})
    was_read = reader.read(path, values=values)
    assert "(10 rows with content)" in was_read.warning


def _xls(tmp_path: Path, name: str = "Alt.xls", lines: int = 0) -> Path:
    workbook = xlwt.Workbook()
    sheet = workbook.add_sheet("Aufmass")
    date = xlwt.easyxf(num_format_str="YYYY-MM-DD")
    time_of_day = xlwt.easyxf(num_format_str="HH:MM:SS")
    sheet.write(0, 0, "Position")
    sheet.write(0, 1, "Menge")
    sheet.write(0, 2, "Datum")
    sheet.write(0, 3, "Beginn")
    sheet.write(1, 0, "Aufbau")
    sheet.write(1, 1, 12.0)
    sheet.write(1, 2, 45425.0, date)
    sheet.write(1, 3, 0.5, time_of_day)
    sheet.write(3, 0, "", xlwt.easyxf("pattern: pattern solid;"))
    sheet.write(4, 1, 2.5)
    second = workbook.add_sheet("Liste")
    for line in range(lines):
        second.write(line, 0, f"Zeile {line}")
    path = tmp_path / "case" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(str(path))
    return path


def test_xls_sheets_date_and_integer_as_with_xlsx(tmp_path, environment):
    values, _ = environment()
    path = _xls(tmp_path, lines=2)
    was_read = reader.read(path, values=values)
    assert was_read.kind == "xls" and was_read.text_source == "xlrd"
    assert was_read.text == (
        "=== Blatt: Aufmass ===\n"
        "Position\tMenge\tDatum\tBeginn\n"
        "Aufbau\t12\t2024-05-13 00:00:00\t12:00:00\n"
        "\t2.5\n"
        "=== Blatt: Liste ===\n"
        "Zeile 0\n"
        "Zeile 1"
    )
    os.replace(path, path.with_name("umbenannt.xls"))  # the file is released


def test_xls_bulk_data_gives_only_a_note(tmp_path, environment):
    values, _ = environment(read={"xlsx_max_lines": 5})
    was_read = reader.read(_xls(tmp_path, lines=3), values=values)
    assert was_read.kind == "xls-massendaten" and was_read.text == ""
    assert was_read.warning == "bulk data table (6 rows with content) - not dumped; only noted"


def test_xls_that_is_really_xlsx_is_read_by_openpyxl(tmp_path, environment):
    """An XLSX under the extension .xls (for example a short name `B-4-K-~1.XLS`) is recognized by
    the reader from its content; the type stays that of the extension."""
    values, _ = environment()
    was_read = reader.read(_xlsx(tmp_path, "B-4-K-~1.XLS"), values=values)
    assert was_read.kind == "xls" and was_read.text_source == "openpyxl"
    assert was_read.text == XLSX_TEXT


# --- Plain text (txt, csv) -------------------------------------------------------------------


def test_txt_utf8_with_charset(tmp_path, environment):
    values, _ = environment()
    was_read = reader.read(_file(tmp_path, "Notiz.txt", "Größe: 3 m²\r\nMaß"), values=values)
    assert was_read.kind == "txt" and was_read.text_source == "klartext-utf-8"
    assert was_read.text == "Größe: 3 m²\nMaß"


def test_txt_cp1252_umlauts(tmp_path, environment):
    values, _ = environment()
    path = _file(tmp_path, "Alt.txt", "Prüfbericht Größe Maß".encode("cp1252"))
    was_read = reader.read(path, values=values)
    assert was_read.text == "Prüfbericht Größe Maß"
    assert was_read.text_source == "klartext-cp1252"


def test_txt_with_bom(tmp_path, environment):
    values, _ = environment()
    was_read = reader.read(_file(tmp_path, "Bom.txt", b"\xef\xbb\xbfHallo"), values=values)
    assert was_read.text == "Hallo"
    path = _file(tmp_path, "Utf16.txt", "Grüße".encode("utf-16"))
    assert reader.read(path, values=values).text == "Grüße"


def test_csv_as_plain_text(tmp_path, environment):
    values, _ = environment()
    was_read = reader.read(_file(tmp_path, "Liste.csv", "a;b\n1;2\n"), values=values)
    assert was_read.kind == "csv" and was_read.text == "a;b\n1;2\n"


def test_markdown_as_plain_text(tmp_path, environment):
    """Notes in Markdown (the usual case of a mobile upload from free folders) are read like
    .txt."""
    values, _ = environment()
    path = _file(tmp_path, "Notiz.md", "# Rezept\n- Mehl\n")
    was_read = reader.read(path, values=values)
    assert was_read.kind == "md" and was_read.text == "# Rezept\n- Mehl\n"
    assert was_read.text_source == "klartext-utf-8"


def test_plain_text_truncated_at_the_limit(tmp_path, environment):
    path = _file(tmp_path, "Lang.txt", "x" * 100)
    values, _ = environment(read={"text_max_char": 10})
    was_read = reader.read(path, values=values)
    assert was_read.text == "x" * 10 and was_read.truncated
    values, _ = environment()
    was_read = reader.read(path, values=values)
    assert was_read.text == "x" * 100 and not was_read.truncated


def test_plain_text_reads_at_most_a_head_of_fixed_size(tmp_path, environment, monkeypatch):
    values, _ = environment(read={"plain_text_max_bytes": 1000})
    path = _file(tmp_path, "Riesig.csv", "y" * 100_000)
    was_read_bytes: list[int] = []

    class Transcript:
        def __init__(self, stream):
            self.stream = stream

        def read(self, size=-1):
            data = self.stream.read(size)
            was_read_bytes.append(len(data))
            return data

        def __enter__(self):
            return self

        def __exit__(self, *_):
            self.stream.close()

    monkeypatch.setattr(reader, "open", lambda *a, **k: Transcript(open(*a, **k)), raising=False)
    was_read = reader.read(path, values=values)
    assert was_read.text == "y" * 1000 and was_read.truncated
    assert was_read_bytes == [1001]


def test_plain_text_head_cuts_no_character_in_two(tmp_path, environment):
    values, _ = environment(read={"plain_text_max_bytes": 1001})
    was_read = reader.read(_file(tmp_path, "Umlaute.txt", "ä" * 1000), values=values)
    assert was_read.text == "ä" * 500 and was_read.text_source == "klartext-utf-8"
    assert was_read.truncated


# --- Extensions without reader ---------------------------------------------------------------


def test_p20_has_no_reader(tmp_path, environment):
    values, _ = environment()
    was_read = reader.read(_file(tmp_path, "Berechnung.p20", "GGU"), values=values)
    assert was_read.kind == "p20" and was_read.text == ""
    assert was_read.warning == "no text extractor for .p20"


# --- Mails -----------------------------------------------------------------------------------

DATE_MAIL = datetime(2024, 5, 13, 8, 15, tzinfo=UTC).astimezone().replace(tzinfo=None)
ATTACHMENT = b"%PDF-1.4 Plan"


def _eml(tmp_path: Path, *, html: bool = False) -> Path:
    message = email.message.EmailMessage(policy=email.policy.default)
    message["Subject"] = "Angebot Abschnitt"
    message["From"] = "Erika Muster <erika@example.org>"
    message["Date"] = "Mon, 13 May 2024 10:15:00 +0200"
    if html:
        message.set_content(
            "<html><body><p>Guten Tag,</p><p>anbei der <b>Plan</b>.</p>"
            "<script>var x;</script></body></html>",
            subtype="html",
        )
    else:
        message.set_content("Guten Tag,\nanbei der Plan.\n")
    message.add_attachment(ATTACHMENT, maintype="application", subtype="pdf", filename="Plan.pdf")
    return _file(tmp_path, "Angebot.eml", message.as_bytes())


def test_eml(tmp_path, environment):
    values, _ = environment()
    was_read = reader.read(_eml(tmp_path), values=values)
    assert was_read.kind == "eml"
    assert was_read.subject == "Angebot Abschnitt"
    assert was_read.sender == "Erika Muster <erika@example.org>"
    assert was_read.date_mail == DATE_MAIL
    assert was_read.text == "Guten Tag,\nanbei der Plan.\n"
    assert was_read.attachments == (
        domain.Attachment(name="Plan.pdf", checksum=checksum.from_bytes(ATTACHMENT)),
    )


@pytest.mark.parametrize(
    ("language", "marker", "warning", "plan_warning", "attachment"),
    [
        (
            "en",
            "===== Page 1 =====",
            "page 2 large-format scan (33.1×46.8 inch) - no OCR",
            "large-format scan (33.1×46.8 inch) - no OCR",
            "Attachment",
        ),
        (
            "es",
            "===== Page 1 =====",
            "página 2: escaneo de gran formato (33.1×46.8 pulgadas) - sin OCR",
            "escaneo de gran formato (33.1×46.8 pulgadas) - sin OCR",
            "Adjunto",
        ),
    ],
)
def test_marker_warnings_and_attachment_name_in_the_set_language(
    tmp_path, environment, language, marker, warning, plan_warning, attachment
):
    """Large-format warnings and the name of an unnamed attachment come from the
    language file of the set language; the page marker stays fixed English (it goes to the AI)."""
    values, _ = environment()
    wording.use(language)
    path = _pdf(tmp_path, "Scan.pdf", _page(image=True), _page(image=True, size=A0))
    was_read = reader.read(path, values=values)
    assert was_read.text.startswith(f"{marker}\n")
    assert was_read.warning == warning
    plan = reader.read(_pdf(tmp_path, "Plan.pdf", _page(image=True, size=A0)), values=values)
    assert plan.warning == plan_warning
    message = email.message.EmailMessage(policy=email.policy.default)
    message["Subject"] = "Ohne Namen"
    message.set_content("Text\n")
    message.add_attachment(ATTACHMENT, maintype="application", subtype="pdf")
    mail = reader.read(_file(tmp_path, "Post.eml", message.as_bytes()), values=values)
    assert [a.name for a in mail.attachments] == [attachment]


def test_eml_html_only_without_markup(tmp_path, environment):
    values, _ = environment()
    was_read = reader.read(_eml(tmp_path, html=True), values=values)
    assert was_read.text == "Guten Tag,\nanbei der Plan."
    assert "<" not in was_read.text and "var x" not in was_read.text


def test_eml_html_table_cells_stay_apart(tmp_path, environment):
    """Without whitespace between the cells, two numbers must not merge into one."""
    values, _ = environment()
    message = email.message.EmailMessage(policy=email.policy.default)
    message["Subject"] = "Preise"
    message.set_content(
        "<table><tr><th>Menge</th><th>Preis</th></tr><tr><td>12</td><td>5,40</td></tr></table>",
        subtype="html",
    )
    path = _file(tmp_path, "Preise.eml", message.as_bytes())
    was_read = reader.read(path, values=values)
    assert was_read.text == "Menge Preis\n12 5,40"


class _OleStorage:
    """Rebuild of `olefile.OleFileIO` over a directory path → content."""

    def __init__(self, streams: dict[str, bytes]) -> None:
        self.streams = streams
        self.closed = False

    def exists(self, name: str) -> bool:
        return name in self.streams

    def openstream(self, name: str):
        return io.BytesIO(self.streams[name])

    def listdir(self, streams=True, storages=False):
        find = set()
        for rel_path in self.streams:
            parts = rel_path.split("/")
            if storages:
                find.update(tuple(parts[: n + 1]) for n in range(len(parts) - 1))
            if streams:
                find.add(tuple(parts))
        return [list(parts) for parts in sorted(find)]

    def close(self) -> None:
        self.closed = True


def _mapi(pid: int, text: str) -> tuple[str, bytes]:
    return f"__substg1.0_{pid:04X}001F", text.encode("utf-16-le")


def _properties(**times: datetime) -> bytes:
    """Head (32 bytes) and one entry per time: identifier, flags, FILETIME."""
    numbers = {"sent": 0x0039, "delivered": 0x0E06}
    data = bytes(32)
    for name, value in times.items():
        filetime = int((value - datetime(1601, 1, 1, tzinfo=UTC)).total_seconds() * 10_000_000)
        data += struct.pack("<IIQ", (numbers[name] << 16) | 0x0040, 6, filetime)
    return data


def _msg_storage(**further: bytes) -> dict[str, bytes]:
    attachment = "__attach_version1.0_#00000000"
    return dict(
        [
            _mapi(0x0037, "Angebot Abschnitt"),
            _mapi(0x0C1A, "Erika Muster"),
            _mapi(0x5D01, "erika@example.org"),
            _mapi(0x1000, "Guten Tag,\nanbei der Plan.\n"),
            (
                "__properties_version1.0",
                _properties(sent=datetime(2024, 5, 13, 8, 15, tzinfo=UTC)),
            ),
            (f"{attachment}/__substg1.0_3707001F", "Plan.pdf".encode("utf-16-le")),
            (f"{attachment}/__substg1.0_37010102", ATTACHMENT),
            (f"{attachment}/__properties_version1.0", bytes(8)),
        ],
        **further,
    )


def _olefile(monkeypatch, streams: dict[str, bytes]) -> list[_OleStorage]:
    opened: list[_OleStorage] = []

    def open_(stream):
        assert stream.read(1) is not None
        storage = _OleStorage(streams)
        opened.append(storage)
        return storage

    monkeypatch.setitem(sys.modules, "olefile", types.SimpleNamespace(OleFileIO=open_))
    return opened


def test_msg(tmp_path, environment, monkeypatch):
    values, _ = environment()
    opened = _olefile(monkeypatch, _msg_storage())
    was_read = reader.read(_file(tmp_path, "Angebot.msg", b"OLE"), values=values)
    assert was_read.kind == "msg"
    assert was_read.subject == "Angebot Abschnitt"
    assert was_read.sender == "Erika Muster <erika@example.org>"
    assert was_read.date_mail == DATE_MAIL
    assert was_read.text == "Guten Tag,\nanbei der Plan.\n"
    assert was_read.attachments == (
        domain.Attachment(name="Plan.pdf", checksum=checksum.from_bytes(ATTACHMENT)),
    )
    assert opened[0].closed


def test_eml_gives_the_same_fields_as_msg(tmp_path, environment, monkeypatch):
    values, _ = environment()
    eml = reader.read(_eml(tmp_path), values=values)
    _olefile(monkeypatch, _msg_storage())
    msg = reader.read(_file(tmp_path, "Angebot.msg", b"OLE"), values=values)
    for field in ("subject", "sender", "date_mail", "text", "attachments", "truncated", "warning"):
        assert getattr(eml, field) == getattr(msg, field), field
    assert reader.has_reader("eml") and reader.has_reader("msg")


def test_msg_html_only_and_delivery_time(tmp_path, environment, monkeypatch):
    values, _ = environment()
    streams = _msg_storage()
    del streams[_mapi(0x1000, "")[0]]
    streams["__substg1.0_10130102"] = b"<html><body><p>Guten Tag</p></body></html>"
    streams["__properties_version1.0"] = _properties(
        delivered=datetime(2024, 5, 13, 8, 15, tzinfo=UTC)
    )
    _olefile(monkeypatch, streams)
    was_read = reader.read(_file(tmp_path, "Html.msg", b"OLE"), values=values)
    assert was_read.text == "Guten Tag"
    assert was_read.date_mail == DATE_MAIL


def test_broken_msg_is_an_oserror(tmp_path, environment):
    """olefile reports "not an OLE2 structured storage file" as `OSError`; whether that is due to
    the file or to the machine, the caller decides."""
    values, _ = environment()
    with pytest.raises(OSError):
        reader.read(_file(tmp_path, "kaputt.msg", b"kein OLE" * 100), values=values)


# --- Attachments of a mail as content --------------------------------------------------------

LOGO = b"\x89PNG Logo"


def _mail(
    subject: str,
    attachments: list[tuple[str, bytes]] = (),
    *,
    html: str | None = None,
    images: list[tuple[str, bytes, str]] = (),
    mails: list[tuple[str | None, email.message.EmailMessage]] = (),
    date: str | None = "Mon, 13 May 2024 10:15:00 +0200",
) -> email.message.EmailMessage:
    """A mail with file attachments, images with Content-ID (name, data, ID) and attached mails
    (file name or `None`, mail)."""
    message = email.message.EmailMessage(policy=email.policy.default)
    message["Subject"] = subject
    message["From"] = "Erika Muster <erika@example.org>"
    if date:
        message["Date"] = date
    message.set_content("Guten Tag,\nanbei die Unterlagen.\n")
    if html is not None:
        message.add_alternative(html, subtype="html")
    for name, data, identifier in images:
        message.add_attachment(data, maintype="image", subtype="png", filename=name, cid=identifier)
    for name, data in attachments:
        message.add_attachment(data, maintype="application", subtype="pdf", filename=name)
    for name, inside in mails:
        message.add_attachment(inside, filename=name) if name else message.add_attachment(inside)
    return message


def _mail_file(tmp_path: Path, name: str, message: email.message.EmailMessage) -> Path:
    return _file(tmp_path, name, message.as_bytes())


def _rel_paths(was_read: reader.WasRead) -> list[str]:
    return [m.path for m in was_read.content]


def test_eml_content_is_the_attachments(tmp_path, environment):
    values, _ = environment()
    message = _mail("Unterlagen", [("Eins.pdf", b"%PDF eins"), ("Zwei.pdf", b"%PDF zwei")])
    was_read = reader.read(_mail_file(tmp_path, "Post.eml", message), values=values)
    assert was_read.content == (
        text_cache.ArchiveContent(
            path="Eins.pdf",
            size=9,
            date=DATE_MAIL,
            checksum=checksum.from_bytes(b"%PDF eins"),
        ),
        text_cache.ArchiveContent(
            path="Zwei.pdf",
            size=9,
            date=DATE_MAIL,
            checksum=checksum.from_bytes(b"%PDF zwei"),
        ),
    )
    assert [a.name for a in was_read.attachments] == ["Eins.pdf", "Zwei.pdf"]


def test_eml_without_mail_date_takes_the_file_date(tmp_path, environment):
    values, _ = environment()
    path = _mail_file(tmp_path, "Post.eml", _mail("Unterlagen", [("Eins.pdf", b"1")], date=None))
    stamp = datetime(2029, 2, 3, 4, 5, 6).timestamp()
    os.utime(path, (stamp, stamp))
    (member,) = reader.read(path, values=values).content
    assert member.date == datetime(2029, 2, 3, 4, 5, 6)


def test_eml_embedded_image_is_no_content(tmp_path, environment):
    """An image with Content-ID that the HTML text uses as `cid:` is no attachment; one with a
    Content-ID that the text does not use is. The list `attachments` stays as it was."""
    values, _ = environment()
    message = _mail(
        "Gruß",
        [("Brief.pdf", b"%PDF brief")],
        html='<p>Gruß</p><img src="cid:logo123@example.org">',
        images=[
            ("logo.png", LOGO, "<logo123@example.org>"),
            ("foto.png", b"\x89PNG Foto", "<foto@example.org>"),
        ],
    )
    was_read = reader.read(_mail_file(tmp_path, "Gruss.eml", message), values=values)
    assert _rel_paths(was_read) == ["foto.png", "Brief.pdf"]
    assert [a.name for a in was_read.attachments] == ["logo.png", "foto.png", "Brief.pdf"]


def test_eml_embedded_mail_is_resolved(tmp_path, environment):
    values, _ = environment()
    inside = _mail("Weitergeleitet", [("Liste.pdf", b"%PDF liste")])
    depth = _mail("Ganz innen", [("Tief.pdf", b"%PDF tief")])
    middle = _mail("Mitte", [("Mitte.pdf", b"%PDF mitte")], mails=[(None, depth)])
    message = _mail(
        "Oben", [("Oben.pdf", b"%PDF oben")], mails=[("Alt.eml", inside), (None, middle)]
    )
    was_read = reader.read(_mail_file(tmp_path, "Oben.eml", message), values=values)
    assert _rel_paths(was_read) == [
        "Oben.pdf",
        "Alt.eml/Liste.pdf",
        "Mitte/Mitte.pdf",
        "Mitte/Ganz innen/Tief.pdf",
    ]
    flat = reader.read(
        _mail_file(tmp_path, "Oben.eml", message),
        values=_values(tmp_path, features={"archives": {"depth": 2}}),
    )
    assert _rel_paths(flat) == ["Oben.pdf", "Alt.eml/Liste.pdf", "Mitte/Mitte.pdf"]
    assert "too deeply" in flat.warning


def test_eml_equal_names_are_made_unique(tmp_path, environment):
    values, _ = environment()
    message = _mail(
        "Doppelt",
        [("Name.pdf", b"1"), ("Name.pdf", b"2"), ("Name (2).pdf", b"3"), ("Name.pdf", b"4")],
    )
    was_read = reader.read(_mail_file(tmp_path, "D.eml", message), values=values)
    assert _rel_paths(was_read) == ["Name.pdf", "Name (2).pdf", "Name (2) (2).pdf", "Name (3).pdf"]


def test_attachments_are_fetched_as_listed(tmp_path, environment):
    values, _ = environment()
    inside = _mail("Innen", [("Liste.pdf", b"%PDF liste")])
    message = _mail("Oben", [("Name.pdf", b"1"), ("Name.pdf", b"2")], mails=[("Alt.eml", inside)])
    path = _mail_file(tmp_path, "Oben.eml", message)
    target = tmp_path / "target"
    target.mkdir()
    fetched = reader.attachment_fetch(
        path, ["Name (2).pdf", "Alt.eml/Liste.pdf", "fehlt.pdf"], target, values=values
    )
    assert set(fetched) == {"Name (2).pdf", "Alt.eml/Liste.pdf"}
    assert fetched["Name (2).pdf"].read_bytes() == b"2"
    assert fetched["Name (2).pdf"].suffix == ".pdf"
    assert fetched["Alt.eml/Liste.pdf"].read_bytes() == b"%PDF liste"
    assert fetched["Alt.eml/Liste.pdf"].name == "Liste.pdf"
    assert all(target in p.parents for p in fetched.values())


def test_attachment_names_become_valid_file_names(tmp_path, environment):
    values, _ = environment()
    path = _mail_file(tmp_path, "O.eml", _mail("Oben", [("a:b?.pdf", b"1"), ("...", b"2")]))
    target = tmp_path / "target"
    target.mkdir()
    fetched = reader.attachment_fetch(path, ["a:b?.pdf", "..."], target, values=values)
    assert fetched["a:b?.pdf"].name == "a_b_.pdf"
    assert fetched["..."].name == wording.text(reader.ATTACHMENT_WITHOUT_NAMES)


# --- All text parts and all attachments of an `.eml` ------------------------------------------


def _leaf(kind: str, data: bytes, *headers: str) -> bytes:
    """A MIME part as it stands in the file."""
    return "\r\n".join([f"Content-Type: {kind}", *headers, "", ""]).encode() + data


def _plain(text: str, *headers: str) -> bytes:
    return _leaf("text/plain; charset=utf-8", text.encode(), *headers)


def _html(text: str, *headers: str) -> bytes:
    return _leaf("text/html; charset=utf-8", text.encode(), *headers)


def _file_part(name: str, data: bytes, *headers: str) -> bytes:
    disposition = f'Content-Disposition: attachment; filename="{name}"'
    return _leaf("application/pdf", data, disposition, *headers)


def _multi(kind: str, *parts: bytes) -> bytes:
    boundary = f"b{checksum.from_bytes(b''.join(parts))[:16]}"
    body = b"".join(f"--{boundary}\r\n".encode() + part + b"\r\n" for part in parts)
    end = f"--{boundary}--\r\n".encode()
    return _leaf(f'multipart/{kind}; boundary="{boundary}"', body + end)


def _read_raw(tmp_path: Path, environment, part: bytes) -> reader.WasRead:
    values, _ = environment()
    head = b"From: erika@example.org\r\nDate: Mon, 13 May 2024 10:15:00 +0200\r\n"
    path = _file(tmp_path, "Post.eml", head + part)
    return reader.read(path, values=values)


def _names(was_read: reader.WasRead) -> list[str]:
    return [a.name for a in was_read.attachments]


PHOTO = _leaf("image/jpeg", b"JPG", 'Content-Disposition: inline; filename="Foto.jpg"')
UNKNOWN = _leaf("text/plain; charset=x-unknown", b"Unlesbar")


@pytest.mark.parametrize(
    ("parts", "text", "names"),
    [
        ((_plain("Oben"), PHOTO, _plain("Unten")), "Oben\n\nUnten", ["Foto.jpg"]),
        ((_html("<p>Oben</p>"), PHOTO, _html("<p>Unten</p>")), "Oben\n\nUnten", ["Foto.jpg"]),
        ((_html("<p>Die Mail</p>"), _plain("Verteiler")), "Die Mail\n\nVerteiler", []),
        (
            (_multi("alternative", _plain("Text"), _html("<p>Text</p>")), _plain("Verteiler")),
            "Text\n\nVerteiler",
            [],
        ),
        (
            (
                _multi("alternative", _plain("Eins"), _html("<p>Eins</p>")),
                PHOTO,
                _multi("alternative", _plain("Zwei"), _html("<p>Zwei</p>")),
            ),
            "Eins\n\nZwei",
            ["Foto.jpg"],
        ),
        ((_plain("Oben"), PHOTO, _plain("\r\n")), "Oben", ["Foto.jpg"]),
    ],
)
def test_eml_text_has_all_text_parts(tmp_path, environment, parts, text, names):
    """Every visible text part, of an alternative only one version; what stands in the text is no
    unnamed attachment any more."""
    was_read = _read_raw(tmp_path, environment, _multi("mixed", *parts))
    assert was_read.text == text
    assert _names(was_read) == names
    assert _rel_paths(was_read) == names


def test_eml_empty_plain_version_gives_way_to_the_html(tmp_path, environment):
    mail = _multi("alternative", _plain(" \r\n"), _html("<p>Die Mail</p>"))
    assert _read_raw(tmp_path, environment, mail).text == "Die Mail"


def test_eml_named_inline_text_stands_in_the_text_and_stays_attachment(tmp_path, environment):
    note = _plain("Inhalt", 'Content-Disposition: inline; filename="Notiz.txt"')
    marked = _plain("Verborgen", 'Content-Disposition: attachment; filename="Liste.txt"')
    was_read = _read_raw(tmp_path, environment, _multi("mixed", _html("<p>Mail</p>"), note, marked))
    assert was_read.text == "Mail\n\n[Notiz.txt]\nInhalt"
    assert sorted(_names(was_read)) == sorted(_rel_paths(was_read)) == ["Liste.txt", "Notiz.txt"]


def test_eml_text_of_an_attached_mail_stays_out(tmp_path, environment):
    inside = _leaf("message/rfc822", b"Subject: Innen\r\n" + _plain("Fremd"))
    was_read = _read_raw(tmp_path, environment, _multi("mixed", _plain("Oben"), inside))
    assert was_read.text == "Oben"
    assert len(was_read.attachments) == 1


def test_eml_unknown_character_set_in_a_further_part(tmp_path, environment):
    """The part stays an attachment; if the mail text itself is unreadable, that stays an error."""
    was_read = _read_raw(tmp_path, environment, _multi("mixed", _html("<p>Mail</p>"), UNKNOWN))
    assert was_read.text == "Mail"
    assert was_read.attachments == (
        domain.Attachment(name="Anhang", checksum=checksum.from_bytes(b"Unlesbar")),
    )
    assert _rel_paths(was_read) == ["Anhang"]
    with pytest.raises(LookupError):
        _read_raw(tmp_path, environment, _multi("mixed", UNKNOWN, _plain("Verteiler")))


def test_eml_files_in_the_versions_of_an_alternative(tmp_path, environment):
    """Built like Apple Mail: the files stand in the HTML version. Each counts once, the embedded
    image not at all, and what was listed before keeps its path."""
    plan = _file_part("Plan.pdf", b"%PDF plan")
    logo = _leaf("image/png", LOGO, "Content-ID: <logo@x>", "Content-Disposition: inline")
    body = _multi("related", _html('<p>Mail</p><img src="cid:logo@x">'), logo)
    alternative = _multi(
        "alternative",
        _multi("mixed", _plain("Mail"), plan),
        _multi("mixed", body, plan, _html("<p>Gruss</p>")),
    )
    was_read = _read_raw(tmp_path, environment, alternative)
    assert was_read.text == "Mail"
    assert was_read.attachments == (
        domain.Attachment(name="Plan.pdf", checksum=checksum.from_bytes(b"%PDF plan")),
    )
    assert _rel_paths(was_read) == ["Plan.pdf"]

    outside = _multi("mixed", alternative, _file_part("Plan.pdf", b"%PDF other"))
    was_read = _read_raw(tmp_path, environment, outside)
    assert [(m.path, m.checksum) for m in was_read.content] == [
        ("Plan.pdf", checksum.from_bytes(b"%PDF other")),
        ("Plan (2).pdf", checksum.from_bytes(b"%PDF plan")),
    ]
    values, _ = environment()
    target = tmp_path / "target"
    target.mkdir()
    path = tmp_path / "case" / "Post.eml"
    fetched = reader.attachment_fetch(path, ["Plan (2).pdf"], target, values=values)
    assert fetched["Plan (2).pdf"].read_bytes() == b"%PDF plan"


CALENDAR = _leaf("text/calendar; charset=utf-8; method=REQUEST; name=meeting.ics", b"BEGIN")


def _with_html(html_text: str, *others: bytes) -> bytes:
    related = _multi("related", _html(f"<p>Mail</p>{html_text}"), *others)
    return _multi("alternative", _plain("Mail"), related)


@pytest.mark.parametrize(
    ("mail", "names"),
    [
        (_multi("alternative", _plain("Mail"), _html("<p>Mail</p>"), CALENDAR), []),
        (
            _multi(
                "mixed",
                _multi("alternative", _plain("Mail"), _html("<p>Mail</p>"), CALENDAR),
                _leaf("application/ics", b"BEGIN", "Content-Disposition: attachment"),
            ),
            ["Anhang"],
        ),
        (
            _with_html(
                '<img src="cid:l%40x">',
                _leaf("image/png; name=i.png", LOGO, "Content-ID: <l@x>"),
            ),
            [],
        ),
        (_with_html("", _leaf("image/png; name=i.png", LOGO, "Content-ID: <l@x>")), []),
        (
            _with_html('<img src="i.png">', _leaf("image/png", LOGO, "Content-Location: i.png")),
            [],
        ),
        (_with_html("", _leaf("text/css; name=a.css", b"p {}")), []),
        (
            _multi(
                "alternative",
                _plain("Mail"),
                _html("<p>Mail</p>"),
                _leaf("application/rtf", b"{rtf}"),
            ),
            [],
        ),
        (
            _with_html(
                '<img src="cid:l@x">',
                _leaf(
                    "image/png",
                    LOGO,
                    "Content-ID: <l@x>",
                    'Content-Disposition: attachment; filename="i.png"',
                ),
            ),
            [],
        ),
        (
            _multi(
                "mixed",
                _multi("alternative", _plain("Mail", 'Content-Disposition: inline; filename="t"')),
                _file_part("Plan.pdf", b"%PDF plan"),
            ),
            ["Plan.pdf"],
        ),
    ],
    ids=[
        "calendar",
        "calendar-and-ics",
        "logo-encoded",
        "logo-unused",
        "logo-location",
        "css",
        "rtf",
        "logo-marked",
        "named-version",
    ],
)
def test_eml_ordinary_mail_gets_no_further_attachments(tmp_path, environment, mail, names):
    """What belongs to a version of the mail text is no attachment."""
    was_read = _read_raw(tmp_path, environment, mail)
    assert was_read.text == "Mail"
    assert _names(was_read) == names
    assert _rel_paths(was_read) == names


@pytest.mark.parametrize("kind", ["text/plain", "text/csv"])
def test_eml_named_text_file_in_the_version_not_chosen(tmp_path, environment, kind):
    notes = _leaf(kind, b"Notiz", 'Content-Disposition: inline; filename="notes.txt"')
    body = _html("<p>Mail</p>", 'Content-Disposition: inline; filename="mail.html"')
    mail = _multi("alternative", _plain("Mail"), _multi("mixed", body, notes))
    was_read = _read_raw(tmp_path, environment, mail)
    assert was_read.text == "Mail"
    assert _names(was_read) == _rel_paths(was_read) == ["notes.txt"]
    was_read = _read_raw(tmp_path, environment, _multi("mixed", mail, _plain("Verteiler")))
    assert was_read.text == "Mail\n\nVerteiler"
    assert _names(was_read) == _rel_paths(was_read) == ["notes.txt"]


def test_eml_two_attached_mails_without_a_name_both_count(tmp_path, environment):
    """One in a version, one outside: without name and data they are still two mails."""
    one, two = (
        _leaf(
            "message/rfc822",
            f"Subject: {subject}\r\n".encode()
            + _multi("mixed", _plain("Text"), _file_part(f"{subject}.pdf", b"%PDF")),
        )
        for subject in ("Eins", "Zwei")
    )
    versions = _multi("alternative", _plain("Mail"), _multi("mixed", _html("<p>Mail</p>"), one))
    was_read = _read_raw(tmp_path, environment, _multi("mixed", versions, two))
    assert len(was_read.attachments) == 2
    assert _rel_paths(was_read) == ["Zwei/Zwei.pdf", "Eins/Eins.pdf"]


def test_eml_further_text_of_an_attached_mail_stays_listed(tmp_path, environment):
    """The text of an attached mail is not read, so its further text part must not vanish."""
    inside = _multi("mixed", _plain("Oben"), PHOTO, _plain("Unten"))
    forwarded = _leaf("message/rfc822", b"Subject: Innen\r\n" + inside)
    was_read = _read_raw(tmp_path, environment, _multi("mixed", _plain("Mail"), forwarded))
    assert was_read.text == "Mail"
    assert _rel_paths(was_read) == ["Innen/Foto.jpg", "Innen/Anhang"]


def test_eml_attached_mail_with_raw_header_characters(tmp_path, environment):
    """In a version of the text it was passed over before, now it must not fail the mail."""
    raw = "Subject: Innen\r\nContent-Type: text/plain; na\ufffdme=x\r\n\r\nText".encode()
    body = _multi("mixed", _html("<p>Mail</p>"), _leaf("message/rfc822", raw))
    was_read = _read_raw(tmp_path, environment, _multi("alternative", _plain("Mail"), body))
    assert was_read.text == "Mail"
    assert len(was_read.attachments) == 1


def test_eml_damaged_related_does_not_fail_the_mail(tmp_path, environment):
    damaged = _leaf('multipart/related; boundary="missing"', b"Rest")
    signed = _multi("signed", _plain("Mail"), damaged)
    assert _read_raw(tmp_path, environment, signed).text == "Mail"


def test_eml_signed_mail_keeps_its_attachments(tmp_path, environment):
    """With one text part nothing changes: the signed container stays one attachment."""
    signed = _multi("mixed", _plain("Mail"), _file_part("Plan.pdf", b"%PDF plan"))
    signature = _leaf("application/pkcs7-signature; name=smime.p7s", b"SIG")
    was_read = _read_raw(tmp_path, environment, _multi("signed", signed, signature))
    assert was_read.text == "Mail"
    assert _names(was_read) == ["Anhang", "smime.p7s"]
    assert _rel_paths(was_read) == ["Plan.pdf"]


def _msg_attachment(number: int, folder: str = "", **streams: bytes) -> dict[str, bytes]:
    front = f"{folder}/" if folder else ""
    attachment = f"{front}__attach_version1.0_#{number:08X}"
    return {f"{attachment}/{name}": data for name, data in streams.items()} | {
        f"{attachment}/__properties_version1.0": bytes(8)
    }


def _text(text: str) -> bytes:
    return text.encode("utf-16-le")


def test_msg_content_without_logo_with_embedded_mail(tmp_path, environment, monkeypatch):
    """The same rules as for `.eml`: a logo with Content-ID in the HTML is dropped, the embedded
    mail is resolved, equal names are made unique."""
    values, _ = environment()
    inside = "__attach_version1.0_#00000003/__substg1.0_3701000D"
    streams = (
        _msg_storage()
        | {"__substg1.0_1013001F": _text('<p>Hallo</p><img src="cid:bild1">')}
        | _msg_attachment(
            1,
            __substg1_0_3707001F=_text("logo.png"),
            __substg1_0_37010102=LOGO,
            __substg1_0_3712001F=_text("bild1"),
        )
        | _msg_attachment(2, __substg1_0_3707001F=_text("Plan.pdf"), __substg1_0_37010102=b"two")
        | _msg_attachment(3, __substg1_0_3001001F=_text("Weitergeleitet"))
        | {f"{inside}/__substg1.0_0037001F": _text("Betreff innen")}
        | _msg_attachment(
            0, inside, __substg1_0_3707001F=_text("Innen.pdf"), __substg1_0_37010102=b"i"
        )
    )
    streams = {
        rel_path.replace("__substg1_0_", "__substg1.0_"): data for rel_path, data in streams.items()
    }
    _olefile(monkeypatch, streams)
    path = _file(tmp_path, "Post.msg", b"OLE")
    was_read = reader.read(path, values=values)
    assert _rel_paths(was_read) == ["Plan.pdf", "Plan (2).pdf", "Weitergeleitet/Innen.pdf"]
    assert {m.date for m in was_read.content} == {DATE_MAIL}
    assert was_read.content[1].checksum == checksum.from_bytes(b"two")
    assert [a.name for a in was_read.attachments] == ["Plan.pdf", "logo.png", "Plan.pdf"]
    target = tmp_path / "target"
    target.mkdir()
    fetched = reader.attachment_fetch(
        path, ["Plan (2).pdf", "Weitergeleitet/Innen.pdf"], target, values=values
    )
    assert fetched["Plan (2).pdf"].read_bytes() == b"two"
    assert fetched["Weitergeleitet/Innen.pdf"].read_bytes() == b"i"


def _hidden(number: int) -> dict[str, bytes]:
    """Property stream of an attachment (head 8 bytes) with "hidden" (0x7FFE, Boolean) = 1."""
    entry = struct.pack("<IIQ", (0x7FFE << 16) | 0x000B, 6, 1)
    return {f"__attach_version1.0_#{number:08X}/__properties_version1.0": bytes(8) + entry}


def test_msg_without_html_hidden_image_is_no_attachment(tmp_path, environment, monkeypatch):
    """Outlook often writes only RTF, no HTML text; a signature image is then recognized by Outlook
    marking it as hidden and it having a Content-ID. A hidden attachment without Content-ID stays
    an attachment."""
    values, _ = environment()
    streams = (
        _msg_storage()
        | _msg_attachment(
            1,
            __substg1_0_3707001F=_text("image001.png"),
            __substg1_0_37010102=LOGO,
            __substg1_0_3712001F=_text("image001.png@01DC013A.FF9C8150"),
        )
        | _hidden(1)
        | _msg_attachment(
            2, __substg1_0_3707001F=_text("Berechnung.pdf"), __substg1_0_37010102=b"s"
        )
        | _msg_attachment(3, __substg1_0_3707001F=_text("Liste.pdf"), __substg1_0_37010102=b"l")
        | _hidden(3)
    )
    streams = {
        rel_path.replace("__substg1_0_", "__substg1.0_"): data for rel_path, data in streams.items()
    }
    _olefile(monkeypatch, streams)
    was_read = reader.read(_file(tmp_path, "Post.msg", b"OLE"), values=values)
    assert _rel_paths(was_read) == ["Plan.pdf", "Berechnung.pdf", "Liste.pdf"]


# --- Old Word (doc) via LibreOffice ----------------------------------------------------------


def _doc(tmp_path: Path, name: str = "Brief.doc") -> Path:
    return _file(tmp_path, name, b"\xd0\xcf\x11\xe0" + bytes(508))


def _profile(values, number: int = 0) -> Path:
    name = "_soffice_profile" if number == 0 else f"_soffice_profile_{number}"
    return _reader_folder(values) / name


def _profile_argument(call: dict) -> str | None:
    return next((t for t in call["command"] if t.startswith("-env:UserInstallation=")), None)


def _screenplay(programs: Programs, *answers):
    """Answers in order: 'text' (file, return 0), 'leer' (return 0 without a file), a number (return
    value without a file) or an exception."""
    open_ = list(answers)

    def soffice(command, folder):
        answer = open_.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        if answer == "text":
            return Programs.soffice(command, folder)
        return processes.Result(0 if answer == "empty" else answer, b"", b"")

    programs.behavior["soffice"] = soffice
    return open_


def test_doc_via_libreoffice(tmp_path, environment):
    values, programs = environment()
    was_read = reader.read(_doc(tmp_path), values=values)
    assert was_read.kind == "doc" and was_read.text_source == "libreoffice"
    assert was_read.text == "Text aus LibreOffice\n"  # without BOM


def test_soffice_call_own_profile_utf8_and_time_limit(tmp_path, environment):
    values, programs = environment()
    path = _doc(tmp_path)
    reader.read(Path(files.long(path)), values=values)
    (call,) = programs.from_("soffice")
    command = call["command"]
    assert _profile_argument(call) == f"-env:UserInstallation={_profile(values).as_uri()}"
    assert "--headless" in command
    assert command[command.index("--convert-to") + 1] == "txt:Text (encoded):UTF8"
    assert command[command.index("--outdir") + 1] == str(call["folder"])
    assert command[-1] == str(path)
    assert call["deadline_s"] == 180


def test_doc_profile_lives_fixed_in_the_work_dir_and_output_is_cleared(tmp_path, environment):
    values, programs = environment()
    reader.read(_doc(tmp_path, "Eins.doc"), values=values)
    reader.read(_doc(tmp_path, "Zwei.doc"), values=values)
    profile = {_profile_argument(a) for a in programs.from_("soffice")}
    assert profile == {f"-env:UserInstallation={_profile(values).as_uri()}"}
    assert _content(_reader_folder(values)) == ["_soffice_profile"]


def test_doc_gets_a_short_copy_for_an_unsuitable_path(tmp_path, environment, monkeypatch):
    """If LibreOffice cannot open the path (too long, foreign characters), it converts a copy in its
    own folder; that disappears with the output."""
    values, programs = environment()
    path = _doc(tmp_path, "Brief Ä.doc")
    monkeypatch.setattr(
        files, "program_suitable", lambda rel_path: Path(rel_path).name != path.name
    )
    was_read = reader.read(path, values=values)
    (call,) = programs.from_("soffice")
    assert Path(call["command"][-1]).parent == Path(call["folder"])
    assert was_read.text == "Text aus LibreOffice\n"
    assert _content(_reader_folder(values)) == ["_soffice_profile"]


def test_doc_profile_without_update_check(tmp_path, environment):
    values, _ = environment()
    reader.read(_doc(tmp_path), values=values)
    template = (_profile(values) / "user" / "registrymodifications.xcu").read_text(encoding="utf-8")
    assert "UpdateCheck" in template
    assert '<prop oor:name="AutoCheckEnabled" oor:op="fuse"><value>false</value></prop>' in template


def test_doc_template_does_not_overwrite_a_used_profile(tmp_path, environment):
    values, _ = environment()
    maintained = _profile(values) / "user" / "registrymodifications.xcu"
    maintained.parent.mkdir(parents=True)
    maintained.write_text("von LibreOffice gepflegt", encoding="utf-8")
    reader.read(_doc(tmp_path), values=values)
    assert maintained.read_text(encoding="utf-8") == "von LibreOffice gepflegt"


def test_doc_without_libreoffice_leaves_a_named_gap(tmp_path, environment):
    values, programs = environment(machine={"soffice": ""})
    path = _doc(tmp_path)
    assert reader.doc_convert(path, values) is None
    with pytest.raises(domain.Environment) as error:
        reader.read(path, values=values)
    assert str(error.value).startswith("no text extractor for .doc - LibreOffice not available")
    values, _ = environment(machine={"soffice": str(tmp_path / "missing" / "soffice.exe")})
    assert reader.doc_convert(path, values) is None
    assert programs.from_("soffice") == []


def test_soffice_as_program_name_is_found_via_the_search_path(tmp_path, monkeypatch):
    replace = ReplaceProgram(tmp_path / "replace", name="soffice")
    replace.preset(Answer(files={"Brief.txt": "\ufeffAus dem Suchpfad\n"}))
    replace.on_path(monkeypatch)
    values = _values(tmp_path, machine={"soffice": "soffice"})
    was_read = reader.read(_doc(tmp_path), values=values)
    assert was_read.text == "Aus dem Suchpfad\n"
    assert len(replace.calls()) == 1


def test_doc_starts_via_soffice_com_if_present(tmp_path, environment):
    values, programs = environment()
    com = programs.path("soffice", ".com")
    reader.read(_doc(tmp_path), values=values)
    assert programs.from_("soffice")[0]["command"][0] == str(com)


def test_doc_second_attempt_after_failed_start(tmp_path, environment):
    values, programs = environment()
    _screenplay(programs, FAILED_START, "text")
    assert reader.read(_doc(tmp_path), values=values).text == "Text aus LibreOffice\n"
    assert len(programs.from_("soffice")) == 2


def test_doc_two_failed_starts_are_an_error_and_discard_the_profile(tmp_path, environment):
    values, programs = environment()
    _screenplay(programs, FAILED_START, CRASH)
    with pytest.raises(reader.ToolError) as error:
        reader.read(_doc(tmp_path), values=values)
    assert "0xC0000409" in str(error.value) and error.value.return_value == CRASH
    assert _content(_reader_folder(values)) == []  # renamed and cleared away
    _screenplay(programs, "text")
    reader.read(_doc(tmp_path, "Neu.doc"), values=values)
    assert _profile_argument(programs.from_("soffice")[-1]).endswith("/_soffice_profile")


def test_doc_never_two_libreoffice_at_the_same_time(tmp_path, environment):
    values, programs = environment()
    counter = {"active": 0, "at_most": 0}
    lock = threading.Lock()

    def soffice(command, folder):
        with lock:
            counter["active"] += 1
            counter["at_most"] = max(counter["at_most"], counter["active"])
        time.sleep(0.05)
        with lock:
            counter["active"] -= 1
        return Programs.soffice(command, folder)

    programs.behavior["soffice"] = soffice
    paths = [_doc(tmp_path, f"Brief{n}.doc") for n in range(4)]
    texts: list[str] = []
    threads = [
        threading.Thread(target=lambda p=p: texts.append(reader.read(p, values=values).text))
        for p in paths
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert counter["at_most"] == 1 and len(texts) == 4


def test_doc_return_zero_without_file_second_attempt_on_the_same_profile(tmp_path, environment):
    values, programs = environment()
    _screenplay(programs, "empty", "text")
    assert reader.read(_doc(tmp_path), values=values).text == "Text aus LibreOffice\n"
    first, second = programs.from_("soffice")
    assert _profile_argument(first) == _profile_argument(second) is not None


def test_doc_falls_back_to_the_default_profile_and_stays_there(tmp_path, environment, caplog):
    values, programs = environment()
    _screenplay(programs, "empty", "empty", "text", "text")
    caplog.set_level(logging.WARNING, logger="vbkb")
    assert reader.read(_doc(tmp_path, "Eins.doc"), values=values).text
    assert reader.read(_doc(tmp_path, "Zwei.doc"), values=values).text
    profile = [_profile_argument(a) for a in programs.from_("soffice")]
    assert profile[:2] != [None, None] and profile[2:] == [None, None]
    assert len(programs.from_("soffice")) == 4  # no double failed attempt per file
    warnings = [r for r in caplog.records if "default profile" in r.getMessage()]
    assert len(warnings) == 1


def test_doc_proven_profile_no_fallback_for_a_broken_file(tmp_path, environment):
    values, programs = environment()
    _screenplay(programs, "text", "empty", "empty")
    reader.read(_doc(tmp_path, "Gut.doc"), values=values)
    with pytest.raises(domain.UnitError, match="no output file"):
        reader.read(_doc(tmp_path, "Kaputt.doc"), values=values)
    assert all(_profile_argument(a) is not None for a in programs.from_("soffice"))
    assert len(programs.from_("soffice")) == 3


def test_doc_libreoffice_present_but_nothing_is_an_error_not_a_gap(tmp_path, environment):
    values, programs = environment()
    _screenplay(programs, "empty", "empty", "empty", "empty")
    with pytest.raises(domain.UnitError, match="no output file") as error:
        reader.read(_doc(tmp_path), values=values)
    assert "not available" not in str(error.value)
    assert not isinstance(error.value, domain.Environment)


def test_doc_other_return_is_an_error_of_the_file(tmp_path, environment):
    values, programs = environment()
    _screenplay(programs, 1)
    with pytest.raises(reader.ToolError, match="return value 1"):
        reader.read(_doc(tmp_path), values=values)
    assert len(programs.from_("soffice")) == 1


def test_doc_after_timeout_fresh_profile(tmp_path, environment):
    values, programs = environment()
    use = []

    def soffice(command, folder):
        profile = Path(files.for_program(_profile(values)))
        use.append((profile / "user" / "use").exists())
        (profile / "user" / "use").write_text("x")
        if len(use) == 1:
            raise processes.Timeout(command, 180)
        return Programs.soffice(command, folder)

    programs.behavior["soffice"] = soffice
    with pytest.raises(domain.Timeout):
        reader.read(_doc(tmp_path, "Haengt.doc"), values=values)
    assert reader.read(_doc(tmp_path, "Danach.doc"), values=values).text
    assert use == [False, False]
    assert _content(_reader_folder(values)) == ["_soffice_profile"]


def test_doc_held_discarded_profile_is_skipped(tmp_path, environment, monkeypatch):
    values, programs = environment()
    _screenplay(programs, processes.Timeout(["soffice"], 180), "text", "text")
    real = os.rename

    def rename(source, target, *args, **kwargs):
        if os.fspath(source).endswith("_soffice_profile"):
            raise PermissionError(13, "Der Prozess kann nicht auf die Datei zugreifen", source)
        return real(source, target, *args, **kwargs)

    monkeypatch.setattr(os, "rename", rename)
    with pytest.raises(domain.Timeout):
        reader.read(_doc(tmp_path, "Haengt.doc"), values=values)
    reader.read(_doc(tmp_path, "Zwei.doc"), values=values)
    reader.read(_doc(tmp_path, "Drei.doc"), values=values)
    profile = [_profile_argument(a) for a in programs.from_("soffice")]
    new = f"-env:UserInstallation={_profile(values, 1).as_uri()}"
    assert profile[1:] == [new, new]


def _lock_create(values) -> Path:
    lock = _profile(values) / "user" / ".lock"
    lock.parent.mkdir(parents=True)
    lock.write_text("verwaist")
    return lock


def test_doc_after_crash_no_waiting_for_the_lock(tmp_path, environment, monkeypatch):
    values, programs = environment()
    fake_clock = FakeClock(datetime(2030, 1, 1))
    fake_clock.insert(monkeypatch, clock)
    _lock_create(values)
    _screenplay(programs, CRASH, "text")
    assert reader.read(_doc(tmp_path), values=values).text
    assert fake_clock.pauses == []


def test_doc_waits_for_the_profile_to_be_released(tmp_path, environment, monkeypatch):
    values, programs = environment()
    lock = _lock_create(values)
    pauses: list[float] = []

    def sleep(seconds):
        pauses.append(seconds)
        if len(pauses) == 3:
            lock.unlink()

    monkeypatch.setattr(clock, "sleep", sleep)
    locked_on_start: list[bool] = []
    open_ = _screenplay(programs, "empty", "text")
    inside = programs.behavior["soffice"]

    def soffice(command, folder):
        locked_on_start.append(lock.exists())
        return inside(command, folder)

    programs.behavior["soffice"] = soffice
    assert reader.read(_doc(tmp_path), values=values).text
    assert len(pauses) == 3 and locked_on_start == [True, False] and open_ == []


def test_doc_does_not_wait_forever_for_an_orphaned_lock(tmp_path, environment, monkeypatch):
    values, programs = environment()
    fake_clock = FakeClock(datetime(2030, 1, 1))
    fake_clock.insert(monkeypatch, clock)
    _lock_create(values)
    _screenplay(programs, "empty", "text")
    assert reader.read(_doc(tmp_path), values=values).text
    assert 0 < sum(fake_clock.pauses) <= 30


def test_soffice_timeout_moves_on_and_cleans_up(tmp_path, environment):
    values, programs = environment()
    _screenplay(programs, processes.Timeout(["soffice"], 180))
    with pytest.raises(domain.Timeout):
        reader.read(_doc(tmp_path), values=values)
    assert _content(_reader_folder(values)) == []


@ONLY_WINDOWS
def test_doc_text_survives_a_held_output(tmp_path, environment, caplog):
    """If a trailing `soffice.bin` still holds something in the output folder, the text already
    converted is not lost; the rest stays behind (warning)."""
    values, programs = environment()
    held = []

    def soffice(command, folder):
        result = Programs.soffice(command, folder)
        held.append(open(folder / "follow_up.tmp", "w"))
        return result

    programs.behavior["soffice"] = soffice
    caplog.set_level(logging.WARNING, logger="vbkb")
    try:
        was_read = reader.read(_doc(tmp_path), values=values)
    finally:
        for file in held:
            file.close()
    assert was_read.text == "Text aus LibreOffice\n"
    assert any("not cleaned up" in r.getMessage() for r in caplog.records)


def _real_libreoffice() -> str | None:
    for candidate in (
        shutil.which("soffice"),
        r"C:\Program Files\LibreOffice\program\soffice.exe",
    ):
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


@pytest.mark.skipif(_real_libreoffice() is None, reason="LibreOffice nicht auf dem Rechner")
def test_real_libreoffice_reads_a_doc(tmp_path):
    source = tmp_path / "source" / "Brief.txt"
    source.parent.mkdir()
    source.write_text("Sehr geehrte Damen und Herren, anbei das Angebot.", encoding="utf-8")
    profile = (tmp_path / "create_profile").as_uri()
    doc = tmp_path / "case" / "Brief.doc"
    for _ in range(3):  # a fresh profile often does not convert yet on the first start
        subprocess.run(
            [
                _real_libreoffice(),
                f"-env:UserInstallation={profile}",
                "--headless",
                "--convert-to",
                "doc",
                "--outdir",
                str(doc.parent),
                str(source),
            ],
            check=True,
            timeout=300,
            capture_output=True,
        )
        if doc.is_file():
            break
    values = _values(tmp_path, machine={"soffice": _real_libreoffice()})
    was_read = reader.read(doc, values=values)
    assert "anbei das Angebot" in was_read.text
    assert _content(_reader_folder(values)) == ["_soffice_profile"]


# --- Libraries -------------------------------------------------------------------------------


def test_missing_library_is_environment(tmp_path, environment, monkeypatch):
    values, _ = environment()
    path = _docx(tmp_path)
    monkeypatch.setitem(sys.modules, "docx", None)
    with pytest.raises(domain.Environment, match="on this computer"):
        reader.read(path, values=values)


class _Blocked:
    """Finder that makes a library fail like a blocked DLL."""

    def __init__(self, name: str) -> None:
        self.name = name

    def find_spec(self, name, path=None, target=None):
        if name == self.name or name.startswith(self.name + "."):
            raise ImportError(
                f"DLL load failed while importing {name}: Eine Anwendungssteuerungsrichtlinie "
                "hat diese Datei blockiert."
            )
        return None


def test_blocked_library_is_environment(tmp_path, environment, monkeypatch):
    values, _ = environment()
    path = _xlsx(tmp_path)
    for name in [m for m in sys.modules if m == "openpyxl" or m.startswith("openpyxl.")]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setattr(sys, "meta_path", [_Blocked("openpyxl"), *sys.meta_path])
    with pytest.raises(domain.Environment) as error:
        reader.read(path, values=values)
    assert "on this computer" in str(error.value) and "Anwendungssteuerungsrichtlinie" in str(
        error.value
    )


def test_after_a_failed_import_the_next_one_works(tmp_path, monkeypatch):
    addon = tmp_path / "addons" / "half_addon"
    addon.mkdir(parents=True)
    (addon / "__init__.py").write_text(
        "from half_addon import part\nfrom half_addon import core\n", encoding="utf-8"
    )
    (addon / "part.py").write_text("VALUE = 1\n", encoding="utf-8")
    mark = tmp_path / "blocked"
    mark.touch()
    (addon / "core.py").write_text(
        f"import os\nif os.path.exists({str(mark)!r}):\n    raise ImportError('DLL blockiert')\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path / "addons"))
    with pytest.raises(domain.Environment):
        reader._library("half_addon")
    assert not [m for m in sys.modules if m.startswith("half_addon")]
    mark.unlink()
    module = reader._library("half_addon")
    assert module.part.VALUE == 1
    for name in [m for m in sys.modules if m.startswith("half_addon")]:
        monkeypatch.delitem(sys.modules, name)


def test_reading_touches_libraries_only_when_needed():
    """The reader loads no reading library on import, only when reading."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; import vbkb.tasks.reader; "
            "print(sorted(m for m in ('pypdfium2', 'docx', 'openpyxl', 'xlrd', 'olefile') "
            "if m in sys.modules))",
        ],
        capture_output=True,
        text=True,
        check=True,
        cwd=Path(__file__).resolve().parent.parent,
    )
    assert result.stdout.strip() == "[]"


def test_mail_times_without_zone_and_fraction(tmp_path, environment):
    """The mail time comes in local time without zone, the way the text cache stores it."""
    values, _ = environment()
    was_read = reader.read(_eml(tmp_path), values=values)
    assert was_read.date_mail.tzinfo is None and was_read.date_mail.microsecond == 0
    assert was_read.date_mail - DATE_MAIL == timedelta(0)
