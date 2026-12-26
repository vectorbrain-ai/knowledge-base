"""Tests of `cli.admin.server` and the command `vbkb admin`: who gets in, what is served, what the
answers look like, when the server ends.

Against a real server on a free port of 127.0.0.1, without a browser. Nothing waits a fixed time:
threads are released by events, and the idle time runs on a clock that is set.
"""

import http.client
import json
import socket
import threading
from datetime import datetime

import pytest

from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import addons, cli, domain
from vbkb.base import catalog, clock
from vbkb.cli.admin import logic, overview, server
from vbkb.config import secret_store

NOW = datetime(2026, 10, 5, 10, 5, 0)
# Only so that a hanging test ends; no test waits that long
AT_MOST_S = 30
IDLE_MIN = 30
SECRET = "geheim-4711"
SAVE = {"stamp": "", "changes": {}, "remove": [], "reason": "Test"}
ACTION = {"addon": "mail", "action": "mail-check", "arguments": [], "confirmed": False}


class World:
    """A running server for a config in the temp folder."""

    def __init__(self, root, the_clock):
        self.clock = the_clock
        self.places = test_locations.fresh_locations(
            root / "world",
            config={"ai": {"connector": ""}, "features": {"addons": []}},
            example=False,
        )
        self.secrets = root / "secrets" / "secrets.txt"
        self.places.config_change({"machine": {"secrets_file": str(self.secrets)}})
        self.server = server.Server(self.places.config, idle_min=IDLE_MIN)
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True)
        self.thread.start()

    def request(self, method, path, body=None, *, key=None, **head):
        """Status, headers and text. `key`: the start key as header, none without; `head` replaces
        headers, with `_` for `-`."""
        connection = http.client.HTTPConnection(server.HOST, self.server.port, timeout=AT_MOST_S)
        headers = {"Host": f"{server.HOST}:{self.server.port}"}
        if key is not None:
            headers[server.KEY_HEADER] = key
        if body is not None:
            headers["Content-Type"] = "application/json"
        headers |= {name.replace("_", "-"): value for name, value in head.items()}
        connection.request(method, path, body=body, headers=headers)
        answer = connection.getresponse()
        text = answer.read().decode("utf-8")
        connection.close()
        return answer.status, dict(answer.getheaders()), text

    def get(self, name):
        status, _, text = self.request("GET", f"/api/{name}", key=self.server.key)
        return status, json.loads(text)

    def post(self, name, data):
        body = data if isinstance(data, bytes) else json.dumps(data)
        status, _, text = self.request("POST", f"/api/{name}", body, key=self.server.key)
        return status, json.loads(text)

    def page(self, path="/", **head):
        return self.request("GET", f"{path}?k={self.server.key}", **head)

    def rerun(self, order):
        """A new server, run to its end like by the command; then `order` gets "ended"."""
        self.close()
        self.server = server.Server(self.places.config, idle_min=IDLE_MIN)

        def work():
            server.run(self.server, browser=False)
            order.append("ended")

        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()

    def ended(self):
        self.thread.join(AT_MOST_S)
        return not self.thread.is_alive()

    def close(self):
        if self.thread.is_alive():
            self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(addons, "__path__", list(addons.__path__))
    the_clock = FakeClock(NOW)
    the_clock.insert(monkeypatch, clock)
    before = catalog.language()
    world = World(tmp_path, the_clock)
    yield world
    world.close()
    catalog.use(before)


def _message(answer):
    """The only message of a refusal; it always has the same fields."""
    assert answer["ok"] is False
    (message,) = answer["messages"]
    assert set(message) == {"code", "key", "label", "detail"}
    return message


class Held:
    """A function that stops until it is released; it counts its calls."""

    def __init__(self, result):
        self.result = result
        self.calls = 0
        self.begun = threading.Event()
        self.go_on = threading.Event()

    def __call__(self, *_):
        self.calls += 1
        self.begun.set()
        assert self.go_on.wait(AT_MOST_S)
        return self.result() if callable(self.result) else self.result


class Aside:
    """A call in a thread of its own; `result` waits for it."""

    def __init__(self, function, *arguments):
        self._found = []
        self._thread = threading.Thread(
            target=lambda: self._found.append(function(*arguments)), daemon=True
        )
        self._thread.start()

    def result(self):
        self._thread.join(AT_MOST_S)
        return self._found[0]


# --- Access -------------------------------------------------------------------------------------


