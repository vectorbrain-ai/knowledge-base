"""Tests for `base.log`: line form, target, by-products, log file with swap."""

import errno
import gzip
import io
import logging
import os
import re
import subprocess
import sys
import threading
import types
from datetime import datetime, timedelta
from importlib.machinery import ModuleSpec
from pathlib import Path

import pytest

from tests.environment import places
from tests.environment.fake_clock import FakeClock
from vbkb.base import clock, log

CODE_FOLDER = Path(__file__).resolve().parent.parent
LINE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} (INFO|WARNING|ERROR) (\S+): (.*)$")

only_windows = pytest.mark.skipif(sys.platform != "win32", reason="Verhalten nach Windows-Art")


@pytest.fixture(autouse=True)
def _log_back_set():
    """Each test starts without a set-up log and with an empty list of by-products."""
    addon = logging.getLogger("vbkb")
    beforehand = (list(addon.handlers), addon.level, list(logging.root.handlers))
    log.forget_by_products()
    yield
    for handler in addon.handlers:
        if handler not in beforehand[0]:
            addon.removeHandler(handler)
            handler.close()
    addon.setLevel(beforehand[1])
    for handler in logging.root.handlers:
        if handler not in beforehand[2]:
            logging.root.removeHandler(handler)
    log.forget_by_products()


def _lines(text: str) -> list[str]:
    return text.splitlines()


# --- line form and target --------------------------------------------------------------------


def test_line_with_time_level_and_module(capsys):
    log.setup()
    logging.getLogger("vbkb.flows.test").warning("Akte gelesen: Bürohaus")
    logging.getLogger("vbkb.flows.test").info("[Akte] fertig")
    logging.getLogger("vbkb.flows.test").debug("zu leise")
    output = capsys.readouterr()
    lines = _lines(output.out)
    assert len(lines) == 2
    hit = LINE.match(lines[0])
    assert hit, lines[0]
    assert hit.groups() == ("WARNING", "vbkb.flows.test", "Akte gelesen: Bürohaus")
    assert LINE.match(lines[1]).group(1) == "INFO"
    assert output.err == ""


def test_target_is_stdout_at_write_time(monkeypatch):
    log.setup()
    transcript = io.StringIO()
    monkeypatch.setattr(sys, "stdout", transcript)
    logging.getLogger("vbkb.test").warning("nach dem Tausch")
    assert "nach dem Tausch" in transcript.getvalue()


def test_order_with_print(capsys):
    log.setup()
    print("first")
    logging.getLogger("vbkb.test").warning("middle")
    print("last")
    lines = _lines(capsys.readouterr().out)
    assert lines[0] == "first"
    assert lines[1].endswith("middle")
    assert lines[2] == "last"


def test_setting_up_twice_writes_once(capsys):
    log.setup()
    log.setup()
    logging.getLogger("vbkb.test").warning("once")
    assert capsys.readouterr().out.count("once") == 1


def test_fixed_target(tmp_path, capsys):
    target = tmp_path / "_ai.log"
    log.setup(target)
    logging.getLogger("vbkb.test").error("in die Datei")
    assert capsys.readouterr().out == ""
    lines = _lines(target.read_text(encoding="utf-8"))
    assert len(lines) == 1
    assert LINE.match(lines[0]).groups() == ("ERROR", "vbkb.test", "in die Datei")


def test_caplog_still_sees_the_lines(caplog):
    log.setup()
    with caplog.at_level(logging.INFO):
        logging.getLogger("vbkb.test").info("visible")
    assert [r.getMessage() for r in caplog.records] == ["visible"]


def test_foreign_libraries_stay_untouched(capsys):
    log.setup()
    logging.getLogger("pdfminer.pdfpage").warning("fremde Warnung")
    output = capsys.readouterr()
    assert "fremde Warnung" not in output.out + output.err


def test_logger_of_a_module_started_as_main_has_the_real_name(monkeypatch):
    main = types.ModuleType("__main__")
    main.__spec__ = ModuleSpec("vbkb.addons.questions.watcher", None)
    monkeypatch.setitem(sys.modules, "__main__", main)
    assert log.logger("__main__").name == "vbkb.addons.questions.watcher"
    assert log.logger("vbkb.flows.run").name == "vbkb.flows.run"


