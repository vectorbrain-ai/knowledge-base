"""`vbkb admin` — the administration page of the channels (mail, Telegram) in the browser, only on
the scan computer, only while it is needed.

For companies without command line: put senders on the list, set passwords and keys, check the
connection, create the read pointer, look up unknown senders at Telegram and release them.
Whoever works with the config file does the same there and with the commands of the channels;
without this page everything runs the same.

**Start:** `vbkb admin [--no-browser] [--port N] [--config FILE]`, on Windows by double-click on
`vbkb_admin.cmd`; it opens the browser. Not a service: it runs until the button on the page,
Ctrl+C in its window or `questions.admin_idle_min` minutes without use. On Linux without a
browser: start it over SSH with a fixed port and forward the same port
(`ssh -L 8765:127.0.0.1:8765 …`, then `vbkb admin --no-browser --port 8765`).

**Which channels:** every switched-on add-on that brings the command `<name>-check`; its
settings, explanations (catalog `config.<key>`) and secrets (`SECRETS` at the extension point)
make the tab. Actions run the commands of the channel itself (`<name>-check`,
`<name>-read-pointer`, `<name>-look-up`, `release`), what they report is shown. Writing only
through `config.write` (checked, all or nothing, backup and change log) and
`config.secret_store` (never shown); the config is read anew for every page.

**Protection:** listens only on 127.0.0.1; the lock is the login at the scan computer. A random
start key in every request and the check of the Host and Origin headers keep foreign web pages
in the same browser out, which could otherwise send forms to 127.0.0.1. Secrets go only into
the file, never to the browser. No JavaScript.
"""

import argparse
import dataclasses
import hashlib
import hmac
import http.server
import logging
import secrets
import threading
import time
import urllib.parse
import webbrowser
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from vbkb.addons.questions import admin_page, state, wording
from vbkb.base import files, log
from vbkb.config import locations, module_directory, secret_store, settings, write

COMMAND = "admin"
# Minutes without use after which the page closes (setting of `questions`).
IDLE = "questions.admin_idle_min"
HELP_SWITCH = ("--help", "-h")
# Keys of the help texts (description, options) in the catalog of `questions`.
HELP = "questions.cli.admin.help"
HELP_NO_BROWSER = "questions.cli.admin.no_browser"
HELP_PORT = "questions.cli.admin.port"
HELP_CONFIG = "questions.cli.admin.config"
HELP_HELP = "questions.cli.admin.show_help"
HOST = "127.0.0.1"
LOCAL_NAMES = (HOST, "localhost")
MAX_FORM = 1_000_000

SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    # same-origin, not no-referrer: with no-referrer Chromium sends `Origin: null` with every
    # form and the Origin check would refuse the own saving. Foreign pages still never get the
    # address with the key.
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
}

_log = log.logger(__name__)


@dataclasses.dataclass(frozen=True)
class _Loaded:
    """The config as read for one page: start, round, directory, secrets file."""

    start: settings.Start
    round: Any
    directory: module_directory.Directory
    secrets_file: Path | None


class Admin:
    """The running server: config, address, start key, idle clock, message for the next page."""

    def __init__(self, config: Path, port: int = 0) -> None:
        self.config = config
        self.key = f"{secrets.randbits(256):064x}"
        self.server = http.server.ThreadingHTTPServer((HOST, port), _Request)
        self.server.admin = self  # type: ignore[attr-defined]
        self.port = self.server.server_address[1]
        self.lock = threading.Lock()  # actions one after the other
        self.last_request = time.monotonic()
        self.message: tuple[bool, list[str]] | None = None
        self.confirm: str | None = None  # channel with open read pointer question

    @property
    def address(self) -> str:
        return f"http://{HOST}:{self.port}/?k={urllib.parse.quote(self.key)}"

    def stop(self) -> None:
        threading.Thread(target=self.server.shutdown, daemon=True).start()

    def watch_idle(self, minutes: int, tick_s: float = 30.0) -> None:
        """Ends the server after `minutes` without a request (background thread)."""

        def watch() -> None:
            while True:
                time.sleep(tick_s)
                if time.monotonic() - self.last_request > minutes * 60:
                    _log.info(wording.text("questions.admin.idle_end", minutes=minutes))
                    self.server.shutdown()
                    return

        threading.Thread(target=watch, daemon=True).start()

    # --- Reading the config -------------------------------------------------------------------

    def load(self) -> _Loaded:
        start = settings.start(self.config)
        round_, directory = module_directory.read(start)
        return _Loaded(start, round_, directory, secret_store.location(round_))

    def channels(self, loaded: _Loaded) -> list[admin_page.Channel]:
        return [_channel(addon, loaded) for addon in _channel_addons(loaded.directory)]

    def stamp(self) -> str:
        """Fingerprint of the config file: saving is refused if it changed in between."""
        return hashlib.sha256(files.read_bytes(self.config) or b"").hexdigest()


