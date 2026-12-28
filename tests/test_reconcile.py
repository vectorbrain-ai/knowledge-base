"""Tests for `flows.reconcile`: the nightly reconcile end to end.

Also: an error of one check does not stop the others, and the command sends its output into
the log file. The cases are really read in (`vbkb run`); the
rules themselves are checked by `test_reconcile_rule.py`, the form of the report by
`test_reconcile_report.py`.
"""

import contextlib
import dataclasses
import io
import json
import logging
import os
import shutil
import sys
import types
import zipfile
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.environment import access, places
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import cli, domain
from vbkb.base import clock, log, processes
from vbkb.config import module_directory
from vbkb.flows import reconcile, run
from vbkb.render import reconcile_report
from vbkb.storage import dossier_key, file_store, ledger, manifest, web_folder
from vbkb.tasks import archives

# Wednesday, 04:30 like the task of the task scheduler; the time of the cases lies before it.
NIGHT = datetime(2030, 6, 5, 4, 30, 0)
DAY = NIGHT.date().isoformat()
WITHOUT_PROGRAMS = {"tesseract": "", "pdftotext": "", "soffice": "", "tar": ""}
ARCHIVE_RULE = {"pattern": r"Archiv (?P<year>\d{4})", "depth": 1}


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    posed = FakeClock(NIGHT)
    posed.insert(monkeypatch, clock)
    return posed


@pytest.fixture
def location(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_clock: FakeClock
) -> test_locations.Locations:
    """Projects and quotes with one volume each, AI off, no external programs (the overall check
    then looks for none)."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    fresh = test_locations.fresh_locations(
        tmp_path / "locations",
        config={"machine": WITHOUT_PROGRAMS, "ai": {"connector": ""}},
        example=False,
    )
    # The placeholder would count as a free folder here: the tests lay their cases first.
    for kind in fresh.types:
        (fresh.volume(kind) / "_volume_marker").rmdir()
    return fresh


def case(location: test_locations.Locations, kind: str, name: str) -> Path:
    return location.case_create(kind, name, {"Brief.txt": f"Brief zu {name}\n"})


def ingest(location: test_locations.Locations) -> None:
    # An empty volume counts as not reachable (start check): the placeholder stands only while
    # the run goes, so that it is never a free folder for the reconcile.
    placed = [
        location.volume(kind) / "_volume_marker"
        for kind in location.types
        if not any(location.volume(kind).iterdir())
    ]
    for folder in placed:
        folder.mkdir()
    try:
        result = run.poll(location.config)
    finally:
        for folder in placed:
            folder.rmdir()
    assert result.outcome is run.Outcome.FINISHED, result


def run_reconcile(location: test_locations.Locations) -> reconcile.Result:
    result = reconcile.running(location.config, load=module_directory.connector)
    assert result.outcome is reconcile.Outcome.FINISHED, result.notice
    return result


def web(location: test_locations.Locations) -> Path:
    return location.memory / "Web"


def report(location: test_locations.Locations, day: str = DAY) -> str:
    return (web(location) / "Reconcile" / f"Reconcile_{day}.md").read_text(encoding="utf-8")


def start_page_file(location: test_locations.Locations) -> dict:
    text = (web(location) / web_folder.RECONCILE).read_text(encoding="utf-8")
    preamble = f"window.{reconcile_report.VARIABLE} = "
    assert text.startswith(preamble) and text.endswith(";\n"), text
    return json.loads(text[len(preamble) : -2])


def start_page_file_write(location: test_locations.Locations, values: dict) -> None:
    text = f"window.{reconcile_report.VARIABLE} = {json.dumps(values, ensure_ascii=False)};\n"
    (web(location) / web_folder.RECONCILE).write_text(text, encoding="utf-8")


def header(location: test_locations.Locations, day: str = DAY) -> list[str]:
    """The lines of the head (before the first section), without bullet."""
    lines = report(location, day).split("\n## ")[0].splitlines()
    return [z[2:] for z in lines if z.startswith("- ")]


def not_check(location: test_locations.Locations) -> list[str]:
    return [z for z in header(location) if z.startswith("nicht geprüft: ")]


def hit(location: test_locations.Locations) -> list[tuple[str, str, str]]:
    return [(b["identifier"], b["type"], b["topic"]) for b in start_page_file(location)["findings"]]


def dossier(location: test_locations.Locations, kind: str, name: str) -> Path:
    return location.memory / kind / name


def rel_path_from_server(folder: Path) -> None:
    shutil.rmtree(folder)


def content(*roots: Path) -> dict[Path, bytes | None]:
    """Every file with its bytes and every folder (`None`) under the roots."""
    return {
        p: (p.read_bytes() if p.is_file() else None) for w in roots for p in sorted(w.rglob("*"))
    }


# --- Base run and report ------------------------------------------------------------------------


def test_healthy_inventory_without_hits(location):
    case(location, "Projekt", "4711_Halle")
    case(location, "Angebot", "25001_Anfrage")
    ingest(location)

    result = run_reconcile(location)

    assert result.report == web(location) / "Reconcile" / f"Reconcile_{DAY}.md"
    assert (result.hit, result.new) == (0, 0)
    assert hit(location) == []
    assert header(location) == [
        f"Beginn: {DAY}T04:30:00",
        f"Ende: {DAY}T04:30:00",
        "Dauer Server-Ordner: 0,0 s",
        "Dauer Akten: 0,0 s",
        "Ordner: 2",
        "Akten: 2",
        account_line(cases=(2, 2)),
        "nicht geprüft: —",
    ]
    assert report(location).endswith("## Zusammenfassung\n\n- keine Befunde\n")
    data = start_page_file(location)
    assert data["report"] == f"Reconcile/Reconcile_{DAY}.md"
    assert data["header"]["everything"] is True


def test_a7_report_end_to_end_and_the_next_night(location, fake_clock):
    """Two folders of the same number with dossiers, volume for quotes missing: head with start,
    end, duration, folders, dossiers and "nicht geprüft: Angebot (…)", only the section NL-08 with
    "seit", summary "NL-08: 1 (neu 1)", the home page file with the same data; the next day the same
    hit with "seit" yesterday and "neu 0"."""
    case(location, "Projekt", "4711_Halle")
    case(location, "Projekt", "4711_Lager")
    case(location, "Angebot", "25001_Anfrage")
    ingest(location)
    rel_path_from_server(location.volume("Angebot"))

    result = run_reconcile(location)

    assert (result.hit, result.new) == (1, 1)
    lines = header(location)
    assert lines[:6] == [
        f"Beginn: {DAY}T04:30:00",
        f"Ende: {DAY}T04:30:00",
        "Dauer Server-Ordner: 0,0 s",
        "Dauer Akten: 0,0 s",
        "Ordner: 2",
        "Akten: 2",
    ]
    assert len(not_check(location)) == 1
    assert not_check(location)[0].startswith("nicht geprüft: Angebot (")
    text = report(location)
    assert "## Wichtig" in text and "## Hinweise" not in text
    assert text.count("### ") == 1 and "### NL-08 · 1" in text
    assert f"NL-08 | Projekt | 4711 | 4711_Halle, 4711_Lager | seit {DAY}" in text
    assert text.rstrip().endswith("- NL-08: 1 (neu 1)")
    (entry,) = start_page_file(location)["findings"]
    assert {k: entry[k] for k in ("identifier", "weight", "type", "topic", "since", "new")} == {
        "identifier": "NL-08",
        "weight": "important",
        "type": "Projekt",
        "topic": "4711",
        "since": DAY,
        "new": True,
    }
    assert entry["sentence"] in text

    fake_clock.places(NIGHT + timedelta(days=1))
    run_reconcile(location)

    tomorrow = (NIGHT + timedelta(days=1)).date().isoformat()
    assert f"NL-08 | Projekt | 4711 | 4711_Halle, 4711_Lager | seit {DAY}" in report(
        location, tomorrow
    )
    assert report(location, tomorrow).rstrip().endswith("- NL-08: 1 (neu 0)")
    (entry,) = start_page_file(location)["findings"]
    assert (entry["since"], entry["new"]) == (DAY, False)
    assert start_page_file(location)["report"] == f"Reconcile/Reconcile_{tomorrow}.md"


def test_a9_only_the_newest_reports_stay(location):
    """`reconcile.report_keep = 2`, three old reports and a foreign file: the new one and the
    youngest old one stay; the foreign file stays."""
    location.config_change({"reconcile": {"report_keep": 2}})
    folder = web(location) / "Reconcile"
    folder.mkdir(parents=True)
    for day in ("2030-06-01", "2030-06-02", "2030-06-03"):
        (folder / f"Reconcile_{day}.md").write_text("old", encoding="utf-8")
    (folder / "Notiz.md").write_text("foreign", encoding="utf-8")

    run_reconcile(location)

    assert sorted(os.listdir(folder)) == [
        "Notiz.md",
        "Reconcile_2030-06-03.md",
        f"Reconcile_{DAY}.md",
    ]


def test_reports_to_keep_default_is_fourteen(location, fake_clock):
    for day in range(15):
        fake_clock.places(NIGHT + timedelta(days=day))
        run_reconcile(location)
    names = sorted(os.listdir(web(location) / "Reconcile"))
    assert len(names) == 14
    assert names[0] == f"Reconcile_{(NIGHT + timedelta(days=1)).date().isoformat()}.md"


def test_a10_reconcile_command_returns_0_and_exactly_one_report(location, capsys):
    """`vbkb reconcile` returns 0 and exactly one report of the day; if a volume is missing,
    still 0 and the line "nicht geprüft: Angebot (…)"."""
    case(location, "Projekt", "4711_Halle")
    ingest(location)
    capsys.readouterr()
    try:
        assert cli.main(["reconcile", "--config", str(location.config)]) == 0
        assert os.listdir(web(location) / "Reconcile") == [f"Reconcile_{DAY}.md"]
        assert "Abgleich fertig: 0 Treffer, davon 0 neu" in capsys.readouterr().out

        rel_path_from_server(location.volume("Angebot"))
        assert cli.main(["reconcile", "--config", str(location.config)]) == 0
    finally:
        log.setup()
    assert os.listdir(web(location) / "Reconcile") == [f"Reconcile_{DAY}.md"]
    assert not_check(location)[0].startswith("nicht geprüft: Angebot (")


# --- Command ----------------------------------------------------------------------------------


def test_reconcile_is_in_the_command_table_and_help_does_no_work(capsys, monkeypatch):
    """Target, prefix, help; the help does no work."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    command = cli.COMMANDS["reconcile"]
    assert callable(command.target) and isinstance(command.preamble, tuple) and command.help
    places.trap(monkeypatch, "vbkb.flows.reconcile.running")

    assert cli.main(["reconcile", "--help"]) == 0
    assert capsys.readouterr().out.startswith("usage: vbkb reconcile ")
    assert cli.main(["reconcile", "--everything"]) == 2
    cli.main([])
    assert "  reconcile  " in capsys.readouterr().out


