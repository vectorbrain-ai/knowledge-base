"""Text logs of the processes: fixed line form, target standard output or file, rotation into the
archive and by-products whose failure is only a warning.

Line: `YYYY-MM-DD HH:MM:SS,mmm <LEVEL> <origin>: <text>`, levels `INFO`, `WARNING`, `ERROR`.
Only the logger of the own package is set up; foreign libraries write nothing into it,
and the standard mechanism of `logging` (passing on to the root) stays as it is.

A log file is only appended to. From `max_bytes` (0 = never) it is renamed and packed into
the archive folder (`<name>_<YYYY-MM-DD_HHMMSS>.log.gz`, if the name exists `_2`, `_3` …);
nothing is ever deleted.
"""

import collections
import contextlib
import gzip
import io
import itertools
import logging
import os
import shutil
import sys
import threading
from collections.abc import Iterable, Iterator
from pathlib import Path

from vbkb.base import clock, files

PathLike = str | os.PathLike[str]

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
LOG_FILE_VARIABLE = "VBKB_LOG_FILE"
BY_PRODUCT_AT_MOST = 200
# Marks a line that only helps at the command line because it names a command to type:
# `logger.info(text, extra={log.COMMAND_LINE: True})`. The admin interface, which runs the same
# commands behind its buttons, leaves it out.
COMMAND_LINE = "command_line"

_ADDON = __name__.split(".")[0]
_failed: collections.deque[tuple[str, str]] = collections.deque(maxlen=BY_PRODUCT_AT_MOST)
_failed_lock = threading.Lock()


# --- Setup -----------------------------------------------------------------------------------


def setup(
    target: PathLike | None = None, *, max_bytes: int = 0, archive: PathLike | None = None
) -> None:
    """Sets up the log of this process before it does anything; doing it twice does no harm.

    Without `target` the lines go to the standard output that applies at the time of writing; with
    `target` into that file (and not to the standard output).
    """
    addon = logging.getLogger(_ADDON)
    for handler in [h for h in addon.handlers if isinstance(h, _Lines)]:
        addon.removeHandler(handler)
        handler.close()
    file = None if target is None else LogFile(target, max_bytes=max_bytes, archive=archive)
    addon.addHandler(_Lines(file))
    addon.setLevel(logging.INFO)
    if not any(isinstance(h, _Quiet) for h in logging.root.handlers):
        logging.root.addHandler(_Quiet())


def logger(name: str) -> logging.Logger:
    """Logger under the real module name, also in a module started as `python -m …`."""
    if name == "__main__":
        spec = getattr(sys.modules.get("__main__"), "__spec__", None)
        if spec is not None:
            name = spec.name
    return logging.getLogger(name)


class _Lines(logging.Handler):
    """Writes every line at once into the log file or to the current standard output."""

    def __init__(self, file: "LogFile | None") -> None:
        super().__init__(logging.INFO)
        self.file = file
        self.setFormatter(logging.Formatter(FORMAT))

    def emit(self, record: logging.LogRecord) -> None:
        stream = self.file if self.file is not None else sys.stdout
        if stream is None:
            return
        try:
            stream.write(self.format(record) + "\n")
            stream.flush()
        except (OSError, ValueError, TypeError):
            self.handleError(record)


class _Quiet(logging.NullHandler):
    """Keeps lines of foreign libraries away from the error output."""


# --- By-products -----------------------------------------------------------------------------


@contextlib.contextmanager
def by_product(what: str, origin: str, *, log_as: str | None = None) -> Iterator[None]:
    """A by-product (page, overview, heartbeat …) whose failure never costs the case: warning
    "<what> skipped (<reason>)" under `origin` (the `__name__` of the caller), entry in the list
    of failed by-products, then it continues after the block. Base exceptions (abort, process end)
    pass through.

    `log_as`: the fixed English name for the log line if `what` is a display text in the
    configured language (log lines are fixed English); the list keeps `what`."""
    try:
        yield
    except Exception as error:
        reason = error_text(error)
        logger(origin).warning("%s skipped (%s)", log_as or what, reason)
        with _failed_lock:
            _failed.append((what, reason))


def error_text(error: BaseException) -> str:
    """The reason of an error for humans; without text the error type."""
    if isinstance(error, OSError) and error.strerror:
        return error.strerror
    return str(error) or type(error).__name__


def failure_by_products() -> list[tuple[str, str]]:
    """Copy of the failed by-products (what, reason) in order, at most the last
    `BY_PRODUCT_AT_MOST`."""
    with _failed_lock:
        return list(_failed)


