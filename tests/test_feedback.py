"""Tests for `tasks.feedback`: entries in the notice board for requests.

The requests really lie in the inbox, the entries in the notice folder; the clock is
passed in.
"""

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.base import processes
from vbkb.config import locations, settings
from vbkb.storage import inbox, notice_folder
from vbkb.tasks import feedback as fb

DEEP_SCAN = domain.RequestType.DEEP_SCAN
HUB = domain.RequestType.HUB
NOW = datetime(2030, 6, 3, 10, 0, 0)
SLOT_A = "PC-07_meier"
SLOT_B = "PC-08_huber"
SEVEN_DAYS = timedelta(days=7)


def _round(tmp_path: Path, **notices) -> settings.Settings:
    location = test_locations.fresh_locations(
        tmp_path / "locations",
        config={"features": {"notices": {"enabled": True, **notices}}},
        example=False,
    )
    return settings.for_round(settings.start(location.config))


@pytest.fixture
def round_(tmp_path: Path) -> settings.Settings:
    return _round(tmp_path)


@pytest.fixture
def target(round_) -> fb.Target:
    formed = fb.target(round_, service=True)
    assert formed is not None
    return formed


def _box(round_) -> Path:
    box = locations.compose(round_).inbox
    (box / "hub").mkdir(parents=True, exist_ok=True)
    return box


def _request(round_, kind=DEEP_SCAN, case="4779", slot: str | None = SLOT_A) -> domain.Request:
    """Puts the request into the inbox and returns it as the inbox reads it."""
    box = _box(round_)
    content = {"case": case, "type": kind.value, "time": "2030-06-03T09:50:00"}
    if slot:
        content |= {"computer": slot.split("_")[0], "identifier": slot}
    folder = box / "hub" if kind is HUB else box
    (folder / f"{case}.json").write_text(json.dumps(content), encoding="utf-8")
    return next(a for a in inbox.requests(box, kind) if a.case == case)


def _entry(target: fb.Target, slot=SLOT_A, kind=DEEP_SCAN, case="4779") -> dict:
    file = target.folder / slot / f"anf-{kind.value}-{case}.json"
    return json.loads(file.read_text(encoding="utf-8"))


def _gives_it(target: fb.Target, slot=SLOT_A, kind=DEEP_SCAN, case="4779") -> bool:
    return (target.folder / slot / f"anf-{kind.value}-{case}.json").is_file()


def _location(moment: str) -> datetime:
    time = datetime.fromisoformat(moment)
    assert time.tzinfo is not None  # with zone
    return time.astimezone().replace(tzinfo=None)


def _tick(target, round_, now=NOW, active=None, retain=SEVEN_DAYS) -> fb.Tick:
    return fb.tick(
        target,
        inbox_location=locations.compose(round_).inbox,
        now=now,
        active=active or {},
        retain=retain,
    )


# --- Target ------------------------------------------------------------------------------------


def test_without_feature_there_is_no_target_and_nothing_arises(tmp_path):
    """Off means off — no entry, no folder."""
    location = test_locations.fresh_locations(tmp_path / "locations", example=False)
    round_ = settings.for_round(settings.start(location.config))
    request = _request(round_)

    assert fb.target(round_, service=True) is None
    assert fb.notify(None, request, fb.State.WAIT, now=NOW) == 0
    assert _tick(None, round_) == fb.Tick()
    assert not (locations.compose(round_).inbox / "_notices").exists()


def test_target_by_the_config(round_, target):
    assert target.folder == locations.compose(round_).inbox / "_notices"
    assert target.sender == "Scan-Rechner"
    assert target.valid == timedelta(minutes=15)  # three ticks
    assert target.wait is True
    assert fb.target(round_, service=False).wait is False


_SAVING = {"rest_days": [0, 1, 2, 3, 4, 5, 6], "tick_s": 300, "wake_every_h": 2}
_NEVER = {"wake_every_h": 0, "wake_free_day_every_h": 0, "wake_night_every_h": 0}


def _round_with_times(tmp_path: Path, times: dict) -> settings.Settings:
    location = test_locations.fresh_locations(
        tmp_path / "locations",
        config={"features": {"notices": {"enabled": True}}, "times": times},
        example=False,
    )
    return settings.for_round(settings.start(location.config))