def test_reconcile_command_redirects_output_to_a_log_file(location, tmp_path, monkeypatch):
    """Under the task scheduler the starter
    names the log file; the output goes there before the log is set up, so that nothing is lost."""
    file = tmp_path / "reconcile.log"
    monkeypatch.setenv(log.LOG_FILE_VARIABLE, str(file))
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(sys, "stderr", sys.stderr)
    order: list[str] = []
    redirect, setup = log.from_environment, log.setup

    def from_environment() -> bool:
        order.append("redirect")
        return redirect()

    def log_setup(*args, **kwargs) -> None:
        order.append("protokoll")
        setup(*args, **kwargs)

    monkeypatch.setattr(log, "from_environment", from_environment)
    monkeypatch.setattr(log, "setup", log_setup)
    try:
        assert cli.main(["reconcile", "--config", str(location.config)]) == 0
        sys.stdout.flush()
    finally:
        setup()

    assert order[:2] == ["redirect", "protokoll"]
    text = file.read_text(encoding="utf-8")
    assert "[Reconcile] starts" in text
    assert "Abgleich fertig: 0 Treffer" in text


def test_without_config_impossible_and_return_1(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    missing = tmp_path / "config.json"

    assert reconcile.running(missing, load=module_directory.connector).outcome is (
        reconcile.Outcome.IMPOSSIBLE
    )
    try:
        assert cli.main(["reconcile", "--config", str(missing)]) == 1
    finally:
        log.setup()
    assert f"The config is missing: {missing}" in capsys.readouterr().out
    assert not (tmp_path / "Web").exists()


def test_unwritable_report_counts_as_failed(location, monkeypatch):
    places.feed(
        monkeypatch,
        "vbkb.storage.web_folder.reconcile_write",
        error=places.disk_full(),
        permanent=True,
    )
    result = reconcile.running(location.config, load=module_directory.connector)
    assert result.outcome is reconcile.Outcome.FAILED
    assert "Abgleich gescheitert: OSError" in result.notice


# --- Overall check and alert --------------------------------------------------------------------


def test_a30_broken_page_form_appears_once_in_the_head(location):
    """The message of the overall check appears exactly once in the head (not per dossier),
    in the wording of `vbkb check`, and there are no hits per dossier."""
    for name in ("4711_Halle", "4712_Kita", "4713_Lager"):
        case(location, "Projekt", name)
    case(location, "Angebot", "25001_Anfrage")  # no empty volume: start check
    ingest(location)
    location.config_change({"dossier": {"page": []}})

    run_reconcile(location)

    check = [z for z in header(location) if z.endswith("(vbkb check)")]
    assert check == [
        "dossier.page: the list is empty — the project page would have no section (vbkb check)"
    ]
    assert hit(location) == []
    assert start_page_file(location)["header"]["error"] == check


def test_every_message_of_the_overall_check_is_in_the_head(location, monkeypatch, caplog):
    """The reconcile takes over every message of `vbkb check`, whatever its severity;
    the missing volume also appears as "nicht geprüft" (duplication accepted)."""
    rel_path_from_server(location.volume("Angebot"))
    notices = (
        domain.CheckFinding(text="Hinweis eins", severity=domain.Severity.HINT),
        domain.CheckFinding(text="Warnung zwei", severity=domain.Severity.WARNING),
    )
    real = reconcile.overall_check.check
    monkeypatch.setattr(
        reconcile.overall_check, "check", lambda *a, **k: (*notices, *real(*a, **k))
    )

    with caplog.at_level(logging.WARNING, logger="vbkb"):
        run_reconcile(location)

    assert "[Reconcile] vbkb check finding (hint)" in caplog.text
    assert "[Reconcile] vbkb check finding (warning)" in caplog.text
    assert "Hinweis eins" not in caplog.text and "Warnung zwei" not in caplog.text
    lines = header(location)
    assert "Hinweis eins (vbkb check)" in lines
    assert "Warnung zwei (vbkb check)" in lines
    assert any(z.startswith("Laufwerk Angebot: nicht erreichbar") for z in lines)
    assert not_check(location)[0].startswith("nicht geprüft: Angebot (")


def test_if_the_overall_check_fails_the_reconcile_goes_on(location, monkeypatch):
    case(location, "Projekt", "4711_Halle")
    ingest(location)
    rel_path_from_server(location.volume("Projekt") / "4711_Halle")
    places.feed(monkeypatch, "vbkb.tasks.overall_check.check", error=ValueError("broken"))

    run_reconcile(location)

    assert "Prüfung nicht möglich (ValueError: broken) (vbkb check)" in header(location)
    assert hit(location) == [("NL-03", "Projekt", "4711_Halle")]


def test_unreadable_secrets_in_the_overall_check_do_not_stop_the_reconcile(location, monkeypatch):
    """A secrets file that cannot be read (`RunImpossible` from the overall check)
    costs only the check; alert and report still come."""
    case(location, "Projekt", "4711_Halle")
    ingest(location)
    rel_path_from_server(location.volume("Projekt") / "4711_Halle")
    reason = "The secrets file is not readable: X:/geheim.txt (access denied)"
    places.feed(monkeypatch, "vbkb.tasks.overall_check.check", error=domain.RunImpossible(reason))
    called = places.with_write(monkeypatch, "vbkb.tasks.alert.run_round")

    run_reconcile(location)

    assert any(
        line.startswith("Prüfung nicht möglich (") and reason in line for line in header(location)
    )
    assert hit(location) == [("NL-03", "Projekt", "4711_Halle")]
    assert len(called.calls) == 1


def test_alert_runs_as_a_process_of_the_reconcile(location, monkeypatch):
    """Alert on messages: the same round of the alert as in the service (check of the connector, due
    mails), in the system log under the process "abgleich"."""
    called = places.with_write(monkeypatch, "vbkb.tasks.alert.run_round")

    run_reconcile(location)

    assert [a.kwargs["process"] for a in called.calls] == [domain.Process.RECONCILE]


def test_if_the_alert_fails_the_reconcile_goes_on(location, monkeypatch, caplog):
    places.feed(
        monkeypatch, "vbkb.tasks.alert.run_round", error=RuntimeError("Netz"), permanent=True
    )
    with caplog.at_level(logging.ERROR, logger="vbkb"):
        run_reconcile(location)
    assert "Alert skipped: RuntimeError: Netz" in caplog.text


def test_reconcile_takes_no_lock(location, monkeypatch):
    """The task scheduler prevents two at the same time; the reconcile holds no lock and does not
    take that of the read."""
    case(location, "Projekt", "4711_Halle")
    ingest(location)
    places.trap(monkeypatch, "vbkb.base.locks.take")
    places.trap(monkeypatch, "vbkb.base.locks.short")

    run_reconcile(location)


class Holds:
    """Replacement for `processes.awake_held`: records the outermost take and release."""

    def __init__(self) -> None:
        self.depth = 0
        self.events: list[str] = []

    @contextlib.contextmanager
    def held(self) -> Iterator[None]:
        if self.depth == 0:
            self.events.append("take")
        self.depth += 1
        try:
            yield
        finally:
            self.depth -= 1
            if self.depth == 0:
                self.events.append("release")


def test_reconcile_keeps_the_machine_awake_over_its_run(location, monkeypatch):
    """In energy saving mode nothing else holds the machine while the reconcile runs (the service
    releases in its pause): the reconcile holds from the overall check to the written report."""
    holds = Holds()
    monkeypatch.setattr(processes, "awake_held", holds.held)
    seen: dict[str, list[int]] = {}
    for name in ("vbkb.tasks.overall_check.check", "vbkb.storage.web_folder.reconcile_write"):
        seen[name] = []
        places.feed(
            monkeypatch,
            name,
            error=None,
            action=lambda name=name: seen[name].append(holds.depth),
            permanent=True,
        )

    run_reconcile(location)

    assert seen == {
        "vbkb.tasks.overall_check.check": [1],
        "vbkb.storage.web_folder.reconcile_write": [1],
    }
    assert holds.events == ["take", "release"]


# --- Failures: never hits from a failure --------------------------------------------------------


def test_a22_broken_ledger_exactly_one_reason(location):
    """Return done, report arises, the head shows "nicht geprüft" for the list of failed cases
    with exactly one reason."""
    case(location, "Projekt", "4711_Halle")
    ingest(location)
    ledger.close(ledger.open_ledger(location.log_folder))
    (location.log_folder / ledger.FILE_NAME).write_bytes(b"kein Logbuch " * 200)

    run_reconcile(location)

    (line,) = not_check(location)
    assert line.startswith("nicht geprüft: Liste der gescheiterten Vorgänge (")
    assert line.count("unreadable") == 1
    assert line.count("Ledger") == 1
    assert hit(location) == []
    reason = start_page_file(location)["header"]["not_check"]
    assert list(reason) == [reconcile_report.LEDGER]


def test_a24_volume_gone_no_hits_of_its_type(location):
    """First part: volume of the quotes missing, their dossiers are there — no hits for
    quotes (no NL-03), exactly one line "nicht geprüft: Angebot (…)"."""
    case(location, "Projekt", "4711_Halle")
    case(location, "Angebot", "25001_Anfrage")
    case(location, "Angebot", "25002_Zweite")
    ingest(location)
    rel_path_from_server(location.volume("Angebot"))

    run_reconcile(location)

    assert hit(location) == []
    (line,) = not_check(location)
    assert line.startswith("nicht geprüft: Angebot (")
    assert "Akten: 1" in header(location)


def test_a24_dossier_folder_unreadable_no_folders_without_dossier(location, caplog):
    """Second part: if the dossier folder of the projects is unreadable, there is no "Ordner
    ohne Akte", only "nicht geprüft: Projekt (…)"."""
    case(location, "Projekt", "4711_Halle")
    case(location, "Projekt", "4712_Kita")
    ingest(location)
    shutil.rmtree(location.memory / "Projekt")
    (location.memory / "Projekt").write_text("keine Akten", encoding="utf-8")

    with caplog.at_level(logging.WARNING, logger="vbkb"):
        run_reconcile(location)

    assert hit(location) == []
    (line,) = not_check(location)
    assert line.startswith("nicht geprüft: Projekt (Akten-Ordner nicht lesbar: ")
    assert "[Reconcile] Dossier folder unreadable: " in caplog.text
    assert "Akten-Ordner nicht lesbar" not in caplog.text


def test_manifests_unreadable_log_line_in_english(location, monkeypatch, caplog):
    case(location, "Projekt", "4711_Halle")
    ingest(location)
    places.feed(monkeypatch, "vbkb.storage.manifest.stock", error=OSError("gesperrt"))

    with caplog.at_level(logging.WARNING, logger="vbkb"):
        run_reconcile(location)

    assert "[Reconcile] Manifests not readable: " in caplog.text
    assert "nicht lesbar" not in caplog.text.split("[Reconcile] Manifests", 1)[1].splitlines()[0]


def test_check_error_goes_on(location, monkeypatch, caplog):
    """If reading fails at one dossier, the other checks and dossiers go on, the error
    appears as a line in the head."""
    for name in ("4711_Halle", "4712_Kita", "4713_Lager"):
        case(location, "Projekt", name)
    ingest(location)
    rel_path_from_server(location.volume("Projekt") / "4713_Lager")
    hall = dossier_key.read(dossier(location, "Projekt", "4711_Halle")).dossier_id
    real = manifest.read

    def read(work_dir, dossier_id):
        if dossier_id == hall:
            raise domain.UnitError("Karte kaputt")
        return real(work_dir, dossier_id)

    monkeypatch.setattr(manifest, "read", read)

    with caplog.at_level(logging.WARNING, logger="vbkb"):
        run_reconcile(location)

    assert (
        "Prüfung NL-13, NL-18, NL-19 an Projekt 4711_Halle fehlgeschlagen (UnitError: Karte kaputt)"
    ) in header(location)
    assert "[Reconcile] Check NL-13, NL-18, NL-19 failed at Projekt 4711_Halle: " in caplog.text
    assert "fehlgeschlagen" not in caplog.text
    assert hit(location) == [("NL-03", "Projekt", "4713_Lager")]
    assert "Akten: 3" in header(location)


def test_a33_access_error_hits_only_this_dossier(location):
    """The key of one dossier and the manifest of another cannot be opened right now: one line
    each in the head, no NL-09 and no NL-01 from it, the other dossiers are checked (an NL-03 for
    another appears)."""
    for name in ("4711_Halle", "4712_Kita", "4713_Lager", "4714_Gut"):
        case(location, "Projekt", name)
    ingest(location)
    rel_path_from_server(location.volume("Projekt") / "4713_Lager")
    key = dossier_key.file(dossier(location, "Projekt", "4711_Halle"))
    daycare = dossier_key.read(dossier(location, "Projekt", "4712_Kita")).dossier_id
    daycare_manifest = (
        location.work_dir / manifest.MANIFEST_FOLDER / f"{daycare}{manifest.EXTENSION}"
    )

    with access.locked(key), access.locked(daycare_manifest):
        run_reconcile(location)

    lines = [z for z in header(location) if "fehlgeschlagen" in z]
    assert len(lines) == 2
    assert lines[0].startswith("Prüfung NL-09 an Projekt 4711_Halle fehlgeschlagen (")
    assert lines[1].startswith("Prüfung NL-13, NL-18, NL-19 an Projekt 4712_Kita fehlgeschlagen (")
    assert hit(location) == [("NL-03", "Projekt", "4713_Lager")]


def test_collection_folder_unreadable_its_type_not_checked(location):
    """A collection folder that cannot be listed: its own line in the head, its type is not
    checked — otherwise its dossiers would stand there as "without folder"."""
    sources = location.config_read()["storage"]["sources"]
    sources[0]["collection_folder"] = [ARCHIVE_RULE]
    location.config_change({"storage": {"sources": sources}})
    case(location, "Projekt", "Archiv 2020/4700_Alt")
    case(location, "Projekt", "4711_Halle")
    ingest(location)
    run_reconcile(location)
    assert hit(location) == []

    with access.locked(location.volume("Projekt") / "Archiv 2020"):
        run_reconcile(location)

    assert "Sammelordner unlesbar: Projekt Archiv 2020" in header(location)
    assert not_check(location)[0].startswith("nicht geprüft: Projekt (")
    assert hit(location) == []


@pytest.mark.parametrize(
    ("language", "beginning"),
    [("de", "Gepackte Datei nicht lesbar ("), ("en", "Packed file not readable (")],
)
def test_archive_warning_recognized(location, language, beginning):
    """The warning "nicht lesbar" of a broken archive is in the manifest in the configured language;
    the reconcile recognizes it in the same language and reports NL-19."""
    location.config_change({"language": language})
    location.case_create("Projekt", "4711_Halle", {"kaputt.zip": b"PK\x03\x04 kein Archiv"})
    ingest(location)
    (entry,) = manifest.stock(location.work_dir).values()
    case = manifest.read(location.work_dir, entry.header.dossier_id)
    (archive,) = [d for d in case.files if d.rel_path == "kaputt.zip"]
    assert archive.warning.startswith(beginning)

    run_reconcile(location)

    assert [identifier for identifier, _, _ in hit(location)] == ["NL-19"]


@pytest.mark.parametrize("beginning", ["Archiv nicht lesbar (", "Archive not readable ("])
def test_archive_warning_with_the_former_words_is_recognized(location, monkeypatch, beginning):
    """A file that has not changed is not read again: its warning keeps the words of its time."""
    location.case_create("Projekt", "4711_Halle", {"kaputt.zip": b"PK\x03\x04 kein Archiv"})
    with monkeypatch.context() as earlier:
        earlier.setattr(
            archives,
            "_broken",
            lambda source, why: archives._entry(source, [], f"{beginning}{why})"),
        )
        ingest(location)

    run_reconcile(location)

    assert [identifier for identifier, _, _ in hit(location)] == ["NL-19"]


def _package(**content: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in content.items():
            archive.writestr(f"{name}.txt", text)
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("was_read", "identifiers"),
    [((True,), []), ((False,), ["NL-19"]), ((False, True), ["NL-19"]), ((True, False), ["NL-19"])],
)
def test_archive_is_readable_if_only_something_beside_the_text_is_pending(
    location, was_read, identifiers
):
    """A locked sheet or a failed rereading does not make it unreadable, a failed content does,
    also with both."""
    location.case_create("Projekt", "4711_Halle", {"Paket.zip": _package(innen="im Archiv\n")})
    ingest(location)
    (entry,) = manifest.stock(location.work_dir).values()
    case = manifest.read(location.work_dir, entry.header.dossier_id)
    without = tuple(
        manifest.WithoutResult(rel_path="Paket.zip", reason="pending", was_read=value)
        for value in was_read
    )
    manifest.write(location.work_dir, dataclasses.replace(case, without_result=without))

    run_reconcile(location)
    assert [identifier for identifier, _, _ in hit(location)] == identifiers


def test_archive_with_one_missing_content_is_reported(location, monkeypatch):
    """The text of the other content does not hide it."""
    real = archives.fetch

    def fetch(path, members, target, **more):
        found = real(path, members, target, **more)
        return {name: place for name, place in found.items() if name != "weg.txt"}

    monkeypatch.setattr(archives, "fetch", fetch)
    package = _package(gut="im Archiv\n", weg="fehlt\n")
    location.case_create("Projekt", "4711_Halle", {"Paket.zip": package})
    ingest(location)

    run_reconcile(location)
    assert [identifier for identifier, _, _ in hit(location)] == ["NL-19"]


# --- Healthy is healthy, everything is checked, server folder gone ------------------------------


def test_a29_state_newer_than_the_page_is_no_hit(location):
    case(location, "Projekt", "4711_Halle")
    case(location, "Angebot", "25001_Anfrage")  # no empty volume: start check
    ingest(location)
    hall = dossier(location, "Projekt", "4711_Halle")
    later = (hall / "_Project.md").stat().st_mtime + 3600
    os.utime(hall / "_Parts" / "state.json", (later, later))

    run_reconcile(location)

    assert hit(location) == []
    assert header(location)[6:] == [account_line(cases=(2, 2)), "nicht geprüft: —"]
    assert start_page_file(location)["header"]["error"] == []


@pytest.mark.parametrize("days", [1, 4], ids=["thursday", "sunday"])
def test_a35_every_night_all_dossiers(location, fake_clock, days):
    """Five dossiers, none touched since the last report, one with a defect: on every
    weekday all five are checked, the defect is in the report, the head names 5 dossiers."""
    for number in range(4711, 4716):
        case(location, "Projekt", f"{number}_Akte")
    ingest(location)
    rel_path_from_server(location.volume("Projekt") / "4713_Akte")
    run_reconcile(location)

    fake_clock.places(NIGHT + timedelta(days=days))
    run_reconcile(location)

    day = (NIGHT + timedelta(days=days)).date().isoformat()
    assert "Akten: 5" in header(location, day)
    assert hit(location) == [("NL-03", "Projekt", "4713_Akte")]
    assert start_page_file(location)["header"]["dossier_all"] == 5


def test_a10_server_folder_gone_dossier_stays_and_nl03(location):
    """If the server folder of one of two dossiers is gone, it
    stays unchanged after the night run, and the reconcile reports NL-03 for exactly it."""
    case(location, "Projekt", "1001_Halle")
    case(location, "Projekt", "1002_Lager")
    case(location, "Angebot", "25001_Anfrage")  # no empty volume: start check
    ingest(location)
    warehouse = dossier(location, "Projekt", "1002_Lager")
    rel_path_from_server(location.volume("Projekt") / "1002_Lager")
    beforehand = content(warehouse)
    assert run.sweep(location.config).outcome is run.Outcome.FINISHED

    run_reconcile(location)

    assert content(warehouse) == beforehand
    assert hit(location) == [("NL-03", "Projekt", "1002_Lager")]


# --- Read-only ----------------------------------------------------------------------------------


def test_a34_reconcile_changes_only_report_and_home_page_file(location, caplog):
    """With a rich inventory nothing changes in memory, work dir and manifests except report
    and home page file; one warning per hit in the log."""
    for name in ("4711_Halle", "4712_Kita", "4713_Weg", "4714_A", "4714_B", "4715_Kopf"):
        case(location, "Projekt", name)
    case(location, "Projekt", "4716_Doppelt")
    case(location, "Angebot", "4716_Doppelt")
    case(location, "Angebot", "25001_Anfrage")
    ingest(location)
    case(location, "Projekt", "4720_Neu")
    case(location, "Projekt", "Ohne Nummer")
    rel_path_from_server(location.volume("Projekt") / "4713_Weg")
    dossier_key.file(dossier(location, "Projekt", "4715_Kopf")).write_text("{", encoding="utf-8")
    beforehand = content(location.memory, location.work_dir)

    with caplog.at_level(logging.WARNING, logger="vbkb"):
        result = run_reconcile(location)

    afterwards = content(location.memory, location.work_dir)
    new = {
        web(location) / "Reconcile",
        web(location) / "Reconcile" / f"Reconcile_{DAY}.md",
        web(location) / web_folder.RECONCILE,
    }
    assert {p for p in afterwards if afterwards[p] != beforehand.get(p, "missing")} == new
    assert set(beforehand) <= set(afterwards)
    identifiers = {k for k, _, _ in hit(location)}
    assert {"NL-01", "NL-03", "NL-07", "NL-08", "NL-09", "NL-17"} <= identifiers
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("[Reconcile] NL-")]
    assert len(lines) == result.hit == len(hit(location))
    # only identifier, type and topic — the sentence (catalog text) stays out of the log
    assert sorted(lines) == sorted(f"[Reconcile] {k} {t} {g}" for k, t, g in hit(location))


