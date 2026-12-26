"""The web server of the admin interface: takes requests, checks who asks, calls the logic
(`logic.Admin`, `overview`) and answers with JSON. It knows no setting but its own idle time.

**Paths:** `/`, `/app.js`, `/editor.js` and `/app.css` are the files in `static`, nothing
else of that folder. `GET /api/state`, `/api/overview` and `/api/backups` read; `POST /api/plan`,
`/api/save`, `/api/secret`, `/api/backup`, `/api/backup-comment`, `/api/backup-compare`,
`/api/restore`, `/api/read-dates`, `/api/action` and `/api/stop` take a JSON object with exactly the
fields in `FIELDS`.

**Protection:** listens only on 127.0.0.1; the lock is the login at the scan computer. A random
start key and the check of the Host and Origin headers keep foreign web pages in the same browser
out. The files get the key as `?k=` (`KEY_MARK` in `index.html` becomes the key); the API takes it
only as the header `KEY_HEADER`, which a foreign page cannot send, as little as JSON.

**Answers:** the status is 200 for everything the logic answered, also for its refusals. Any other
status comes with `{"ok": false, "messages": [...]}` in the form of `logic`, with the codes
`no_access` (403), `not_found` (404), `too_large` (413), `not_json` (415), `bad_request` (400: not a
JSON object, or `key` names the field that is missing, unknown or of the wrong type) and `aborted`
(500). The detail of `aborted` is the type of the error, and its text only if it is one of our own
or of the operating system: a foreign one could hold a secret. Outside the API it is plain text.

**At the same time:** the requests to the logic run one after the other. The overview runs beside
them, because it can wait long for the ledger; only for reading the config it takes its turn. A
second request gets the result of the running one. An action takes its turn, but gives it up as
soon as it opens a connection (`Admin.action`), so a server that does not answer stops nobody; a
second action is refused meanwhile.
Language and search path of the add-ons belong to the whole process, so an overview during which
something was saved or the config changed is read again (`Server.overview`).

**End:** by `/api/stop`, Ctrl+C or after the idle time. The overview is no use, otherwise a page
left open would never close. Requests that are being answered still get their answer, but the end
waits only a limited time for them (`Server.finish`).
"""

import hmac
import http.server
import json
import secrets
import sys
import threading
import traceback
import urllib.parse
import webbrowser
from collections.abc import Callable, Mapping
from concurrent import futures
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import clock, files, log, processes
from vbkb.cli.admin import dossier_editor, logic, overview
from vbkb.render import wording

HOST = "127.0.0.1"
LOCAL_NAMES = (HOST, "localhost")
# The minutes without use after which the server ends.
IDLE = "machine.admin_idle_min"
KEY_HEADER = "X-Vbkb-Key"
KEY_MARK = "{{key}}"
MAX_BODY = 1_000_000
# How long the end waits for requests that are still being answered, such as a save, and for an
# overview, which changes nothing. An action that hangs longer has written nothing yet: it writes
# only after the answer of the other side.
END_WAIT_S = 30
OVERVIEW_END_WAIT_S = 2
# How often an overview is read while the config keeps changing.
OVERVIEW_TRIES = 3

API = "/api/"
OVERVIEW = API + "overview"
STATIC = Path(__file__).resolve().parent / "static"
FILES = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/editor.js": ("editor.js", "text/javascript"),
    "/app.css": ("app.css", "text/css"),
}
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
    "connect-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    # same-origin, not no-referrer: with no-referrer Chromium sends `Origin: null` and the check
    # would refuse the own page. Foreign pages still never get the address with the key.
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
}

_log = log.logger(__name__)


def _is_texts(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(entry, str) for entry in value)


def _is_hits(value: Any) -> bool:
    return isinstance(value, list) and all(
        isinstance(hit, dict) and _is_texts(list(hit.values())) for hit in value
    )


# What a field can be: its name for the message and the check.
_TEXT = ("text", lambda value: isinstance(value, str))
_TEXTS = ("a list of text", _is_texts)
_HITS = ("a list of objects with text", _is_hits)
_OBJECT = ("an object", lambda value: isinstance(value, dict))
_SWITCH = ("true or false", lambda value: isinstance(value, bool))