@pytest.mark.parametrize(
    ("times", "wake_set_up", "minutes"),
    [
        (_SAVING, True, 90 + 15),  # 08:30 to the wake time 10:00, plus three ticks
        (_SAVING, False, 15),  # nothing wakes the machine
        ({**_SAVING, **_NEVER}, True, 15),  # no wake time planned
        ({"rest_days": [5, 6], "tick_s": 300}, True, 15),  # continuous operation
    ],
)
def test_validity_reaches_over_the_planned_sleep(
    tmp_path, monkeypatch, times, wake_set_up, minutes
):
    monkeypatch.setattr(processes, "wake_set_up", lambda: wake_set_up)
    round_ = _round_with_times(tmp_path, times)
    target = fb.target(round_, service=True, now=datetime(2030, 6, 3, 8, 30))
    assert target.valid == timedelta(minutes=minutes)


def test_last_tick_before_the_sleep_is_valid_at_the_next_wake(tmp_path, monkeypatch):
    """The last entry before the machine falls asleep (12:03) is still valid when it is woken at
    14:00, and for three ticks after that, in which the service renews it."""
    monkeypatch.setattr(processes, "wake_set_up", lambda: True)
    round_ = _round_with_times(tmp_path, _SAVING)
    _request(round_)
    asleep = datetime(2030, 6, 3, 12, 3)
    target = fb.target(round_, service=True, now=asleep)
    assert _tick(target, round_, asleep).backfill == 1
    assert _location(_entry(target)["gueltig_bis"]) == datetime(2030, 6, 3, 14, 15)


@pytest.mark.parametrize(
    ("asleep", "wake"),
    [
        (datetime(2027, 3, 27, 22, 5), datetime(2027, 3, 28, 4, 0)),  # an hour less
        (datetime(2026, 10, 24, 22, 5), datetime(2026, 10, 25, 4, 0)),  # an hour more
    ],
)
def test_validity_over_the_change_of_summer_time(tmp_path, monkeypatch, asleep, wake):
    """The entry expires exactly three ticks after the wake time, also in the nights of the
    change."""
    if wake.timestamp() - asleep.timestamp() == (wake - asleep).total_seconds():
        pytest.skip("the local zone has no change of summer time")
    monkeypatch.setattr(processes, "wake_set_up", lambda: True)
    round_ = _round_with_times(tmp_path, _SAVING)
    request = _request(round_)
    target = fb.target(round_, service=True, now=asleep)
    fb.notify(target, request, fb.State.WAIT, now=asleep)
    assert _location(_entry(target)["gueltig_bis"]) == wake + timedelta(minutes=15)


def test_sender_from_catalog(tmp_path):
    """Default empty: the sender comes from the language file of the set language."""
    for language, sender in (("de", "Scan-Rechner"), ("en", "Scan computer")):
        location = test_locations.fresh_locations(
            tmp_path / language,
            config={"language": language, "features": {"notices": {"enabled": True}}},
            example=False,
        )
        round_ = settings.for_round(settings.start(location.config))
        assert fb.target(round_, service=True).sender == sender


def test_target_with_own_folder_and_sender(tmp_path):
    round_ = _round(tmp_path, folder="Fenster", sender="Halle 2")
    target = fb.target(round_, service=True)
    assert target.folder == locations.compose(round_).inbox / "Fenster"
    assert target.sender == "Halle 2"


# --- Wording of the entries --------------------------------------------------------------------


def test_waiting_carries_expiry_time_and_is_a_notice(round_, target):
    request = _request(round_)
    assert fb.notify(target, request, fb.State.WAIT, now=NOW) == 1
    entry = _entry(target)
    assert entry["art"] == "meldung"
    assert entry["titel"] == "Tiefenscan 4779 angefordert · wartet"
    assert entry["absender"] == "Scan-Rechner"
    assert _location(entry["zeit"]) == NOW
    assert _location(entry["gueltig_bis"]) == NOW + timedelta(minutes=15)


def test_running_names_the_start_done_has_no_expiry(round_, target):
    """ "läuft · seit 10:02", then "fertig" with count and without expiry time."""
    request = _request(round_)
    begin = datetime(2030, 6, 3, 10, 2)
    fb.notify(target, request, fb.State.RUNNING, now=begin)
    assert _entry(target)["titel"] == "Tiefenscan 4779 läuft · seit 10:02"
    assert "gueltig_bis" in _entry(target)

    fb.notify(target, request, fb.State.FINISHED, now=NOW, count=213)
    finished = _entry(target)
    assert finished["art"] == "hinweis"
    assert finished["titel"] == "Tiefenscan 4779 fertig"
    assert "213 Dokumente" in finished["text"]
    assert "gueltig_bis" not in finished