def _channel_addons(directory: module_directory.Directory) -> list[module_directory.Addon]:
    """The switched-on channels: add-ons that bring `<name>-check`, sorted by name."""
    names = {command.name for command in directory.commands}
    return sorted(
        (addon for addon in directory.addons if f"{addon.name}-{admin_page.CHECK}" in names),
        key=lambda addon: addon.name,
    )


def _channel(addon: module_directory.Addon, loaded: _Loaded) -> admin_page.Channel:
    catalog = addon.wording
    explanations: dict[str, str] = {}
    for setting in addon.settings:
        for key in (setting.key, *(f"{setting.key}.{f.key}" for f in setting.fields)):
            if catalog is not None and catalog.has(f"config.{key}"):
                explanations[key] = catalog.text(f"config.{key}")
    items: list[admin_page.Secret] = []
    problem = None
    try:
        for name, purpose in addon.secrets:
            text = catalog.text(purpose) if catalog is not None else name
            items.append(
                admin_page.Secret(name, text, secret_store.is_set(loaded.secrets_file, name))
            )
    except Exception as error:  # the secrets file not readable: say so, show the rest
        problem = log.error_text(error) or type(error).__name__
        items = []
    if loaded.secrets_file is None and addon.secrets:
        problem = wording.text("questions.admin.no_secrets_file", setting=secret_store.KEY)
    commands = {command.name for command in addon.commands}
    actions = {
        action
        for action in (admin_page.CHECK, admin_page.READ_POINTER, admin_page.LOOK_UP)
        if f"{addon.name}-{action}" in commands
    }
    if admin_page.RELEASE in commands:
        actions.add(admin_page.RELEASE)
    return admin_page.Channel(
        name=addon.name,
        settings=addon.settings,
        values={s.key: loaded.round.value(s.key) for s in addon.settings},
        explanations=explanations,
        secrets=tuple(items),
        secrets_problem=problem,
        actions=frozenset(actions),
        unknown=tuple(state.unknown(loaded.start.log_folder, addon.name)),
    )


# --- Requests ---------------------------------------------------------------------------------