# The fields of every `POST`, all of them required.
FIELDS: dict[str, dict[str, tuple[str, Callable[[Any], bool]]]] = {
    API + "plan": {"changes": _OBJECT},
    API + "save": {"stamp": _TEXT, "changes": _OBJECT, "remove": _TEXTS, "reason": _TEXT},
    API + "secret": {"name": _TEXT, "value": _TEXT},
    API + "backup": {"comment": _TEXT},
    API + "backup-comment": {"name": _TEXT, "comment": _TEXT},
    API + "backup-compare": {"name": _TEXT},
    API + "restore": {"stamp": _TEXT, "name": _TEXT},
    API + "read-dates": {"hits": _HITS, "months": _TEXTS},
    API + "action": {"addon": _TEXT, "action": _TEXT, "arguments": _TEXTS, "confirmed": _SWITCH},
    API + "stop": {},
}


class Server(http.server.ThreadingHTTPServer):
    """The running server: address, start key, the logic and the idle time."""

    # Under Windows this would let a second server take the same port; there it is not needed.
    allow_reuse_address = processes.SYSTEM != "windows"
    allow_reuse_port = False

    def __init__(self, config: Path, port: int = 0, *, idle_min: float) -> None:
        super().__init__((HOST, port), _Request)
        self.port = self.server_address[1]
        self.key = f"{secrets.randbits(256):064x}"
        self.admin = logic.Admin(config)
        self.idle_min = idle_min
        self.lock = threading.Lock()  # requests to the logic one after the other
        self._last_use = clock.monotonic()
        self._ending = False
        self._saves = 0
        self._overview: futures.Future | None = None
        self._overview_lock = threading.Lock()
        # The connections being answered, and whether with the overview.
        self._open: dict[Any, bool] = {}
        self._answered = threading.Condition()

    @property
    def address(self) -> str:
        return f"http://{HOST}:{self.port}/?k={self.key}"

    def used(self) -> None:
        """Someone uses the page: the idle time begins anew."""
        self._last_use = clock.monotonic()

    def stop(self) -> None:
        """Ends `serve_forever`, from any thread and without waiting for it."""
        self._ending = True
        threading.Thread(target=self.shutdown, daemon=True).start()

    def answers(self, connection: Any, *, with_overview: bool) -> None:
        """This connection gets an answer: until it is closed the end waits for it."""
        with self._answered:
            self._open[connection] = with_overview

    def shutdown_request(self, request: Any) -> None:
        """Closes a connection; only then its answer is certainly out."""
        super().shutdown_request(request)
        with self._answered:
            self._open.pop(request, None)
            self._answered.notify_all()

    def finish(self) -> None:
        """Waits until everyone has the answer, for a limited time."""
        with self._answered:
            if not self._answered.wait_for(lambda: all(self._open.values()), END_WAIT_S):
                _log.warning(
                    "Admin interface ended before %d request(s) were finished; whether they took "
                    "effect is not known",
                    sum(not with_overview for with_overview in self._open.values()),
                )
            self._answered.wait_for(lambda: not self._open, OVERVIEW_END_WAIT_S)

    def service_actions(self) -> None:
        """Called by `serve_forever` in every round: ends the server after the idle time, but not
        while a request other than the overview is being answered."""
        with self._answered:
            busy = not all(self._open.values())
            idle_s = clock.monotonic() - self._last_use
        if idle_s > self.idle_min * 60 and not self._ending and not busy:
            _log.info("No use for %s minutes, admin interface closed", self.idle_min)
            self.stop()

    def handle_error(self, request: Any, client_address: Any) -> None:
        """A connection that broke off, for instance because the page was closed; the errors of
        the logic never get here."""
        _log.info("Connection of the admin interface broke off (%s)", sys.exc_info()[0].__name__)

    def save(self, *arguments: Any) -> dict[str, Any]:
        """Saves, only under `lock`. Counted even if refused: the check sets language and search
        path to those of the refused config for a moment."""
        self._saves += 1
        return self.admin.save(*arguments)

    def compare(self, name: str) -> dict[str, Any]:
        """Compares with a backup; counted like `save`, because it checks the same way."""
        self._saves += 1
        return self.admin.compare(name)

    def restore(self, *arguments: Any) -> dict[str, Any]:
        """Restores a backup; under the same rules as `save`."""
        self._saves += 1
        return self.admin.restore(*arguments)

    def overview(self) -> dict[str, Any]:
        """The overview, or the result of the one that is being read already."""
        with self._overview_lock:
            running = self._overview
            if running is None:
                mine = self._overview = futures.Future()
        if running is not None:
            return running.result()
        try:
            found = self._steady_overview()
        except BaseException as error:
            mine.set_exception(error)
            raise
        else:
            mine.set_result(found)
            return found
        finally:
            with self._overview_lock:
                self._overview = None

    def _steady_overview(self) -> dict[str, Any]:
        """Reads until nothing changed language or search path of the process meanwhile; after
        `OVERVIEW_TRIES` it is impossible, rather than maybe in the wrong language."""
        for _ in range(OVERVIEW_TRIES):
            before = self._basis()
            found = overview.read(self.admin.config, self.lock)
            if self._basis() == before:
                return found
        raise domain.RunImpossible("the config keeps changing, try again")

    def _basis(self) -> tuple[int, str | None]:
        """What the overview depends on: the saves so far and the config; asked under `lock`, so
        never in the middle of a save."""
        with self.lock:
            try:
                return self._saves, self.admin.stamp()
            except domain.RunImpossible:
                return self._saves, None