# --- Last report missing or broken --------------------------------------------------------------


def _without_begin(values: dict) -> None:
    del values["header"]["begin"]


def _with_time_zone(values: dict) -> None:
    values["header"]["begin"] = f"{DAY}T04:30:00+02:00"


def _identifier_as_list(values: dict) -> None:
    values["findings"][0]["identifier"] = [values["findings"][0]["identifier"]]


@pytest.mark.parametrize(
    "corrupt",
    [
        "missing",
        "utf16",
        "none_json",
        "vorspann",
        _without_begin,
        _with_time_zone,
        _identifier_as_list,
    ],
    ids=lambda v: v if isinstance(v, str) else v.__name__.lstrip("_"),
)
def test_a36_without_a_last_report_everything_is_new(location, fake_clock, corrupt):
    """The last report is missing, UTF-16, no JSON, with preamble, without start, with time
    zone or identifier as a list: the reconcile runs, a new report arises, existing hits count
    as new with "seit" today."""
    case(location, "Projekt", "4711_Halle")
    ingest(location)
    rel_path_from_server(location.volume("Projekt") / "4711_Halle")
    run_reconcile(location)
    file = web(location) / web_folder.RECONCILE
    text = file.read_text(encoding="utf-8")
    if corrupt == "missing":
        file.unlink()
    elif corrupt == "utf16":
        file.write_bytes(text.encode("utf-16"))
    elif corrupt == "none_json":
        file.write_text(f"window.{reconcile_report.VARIABLE} = {{kaputt;\n", encoding="utf-8")
    elif corrupt == "vorspann":
        file.write_text("// von Hand\n" + text, encoding="utf-8")
    else:
        values = start_page_file(location)
        corrupt(values)
        start_page_file_write(location, values)

    fake_clock.places(NIGHT + timedelta(days=1))
    result = run_reconcile(location)

    tomorrow = (NIGHT + timedelta(days=1)).date().isoformat()
    assert (result.hit, result.new) == (1, 1)
    (entry,) = start_page_file(location)["findings"]
    assert (entry["identifier"], entry["since"], entry["new"]) == ("NL-03", tomorrow, True)
    assert report(location, tomorrow).rstrip().endswith("- NL-03: 1 (neu 1)")