def test_without_key_wrong_host_or_foreign_origin_no_access(world):
    port, key = world.server.port, world.server.key
    for path in ("/", "/app.js", "/editor.js", "/app.css", "/unknown"):
        assert world.request("GET", path)[0] == 403
        assert world.request("GET", f"{path}?k=wrong")[0] == 403
        assert world.request("GET", path, key=key)[0] == 403  # the header is only for the API
        assert world.page(path, Host=f"example.org:{port}")[0] == 403
    for method, path, body in (
        ("GET", "/api/state", None),
        ("GET", "/api/overview", None),
        ("POST", "/api/save", json.dumps(SAVE)),
        ("POST", "/api/stop", "{}"),
    ):
        for head in (
            {"key": None},
            {"key": "wrong"},
            {"key": key, "Host": f"example.org:{port}"},
            {"key": key, "Host": server.HOST},
            {"key": key, "Origin": "http://example.org"},
            {"key": key, "Origin": "null"},
            {"key": key, "Origin": f"http://localhost:{port}"},  # not the host of the request
        ):
            status, _, text = world.request(method, path, body, **head)
            assert status == 403 and _message(json.loads(text))["code"] == "no_access"
    assert world.thread.is_alive()
    local = f"localhost:{port}"
    assert world.page(Host=local)[0] == 200
    head = {"Host": local, "Origin": f"http://{local}"}
    assert world.request("GET", "/api/state", key=key, **head)[0] == 200


def test_key_in_the_address_is_not_enough_for_the_api(world):
    key = world.server.key
    assert world.request("GET", f"/api/state?k={key}")[0] == 403
    assert world.request("POST", f"/api/stop?k={key}", "{}")[0] == 403
    assert world.thread.is_alive()