def test_done_without_new_documents_says_already_complete(round_, target):
    fb.notify(target, _request(round_), fb.State.FINISHED, now=NOW, count=0)
    assert "vollständig eingelesen" in _entry(target)["text"]


def test_not_found_and_error(round_, target):
    """ "gibt es nicht" without expiry; the error with hint and technical reason."""
    request = _request(round_, case="9999")
    fb.notify(target, request, fb.State.NOT_FIND, now=NOW)
    entry = _entry(target, case="9999")
    assert entry["titel"] == "Tiefenscan 9999 nicht möglich"
    assert "gibt es nicht" in entry["text"]
    assert "gueltig_bis" not in entry

    fb.notify(target, request, fb.State.ERROR, now=NOW, reason="PDF kaputt")
    text = _entry(target, case="9999")["text"]
    assert "Bitte den Administrator informieren." in text
    assert "(Technisch: PDF kaputt)" in text


def test_a_long_reason_is_shortened(round_, target):
    fb.notify(target, _request(round_), fb.State.ERROR, now=NOW, reason="x" * 500)
    text = _entry(target)["text"]
    assert len(text) < 400
    assert "…" in text


def test_several_folders_names_them_by_name(round_, target):
    """Title "Mehrere Ordner", all names in the text, without placeholder and expiry."""
    for kind in (DEEP_SCAN, HUB):
        request = _request(round_, kind=kind, case="1370")
        fb.notify(
            target,
            request,
            fb.State.SEVERAL,
            now=NOW,
            folder=["1370 A", "1370 B", "1370 C"],
        )
        entry = _entry(target, kind=kind, case="1370")
        assert entry["titel"] == "Mehrere Ordner"
        assert entry["text"] == (
            "Zu 1370 gibt es mehrere Ordner: 1370 A, 1370 B, 1370 C — bitte genauer angeben."
        )
        assert entry["art"] == "hinweis"
        assert "{" not in entry["text"]


def test_switched_off_names_the_word(round_, target):
    for kind, title in ((DEEP_SCAN, "Tiefenscan 4779"), (HUB, "Akte 4779")):
        fb.notify(target, _request(round_, kind=kind), fb.State.DISABLED, now=NOW)
        entry = _entry(target, kind=kind)
        assert entry["titel"] == f"{title} nicht möglich"
        assert "abgeschaltet" in entry["text"]


def test_dossier_levels(round_, target):
    request = _request(round_, kind=HUB)
    expected = {
        fb.State.WAIT: ("Akte 4779 wird aufbereitet · wartet", "meldung"),
        fb.State.RUNNING: ("Akte 4779 wird aufbereitet · läuft seit 10:00", "meldung"),
        fb.State.FINISHED: ("Akte 4779 ist aufbereitet", "hinweis"),
        fb.State.EMPTY: ("Akte 4779 ist noch leer", "hinweis"),
    }
    for state, (title, kind) in expected.items():
        fb.notify(target, request, state, now=NOW)
        entry = _entry(target, kind=HUB)
        assert (entry["titel"], entry["art"]) == (title, kind)
        assert ("gueltig_bis" in entry) == (kind == "meldung")


def test_empty_exists_only_for_the_dossier(round_, target):
    with pytest.raises(ValueError):
        fb.notify(target, _request(round_), fb.State.EMPTY, now=NOW)


# --- Dossier waits for the AI ------------------------------------------------------------------


def test_quota_with_time_of_day_today_and_on_another_day(round_, target):
    """ "… wartet auf KI-Kontingent bis 10:00" today, "bis Do 10:00" on another
    day; text "Geht dann von selbst weiter. Sie müssen nichts tun.", waiting."""
    request = _request(round_, kind=HUB)
    today = NOW.replace(hour=14)
    fb.notify(target, request, fb.State.QUOTA, now=NOW, until=today)
    entry = _entry(target, kind=HUB)
    assert entry["titel"] == "Akte 4779 · wartet auf KI-Kontingent bis 14:00"
    assert entry["text"] == "Geht dann von selbst weiter. Sie müssen nichts tun."
    assert entry["art"] == "meldung"
    assert _location(entry["gueltig_bis"]) == NOW + timedelta(minutes=15)
    assert "nicht erreichbar" not in entry["titel"]

    thursday = datetime(2030, 6, 6, 10, 0)  # NOW is Monday
    fb.notify(target, request, fb.State.QUOTA, now=NOW, until=thursday)
    assert _entry(target, kind=HUB)["titel"] == "Akte 4779 · wartet auf KI-Kontingent bis Do 10:00"