def test_logger_without_spec_stays_main(monkeypatch):
    main = types.ModuleType("__main__")
    main.__spec__ = None
    monkeypatch.setitem(sys.modules, "__main__", main)
    assert log.logger("__main__").name == "__main__"


# --- by-products -----------------------------------------------------------------------------


def test_by_product_catches_and_logs(caplog):
    further = []
    with caplog.at_level(logging.INFO):
        with log.by_product("Lebenszeichen der Übersicht", "vbkb.flows.test"):
            raise OSError(errno.ENOSPC, "Laufwerk voll")
        further.append("dahinter")
    assert further == ["dahinter"]
    (entry,) = caplog.records
    assert entry.levelno == logging.WARNING
    assert entry.name == "vbkb.flows.test"
    assert entry.getMessage() == "Lebenszeichen der Übersicht skipped (Laufwerk voll)"


def test_by_product_without_error_text_names_the_type(caplog):
    with caplog.at_level(logging.INFO), log.by_product("Übersicht", "vbkb.test"):
        raise RuntimeError()
    assert caplog.records[0].getMessage() == "Übersicht skipped (RuntimeError)"


def test_by_product_with_own_name_for_the_log(caplog):
    """The log line takes the fixed English name; the list of failed
    by-products (display) keeps the name in the configured language."""
    with caplog.at_level(logging.INFO):
        with log.by_product("Dokumentindex von 1001", "vbkb.test", log_as="document index of 1001"):
            raise OSError(errno.ENOSPC, "Laufwerk voll")
    assert caplog.records[0].getMessage() == "document index of 1001 skipped (Laufwerk voll)"
    assert log.failure_by_products() == [("Dokumentindex von 1001", "Laufwerk voll")]


def test_error_text_takes_the_text_of_the_error():
    assert log.error_text(ValueError("broken")) == "broken"
    assert log.error_text(KeyError()) == "KeyError"
    assert log.error_text(OSError(errno.EACCES, "Zugriff verweigert", "x")) == (
        "Zugriff verweigert"
    )


def test_by_product_in_a_module_started_as_main(monkeypatch, capsys):
    """The line runs under the real name, so that it does not bypass the handler."""
    main = types.ModuleType("__main__")
    main.__spec__ = ModuleSpec("vbkb.addons.questions.watcher", None)
    monkeypatch.setitem(sys.modules, "__main__", main)
    log.setup()
    with log.by_product("Rückmeldung", "__main__"):
        raise PermissionError(errno.EACCES, "Briefkasten gesperrt")
    lines = _lines(capsys.readouterr().out)
    assert LINE.match(lines[0]).groups() == (
        "WARNING",
        "vbkb.addons.questions.watcher",
        "Rückmeldung skipped (Briefkasten gesperrt)",
    )


@pytest.mark.parametrize("error", [KeyboardInterrupt, SystemExit, places.ProcessDies])
def test_by_product_lets_base_exceptions_through(error):
    with pytest.raises(error), log.by_product("Seite", "vbkb.test"):
        raise error()
    assert log.failure_by_products() == []


def test_by_product_without_error_writes_nothing(caplog):
    with caplog.at_level(logging.DEBUG), log.by_product("Seite", "vbkb.test"):
        pass
    assert caplog.records == []
    assert log.failure_by_products() == []


def test_by_product_remembers_failure():
    """Each failure stands in the list in order, also from several threads; the returned
    list is a copy."""
    with log.by_product("Seite KI-Kontingent", "vbkb.test"):
        raise PermissionError(errno.EACCES, "Datei gesperrt")

    def thread(number: int) -> None:
        with log.by_product(f"Faden {number}", "vbkb.test"):
            raise ValueError(str(number))

    threads = [threading.Thread(target=thread, args=(n,)) for n in range(20)]
    for f in threads:
        f.start()
    for f in threads:
        f.join()
    items = log.failure_by_products()
    assert items[0] == ("Seite KI-Kontingent", "Datei gesperrt")
    assert sorted(items[1:]) == sorted((f"Faden {n}", str(n)) for n in range(20))
    items.clear()
    assert len(log.failure_by_products()) == 21