def test_security_headers(world):
    answers = [
        world.page(),
        world.page("/app.js"),
        world.page("/editor.js"),
        world.page("/unknown"),
        world.request("GET", "/"),
        world.request("GET", "/api/state", key=world.server.key),
        world.request("PUT", "/api/save", key=world.server.key),
    ]
    assert [status for status, _, _ in answers] == [200, 200, 200, 404, 403, 200, 501]
    for _, head, _ in answers:
        assert head["Content-Security-Policy"] == (
            "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
            "form-action 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
        assert head["X-Frame-Options"] == "DENY"
        assert head["X-Content-Type-Options"] == "nosniff"
        assert head["Referrer-Policy"] == "same-origin"
        assert head["Cache-Control"] == "no-store"
        assert "Access-Control-Allow-Origin" not in head


def test_only_the_files_of_the_page_are_served(world):
    kinds = {
        "/": "text/html",
        "/app.js": "text/javascript",
        "/editor.js": "text/javascript",
        "/app.css": "text/css",
    }
    assert set(server.FILES) == set(kinds)
    for path, kind in kinds.items():
        status, head, _ = world.page(path)
        assert status == 200 and head["Content-Type"] == f"{kind}; charset=utf-8"
    for path in (
        "/index.html",
        "/app.js/",
        "/../server.py",
        "/static/../../server.py",
        "/%2e%2e/server.py",
        "/..%5cserver.py",
        "//app.js/../server.py",
        "/static/app.js",
        "/api/../app.js",
    ):
        head = {"key": world.server.key} if path.startswith("/api/") else {}
        status, _, text = world.request("GET", f"{path}?k={world.server.key}", **head)
        assert status == 404 and "import" not in text, path


def test_the_page_hands_the_key_to_its_own_files(world):
    _, _, text = world.page()
    assert server.KEY_MARK not in text
    for path in ("/app.js", "/editor.js", "/app.css"):
        assert f'"{path}?k={world.server.key}"' in text


# --- What goes in and out -----------------------------------------------------------------------


def test_state_plan_save_and_secret_reach_the_logic(world):
    status, state = world.get("state")
    assert status == 200 and state["values"]["times.active_days"] != 17

    status, plan = world.post("plan", {"changes": {"times.rest_days": [0, 1, 2, 3, 4, 5, 6]}})
    assert status == 200 and plan["energy_saving"] is True

    save = {**SAVE, "stamp": state["stamp"], "changes": {"times.active_days": 17}}
    assert world.post("save", save) == (
        200,
        {"ok": True, "changed": ["times.active_days"], "setup_again": False},
    )
    assert world.get("state")[1]["values"]["times.active_days"] == 17
    status, answer = world.post("save", save)
    assert (status, answer["reason"]) == (200, "changed_meanwhile")

    name = state["secrets"][0]["name"]
    assert world.post("secret", {"name": name, "value": SECRET}) == (200, {"ok": True})
    assert secret_store.value(world.secrets, name) == SECRET
    assert SECRET not in json.dumps(world.get("state")[1])


def test_read_dates_reaches_the_editor(world):
    hit = {"day": "3", "month": "5", "year": "2025"}
    status, answer = world.post("read-dates", {"hits": [hit], "months": []})
    assert (status, answer["ok"], answer["dates"]) == (200, True, ["2025-05-03"])


def test_backups_reach_the_logic(world):
    stamp = world.get("state")[1]["stamp"]
    assert world.get("backups")[1]["backups"] == []
    assert world.post("backup", {"comment": "one"}) == (200, {"ok": True})
    (made,) = world.get("backups")[1]["backups"]
    name = made["name"]
    save = {**SAVE, "stamp": stamp, "changes": {"times.active_days": 17}}
    assert world.post("save", save)[1]["ok"]
    status, compared = world.post("backup-compare", {"name": name})
    assert status == 200 and [c["key"] for c in compared["changes"]] == ["times.active_days"]
    restore = {"stamp": stamp, "name": name}
    assert world.post("restore", restore)[1]["reason"] == "changed_meanwhile"
    status, answer = world.post("restore", {**restore, "stamp": compared["stamp"]})
    assert (status, answer["ok"], answer["changed"]) == (200, True, ["times.active_days"])
    assert world.get("state")[1]["values"]["times.active_days"] != 17


def test_comment_with_markup_comes_as_plain_text(world):
    """Exactly as typed; that the page only shows text, `test_admin_static` checks."""
    comment = '<img src=x onerror="alert(1)"> & `x` {n}'
    world.post("backup", {"comment": comment})
    (made,) = world.get("backups")[1]["backups"]
    assert made["comment"] == comment
    change = {"name": made["name"], "comment": f"{comment}\n<b>"}
    answer = world.post("backup-comment", change)
    assert answer == (200, {"ok": True, "comment": f"{comment} <b>"})
    assert world.get("backups")[1]["backups"][0]["comment"] == f"{comment} <b>"


@pytest.mark.parametrize(
    ("path", "data"),
    [("backup-compare", {"name": "x"}), ("restore", {"stamp": "x", "name": "x"})],
)
def test_check_of_a_backup_counts_like_a_save(world, path, data):
    """It sets language and search path for a moment: an overview beside it is read again."""
    before = world.server._basis()
    assert world.post(path, data)[0] == 200
    assert world.server._basis() != before


def test_overview_is_the_one_of_the_logic(world):
    status, answer = world.get("overview")
    assert status == 200
    assert set(answer) == {"alive", "faults", "quota", "ai", "next_wake", "changes"}


def test_action_reaches_the_logic(world):
    for data, code in ((ACTION, "not_running"), ({**ACTION, "action": "run"}, "unknown_action")):
        status, answer = world.post("action", data)
        assert (status, _message(answer)["code"]) == (200, code)


@pytest.mark.parametrize(
    ("name", "data", "field"),
    [
        ("plan", {}, "changes"),
        ("plan", {"changes": []}, "changes"),
        ("plan", {"changes": None}, "changes"),
        ("plan", {"changes": {}, "more": 1}, "more"),
        ("save", {**SAVE, "stamp": 1}, "stamp"),
        ("save", {**SAVE, "changes": "x"}, "changes"),
        ("save", {**SAVE, "remove": "times.active_days"}, "remove"),
        ("save", {**SAVE, "remove": [["x"]]}, "remove"),
        ("save", {**SAVE, "reason": None}, "reason"),
        ("secret", {"name": ["A"], "value": "x"}, "name"),
        ("secret", {"name": "A", "value": 4711}, "value"),
        ("read-dates", {"hits": [], "months": "x"}, "months"),
        ("read-dates", {"hits": ["x"], "months": []}, "hits"),
        ("read-dates", {"hits": [{"day": 4711}], "months": []}, "hits"),
        ("backup", {"comment": 4711}, "comment"),
        ("backup-comment", {"name": ["x"], "comment": ""}, "name"),
        ("backup-compare", {"name": None}, "name"),
        ("restore", {"stamp": "", "name": 4711}, "name"),
        ("action", {**ACTION, "addon": 1}, "addon"),
        ("action", {**ACTION, "action": 1}, "action"),
        ("action", {**ACTION, "arguments": [1]}, "arguments"),
        ("action", {**ACTION, "confirmed": "yes"}, "confirmed"),
    ],
)
def test_wrong_type_is_a_message_and_never_reaches_the_logic(world, monkeypatch, name, data, field):
    monkeypatch.setattr(world.server, "admin", None)
    status, answer = world.post(name, data)
    message = _message(answer)
    assert (status, message["code"], message["key"]) == (400, "bad_request", field)
    assert "4711" not in message["detail"]


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"{",
        b"[]",
        b'"x"',
        b"\xff",
        b'{"changes": {"a": NaN}}',
        b'{"changes": {"a": "\\ud800"}}',
    ]
    + [b"[" * 200_000],
)
def test_broken_json_is_a_message(world, body):
    status, answer = world.post("plan", body)
    assert (status, _message(answer)["code"]) == (400, "bad_request")