def test_quota_stays_on_renewal(round_, target):
    """The tick renews only the expiry time, not the text; without time of day without "bis"."""
    request = _request(round_, kind=HUB)
    fb.notify(target, request, fb.State.QUOTA, now=NOW)
    beforehand = _entry(target, kind=HUB)
    assert beforehand["titel"] == "Akte 4779 · wartet auf KI-Kontingent"
    for minutes in (5, 10, 30):
        later = NOW + timedelta(minutes=minutes)
        assert _tick(target, round_, later).renew == 1
        entry = _entry(target, kind=HUB)
        assert (entry["titel"], entry["text"]) == (beforehand["titel"], beforehand["text"])
        assert _location(entry["gueltig_bis"]) == later + timedelta(minutes=15)


def test_ai_unreachable_and_switched_off_wait_with_expiry(round_, target):
    """ "KI gerade nicht erreichbar" (notice) and "KI abgeschaltet"
    (fault) wait with expiry time; the request stays."""
    request = _request(round_, kind=HUB)
    fb.notify(target, request, fb.State.NOT_REACHABLE, now=NOW)
    entry = _entry(target, kind=HUB)
    assert entry["titel"] == "Akte 4779 · wartet, KI gerade nicht erreichbar"
    assert (entry["art"], "gueltig_bis" in entry) == ("meldung", True)

    fb.notify(target, request, fb.State.AI_FROM, now=NOW)
    entry = _entry(target, kind=HUB)
    assert entry["titel"] == "Akte 4779 · wartet, KI abgeschaltet (Störung)"
    assert "Administrator" in entry["text"]
    assert (entry["art"], "gueltig_bis" in entry) == ("stoerung", True)
    assert inbox.requests(locations.compose(round_).inbox, HUB) == [request]


def test_signed_off_is_fault_with_instructions_and_account(round_, target):
    """Kind fault with expiry, "abgemeldet" in the title, instructions in the
    text; the confirmation only with a registered account."""
    request = _request(round_, kind=HUB)
    fb.notify(target, request, fb.State.LOGOUT, now=NOW, account="ki@firma.test")
    entry = _entry(target, kind=HUB)
    assert entry["art"] == "stoerung" and "gueltig_bis" in entry
    assert "abgemeldet" in entry["titel"]
    assert "Wie melde ich den Scan-Rechner neu an?" in entry["text"]
    assert "Die Bestätigung kommt an ki@firma.test." in entry["text"]

    fb.notify(target, request, fb.State.LOGOUT, now=NOW)
    assert "Bestätigung" not in _entry(target, kind=HUB)["text"]


def test_ai_waiting_ones_stay_on_the_tick_and_without_service_there_are_none(round_, target):
    """Fault entries too are waiting: the tick renews them; without service none."""
    request = _request(round_, kind=HUB)
    fb.notify(target, request, fb.State.AI_FROM, now=NOW)
    assert _tick(target, round_, NOW + timedelta(minutes=5)).renew == 1
    assert _entry(target, kind=HUB)["art"] == "stoerung"
    without = fb.target(round_, service=False)
    for state in (fb.State.QUOTA, fb.State.NOT_REACHABLE, fb.State.LOGOUT):
        assert fb.notify(without, request, state, now=NOW) == 0


def test_ai_waiting_reasons_exist_only_for_the_dossier(round_, target):
    for state in (fb.State.QUOTA, fb.State.NOT_REACHABLE, fb.State.AI_FROM):
        with pytest.raises(ValueError):
            fb.notify(target, _request(round_), state, now=NOW)