def test_forget_empties():
    with log.by_product("old", "vbkb.test"):
        raise ValueError("beforehand")
    log.forget_by_products()
    with log.by_product("new", "vbkb.test"):
        raise ValueError("afterwards")
    assert log.failure_by_products() == [("new", "afterwards")]


def test_forget_only_the_reported_ones():
    """The tick reports beside the reading: a failure between its report and forgetting stays,
    also one with the same text."""
    for reason in ("a", "b"):
        with log.by_product("page", "vbkb.test"):
            raise ValueError(reason)
    reported = log.failure_by_products()
    for reason in ("b", "c"):
        with log.by_product("page", "vbkb.test"):
            raise ValueError(reason)

    log.forget_by_products([("page", "already pushed out"), *reported])

    assert log.failure_by_products() == [("page", "b"), ("page", "c")]


def test_failed_by_products_at_most_the_last_ones():
    for number in range(log.BY_PRODUCT_AT_MOST + 5):
        with log.by_product(f"Seite {number}", "vbkb.test"):
            raise ValueError("x")
    items = log.failure_by_products()
    assert len(items) == log.BY_PRODUCT_AT_MOST
    assert items[0][0] == "Seite 5"
    assert items[-1][0] == f"Seite {log.BY_PRODUCT_AT_MOST + 4}"


# --- log file --------------------------------------------------------------------------------


def _archive_lines(archive: Path) -> list[str]:
    lines = []
    for file in sorted(archive.iterdir()):
        lines += gzip.decompress(file.read_bytes()).decode("utf-8").splitlines()
    return lines


def test_appends_to_an_existing_file(tmp_path):
    path = tmp_path / "_service.log"
    path.write_bytes(b"alte Zeile\n")
    file = log.LogFile(path)
    file.write("neue Zeile\n")
    file.close()
    assert path.read_bytes() == b"alte Zeile\nneue Zeile\n"


def test_partial_lines_and_umlauts(tmp_path):
    path = tmp_path / "_ai.log"
    file = log.LogFile(path)
    file.write("Grü")
    file.write("ße an ")
    file.write("alle\nzweite ")
    assert path.read_bytes() == "Grüße an alle\n".encode()
    file.write("Zeile ohne Ende")
    file.close()
    assert path.read_bytes() == "Grüße an alle\nzweite Zeile ohne Ende".encode()


def test_swap_packs_the_full_file_into_the_archive(tmp_path, monkeypatch):
    fake_clock = FakeClock(datetime(2026, 3, 2, 8, 0, 0), per_query_params=timedelta(seconds=1))
    fake_clock.insert(monkeypatch, clock)
    path = tmp_path / "_service.log"
    archive = tmp_path / "archive"
    file = log.LogFile(path, max_bytes=200, archive=archive)
    written = [f"Zeile {n:03d} mit etwas Text" for n in range(60)]
    for line in written:
        file.write(line + "\n")
    file.close()
    names = sorted(p.name for p in archive.iterdir())
    assert names, "mindestens ein Wechsel"
    assert all(re.fullmatch(r"_service_\d{4}-\d{2}-\d{2}_\d{6}(_\d+)?\.log\.gz", n) for n in names)
    everything = _archive_lines(archive) + path.read_text(encoding="utf-8").splitlines()
    assert everything == written, "nichts verloren, jede Zeile genau einmal und in Folge"
    assert path.stat().st_size <= 200 + 40


def test_zero_means_never_swap(tmp_path):
    path = tmp_path / "_ai.log"
    archive = tmp_path / "archive"
    file = log.LogFile(path, max_bytes=0, archive=archive)
    for n in range(200):
        file.write(f"Zeile {n}\n")
    file.close()
    assert not archive.exists()
    assert len(path.read_text(encoding="utf-8").splitlines()) == 200