@pytest.mark.parametrize(
    "value",
    ["1e999", "-1e999", "NaN", "Infinity", "-Infinity", "9" * 400]
    + ["[1e999]", '[{"a": 1e999}]', '{"a": {"b": [-1e999]}}', '[{"a": [NaN]}]'],
)
@pytest.mark.parametrize("key", ["read.series_similar", "storage.sources"])
def test_number_without_bounds_is_a_message_and_not_saved(world, key, value):
    """JSON knows no `Infinity`, but Python makes one of `1e999`; in the config it would keep the
    interface from showing anything."""
    stamp = world.get("state")[1]["stamp"]
    before = world.places.config.read_bytes()
    body = json.dumps({**SAVE, "stamp": stamp, "changes": {key: "VALUE"}})
    status, answer = world.post("save", body.replace('"VALUE"', value).encode())
    assert (status, _message(answer)["code"]) == (400, "bad_request")
    assert world.places.config.read_bytes() == before
    assert "values" in world.get("state")[1]


def test_only_json_of_a_bearable_size(world):
    key = world.server.key
    for kind in ("application/x-www-form-urlencoded", "text/plain", "application/jsonx"):
        status, _, text = world.request("POST", "/api/stop", "{}", key=key, Content_Type=kind)
        assert (status, _message(json.loads(text))["code"]) == (415, "not_json")
    kind = "application/json; charset=utf-8"
    assert world.request("POST", "/api/plan", "{}", key=key, Content_Type=kind)[0] == 400
    too_large = str(server.MAX_BODY + 1)
    for length, expected in (
        (too_large, (413, "too_large")),
        ("-1", (400, "bad_request")),
        ("x", (400, "bad_request")),
    ):
        status, _, text = world.request("POST", "/api/save", key=key, Content_Length=length)
        assert (status, _message(json.loads(text))["code"]) == expected
    assert world.thread.is_alive()


def test_unknown_paths_of_the_api(world):
    for method, path in (("GET", "/api/save"), ("GET", "/api/"), ("POST", "/api/state")):
        body = "{}" if method == "POST" else None
        status, _, text = world.request(method, path, body, key=world.server.key)
        assert (status, _message(json.loads(text))["code"]) == (404, "not_found")


def test_error_never_shows_a_traceback_or_secret(world, monkeypatch, caplog, capfd):
    def fails(error):
        def work(*_):
            raise error

        return work

    monkeypatch.setattr(world.server.admin, "secret", fails(ValueError(f"bad value {SECRET}")))
    status, answer = world.post("secret", {"name": "A", "value": SECRET})
    assert (status, _message(answer)["code"]) == (500, "aborted")
    assert _message(answer)["detail"] == "ValueError"

    monkeypatch.setattr(world.server.admin, "state", fails(domain.RunImpossible("memory is gone")))
    status, answer = world.get("state")
    assert (status, _message(answer)["detail"]) == (500, "RunImpossible: memory is gone")

    monkeypatch.setattr(overview, "read", fails(PermissionError(13, "Permission denied", SECRET)))
    status, answer = world.get("overview")
    assert (status, _message(answer)["detail"]) == (500, "PermissionError: Permission denied")

    monkeypatch.setattr(world.server.admin, "plan", lambda changes: {"a": object()})
    assert world.post("plan", {"changes": {}})[0] == 500

    out, err = capfd.readouterr()
    for text in (caplog.text, out, err):
        assert SECRET not in text and "Traceback" not in text
    assert "test_admin_server.py" in caplog.text  # where it happened