def test_a37_intact_file_carries_since_on(location, fake_clock):
    """Counter-check: with the intact file of the previous night "seit" stays, "neu" is
    false."""
    case(location, "Projekt", "4711_Halle")
    ingest(location)
    rel_path_from_server(location.volume("Projekt") / "4711_Halle")
    run_reconcile(location)

    fake_clock.places(NIGHT + timedelta(days=1))
    result = run_reconcile(location)

    assert (result.hit, result.new) == (1, 0)
    (entry,) = start_page_file(location)["findings"]
    assert (entry["since"], entry["new"]) == (DAY, False)


# --- Free folders and collection folders --------------------------------------------------------


def test_collection_folders_and_free_folders_without_false_hits(location):
    """Cases under a collection folder belong to their dossiers; free folders of the source
    without a case — on their volume and as a folder without number on another — have their
    folder. If the folder of a free folder is gone, the reconcile reports NL-20."""
    general = location.file_store / "Allgemein"
    general.mkdir()
    sources = location.config_read()["storage"]["sources"]
    sources[0].update(collection_folder=[ARCHIVE_RULE], without_number="general")
    sources.append({"type": "Allgemein", "number_pattern": "", "only_text": True})
    volumes = location.config_read()["machine"]["volumes"]
    volumes.append({"type": "Allgemein", "path": str(general)})
    location.config_change({"storage": {"sources": sources}, "machine": {"volumes": volumes}})
    case(location, "Projekt", "Archiv 2020/4700_Alt")
    case(location, "Projekt", "4711_Halle")
    case(location, "Projekt", "Formulare")
    (general / "Vorlagen").mkdir()
    (general / "Vorlagen" / "Brief.txt").write_text("Vorlage\n", encoding="utf-8")
    ingest(location)
    units = sorted(
        e.header.folder_name
        for e in manifest.stock(location.work_dir).values()
        if e.header.dossier is None
    )
    assert units == ["Projekte – Formulare", "Vorlagen"]

    run_reconcile(location)
    assert hit(location) == []
    assert "Ordner: 5" in header(location)

    rel_path_from_server(general / "Vorlagen")
    run_reconcile(location)
    assert hit(location) == [("NL-20", "Allgemein", "Vorlagen")]