def forget_by_products(reported: Iterable[tuple[str, str]] | None = None) -> None:
    """Takes the reported ones off the list, so that what another thread added since stays;
    without them it empties the list."""
    with _failed_lock:
        for entry in list(_failed) if reported is None else reported:
            with contextlib.suppress(ValueError):  # already pushed out by newer ones
                _failed.remove(entry)


# --- Log file --------------------------------------------------------------------------------


class LogFile(io.TextIOBase):
    """Text stream that appends whole lines to a file and swaps it when it is full.

    The file is open only while appending, so that it can be swapped. A remainder without line
    ending is written with `flush` and `close`. If a swap fails, this is in the file exactly
    once, and it continues to be written to.
    """

    encoding = "utf-8"

    def __init__(
        self, path: PathLike, *, max_bytes: int = 0, archive: PathLike | None = None
    ) -> None:
        super().__init__()
        self.path = Path(path)
        self.max_bytes = max_bytes
        self.archive = Path(archive) if archive is not None else self.path.parent / "archive"
        self._remainder = ""
        self._line_open = False
        self._swap_notify = False
        self._lock = threading.RLock()

    def writable(self) -> bool:
        return True

    def isatty(self) -> bool:
        return False

    def write(self, text: str) -> int:
        with self._lock:
            self._remainder += text
            end = self._remainder.rfind("\n") + 1
            if end:
                finished, self._remainder = self._remainder[:end], self._remainder[end:]
                self._attachment(finished)
        return len(text)

    def flush(self) -> None:
        with self._lock:
            if self._remainder:
                remainder, self._remainder = self._remainder, ""
                self._attachment(remainder)

    def close(self) -> None:
        if not self.closed:
            self.flush()
        super().close()

    def _attachment(self, text: str) -> None:
        if not self._line_open:
            self._swap()
        self._raw_attachment(text)
        self._line_open = not text.endswith("\n")

    def _raw_attachment(self, text: str) -> None:
        with open(files.long(self.path), "ab") as file:
            file.write(text.encode("utf-8", "backslashreplace"))

    def _swap(self) -> None:
        try:
            if _swap_if_full(self.path, self.max_bytes, self.archive):
                self._swap_notify = False
        except OSError as error:
            if self._swap_notify:
                return
            self._swap_notify = True
            text = f"Log file swap failed ({error_text(error)}); it keeps being written"
            self._raw_attachment(_line("WARNING", text))


def _line(level: str, text: str) -> str:
    now = clock.now()
    stamp = f"{now:%Y-%m-%d %H:%M:%S},{now.microsecond // 1000:03d}"
    return f"{stamp} {level} {__name__}: {text}\n"


def swap_if_full(path: PathLike, *, max_bytes: int, archive: PathLike) -> bool:
    """Swaps the log file if it is full (e.g. that of a service that is not running at the moment);
    a file that is still open stays. Returns whether it was swapped."""
    try:
        return _swap_if_full(Path(path), max_bytes, Path(archive))
    except PermissionError:
        return False


def _swap_if_full(path: Path, max_bytes: int, archive: Path) -> bool:
    if max_bytes <= 0:
        return False
    try:
        size = os.stat(files.long(path)).st_size
    except FileNotFoundError:
        return False
    if size < max_bytes:
        return False
    os.makedirs(files.long(archive), exist_ok=True)
    stamp = clock.now().strftime("%Y-%m-%d_%H%M%S")
    for number in itertools.count(1):
        extra = "" if number == 1 else f"_{number}"
        rename = archive / f"{path.stem}_{stamp}{extra}{path.suffix}"
        pack = rename.with_name(rename.name + ".gz")
        if not (os.path.lexists(files.long(rename)) or os.path.lexists(files.long(pack))):
            break
    os.rename(files.long(path), files.long(rename))
    with (
        open(files.long(rename), "rb") as source,
        gzip.open(files.long(pack), "xb") as target,
    ):
        shutil.copyfileobj(source, target)
    os.remove(files.long(rename))
    return True


# --- Redirecting -----------------------------------------------------------------------------


def redirect(path: PathLike, *, max_bytes: int = 0, archive: PathLike | None = None) -> LogFile:
    """Redirects `print` and error output of this process into the log file, into one stream, so
    that the order stays."""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.flush()
    file = LogFile(path, max_bytes=max_bytes, archive=archive)
    sys.stdout = sys.stderr = file
    return file


def from_environment() -> bool:
    """Redirects if the environment variable of the log file is set (processes started detached);
    otherwise nothing happens. This file is swapped by the starter, not here."""
    path = os.environ.get("VBKB_LOG_FILE")
    if not path:
        return False
    redirect(path)
    return True