def run(server: Server, *, browser: bool) -> None:
    """Opens the browser and serves until the end; who is being answered gets the answer."""
    if browser:
        webbrowser.open(server.address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        server.finish()


class _Refused(Exception):
    """A request that is not answered: status, code and what is wrong."""

    def __init__(self, status: int, code: str, key: str = "", detail: str = "") -> None:
        super().__init__(code)
        self.status = status
        self.message = {"code": code, "key": key, "label": "", "detail": detail}


class _Request(http.server.BaseHTTPRequestHandler):
    server: Server
    server_version = "vbkb-admin"
    sys_version = ""
    timeout = 30  # seconds without a byte from the browser

    def log_message(self, format: str, *args: Any) -> None:  # never the address with the key
        pass

    def end_headers(self) -> None:
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        super().end_headers()

    def do_GET(self) -> None:
        self._handle(self._get)

    def do_POST(self) -> None:
        self._handle(self._post)

    # --- Answers ------------------------------------------------------------------------------

    def _handle(self, work: Callable[[str, bytes], None]) -> None:
        path, _, query = self.path.partition("?")
        try:
            self._check_access(path, query)
            body = self._body()
            self.server.answers(self.connection, with_overview=path == OVERVIEW)
            work(path, body)
        except _Refused as refused:
            if path.startswith(API):
                data = {"ok": False, "messages": [refused.message]}
                self._json(refused.status, _as_json(data))
            else:
                no_access = refused.status == 403
                text = wording.text("cli.admin.no_access") if no_access else "Not found"
                self._answer(refused.status, text.encode("utf-8"), "text/plain")

    def _json(self, status: int, data: bytes) -> None:
        self._answer(status, data, "application/json")

    def _answer(self, status: int, data: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _run(self, work: Callable[[], Any]) -> bytes:
        """What `work` returns as JSON; a failure becomes a refusal with the reason."""
        try:
            return _as_json(work())
        except (domain.RunImpossible, Exception) as error:
            last = traceback.extract_tb(error.__traceback__)[-1]
            place = f"{Path(last.filename).name}:{last.lineno}"
            _log.error("Request of the admin interface failed: %s in %s", _reason(error), place)
            raise _Refused(500, "aborted", detail=_reason(error)) from None

    # --- Requests -----------------------------------------------------------------------------

    def _check_access(self, path: str, query: str) -> None:
        """Host exactly this computer and port, an Origin (if sent) only from there, the right
        key: for the API in the header, otherwise in the address."""
        if path.startswith(API):
            key = self.headers.get(KEY_HEADER, "")
        else:
            key = urllib.parse.parse_qs(query).get("k", [""])[0]
        host = self.headers.get("Host")
        origin = self.headers.get("Origin")
        if (
            host not in {f"{name}:{self.server.port}" for name in LOCAL_NAMES}
            or (origin is not None and origin != f"http://{host}")
            or not hmac.compare_digest(key.encode(), self.server.key.encode())
        ):
            self._skip_body()
            raise _Refused(403, "no_access")
        if path != OVERVIEW:
            self.server.used()

    def _get(self, path: str, _: bytes) -> None:
        if path in FILES:
            name, kind = FILES[path]
            text = files.read_text(STATIC / name) or ""
            if path == "/":
                text = text.replace(KEY_MARK, self.server.key)
            self._answer(200, text.encode("utf-8"), kind)
        elif path in (API + "state", API + "backups"):
            admin = self.server.admin
            with self.server.lock:
                data = self._run(admin.state if path == API + "state" else admin.backups)
            self._json(200, data)
        elif path == OVERVIEW:
            self._json(200, self._run(self.server.overview))
        else:
            raise _Refused(404, "not_found")

    def _post(self, path: str, body: bytes) -> None:
        if path not in FIELDS:
            raise _Refused(404, "not_found")
        if self.headers.get_content_type() != "application/json":
            raise _Refused(415, "not_json", detail="Content-Type must be application/json")
        values = _values(body, FIELDS[path])
        if path == API + "stop":
            self._json(200, _as_json({"ok": True}))
            self.server.stop()
            return
        admin, lock = self.server.admin, self.server.lock
        if path == API + "action":  # takes the lock itself
            data = self._run(lambda: admin.action(*values, lock))
        else:
            work = {
                API + "plan": lambda: admin.plan(*values),
                API + "save": lambda: self.server.save(*values),
                API + "secret": lambda: admin.secret(*values),
                API + "backup": lambda: admin.backup(*values),
                API + "backup-comment": lambda: admin.backup_comment(*values),
                API + "backup-compare": lambda: self.server.compare(*values),
                API + "restore": lambda: self.server.restore(*values),
                API + "read-dates": lambda: dossier_editor.read_dates(*values),
            }[path]
            with lock:
                data = self._run(work)
        self.server.used()  # the idle time begins only now, however long it took
        self._json(200, data)

    def _body(self) -> bytes:
        """The body, read before any answer: Windows drops an answer when the connection closes
        with something unread."""
        length = self.headers.get("Content-Length", "0")
        if not length.isdecimal():
            raise _Refused(400, "bad_request", detail="Content-Length must be a number")
        if len(length) > len(str(MAX_BODY)) or int(length) > MAX_BODY:
            raise _Refused(413, "too_large", detail=f"more than {MAX_BODY} bytes")
        return self.rfile.read(int(length))

    def _skip_body(self) -> None:
        try:
            self._body()
        except _Refused:
            pass


def _values(body: bytes, fields: Mapping[str, tuple[str, Callable[[Any], bool]]]) -> list[Any]:
    """The values of the fields in their order. Messages never repeat a value: it may be a
    secret."""
    try:
        data = json.loads(body.decode("utf-8"), parse_int=_whole_number)
        # `NaN` and `Infinity`, also from `1e999`, are not JSON. Half a character pair is, but
        # cannot be written to a file.
        json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, OverflowError, RecursionError):
        detail = "not valid JSON or a number too large"
        raise _Refused(400, "bad_request", detail=detail) from None
    if not isinstance(data, dict):
        raise _Refused(400, "bad_request", detail="must be an object")
    for name, (kind, fits) in fields.items():
        if name not in data:
            raise _Refused(400, "bad_request", name, "is missing")
        if not fits(data[name]):
            raise _Refused(400, "bad_request", name, f"must be {kind}")
    for name in data:
        if name not in fields:
            raise _Refused(400, "bad_request", name, "is unknown")
    return [data[name] for name in fields]


def _whole_number(text: str) -> int:
    """A whole number that also fits a decimal one, as the check of the limits needs it; otherwise
    `OverflowError`."""
    number = int(text)
    float(number)
    return number


def _as_json(data: Any) -> bytes:
    return json.dumps(data, allow_nan=False).encode("ascii")


def _reason(error: BaseException) -> str:
    """The type of the error, with its text only if that is ours or the operating system's."""
    name = type(error).__name__
    ours = type(error).__module__.partition(".")[0] == __name__.partition(".")[0]
    if ours or (isinstance(error, OSError) and error.strerror):
        text = log.error_text(error)
        return name if text == name else f"{name}: {text}"
    return name