LOOSE = "Allgemein (lose Dateien)"


@pytest.fixture
def loose(location) -> Path:
    """An open volume with a folder and a loose file, next to a case, read in."""
    general = location.file_store / "Allgemein"
    (general / "Vorlagen").mkdir(parents=True)
    (general / "Vorlagen" / "Brief.txt").write_text("Vorlage\n", encoding="utf-8")
    (general / "Notiz.txt").write_text("Notiz\n", encoding="utf-8")
    sources = location.config_read()["storage"]["sources"]
    sources.append({"type": "Allgemein", "number_pattern": "", "only_text": True})
    volumes = location.config_read()["machine"]["volumes"]
    volumes.append({"type": "Allgemein", "path": str(general)})
    location.config_change({"storage": {"sources": sources}, "machine": {"volumes": volumes}})
    case(location, "Projekt", "4711_Halle")
    case(location, "Angebot", "25001_Anfrage")
    ingest(location)
    names = {e.header.folder_name for e in manifest.stock(location.work_dir).values()}
    assert LOOSE in names
    return general


def test_loose_files_of_a_volume_are_no_hit_and_not_counted(location, loose, monkeypatch):
    """No NL-20, and no NL-11 if reading them has failed twice; the number of folders stays."""
    failed = types.SimpleNamespace(folder_name=LOOSE, dossier_id="0123456789ab")
    monkeypatch.setattr(reconcile.tally_rule, "failures", lambda **_: [failed])

    run_reconcile(location)

    assert [h for h in hit(location) if h[2] == LOOSE] == []
    assert "Ordner: 3" in header(location)


