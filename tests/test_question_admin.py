"""Add-on `questions`, administration page (`vbkb admin`): a page in the browser on 127.0.0.1 for
the channels — settings, secrets (only set, never shown), check, read pointer, look up and
release. Against a real server on a free port and the Telegram stand-in, no real network.
"""

import http.client
import json
import threading
import urllib.parse

import pytest

from tests.environment.telegram_replace import BOT_NAME, KEY
from tests.environment.telegram_world import BOSS, FOREIGN, TelegramWorld
from vbkb import domain
from vbkb.addons import questions
from vbkb.addons.questions import admin, admin_page, state
from vbkb.base import catalog
from vbkb.config import module_directory, secret_store, write
from vbkb.storage import ledger


@pytest.fixture
def world(tmp_path, monkeypatch):
    world = TelegramWorld.create(tmp_path, monkeypatch)
    yield world
    ledger.close(ledger.open_ledger(world.locations.log_folder))


@pytest.fixture
def running(world):
    page = admin.Admin(world.locations.config)
    thread = threading.Thread(target=page.server.serve_forever, daemon=True)
    thread.start()
    yield page
    page.server.shutdown()
    page.server.server_close()


def _request(page, method, path, form=None, *, host=None, origin=None, key=True):
    connection = http.client.HTTPConnection(admin.HOST, page.port, timeout=10)
    head = {"Host": host or f"{admin.HOST}:{page.port}"}
    if origin is not None:
        head["Origin"] = origin
    body = None
    if method == "POST":
        values = {**({"k": page.key} if key else {}), **(form or {})}
        body = urllib.parse.urlencode(values, doseq=True)
        head["Content-Type"] = "application/x-www-form-urlencoded"
    elif key:
        path += ("&" if "?" in path else "?") + "k=" + urllib.parse.quote(page.key)
    connection.request(method, path, body=body, headers=head)
    answer = connection.getresponse()
    return answer.status, dict(answer.getheaders()), answer.read().decode("utf-8")


def _page(page, tab="telegram"):
    status, _, text = _request(page, "GET", f"/?tab={tab}")
    assert status == 200
    return text


def _post(page, path, form):
    status, head, _ = _request(page, "POST", path, {"channel": "telegram", **form})
    assert status == 303 and head["Location"].startswith("/?k=")
    return _page(page)


def _config(world):
    return json.loads(world.locations.config.read_text(encoding="utf-8"))


# --- Page and protection --------------------------------------------------------------------------


def test_page_shows_the_channel_with_its_settings_and_secret_state(running):
    text = _page(running)
    assert "telegram.whitelist" in text and "telegram.deadline_s" in text
    assert "TELEGRAM_TOKEN" in text and "gesetzt" in text
    assert KEY not in text  # never the value
    assert "<script" not in text.lower()


def test_without_key_wrong_host_or_foreign_origin_no_access(running):
    assert _request(running, "GET", "/", key=False)[0] == 403
    assert _request(running, "GET", "/", host=f"example.org:{running.port}")[0] == 403
    status = _request(
        running, "POST", "/save", {"channel": "telegram"}, origin="http://example.org"
    )[0]
    assert status == 403
    assert _request(running, "GET", "/", host=f"localhost:{running.port}")[0] == 200


def test_security_headers_forbid_scripts_and_frames(running):
    _, head, _ = _request(running, "GET", "/")
    assert "default-src 'none'" in head["Content-Security-Policy"]
    assert head["X-Frame-Options"] == "DENY"


def test_without_channel_only_a_hint(world, tmp_path):
    world.a_places({"features": {"addons": ["questions"]}})
    page = admin.Admin(world.locations.config)
    try:
        loaded = page.load()
        assert page.channels(loaded) == []
        assert "Kein Kanal" in admin_page.page([], "", "k", "s", None, None, 30)
    finally:
        page.server.server_close()


# --- Saving -------------------------------------------------------------------------------------