def test_same_second_does_not_overwrite_an_archive(tmp_path, monkeypatch):
    FakeClock(datetime(2026, 3, 2, 8, 0, 0)).insert(monkeypatch, clock)
    path = tmp_path / "_service.log"
    archive = tmp_path / "archive"
    for content in (b"erste\n", b"zweite\n", b"dritte\n"):
        path.write_bytes(content)
        assert log.swap_if_full(path, max_bytes=1, archive=archive)
    assert sorted(p.name for p in archive.iterdir()) == [
        "_service_2026-03-02_080000.log.gz",
        "_service_2026-03-02_080000_2.log.gz",
        "_service_2026-03-02_080000_3.log.gz",
    ]
    assert gzip.decompress((archive / "_service_2026-03-02_080000_3.log.gz").read_bytes()) == (
        b"dritte\n"
    )


@only_windows
def test_swap_if_full_for_the_watchers(tmp_path):
    """Swapped only if the file is full; one that is still open stays, no error."""
    path = tmp_path / "_channel_mail.log"
    archive = tmp_path / "archive"
    assert not log.swap_if_full(path, max_bytes=10, archive=archive), "missing"
    path.write_text("kurz\n", encoding="utf-8")
    assert not log.swap_if_full(path, max_bytes=10, archive=archive), "nicht voll"
    path.write_text("lang genug für einen Wechsel\n", encoding="utf-8")
    assert not log.swap_if_full(path, max_bytes=0, archive=archive), "0 heißt nie"
    with open(path, "rb"):
        assert not log.swap_if_full(path, max_bytes=10, archive=archive), "open"
    assert path.exists()
    assert not archive.exists() or not any(archive.iterdir())
    assert log.swap_if_full(path, max_bytes=10, archive=archive)
    assert not path.exists()
    assert len(list(archive.iterdir())) == 1


@only_windows
def test_failed_swap_reports_once_and_keeps_writing(tmp_path):
    path = tmp_path / "_service.log"
    archive = tmp_path / "archive"
    file = log.LogFile(path, max_bytes=50, archive=archive)
    written = [f"Zeile {n:02d} etwas Text" for n in range(20)]
    with open(path, "ab"):
        for line in written:
            file.write(line + "\n")
    file.close()
    lines = path.read_text(encoding="utf-8").splitlines()
    notices = [z for z in lines if "swap" in z]
    assert len(notices) == 1
    assert LINE.match(notices[0]).group(1) == "WARNING"
    assert "Log file swap failed (" in notices[0] and "it keeps being written" in notices[0]
    assert [z for z in lines if "swap" not in z] == written
    assert not archive.exists() or not any(archive.iterdir())


def test_from_environment_redirects_only_if_set(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(sys, "stderr", sys.stderr)
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    beforehand = sys.stdout
    assert log.from_environment() is False
    assert sys.stdout is beforehand

    path = tmp_path / "_daemon.log"
    monkeypatch.setenv(log.LOG_FILE_VARIABLE, str(path))
    assert log.from_environment() is True
    print("auf stdout")
    print("auf stderr", file=sys.stderr)
    sys.stdout.flush()
    assert path.read_text(encoding="utf-8") == "auf stdout\nauf stderr\n"


START_PART = """
import logging
from vbkb.base import log
log.from_environment()
log.setup()
print("beforehand")
logging.getLogger("vbkb.cli.test").warning("mitten drin")
print("afterwards")
"""


@pytest.mark.parametrize("rel_path", ["variable", "umgeleitet"])
def test_log_of_a_start_part_lands_in_the_file(tmp_path, rel_path):
    log_file = tmp_path / "_daemon.log"
    start_file = tmp_path / "_daemon_start.log"
    environment = dict(os.environ)
    environment.pop(log.LOG_FILE_VARIABLE, None)
    if rel_path == "variable":
        environment[log.LOG_FILE_VARIABLE] = str(log_file)
    with open(start_file, "wb") as start:
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-c", START_PART],
            cwd=CODE_FOLDER,
            env=environment,
            stdout=start,
            stderr=subprocess.STDOUT,
            timeout=60,
        )
    assert result.returncode == 0, start_file.read_text(encoding="utf-8")
    target = log_file if rel_path == "variable" else start_file
    lines = target.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "beforehand"
    assert LINE.match(lines[1]).groups() == ("WARNING", "vbkb.cli.test", "mitten drin")
    assert lines[2] == "afterwards"
    assert len(lines) == 3
    if rel_path == "variable":
        assert start_file.read_bytes() == b""