def test_loose_files_of_the_second_volume_have_no_volume_in_front(location, loose):
    """An ordinary folder there is "<volume> – <folder>", the entry of the loose files is not."""
    second = location.file_store / "Scans"
    (second / "Belege").mkdir(parents=True)
    (second / "Belege" / "B1.txt").write_text("Beleg\n", encoding="utf-8")
    (second / "S1.txt").write_text("Scan\n", encoding="utf-8")
    volumes = location.config_read()["machine"]["volumes"]
    volumes.append({"type": "Allgemein", "path": str(second)})
    location.config_change({"machine": {"volumes": volumes}})
    ingest(location)
    names = {e.header.folder_name for e in manifest.stock(location.work_dir).values()}
    assert {"Scans (lose Dateien)", "Scans – Belege"} <= names

    run_reconcile(location)
    assert hit(location) == []
    assert "Ordner: 4" in header(location)

    (second / "S1.txt").unlink()
    run_reconcile(location)
    assert hit(location) == [("NL-20", "Allgemein", "Scans (lose Dateien)")]


def test_loose_files_gone_but_still_in_memory_are_nl20(location, loose):
    (loose / "Notiz.txt").unlink()
    run_reconcile(location)
    assert hit(location) == [("NL-20", "Allgemein", LOOSE)]