def test_a_browser_that_hangs_up_leaves_no_traceback(world, monkeypatch, capfd):
    held = Held({})
    monkeypatch.setattr(overview, "read", held)
    ended = threading.Event()
    monkeypatch.setattr(world.server, "shutdown_request", lambda request: ended.set())
    connection = socket.create_connection((server.HOST, world.server.port), AT_MOST_S)
    connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")
    head = (
        "GET /api/overview HTTP/1.0",
        f"Host: {server.HOST}:{world.server.port}",
        f"{server.KEY_HEADER}: {world.server.key}",
    )
    connection.sendall("\r\n".join((*head, "", "")).encode())
    assert held.begun.wait(AT_MOST_S)
    connection.close()
    held.go_on.set()
    assert ended.wait(AT_MOST_S)
    assert "Traceback" not in capfd.readouterr().err


# --- Overview beside the other requests ---------------------------------------------------------


def test_overview_blocks_nobody_and_is_read_only_once(world, monkeypatch):
    held = Held({"number": 1})
    monkeypatch.setattr(overview, "read", held)
    joined = threading.Event()
    result = server.futures.Future.result

    def noticed(self, *arguments):
        joined.set()
        return result(self, *arguments)

    first = Aside(world.get, "overview")
    assert held.begun.wait(AT_MOST_S)
    monkeypatch.setattr(server.futures.Future, "result", noticed)
    second = Aside(world.get, "overview")
    assert joined.wait(AT_MOST_S)  # it waits for the result of the first

    assert world.get("state")[0] == 200
    assert world.post("plan", {"changes": {}})[0] == 200
    held.go_on.set()
    assert first.result() == second.result() == (200, {"number": 1})
    assert held.calls == 1

    assert world.get("overview") == (200, {"number": 1})
    assert held.calls == 2  # the next one reads anew


def test_stop_does_not_wait_for_an_overview(world, monkeypatch):
    held = Held({})
    monkeypatch.setattr(overview, "read", held)
    waiting = Aside(world.get, "overview")
    assert held.begun.wait(AT_MOST_S)
    assert world.post("stop", {}) == (200, {"ok": True})
    assert world.ended()
    held.go_on.set()
    waiting.result()


@pytest.mark.parametrize("refused", [True, False])
def test_overview_beside_a_save_is_read_again(world, monkeypatch, refused):
    """Language and search path of the add-ons belong to the whole process: an overview during
    which something was saved, or refused only after both were set, does not count."""
    state = world.get("state")[1]
    assert state["language"] == "de"
    held = Held(catalog.language)
    monkeypatch.setattr(overview, "read", held)
    if refused:
        monkeypatch.setattr(
            logic, "_afterwards", lambda *_: catalog.use("es") or [{"code": "config_unusable"}]
        )
    waiting = Aside(world.get, "overview")
    assert held.begun.wait(AT_MOST_S)
    save = {**SAVE, "stamp": state["stamp"], "changes": {"language": "es"}}
    assert world.post("save", save)[1]["ok"] is not refused
    held.go_on.set()
    waiting.result()
    assert held.calls == 2


def test_overview_beside_a_change_from_outside_is_read_again(world, monkeypatch):
    held = Held({})
    monkeypatch.setattr(overview, "read", held)
    waiting = Aside(world.get, "overview")
    assert held.begun.wait(AT_MOST_S)
    world.places.config_change({"language": "es"})
    assert world.get("state")[1]["language"] == "es"
    held.go_on.set()
    waiting.result()
    assert held.calls == 2


class Observed:
    """The lock of the server; reports when someone has to wait for it."""

    def __init__(self, lock, waits):
        self._lock = lock
        self._waits = waits

    def __enter__(self):
        if not self._lock.acquire(blocking=False):
            self._waits()
            assert self._lock.acquire(timeout=AT_MOST_S)

    def __exit__(self, *_):
        self._lock.release()

    def locked(self):
        return self._lock.locked()