def test_saving_adds_a_sender_and_writes_the_change_log(running, world):
    text = _post(
        running,
        "/save",
        {
            "stamp": running.stamp(),
            "n:telegram.whitelist": "5",
            "o:telegram.whitelist:0:identifier": str(BOSS),
            "o:telegram.whitelist:0:name": "Chef",
            "o:telegram.whitelist:1:identifier": "4712",
            "o:telegram.whitelist:1:name": "Zweite",
            "o:telegram.whitelist:2:identifier": "555",
            "o:telegram.whitelist:2:name": "Neu",
        },
    )
    assert "Gespeichert: telegram.whitelist" in text
    items = _config(world)["telegram"]["whitelist"]
    assert {"identifier": "555", "name": "Neu"} in items and len(items) == 3
    log = (world.locations.config.parent / write.CHANGE_LOG).read_text(encoding="utf-8")
    assert "telegram.whitelist" in log and "Verwaltungsseite" in log


def test_removing_a_row_and_an_unchanged_form(running, world):
    form = {
        "stamp": running.stamp(),
        "n:telegram.whitelist": "2",
        "o:telegram.whitelist:0:identifier": str(BOSS),
        "o:telegram.whitelist:0:name": "Chef",
        "o:telegram.whitelist:1:identifier": "4712",
        "o:telegram.whitelist:1:name": "Zweite",
        "o:telegram.whitelist:1:-": "1",
    }
    _post(running, "/save", form)
    assert _config(world)["telegram"]["whitelist"] == [{"identifier": str(BOSS), "name": "Chef"}]
    form = {**form, "stamp": running.stamp()}
    assert "Keine Änderung" in _post(running, "/save", form)


def test_changed_file_in_between_saves_nothing(running, world):
    before = world.locations.config.read_bytes()
    text = _post(running, "/save", {"stamp": "old", "v:telegram.deadline_s": "99"})
    assert "inzwischen geändert" in text
    assert world.locations.config.read_bytes() == before


def test_wrong_value_saves_nothing(running, world):
    before = world.locations.config.read_bytes()
    text = _post(running, "/save", {"stamp": running.stamp(), "v:telegram.deadline_s": "viele"})
    assert "Nichts gespeichert" in text and "telegram.deadline_s" in text
    text = _post(running, "/save", {"stamp": running.stamp(), "v:telegram.deadline_s": "0"})
    assert "Nichts gespeichert" in text
    assert world.locations.config.read_bytes() == before


# --- Secrets ------------------------------------------------------------------------------------


def test_secret_is_written_and_never_shown(running, world):
    text = _post(running, "/secret", {"name": "TELEGRAM_TOKEN", "value": "123:neu"})
    assert "TELEGRAM_TOKEN gesetzt" in text and "123:neu" not in text
    assert secret_store.value(world.secrets_file, "TELEGRAM_TOKEN") == "123:neu"


def test_foreign_or_empty_secret_is_not_set(running, world):
    text = _post(running, "/secret", {"name": "IMAP_PASS", "value": "x"})
    assert "gehört nicht zu diesem Kanal" in text
    text = _post(running, "/secret", {"name": "TELEGRAM_TOKEN", "value": "  "})
    assert secret_store.value(world.secrets_file, "TELEGRAM_TOKEN") == KEY


# --- Actions ------------------------------------------------------------------------------------


def test_check_shows_the_name_of_the_bot(running):
    assert BOT_NAME in _post(running, "/check", {})


def test_read_pointer_only_after_confirmation(running, world):
    world.telegram.text("old", number=7, date=1_800_000_000)
    text = _post(running, "/read-pointer", {})
    assert "unbeantwortet" in text and "Ja, anlegen" in text
    assert "Ja, anlegen" not in _post(running, "/read-pointer", {"cancel": "1"})
    _post(running, "/read-pointer", {})
    text = _post(running, "/read-pointer", {"confirmed": "1"})
    assert "angelegt" in text