def loose_not_listable(monkeypatch: pytest.MonkeyPatch, folder: Path) -> None:
    """The folders in `folder` can be listed, its files cannot."""
    real = file_store.loose_files

    def not_listable(path, **values):
        if Path(path) == folder:
            raise domain.Environment("not listable")
        return real(path, **values)

    monkeypatch.setattr(file_store, "loose_files", not_listable)


def test_loose_files_not_listable_leave_the_type_unchecked(location, loose, monkeypatch):
    loose_not_listable(monkeypatch, loose)
    run_reconcile(location)
    assert hit(location) == []
    (line,) = not_check(location)
    assert line.startswith("nicht geprüft: Allgemein (")


# --- Account and loose files between the cases (NL-21) ------------------------------------------


def account(location: test_locations.Locations) -> str:
    (line,) = [z for z in header(location) if z.startswith("Bestand: ")]
    return line


def account_line(
    *, cases=(0, 0), free=(0, 0), outside=0, loose_files=0, unknown=0, not_read=0
) -> str:
    return (
        f"Bestand: {cases[0]} Dateien in {cases[1]} Vorgängen, {free[0]} in {free[1]} freien "
        f"Ordnern; absichtlich draußen {outside} Ordner; übrig {loose_files} lose Dateien und "
        f"{unknown} unbekannte Ordner; noch nicht eingelesen {not_read} Ordner"
    )


def put(folder: Path, *names: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / name).write_text(f"{name}\n", encoding="utf-8")


def source_change(location: test_locations.Locations, **values) -> None:
    """Changes the source of the projects."""
    sources = location.config_read()["storage"]["sources"]
    sources[0].update(values)
    location.config_change({"storage": {"sources": sources}})


def files_in(folder: Path) -> int:
    return sum(p.is_file() for p in folder.rglob("*"))


def test_account_agrees_with_the_files_of_the_file_store(location, loose, monkeypatch):
    """Every pot once; files = in cases + in free folders + loose + in the folders that are only
    counted. In no case anything is listed."""
    source_change(location, collection_folder=[ARCHIVE_RULE], exclude=["Privat"])
    projects = location.volume("Projekt")
    put(case(location, "Projekt", "4712_Kita") / "Plaene", "a.txt", "b.txt")
    case(location, "Projekt", "Archiv 2020/4700_Alt")
    ingest(location)
    case(location, "Projekt", "4720_Neu")
    put(projects / "Privat", "geheim.txt")
    put(projects / "Privat" / "4799_Geheim", "geheim.txt")
    put(projects / "Ohne Nummer", "x.txt", "y.txt")
    put(projects, "oben.txt", "auch oben.txt")
    put(projects / "Archiv 2020", "daneben.txt")
    only_counted = sum(files_in(projects / n) for n in ("Privat", "Ohne Nummer", "4720_Neu"))
    listed: list[Path] = []
    for name in ("subfolder", "loose_files", "file_list"):
        real = getattr(file_store, name)
        monkeypatch.setattr(
            file_store,
            name,
            lambda path, *a, _real=real, **k: listed.append(Path(path)) or _real(path, *a, **k),
        )

    run_reconcile(location)

    assert account(location) == account_line(
        cases=(6, 4), free=(2, 2), outside=1, loose_files=3, unknown=1, not_read=1
    )
    assert 6 + 2 + 3 + only_counted == files_in(location.file_store)
    entered = {p for p in listed if p.is_relative_to(location.file_store)}
    assert entered == {
        projects,
        projects / "Archiv 2020",
        location.volume("Angebot"),
        loose,
    }


def test_account_counts_folders_without_number_as_free_folders(location, loose):
    """With `general` a folder without a number of another volume is a free folder, before and
    after it is read."""
    source_change(location, without_number="general")
    case(location, "Projekt", "Formulare")
    run_reconcile(location)
    assert account(location) == account_line(cases=(2, 2), free=(2, 2), not_read=1)

    ingest(location)
    run_reconcile(location)
    assert account(location) == account_line(cases=(2, 2), free=(3, 3))