def test_overview_never_reads_the_config_during_the_last_check_of_a_save(world, monkeypatch):
    """Both set the search path of the add-ons: the check could miss one that is switched on."""
    stamp = world.get("state")[1]["stamp"]
    order = []
    begun, checking, arrived = threading.Event(), threading.Event(), threading.Event()
    real_read, real_round = overview.read, overview._round

    def read(*arguments):
        begun.set()
        assert checking.wait(AT_MOST_S)
        return real_read(*arguments)

    def round_(config):
        order.append("round")
        arrived.set()
        return real_round(config)

    def last_check(*_):
        order.append("check begins")
        checking.set()
        assert arrived.wait(AT_MOST_S)
        order.append("check ends")
        return []

    monkeypatch.setattr(overview, "read", read)
    monkeypatch.setattr(overview, "_round", round_)
    monkeypatch.setattr(logic, "_afterwards", last_check)
    world.server.lock = Observed(world.server.lock, arrived.set)
    waiting = Aside(world.get, "overview")
    assert begun.wait(AT_MOST_S)
    save = {**SAVE, "stamp": stamp, "changes": {"times.active_days": 17}}
    assert world.post("save", save)[1]["ok"]
    assert waiting.result()[0] == 200
    assert order[:3] == ["check begins", "check ends", "round"]


def test_slow_ledger_of_the_overview_does_not_block_a_save(world, monkeypatch):
    stamp = world.get("state")[1]["stamp"]
    held = Held(None)
    monkeypatch.setattr(overview, "_book", held)
    waiting = Aside(world.get, "overview")
    assert held.begun.wait(AT_MOST_S)
    save = {**SAVE, "stamp": stamp, "changes": {"times.active_days": 17}}
    assert world.post("save", save)[1]["ok"]
    held.go_on.set()
    assert waiting.result()[0] == 200


def test_overview_beside_changes_without_end_gives_up(world, monkeypatch):
    calls = []

    def read(*_):
        calls.append(1)
        if len(calls) < 10:
            world.places.config_change({"times": {"active_days": len(calls)}})
        return {}

    monkeypatch.setattr(overview, "read", read)
    status, answer = world.get("overview")
    assert (status, _message(answer)["code"]) == (500, "aborted")
    assert "changing" in _message(answer)["detail"] and len(calls) == server.OVERVIEW_TRIES


def test_one_action_after_the_other(world, monkeypatch):
    held = Held({})
    monkeypatch.setattr(world.server.admin, "plan", held)
    monkeypatch.setattr(world.server.admin, "secret", lambda *_: {"after": held.go_on.is_set()})
    first = Aside(world.post, "plan", {"changes": {}})
    assert held.begun.wait(AT_MOST_S)
    second = Aside(world.post, "secret", {"name": "A", "value": "x"})
    assert world.server.lock.locked()
    held.go_on.set()
    assert first.result()[0] == 200
    assert second.result() == (200, {"after": True})


class SilentMail:
    """A mail server on this computer that takes the connection and says nothing."""

    def __init__(self, world):
        self._listener = socket.create_server((server.HOST, 0))
        self._listener.settimeout(AT_MOST_S)
        self._taken = []
        account = {"host": server.HOST, "port": self._listener.getsockname()[1], "user": "u"}
        world.places.config_change(
            {
                "features": {"addons": ["questions", "mail"]},
                "mail": {
                    "whitelist": [{"identifier": "a@example.com", "name": "A"}],
                    "imap": {**account, "deadline_s": AT_MOST_S},
                    "smtp": {**account, "deadline_s": AT_MOST_S},
                },
            }
        )
        for name in ("GEHEIMCODE", "IMAP_PASS", "SMTP_PASS"):
            secret_store.set_value(world.secrets, name, SECRET)

    def wait(self):
        self._taken.append(self._listener.accept()[0])

    def close(self):
        """Every connection breaks off, also those still to come."""
        self._listener.close()
        for connection in self._taken:
            connection.close()


@pytest.fixture
def silent_mail(world):
    found = SilentMail(world)
    yield found
    found.close()


def test_hanging_connection_stops_nobody(world, silent_mail):
    action = Aside(world.post, "action", ACTION)
    silent_mail.wait()
    state = world.get("state")[1]
    assert not state.get("problem")
    assert world.post("plan", {"changes": {}})[1].get("problem") is None
    save = {**SAVE, "stamp": state["stamp"], "changes": {"times.active_days": 17}}
    assert world.post("save", save)[1]["ok"]
    status, answer = world.post("action", ACTION)
    assert status == 200 and _message(answer)["code"] == "action_running"
    silent_mail.close()
    status, answer = action.result()
    assert status == 200 and answer["ok"] is False and len(answer["lines"]) == 2
    assert SECRET not in json.dumps(answer)
    assert "lines" in world.post("action", ACTION)[1]  # the next one may run again