def test_dossier_not_possible_names_cause_and_administrator(round_, target):
    """From the line of the dossier becomes "Die KI hat die Akte zweimal nicht
    geschafft — <Ursache>." with the administrator, without "VectorBrain"; a result without
    expiry."""
    request = _request(round_, kind=HUB)
    line = (
        "Nicht möglich: Akte am 03.06. zweimal nicht aufbereitet — die KI hat zu lange gebraucht."
    )
    fb.notify(target, request, fb.State.ERROR, now=NOW, reason=line)
    entry = _entry(target, kind=HUB)
    assert entry["titel"] == "Akte 4779 nicht möglich"
    assert entry["text"].startswith(
        "Die KI hat die Akte zweimal nicht geschafft — die KI hat zu lange gebraucht."
    )
    assert "Administrator" in entry["text"]
    assert "VectorBrain" not in entry["text"]
    assert entry["text"].endswith(f"In der Akte steht: {line}")  # same line as the dossier
    assert (entry["art"], "gueltig_bis" in entry) == ("hinweis", False)


def test_dossier_not_possible_without_reason_without_gap_and_with_technical(round_, target):
    """Without reason no placeholder and no " — ."; another reason stays technical."""
    request = _request(round_, kind=HUB)
    fb.notify(target, request, fb.State.ERROR, now=NOW)
    text = _entry(target, kind=HUB)["text"]
    assert " — ." not in text and "{" not in text and "()" not in text
    assert "Administrator" in text

    fb.notify(target, request, fb.State.ERROR, now=NOW, reason="Netz weg")
    assert "(Technisch: Netz weg)" in _entry(target, kind=HUB)["text"]


# --- Who gets the entry ------------------------------------------------------------------------


def test_two_waiting_ones_both_get_the_result(round_, target):
    """Two workstations, one task — both entries show "fertig"."""
    request = _request(round_, slot=SLOT_B)
    second = _request(round_, slot=SLOT_A)
    fb.notify(target, second, fb.State.WAIT, now=NOW)  # the skill of A has created it
    fb.notify(target, request, fb.State.WAIT, now=NOW)  # that of B

    count = fb.notify(target, request, fb.State.FINISHED, now=NOW, count=5)

    assert count == 2
    for slot in (SLOT_A, SLOT_B):
        assert _entry(target, slot=slot)["titel"] == "Tiefenscan 4779 fertig"


def test_an_old_result_of_an_uninvolved_one_stays(round_, target):
    """Whoever has only a result from yesterday and is not waiting does not get the new one."""
    yesterday = _request(round_, slot="PC-09_alt")
    fb.notify(target, yesterday, fb.State.FINISHED, now=NOW - timedelta(days=1), count=7)
    old = _entry(target, slot="PC-09_alt")

    waiting = _request(round_, slot=SLOT_A)
    fb.notify(target, waiting, fb.State.WAIT, now=NOW)
    fb.notify(target, waiting, fb.State.FINISHED, now=NOW, count=0)

    assert _entry(target, slot="PC-09_alt") == old
    assert "vollständig eingelesen" in _entry(target)["text"]


def test_missing_entry_is_created_from_the_task(round_, target):
    """The skill created nothing; "läuft" creates "Tiefenscan 4779 läuft · seit 09:00"."""
    request = _request(round_)
    assert not _gives_it(target)
    fb.notify(target, request, fb.State.RUNNING, now=datetime(2030, 6, 3, 9, 0))
    assert _entry(target)["titel"] == "Tiefenscan 4779 läuft · seit 09:00"


def test_without_workstation_in_the_task_there_is_no_entry(round_, target):
    broken = _request(round_, slot=None)
    assert fb.notify(target, broken, fb.State.FINISHED, now=NOW, count=1) == 0
    assert not target.folder.exists()


def test_without_service_only_results(round_):
    """Without a running service no waiting entries arise, only results."""
    target = fb.target(round_, service=False)
    request = _request(round_)
    assert fb.notify(target, request, fb.State.WAIT, now=NOW) == 0
    assert fb.notify(target, request, fb.State.RUNNING, now=NOW) == 0
    assert not _gives_it(target)
    assert fb.notify(target, request, fb.State.FINISHED, now=NOW, count=3) == 1
    assert _gives_it(target)


def test_result_is_there_and_the_request_stays(round_, target):
    """The result is written without acknowledging; only afterwards the caller acknowledges."""
    request = _request(round_)
    fb.notify(target, request, fb.State.FINISHED, now=NOW, count=2)
    box = locations.compose(round_).inbox
    assert inbox.requests(box, DEEP_SCAN) == [request]
    assert _entry(target)["titel"] == "Tiefenscan 4779 fertig"