def test_account_general_without_an_open_source_leaves_the_folder_over(location):
    source_change(location, without_number="general")
    case(location, "Projekt", "4711_Halle")
    ingest(location)
    case(location, "Projekt", "Formulare")
    run_reconcile(location)
    assert account(location) == account_line(cases=(1, 1), unknown=1)


@pytest.mark.parametrize("rule", [{"starting_at_year": 2021}, {"only_known": True}])
def test_account_collection_folder_not_read_by_itself_counts_its_cases(location, rule):
    """Three cases, one of them with a manifest: that one is a case, the other two are left out;
    the collection folder itself counts nowhere, its loose files are no hit."""
    source_change(location, collection_folder=[ARCHIVE_RULE])
    case(location, "Projekt", "Archiv 2020/4700_Alt")
    ingest(location)
    source_change(location, collection_folder=[{**ARCHIVE_RULE, **rule}])
    case(location, "Projekt", "Archiv 2020/4701_Alt")
    case(location, "Projekt", "Archiv 2020/4702_Alt")
    put(location.volume("Projekt") / "Archiv 2020", "daneben.txt")

    run_reconcile(location)

    assert account(location) == account_line(cases=(1, 1), outside=2)
    assert hit(location) == []


def test_account_excluded_collection_folder_is_one_folder(location):
    source_change(location, collection_folder=[ARCHIVE_RULE], exclude=["Archiv 2020"])
    case(location, "Projekt", "4711_Halle")
    ingest(location)
    for name in ("4700_Alt", "4701_Alt"):
        case(location, "Projekt", f"Archiv 2020/{name}")
    put(location.volume("Projekt") / "Archiv 2020", "daneben.txt")
    run_reconcile(location)
    assert account(location) == account_line(cases=(1, 1), outside=1)
    assert hit(location) == []


def test_account_of_an_excluded_volume_has_no_loose_files(location):
    """The root itself is hit: what lies there is left out on purpose, not left over."""
    source_change(location, exclude=["**"])
    case(location, "Projekt", "4711_Halle")
    put(location.volume("Projekt"), "oben.txt")
    run_reconcile(location)
    assert account(location) == account_line(outside=1)
    assert hit(location) == []


def test_account_without_the_types_not_checked(location):
    case(location, "Projekt", "4711_Halle")
    case(location, "Angebot", "25001_Anfrage")
    ingest(location)
    put(location.volume("Angebot"), "oben.txt")
    with access.locked(dossier(location, "Angebot", "")):
        run_reconcile(location)
    assert not_check(location)[0].startswith("nicht geprüft: Angebot (")
    assert account(location) == account_line(cases=(1, 1))
    assert hit(location) == []


def test_no_account_without_the_manifests(location, monkeypatch):
    """Otherwise every case would stand there as not read yet."""
    case(location, "Projekt", "4711_Halle")
    ingest(location)
    places.feed(monkeypatch, "vbkb.storage.manifest.stock", error=PermissionError("locked"))
    run_reconcile(location)
    assert not [z for z in header(location) if z.startswith("Bestand: ")]


def test_account_names_its_limit_only_without_numbers(location):
    limit = "Ohne Nummern gilt jeder Ordner als Vorgang; übrig bleiben dort nur lose Dateien."
    case(location, "Projekt", "Halle Nord")
    run_reconcile(location)
    assert limit not in header(location)
    assert account(location) == account_line(unknown=1)

    source_change(location, without_number="as_case")
    run_reconcile(location)
    assert header(location)[header(location).index(account(location)) + 1] == limit
    assert account(location) == account_line(not_read=1)


def test_loose_files_between_the_cases_are_one_hit_per_type(location, fake_clock):
    """System files, lock files and `_Notes.md` do not count. The next night with another number
    keeps "seit"."""
    source_change(location, collection_folder=[ARCHIVE_RULE])
    projects = location.volume("Projekt")
    case(location, "Projekt", "Archiv 2020/4700_Alt")
    ingest(location)
    system = ("Thumbs.db", "desktop.ini", ".DS_Store", "~$oben.docx", "_Notes.md")
    put(projects, "oben.txt", *system)
    put(projects / "Archiv 2020", "a.txt", "b.txt", *system)
    put(location.volume("Angebot"), *system)

    run_reconcile(location)

    (entry,) = start_page_file(location)["findings"]
    assert (entry["identifier"], entry["type"], entry["topic"]) == ("NL-21", "Projekt", "Projekt")
    assert entry["extra"] == "Archiv 2020, ganz oben"
    assert "(Dateien: 3, Orte: 2)" in entry["sentence"]
    assert account(location) == account_line(cases=(1, 1), loose_files=3)

    put(projects, "noch eine.txt", "und noch eine.txt")
    fake_clock.places(NIGHT + timedelta(days=1))
    result = run_reconcile(location)

    assert (result.hit, result.new) == (1, 0)
    (entry,) = start_page_file(location)["findings"]
    assert entry["extra"] == "ganz oben, Archiv 2020"
    assert "(Dateien: 5, Orte: 2)" in entry["sentence"]
    assert (entry["since"], entry["new"]) == (DAY, False)


def test_loose_files_of_a_collection_folder_not_listable_leave_the_type_unchecked(
    location, monkeypatch
):
    source_change(location, collection_folder=[ARCHIVE_RULE])
    case(location, "Projekt", "Archiv 2020/4700_Alt")
    ingest(location)
    put(location.volume("Projekt"), "oben.txt")
    loose_not_listable(monkeypatch, location.volume("Projekt") / "Archiv 2020")
    run_reconcile(location)
    assert "Sammelordner unlesbar: Projekt Archiv 2020" in header(location)
    assert not_check(location)[0].startswith("nicht geprüft: Projekt (")
    assert hit(location) == []
    assert account(location) == account_line()


def test_account_real_folder_named_like_the_loose_files(location, loose):
    """The real folder is read, the loose files are not: they count as not read yet."""
    put(loose / LOOSE, "a.txt", "b.txt")
    # The poll recognizes a change by the folder time; the entry so far may be of the same second.
    test_locations.time_set(loose / LOOSE, test_locations.EXAMPLE_TIME)
    ingest(location)
    run_reconcile(location)
    assert account(location) == account_line(cases=(2, 2), free=(3, 2), not_read=1)