def test_save_beside_a_hanging_connection_is_not_lost_at_the_end(world, silent_mail, monkeypatch):
    order = []
    world.rerun(order)
    stamp = world.get("state")[1]["stamp"]
    action = Aside(world.post, "action", ACTION)
    silent_mail.wait()
    held, real = Held(None), world.server.admin.save
    monkeypatch.setattr(world.server.admin, "save", lambda *values: (held(), real(*values))[1])
    save = {**SAVE, "stamp": stamp, "changes": {"times.active_days": 17}}
    saving = Aside(world.post, "save", save)
    assert held.begun.wait(AT_MOST_S)
    assert world.post("stop", {})[0] == 200
    held.go_on.set()
    assert saving.result()[1]["ok"]  # while the action still hangs
    assert world.places.config_read()["times"]["active_days"] == 17 and order == []
    silent_mail.close()
    assert action.result()[1]["ok"] is False
    assert world.ended() and order == ["ended"]


# --- End ----------------------------------------------------------------------------------------


def test_stop_ends_the_server(world):
    assert world.post("stop", {}) == (200, {"ok": True})
    assert world.ended()


@pytest.mark.parametrize("name", ["save", "action"])
def test_who_is_being_answered_gets_the_answer_before_the_end(world, monkeypatch, name):
    order = []
    world.rerun(order)
    save = {**SAVE, "stamp": world.get("state")[1]["stamp"], "changes": {"times.active_days": 17}}
    monkeypatch.setattr(world.server.admin, "action", lambda *_: {"ok": True})
    done, at_the_end = threading.Event(), threading.Event()
    real_answer, real_wait = server._Request._answer, threading.Condition.wait_for

    def answer(self, *arguments):
        if self.path == f"/api/{name}":
            done.set()  # the logic has finished, the answer is not on its way yet
            assert at_the_end.wait(AT_MOST_S)
            order.append("answered")
        real_answer(self, *arguments)

    def wait_for(self, *arguments):
        at_the_end.set()
        return real_wait(self, *arguments)

    monkeypatch.setattr(server._Request, "_answer", answer)
    monkeypatch.setattr(threading.Condition, "wait_for", wait_for)
    waiting = Aside(world.post, name, save if name == "save" else ACTION)
    assert done.wait(AT_MOST_S)
    assert world.post("stop", {})[0] == 200
    assert world.ended()
    at_the_end.set()
    status, found = waiting.result()
    assert status == 200 and found["ok"]
    assert order == ["answered", "ended"]


@pytest.mark.parametrize("name", ["overview", "plan"])
def test_the_end_does_not_wait_forever(world, monkeypatch, caplog, name):
    order = []
    world.rerun(order)
    held = Held({})
    monkeypatch.setattr(overview, "read", held)
    monkeypatch.setattr(world.server.admin, "plan", held)
    monkeypatch.setattr(server, "END_WAIT_S", 0)
    monkeypatch.setattr(server, "OVERVIEW_END_WAIT_S", 0)
    call = (world.get, name) if name == "overview" else (world.post, name, {"changes": {}})
    waiting = Aside(*call)
    assert held.begun.wait(AT_MOST_S)
    assert world.post("stop", {})[0] == 200
    assert world.ended() and order == ["ended"]
    # nothing is lost with an overview; what a request to the logic did, nobody knows
    assert ("ended before" in caplog.text) is (name == "plan")
    held.go_on.set()
    waiting.result()


def test_overview_does_not_keep_the_page_alive(world, monkeypatch):
    monkeypatch.setattr(overview, "read", lambda *_: {})
    world.clock.sleep((IDLE_MIN - 1) * 60)
    assert world.get("overview")[0] == 200
    assert world.request("GET", "/")[0] == 403  # nor does someone without the key
    assert world.thread.is_alive()
    world.clock.sleep(2 * 60)
    assert world.ended()


def test_use_keeps_the_page_alive(world):
    for _ in range(3):
        world.clock.sleep((IDLE_MIN - 1) * 60)
        assert world.post("plan", {"changes": {}})[0] == 200
    world.clock.sleep((IDLE_MIN + 1) * 60)
    assert world.ended()