def test_look_up_and_release_an_unknown_sender(running, world):
    world.telegram.text("hallo", from_=FOREIGN, name="fremd", number=3)
    text = _post(running, "/look-up", {})
    assert str(FOREIGN) in text
    assert [u.identifier for u in state.unknown(world.locations.log_folder, "telegram")] == [
        str(FOREIGN)
    ]
    text = _post(running, "/release", {"identifier": str(FOREIGN), "name": "Neuer"})
    assert "freigeschaltet" in text and "AI disabled" not in text  # only the channel's lines
    assert {"identifier": str(FOREIGN), "name": "Neuer"} in _config(world)["telegram"]["whitelist"]
    assert state.unknown(world.locations.log_folder, "telegram") == []


def test_stop_ends_the_server(world):
    page = admin.Admin(world.locations.config)
    thread = threading.Thread(target=page.server.serve_forever, daemon=True)
    thread.start()
    status, _, text = _request(page, "POST", "/stop", {})
    assert status == 200 and "beendet" in text
    thread.join(5)
    assert not thread.is_alive()
    page.server.server_close()


# --- Form values --------------------------------------------------------------------------------


def _s(key, kind, default=None, **further):
    return domain.AddonSettings(key=key, type=kind, default=default, **further)


@pytest.mark.parametrize("language", ["de", "en", "en_gb", "es"])
def test_help_comes_from_the_language_file(language, capsys):
    """`vbkb admin --help`: description and option help in the set language."""
    catalog.use(language)
    assert admin.main(["--help"]) == 0
    out = "".join(capsys.readouterr().out.split())  # argparse wraps the lines
    texts = questions.wording.CATALOG.per_language[language]
    for key in ("help", "show_help", "no_browser", "port", "config"):
        assert "".join(texts[f"questions.cli.admin.{key}"].split()) in out
    catalog.use("en")


def test_form_values_by_type():
    catalog.use("de")
    settings = (
        _s("x.on", "switch", True),
        _s("x.count", "figure", 1),
        _s("x.lines", "list", []),
        _s("x.word", "text", ""),
        _s("x.absent", "text", ""),
    )
    form = {
        "s:x.on": ["1"],
        "v:x.count": [" 5 "],
        "v:x.lines": ["a\n\n b \n"],
        "v:x.word": [" Wort "],
    }
    values, errors = admin_page.values_from_form(settings, form)
    assert values == {"x.on": False, "x.count": 5, "x.lines": ["a", "b"], "x.word": "Wort"}
    assert errors == []
    values, errors = admin_page.values_from_form(settings, {"v:x.count": ["fünf"]})
    assert values == {} and errors == ["x.count: keine Zahl: fünf"]


def test_idle_setting_and_command_are_registered():
    assert admin.IDLE in {s.key for s in questions.SETTINGS}
    assert set(questions.COMMANDS) == {"admin"}


# --- Extension point: secrets -------------------------------------------------------------------


def test_secrets_at_the_extension_point_need_name_and_text_key():
    texts = catalog.Catalog(de={"a.secret": "x"}, en={"a.secret": "y"})
    assert module_directory._secrets({"A_PASS": "a.secret"}, texts) == (("A_PASS", "a.secret"),)
    assert "not a secret name" in module_directory._secrets({"a_pass": "a.secret"}, texts)
    assert "missing" in module_directory._secrets({"A_PASS": "a.other"}, texts)
    assert "needs a text key" in module_directory._secrets({"A_PASS": "a.secret"}, None)
    assert "not a mapping" in module_directory._secrets(["A_PASS"], texts)


def test_channels_bring_their_secrets(world):
    _, directory = module_directory.read(module_directory.settings.start(world.locations.config))
    (telegram,) = [a for a in directory.addons if a.name == "telegram"]
    assert telegram.secrets == (("TELEGRAM_TOKEN", "telegram.secret.key"),)