def test_a_case_that_cannot_be_a_file_name_gets_no_entry(round_, target):
    request = domain.Request(file="x.json", type=DEEP_SCAN, case="a/b", workplace=SLOT_A)
    assert fb.notify(target, request, fb.State.FINISHED, now=NOW, count=1) == 0


# --- Heartbeat block ---------------------------------------------------------------------------


def test_target_from_the_heartbeat(tmp_path):
    """Only a block with `an: true` gives a target, at the folder named there."""
    box, tasks = tmp_path / "box", tmp_path / "tasks"

    def disabled(block):
        return fb.target_from_heartbeat(block, inbox_location=box, work_dir=tasks)

    assert disabled(None) is None
    assert disabled({"enabled": False}) is None
    assert disabled({"enabled": True}) is None  # unusable without sender and validity
    assert disabled({"enabled": True, "sender": "S", "valid_min": 0, "folder": None}) is None
    block = {"enabled": True, "sender": "Scan-Rechner", "valid_min": 15, "folder": "_notices"}
    target = disabled(block)
    assert target.folder == box / "_notices"
    assert target.valid == timedelta(minutes=15)
    assert target.sender == "Scan-Rechner"
    assert disabled({**block, "folder": None}).folder == notice_folder.default(box)


# --- Tick --------------------------------------------------------------------------------------


def test_tick_renews_only_the_expiry_time(round_, target):
    """Title and text stay, `gueltig_bis` lies 15 minutes after the last tick."""
    request = _request(round_)
    fb.notify(target, request, fb.State.WAIT, now=NOW)
    beforehand = _entry(target)

    for minutes in (5, 10, 60):
        later = NOW + timedelta(minutes=minutes)
        assert _tick(target, round_, later).renew == 1
        entry = _entry(target)
        assert _location(entry["gueltig_bis"]) == later + timedelta(minutes=15)
        assert (entry["titel"], entry["text"], entry["zeit"]) == (
            beforehand["titel"],
            beforehand["text"],
            beforehand["zeit"],
        )


def test_tick_adds_a_missing_entry(round_, target):
    _request(round_)
    result = _tick(target, round_)
    assert result.backfill == 1
    entry = _entry(target)
    assert entry["titel"] == "Tiefenscan 4779 angefordert · wartet"
    assert _location(entry["gueltig_bis"]) == NOW + timedelta(minutes=15)
    assert _tick(target, round_).backfill == 0  # only once


def test_tick_adds_for_the_dossier(round_, target):
    _request(round_, kind=HUB)
    _tick(target, round_)
    assert _entry(target, kind=HUB)["titel"] == "Akte 4779 wird aufbereitet · wartet"


def test_tick_without_service_adds_nothing(round_):
    target = fb.target(round_, service=False)
    _request(round_)
    assert _tick(target, round_) == fb.Tick()
    assert not _gives_it(target)


def test_orphaned_entry_is_removed(round_, target):
    """A waiting entry without a task in the inbox is gone after the tick."""
    request = _request(round_)
    fb.notify(target, request, fb.State.WAIT, now=NOW)
    (locations.compose(round_).inbox / "4779.json").unlink()

    assert _tick(target, round_).remove == 1
    assert not _gives_it(target)


def test_a_result_without_task_stays_until_expiry(round_, target):
    fb.notify(target, _request(round_), fb.State.FINISHED, now=NOW, count=1)
    (locations.compose(round_).inbox / "4779.json").unlink()
    _tick(target, round_)
    assert _gives_it(target)


def test_results_stay_seven_days(round_, target):
    """Still there after 6 days 23 hours, gone after 7 days and one minute."""
    fb.notify(target, _request(round_), fb.State.FINISHED, now=NOW, count=1)

    _tick(target, round_, NOW + timedelta(days=6, hours=23))
    assert _gives_it(target)

    result = _tick(target, round_, NOW + timedelta(days=7, minutes=1))
    assert result.remove == 1
    assert not _gives_it(target)