def test_idle_time_does_not_end_the_server_while_the_logic_works(world, monkeypatch):
    held = Held({})
    monkeypatch.setattr(world.server.admin, "plan", held)
    rounds = threading.Semaphore(0)
    actions = world.server.service_actions
    monkeypatch.setattr(world.server, "service_actions", lambda: (actions(), rounds.release()))
    waiting = Aside(world.post, "plan", {"changes": {}})
    assert held.begun.wait(AT_MOST_S)
    world.clock.sleep((IDLE_MIN + 1) * 60)
    for _ in range(3):  # looked at the idle time, and stays
        assert rounds.acquire(timeout=AT_MOST_S)
    held.go_on.set()
    assert waiting.result()[0] == 200
    assert world.get("state")[0] == 200


# --- Command ------------------------------------------------------------------------------------


@pytest.fixture
def served(monkeypatch):
    """`vbkb admin` without serving: the servers it would have run, and the opened addresses."""
    servers, opened = [], []
    monkeypatch.setattr(server.webbrowser, "open", opened.append)

    def forever(self, poll_interval=0.5):
        servers.append(self)
        raise KeyboardInterrupt

    monkeypatch.setattr(server.Server, "serve_forever", forever)
    return servers, opened


def test_admin_runs_without_any_addon(world, served, capsys):
    servers, opened = served
    world.places.config_change({"machine": {"admin_idle_min": 7}})
    config = str(world.places.config)
    assert cli.main(["admin", "--config", config]) == 0
    (page,) = servers
    out = capsys.readouterr().out
    assert opened == [page.address] and page.address in out and "7 Minuten" in out
    assert page.address.startswith("http://127.0.0.1:") and page.key in page.address
    assert page.idle_min == 7

    assert cli.main(["admin", "--no-browser", "--config", config]) == 0
    assert len(opened) == 1 and len({page.key for page in servers}) == 2


@pytest.mark.parametrize(
    ("change", "reason", "idle_min", "word"),
    [
        ({"machine": {"work_dir": "", "admin_idle_min": 7}}, "machine.work_dir", 7, "Verwaltung"),
        ({"language": "es", "times": {"tick_s": "x"}}, "times.tick_s", 30, "Administración"),
        ({"language": "xx", "machine": {"admin_idle_min": 7}}, "language", 7, "Administration"),
        ({"machine": {"admin_idle_min": 0}}, "machine.admin_idle_min", 30, "Verwaltung"),
        ("{", "not readable", 30, "Administration"),
        ("[]", "not readable", 30, "Administration"),
    ],
)
def test_admin_starts_with_an_unusable_config(
    world, served, capsys, change, reason, idle_min, word
):
    """The page is there to show the reason; what can be read still applies."""
    if isinstance(change, str):
        world.places.config_raw(change)
    else:
        world.places.config_change(change)
    catalog.use("en")
    assert cli.main(["admin", "--config", str(world.places.config)]) == 0
    servers, opened = served
    (page,) = servers
    out = capsys.readouterr().out
    assert opened == [page.address] and page.idle_min == idle_min
    (line,) = [line for line in out.splitlines() if reason in line]
    assert "Traceback" not in out and word in out
    assert page.admin.state().keys() == {"problem", "language", "texts"}


def test_admin_without_a_config_does_not_start(world, served, capsys):
    """A wrong path or a missing setup: only the terminal can say what to do."""
    world.places.config_raw(None)
    assert cli.main(["admin", "--config", str(world.places.config)]) == 1
    assert f"The config is missing: {world.places.config}" in capsys.readouterr().out
    assert served == ([], [])


def test_corrected_config_shows_with_the_next_request(world):
    good = world.places.config.read_text(encoding="utf-8")
    world.places.config_raw("{")
    status, state = world.get("state")
    assert status == 200 and set(state) == {"problem", "language", "texts"}
    assert world.page()[0] == 200
    assert world.get("overview")[1]["quota"]["problem"]["code"] == "config_unusable"
    world.places.config_raw(good)
    assert "values" in world.get("state")[1]


def test_admin_with_a_taken_port(world, served, capsys):
    config = str(world.places.config)
    for port in (str(world.server.port), "70000", "-1"):
        assert cli.main(["admin", "--port", port, "--config", config]) == 2
        assert f"port {port} cannot be used" in capsys.readouterr().err
    assert cli.main(["admin", "--port", "x"]) == 2
    assert served == ([], [])