class _Request(http.server.BaseHTTPRequestHandler):
    server_version = "vbkb-admin"
    sys_version = ""

    def log_message(self, format: str, *args: Any) -> None:  # never the address with the key
        pass

    @property
    def admin(self) -> Admin:
        return self.server.admin  # type: ignore[attr-defined]

    def _answer(
        self, status: int, text: str, kind: str = "text/plain; charset=utf-8", head=None
    ) -> None:
        data = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        for name, value in {**SECURITY_HEADERS, **(head or {})}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def _allowed(self, key: str) -> bool:
        """Host exactly this computer and port, an Origin (if sent) only from there, the right
        key. Otherwise 403 and False."""
        hosts = {f"{name}:{self.admin.port}" for name in LOCAL_NAMES}
        host = self.headers.get("Host")
        origin = self.headers.get("Origin")
        if (
            host not in hosts
            or (origin is not None and origin != f"http://{host}")
            or not hmac.compare_digest(key.encode(), self.admin.key.encode())
        ):
            self._answer(403, wording.text("questions.admin.no_access"))
            return False
        self.admin.last_request = time.monotonic()
        return True

    def do_GET(self) -> None:
        parts = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(parts.query)
        if not self._allowed(admin_page.first(query, "k")):
            return
        if parts.path != "/":
            self._answer(404, wording.text("questions.admin.not_found"))
            return
        with self.admin.lock:
            message, self.admin.message = self.admin.message, None
            try:
                loaded = self.admin.load()
                channels = self.admin.channels(loaded)
                minutes = loaded.round.value(IDLE)
            except Exception as error:  # config not readable: show why, nothing else
                reason = log.error_text(error) or type(error).__name__
                message = (False, [wording.text("questions.admin.not_readable", reason=reason)])
                channels, minutes = [], 0
            text = admin_page.page(
                channels,
                admin_page.first(query, "tab"),
                self.admin.key,
                self.admin.stamp(),
                message,
                self.admin.confirm,
                minutes,
            )
        self._answer(200, text, "text/html; charset=utf-8")

    def do_POST(self) -> None:
        parts = urllib.parse.urlsplit(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_FORM:
            self._answer(413, wording.text("questions.admin.not_found"))
            return
        form = urllib.parse.parse_qs(
            self.rfile.read(length).decode("utf-8", "replace"), keep_blank_values=True
        )
        if not self._allowed(admin_page.first(form, "k")):
            return
        if parts.path == "/stop":
            self._answer(200, admin_page.stopped(), "text/html; charset=utf-8")
            self.admin.stop()
            return
        action = ACTIONS.get(parts.path)
        if action is None:
            self._answer(404, wording.text("questions.admin.not_found"))
            return
        tab = admin_page.first(form, "channel")
        with self.admin.lock:
            try:
                self.admin.message = action(self.admin, form)
            except Exception as error:
                # Never a traceback and never a page without an answer; only the type and the
                # text of our own messages, which never name a secret value.
                reason = log.error_text(error) or type(error).__name__
                self.admin.message = (
                    False,
                    [wording.text("questions.admin.aborted", reason=reason)],
                )
        target = f"/?k={urllib.parse.quote(self.admin.key)}&tab={urllib.parse.quote(tab)}"
        self._answer(303, "", head={"Location": target})


# --- Actions ----------------------------------------------------------------------------------

Message = tuple[bool, list[str]]


def _addon(admin: Admin, form: admin_page.Form) -> tuple[_Loaded, module_directory.Addon]:
    loaded = admin.load()
    name = admin_page.first(form, "channel")
    for addon in _channel_addons(loaded.directory):
        if addon.name == name:
            return loaded, addon
    raise ValueError(wording.text("questions.admin.unknown_channel", channel=name))


def _save(admin: Admin, form: admin_page.Form) -> Message:
    loaded, addon = _addon(admin, form)
    if admin_page.first(form, "stamp") != admin.stamp():
        return False, [wording.text("questions.admin.changed_meanwhile")]
    values, errors = admin_page.values_from_form(addon.settings, form)
    if errors:
        return False, [wording.text("questions.admin.not_saved", reason="; ".join(errors))]
    try:
        new = write.set_values(
            loaded.start.config,
            values,
            wording.text("questions.admin.reason"),
            addons=loaded.directory.settings,
        )
    except (KeyError, ValueError) as error:
        reason = error.args[0] if error.args else type(error).__name__
        return False, [wording.text("questions.admin.not_saved", reason=reason)]
    if not new:
        return True, [wording.text("questions.admin.unchanged")]
    return True, [wording.text("questions.admin.saved", keys=", ".join(new))]


def _secret(admin: Admin, form: admin_page.Form) -> Message:
    loaded, addon = _addon(admin, form)
    name = admin_page.first(form, "name")
    if name not in dict(addon.secrets):
        return False, [wording.text("questions.admin.secret_unknown", name=name)]
    try:
        secret_store.set_value(loaded.secrets_file, name, admin_page.first(form, "value"))
    except ValueError as error:  # its messages never name the value
        return False, [str(error)]
    return True, [wording.text("questions.admin.secret_done", name=name)]


def _check(admin: Admin, form: admin_page.Form) -> Message:
    loaded, addon = _addon(admin, form)
    return _run(admin, addon, f"{addon.name}-{admin_page.CHECK}", [])


def _read_pointer(admin: Admin, form: admin_page.Form) -> Message | None:
    loaded, addon = _addon(admin, form)
    if form.get("cancel"):
        admin.confirm = None
        return None
    if not form.get("confirmed"):
        admin.confirm = addon.name  # ask first (second click)
        return None
    admin.confirm = None
    new = ["--new"] if admin_page.first(form, "new") == "1" else []
    return _run(admin, addon, f"{addon.name}-{admin_page.READ_POINTER}", new)


def _look_up(admin: Admin, form: admin_page.Form) -> Message:
    loaded, addon = _addon(admin, form)
    return _run(admin, addon, f"{addon.name}-{admin_page.LOOK_UP}", [])


def _release(admin: Admin, form: admin_page.Form) -> Message:
    loaded, addon = _addon(admin, form)
    identifier = admin_page.first(form, "identifier")
    name = admin_page.first(form, "name")
    return _run(admin, addon, admin_page.RELEASE, [addon.name, identifier, name])


def _run(
    admin: Admin, addon: module_directory.Addon, command: str, arguments: list[str]
) -> Message:
    """Runs a command of the channel in this process with the config of the page; what it
    reports in its own log (not that of the core it calls) is the message."""
    function = next(c.function for c in addon.commands if c.name == command)
    with _Collect(f"{function.__module__.rsplit('.', 1)[0]}.") as lines:
        code = function([*arguments, "--config", str(admin.config)])
    return code == 0, lines or [wording.text("questions.admin.no_output", code=code)]


class _Collect(logging.Handler):
    """Collects the lines that the modules under `prefix` log while a command runs."""

    def __init__(self, prefix: str) -> None:
        super().__init__(logging.INFO)
        self.prefix = prefix
        self.lines: list[str] = []
        self.package = logging.getLogger(log.__name__.split(".")[0])
        self.level = self.package.level

    def emit(self, record: logging.LogRecord) -> None:
        if record.name.startswith(self.prefix):
            self.lines.append(record.getMessage())

    def __enter__(self) -> list[str]:
        # The lines of the command come at INFO, even where the log is not set up (yet).
        self.package.setLevel(min(self.level or logging.INFO, logging.INFO))
        self.package.addHandler(self)
        return self.lines

    def __exit__(self, *_: object) -> None:
        self.package.removeHandler(self)
        self.package.setLevel(self.level)


ACTIONS: dict[str, Callable[[Admin, admin_page.Form], Message | None]] = {
    "/save": _save,
    "/secret": _secret,
    "/check": _check,
    "/read-pointer": _read_pointer,
    "/look-up": _look_up,
    "/release": _release,
}


# --- Command ----------------------------------------------------------------------------------


def main(arguments: Sequence[str]) -> int:
    """`vbkb admin`: start the page, open the browser, serve until closed. 0 after closing, 1 if
    the config cannot be read, 2 on an argument error."""
    text = wording.text
    reader = argparse.ArgumentParser(prog=f"vbkb {COMMAND}", description=text(HELP), add_help=False)
    reader.add_argument(*HELP_SWITCH, action="help", help=text(HELP_HELP))
    reader.add_argument("--no-browser", action="store_true", help=text(HELP_NO_BROWSER))
    reader.add_argument("--port", type=int, default=0, help=text(HELP_PORT))
    reader.add_argument("--config", metavar="FILE", help=text(HELP_CONFIG))
    try:
        values = reader.parse_args(list(arguments))
    except SystemExit as end:
        return end.code if isinstance(end.code, int) else 2
    config = Path(values.config).absolute() if values.config else locations.config_default()
    admin = Admin(config, values.port)
    try:
        minutes = admin.load().round.value(IDLE)
    except Exception as error:
        reason = log.error_text(error) or type(error).__name__
        print(wording.text("questions.admin.not_readable", reason=reason), flush=True)
        admin.server.server_close()
        return 1
    admin.watch_idle(minutes)
    print(wording.text("questions.admin.running", address=admin.address), flush=True)
    print(wording.text("questions.admin.end_hint", minutes=minutes), flush=True)
    if not values.no_browser:
        webbrowser.open(admin.address)
    try:
        admin.server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        admin.server.server_close()
    return 0