def test_switched_off_feature_becomes_a_hint(round_, target):
    """One request with and one without an entry both stand as "nicht möglich"."""
    with_ = _request(round_, case="4779")
    fb.notify(target, with_, fb.State.WAIT, now=NOW)
    _request(round_, case="4780", slot=SLOT_B)

    result = _tick(target, round_, active={DEEP_SCAN: False})

    assert result.disabled == 2
    for slot, case in ((SLOT_A, "4779"), (SLOT_B, "4780")):
        entry = _entry(target, slot=slot, case=case)
        assert entry["titel"] == f"Tiefenscan {case} nicht möglich"
        assert "abgeschaltet" in entry["text"]
        assert "gueltig_bis" not in entry
    state = _entry(target)
    assert (
        _tick(target, round_, NOW + timedelta(minutes=5), active={DEEP_SCAN: False}).disabled == 0
    )
    assert _entry(target) == state  # a second tick rewrites nothing


def test_tick_does_not_touch_foreign_entries(round_, target):
    foreign = target.folder / SLOT_A / "ext-42.json"
    foreign.parent.mkdir(parents=True)
    foreign.write_bytes(b'{"art": "meldung", "gueltig_bis": "2000-01-01T00:00:00+01:00"}')
    _tick(target, round_, NOW + timedelta(days=30))
    assert foreign.read_bytes() == b'{"art": "meldung", "gueltig_bis": "2000-01-01T00:00:00+01:00"}'


# --- Schema of the notice window ---------------------------------------------------------------

# What the notice window (mod `meldungen`, `hooks/format.ts`: header comment, `ARTEN`, `Eintrag`,
# `pruefe`) reads; copied here so that a change on either side shows. German on purpose: it is
# the interface of the window, not a displayed text.
WINDOW_KINDS = ("alarm", "stoerung", "frage", "meldung", "hinweis", "status")
WINDOW_REQUIRED = ("art", "titel", "absender")
WINDOW_OPTIONAL_TEXTS = ("text", "zeit", "gruppe", "gueltig_bis")


def _window_refusal(entry: dict) -> str | None:
    """Why `pruefe` in `format.ts` would refuse the entry, `None` if it takes it."""
    if entry.get("art") not in WINDOW_KINDS:
        return f"unknown kind {entry.get('art')!r}"
    for field in WINDOW_REQUIRED[1:]:
        if not isinstance(entry.get(field), str) or not entry[field].strip():
            return f"field {field} missing"
    for field in WINDOW_OPTIONAL_TEXTS:
        if field in entry and not isinstance(entry[field], str):
            return f"field {field} is not a text"
    if "gueltig_bis" in entry:
        datetime.fromisoformat(entry["gueltig_bis"])
    if entry["art"] == "frage" and "knoepfe" not in entry:
        return "a question needs buttons"
    return None


def test_field_names_and_kinds_are_those_of_the_notice_window():
    assert (fb.KIND, fb.TITLE, fb.TEXT, fb.SENDER, fb.TIME, fb.VALID_UNTIL) == (
        "art",
        "titel",
        "text",
        "absender",
        "zeit",
        "gueltig_bis",
    )
    assert (fb.NOTICE, fb.HINT, fb.FAULT) == ("meldung", "hinweis", "stoerung")
    assert {fb.NOTICE, fb.HINT, fb.FAULT} <= set(WINDOW_KINDS)


@pytest.mark.parametrize(
    ("kind", "state"),
    [
        (DEEP_SCAN, fb.State.WAIT),
        (DEEP_SCAN, fb.State.RUNNING),
        (DEEP_SCAN, fb.State.FINISHED),
        (DEEP_SCAN, fb.State.ERROR),
        (HUB, fb.State.EMPTY),
        (HUB, fb.State.QUOTA),
        (HUB, fb.State.NOT_REACHABLE),
        (HUB, fb.State.LOGOUT),
        (HUB, fb.State.AI_FROM),
    ],
)
def test_every_entry_is_taken_by_the_notice_window(round_, target, kind, state):
    """The entry carries exactly the fields of the window, nothing in another schema."""
    fb.notify(target, _request(round_, kind=kind), state, now=NOW)
    entry = _entry(target, kind=kind)
    assert _window_refusal(entry) is None
    assert set(entry) <= set(WINDOW_REQUIRED) | set(WINDOW_OPTIONAL_TEXTS)


def test_a_renewed_entry_is_still_taken_by_the_notice_window(round_, target):
    fb.notify(target, _request(round_), fb.State.WAIT, now=NOW)
    assert _tick(target, round_, NOW + timedelta(minutes=5)).renew == 1
    entry = _entry(target)
    assert _window_refusal(entry) is None
    assert _location(entry["gueltig_bis"]) == NOW + timedelta(minutes=20)
