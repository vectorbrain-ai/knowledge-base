"""Tests for `flows.tick`: heartbeat and daemons of the addons, at most once per tick.

The cases of the channels are recast with the
neutral test addon `example`: instead of the watchers for mail and messenger, the tick starts the
daemon of the addon that is handed to it. The process start is replaced (`processes.detached`);
only `test_start_command_loads_daemon_in_fresh_process` really starts one. The clock is set.
Loading enabled addons from the config is tested with `module_directory`.
"""

import contextlib
import errno
import json
import logging
import os
import re
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests import addon_example, connector_example, quota_example
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import clock, locks, log, processes
from vbkb.config import locations, module_directory, settings
from vbkb.flows import ai_round, daemon_run, tick
from vbkb.storage import ledger, web_folder
from vbkb.tasks import heartbeat, web_output

START = datetime(2026, 10, 5, 10, 0, 0)
TICK_S = 300
DAEMON_S = 60  # default of `times.daemon_s`, the own interval of the daemons


@pytest.fixture(autouse=True)
def without_old_ones_by_products():
    log.forget_by_products()
    yield
    log.forget_by_products()


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    posed = FakeClock(START)
    posed.insert(monkeypatch, clock)
    return posed


class Environment:
    """Locations and round; inbox and web folder live in the memory."""

    def __init__(self, root: Path) -> None:
        self.locations = test_locations.fresh_locations(
            root, config={"ai": {"connector": "claude", "quota": "brake"}}, example=False
        )
        self.round = settings.for_round(settings.start(self.locations.config))
        self.web = self.locations.memory / self.round.value("dossier.web_folder")
        self.inbox = locations.compose(self.round).inbox
        self.web.mkdir()
        self.inbox.mkdir()

    def new_read(self) -> None:
        self.round = settings.for_round(settings.start(self.locations.config))

    def daemon(self, name: str = "example") -> domain.Daemon:
        return addon_example.daemon(self.locations.work_dir, name=name)

    def memory_rel_path(self) -> Path:
        rel_path = self.locations.memory.with_name("memory_rel_path")
        self.locations.memory.rename(rel_path)
        return rel_path

    def memory_back(self, rel_path: Path) -> None:
        rel_path.rename(self.locations.memory)

    def state(self) -> dict:
        text = (self.web / "_state.js").read_text(encoding="utf-8")
        return json.loads(text[text.index("{") : text.rindex("}") + 1])

    def log_of_daemon(self, name: str = "example") -> Path:
        return self.locations.log_folder / f"_{name}.log"


@pytest.fixture
def environment(tmp_path: Path, fake_clock: FakeClock) -> Environment:
    return Environment(tmp_path)


class Starts:
    """Replacement for the detached start: records command, folder and environment; fails on
    request for given modules."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.fail: dict[str, BaseException] = {}

    def __call__(self, command, *, work_dir, environment=None) -> int:
        module = list(command)[list(command).index("-m") + 1]
        if module in self.fail:
            raise self.fail[module]
        self.calls.append(
            {"command": list(command), "work_dir": work_dir, "environment": environment}
        )
        return 4000 + len(self.calls)

    @property
    def log_files(self) -> list[str]:
        return [a["environment"][log.LOG_FILE_VARIABLE] for a in self.calls]


@pytest.fixture
def starts(monkeypatch: pytest.MonkeyPatch) -> Starts:
    replace = Starts()
    monkeypatch.setattr(processes, "detached", replace)
    return replace


# --- Daemons: when they start -------------------------------------------------------------------


def test_no_daemons_starts_nothing(environment, starts):
    """Without registered, enabled addons no process starts."""
    assert tick.Tick().daemons(environment.round) == []
    assert starts.calls == []


def test_daemon_gets_exactly_one_detached_start(environment, starts):
    """Exactly one start, detached, in the code folder, with the command that
    loads the module in a fresh process; its file with "Start" is in the log folder. The
    environment gives it log file and lock ("Ende" it writes itself under the lock)."""
    daemon = environment.daemon()
    assert tick.Tick(daemons=[daemon]).daemons(environment.round) == ["example"]
    (call,) = starts.calls
    assert call["command"] == processes.start_command(addon_example.MODULE)
    assert call["work_dir"] == processes.code_folder()
    log_file = environment.log_of_daemon()
    assert call["environment"] == {
        log.LOG_FILE_VARIABLE: str(log_file),
        daemon_run.LOCK_VARIABLE: str(daemon.lock),
        daemon_run.CONFIG_VARIABLE: str(environment.round.start.config),
        module_directory.PATHS_VARIABLE: "",
    }
    lines = log_file.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} INFO [\w.]+: Start", lines[0])


def test_daemon_gets_the_valid_addon_folders(environment, starts, tmp_path):
    """A daemon from a further add-on folder must find its module in the fresh process before it
    reads a config: the environment names the valid folders of `features.addon_paths`."""
    extra = tmp_path / "extra"
    second = tmp_path / "second"
    extra.mkdir()
    second.mkdir()
    paths = [str(extra), "relative_folder", str(tmp_path / "missing"), str(second), str(extra)]
    environment.locations.config_change({"features": {"addon_paths": paths}})
    environment.new_read()
    tick.Tick(daemons=[environment.daemon()]).daemons(environment.round)
    (call,) = starts.calls
    expected = os.pathsep.join([str(extra.resolve()), str(second.resolve())])
    assert call["environment"][module_directory.PATHS_VARIABLE] == expected


def test_extra_packages_go_into_start_command(environment, starts, monkeypatch):
    """What a daemon needs in addition, it names itself;
    via `uv` it ends up as `--extra` in the command."""
    monkeypatch.setenv("UV", "uv")
    daemon = domain.Daemon(
        name="example", addon="example", module=addon_example.MODULE, extra_addon=("language",)
    )
    tick.Tick(daemons=[daemon]).daemons(environment.round)
    (call,) = starts.calls
    assert call["command"] == processes.start_command(
        addon_example.MODULE, extra_addon=["language"]
    )
    assert "--extra" in call["command"] and "language" in call["command"]


def test_running_daemon_gets_no_second_start(environment, starts):
    """If a daemon still holds its lock, it does not start a second time;
    the other one starts."""
    running, free = environment.daemon("example"), environment.daemon("second")
    lock = locks.take(running.lock)
    try:
        assert tick.Tick(daemons=[running, free]).daemons(environment.round) == ["second"]
    finally:
        locks.release(lock)
    assert starts.log_files == [str(environment.log_of_daemon("second"))]


def test_start_failure_costs_only_that_daemon(environment, starts, caplog):
    """If the start of a daemon fails, an error line is in the log, the other
    one starts, and nothing goes to the caller."""
    broken = domain.Daemon(name="broken", addon="example", module="tests.addon_example.missing")
    starts.fail["tests.addon_example.missing"] = FileNotFoundError(
        errno.ENOENT, "Das System kann die angegebene Datei nicht finden"
    )
    with caplog.at_level(logging.INFO, logger="vbkb"):
        started = tick.Tick(daemons=[broken, environment.daemon()]).daemons(environment.round)
    assert started == ["example"]
    error = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert [r.getMessage() for r in error] == [
        "Daemon broken (add-on example) not started "
        "(Das System kann die angegebene Datei nicht finden)"
    ]


def test_malformed_daemon_drops_out_alone(environment, starts, caplog):
    """A daemon without a usable name or module does not start, the other one
    does."""
    without_name = domain.Daemon(name="Großer Name", addon="example", module=addon_example.MODULE)
    without_module = domain.Daemon(name="without_module", addon="example", module="kein modul")
    with caplog.at_level(logging.INFO, logger="vbkb"):
        started = tick.Tick(daemons=[without_name, without_module, environment.daemon()]).daemons(
            environment.round
        )
    assert started == ["example"]
    error = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert len(error) == 2
    assert error[0].startswith("Daemon Großer Name (add-on example) not started")
    assert error[1].startswith("Daemon without_module (add-on example) not started")
    assert not environment.log_of_daemon("without_module").exists()


def test_failure_when_triggering_breaks_nothing(environment, starts, monkeypatch, caplog):
    """If the trigger fails as a whole, an empty
    list comes back, with one line in the log."""

    def broken(_round):
        raise RuntimeError("Anpassung unbrauchbar")

    monkeypatch.setattr(tick.locations, "compose", broken)
    with caplog.at_level(logging.INFO, logger="vbkb"):
        assert tick.Tick(daemons=[environment.daemon()]).daemons(environment.round) == []
    assert starts.calls == []
    assert any("Anpassung unbrauchbar" in r.getMessage() for r in caplog.records)


def test_no_memory_means_no_start(environment, starts):
    """If the memory is not reachable, nothing starts; once it is back, the
    daemon starts on the next call, without waiting for a tick."""
    counter = tick.Tick(daemons=[environment.daemon()])
    rel_path = environment.memory_rel_path()
    assert counter.daemons(environment.round) == []
    assert starts.calls == []
    environment.memory_back(rel_path)
    assert counter.daemons(environment.round) == ["example"]


def test_missing_volume_does_not_stop_daemons(environment, starts):
    """Start check: a missing volume does not stop the daemons."""
    environment.locations.volume("Projekt").rename(environment.locations.file_store / "rel_path")
    assert tick.Tick(daemons=[environment.daemon()]).daemons(environment.round) == ["example"]


def test_at_most_one_start_per_tick(environment, starts, fake_clock):
    """Calls within the interval of the daemons (`times.daemon_s`, not `times.tick_s`) do not
    start, the first one after it does."""
    counter = tick.Tick(daemons=[environment.daemon()])
    assert counter.daemons(environment.round) == ["example"]
    fake_clock.before_places(timedelta(seconds=DAEMON_S - 1))
    assert counter.daemons(environment.round) == []
    fake_clock.before_places(timedelta(seconds=1))
    assert counter.daemons(environment.round) == ["example"]
    assert len(starts.calls) == 2


def test_tick_reads_interval_on_every_use(environment, starts, fake_clock):
    """The interval comes from the round on every use."""
    counter = tick.Tick(daemons=[environment.daemon()])
    counter.daemons(environment.round)
    environment.locations.config_change({"times": {"daemon_s": 30}})
    environment.new_read()
    fake_clock.before_places(timedelta(seconds=30))
    assert counter.daemons(environment.round) == ["example"]


def test_one_tick_for_all_rounds(environment, starts):
    """The tick belongs to the process, not to the round — two rounds shortly after
    each other start the daemon once."""
    counter = tick.Tick(daemons=[environment.daemon()])
    counter.daemons(environment.round)
    environment.new_read()
    counter.daemons(environment.round)
    assert len(starts.calls) == 1


# --- Beside a block -----------------------------------------------------------------------------


def test_thread_does_both_at_the_shorter_interval(environment, starts, monkeypatch):
    """Beside the block a thread writes the heartbeat and starts the daemons; it wakes at the
    shorter of the two intervals."""
    environment.locations.config_change({"times": {"tick_s": 7, "daemon_s": 1}})
    environment.new_read()
    launched = threading.Event()
    launch = processes.detached

    def detached(*arguments, **more):
        launched.set()
        return launch(*arguments, **more)

    monkeypatch.setattr(processes, "detached", detached)
    with tick.Tick(daemons=[environment.daemon()]).running(environment.round):
        assert not (environment.web / "_state.js").exists()
        assert launched.wait(5)
    assert len(starts.calls) == 1
    assert (environment.web / "_state.js").exists()
    assert (environment.inbox / "_pulse.json").exists()


@pytest.mark.parametrize("error", [None, ValueError("broken"), KeyboardInterrupt()])
def test_thread_ends_with_the_block(environment, monkeypatch, error):
    """The end of the block, also by an exception, waits for a tick under way; after it the
    thread is gone and writes nothing any more."""
    monkeypatch.setattr(tick, "_interval_s", lambda round_: 0.01)
    begun, finished = threading.Event(), threading.Event()

    def slow(*_) -> None:
        begun.set()
        time.sleep(0.2)
        finished.set()

    monkeypatch.setattr(tick, "_heartbeat_write", slow)
    with contextlib.suppress(ValueError, KeyboardInterrupt):
        with tick.Tick().running(environment.round):
            assert begun.wait(10)
            if error is not None:
                raise error
    assert finished.is_set()
    assert not any(thread.name == tick.THREAD for thread in threading.enumerate())


def test_daemon_log_is_rotated_when_full(environment, starts):
    """`_<daemon>.log` too moves to the archive from `machine.log_max_mb`."""
    log_file = environment.log_of_daemon()
    log_file.write_bytes(b"x" * (1024 * 1024 + 1))
    environment.locations.config_change({"machine": {"log_max_mb": 1}})
    environment.new_read()
    tick.Tick(daemons=[environment.daemon()]).daemons(environment.round)
    assert list(environment.locations.log_folder.glob("_example_*.log.gz"))
    assert log_file.read_text(encoding="utf-8").endswith(": Start\n")


# --- Heartbeat ----------------------------------------------------------------------------------


def test_heartbeat_at_most_once_per_tick_with_actual_time(environment, fake_clock):
    """In between at most once per tick, with the time of writing."""
    counter = tick.Tick()
    counter.heartbeat(environment.round)
    assert environment.state()["time"] == "2026-10-05T10:00:00"
    fake_clock.before_places(timedelta(seconds=120))
    counter.heartbeat(environment.round)
    assert environment.state()["time"] == "2026-10-05T10:00:00"
    fake_clock.before_places(timedelta(seconds=TICK_S - 120))
    counter.heartbeat(environment.round)
    assert environment.state()["time"] == "2026-10-05T10:05:00"
    assert json.loads((environment.inbox / "_pulse.json").read_text(encoding="utf-8"))


def test_heartbeat_always_at_end_of_round(environment, fake_clock):
    """At the end of the round once more, even within the tick."""
    counter = tick.Tick()
    counter.heartbeat(environment.round)
    fake_clock.before_places(timedelta(seconds=30))
    assert counter.heartbeat(environment.round, immediately=True) is True
    assert environment.state()["time"] == "2026-10-05T10:00:30"


def test_heartbeat_does_not_shift_daemon_tick(environment, starts, fake_clock):
    """Each task has its own tick."""
    counter = tick.Tick(daemons=[environment.daemon()])
    counter.daemons(environment.round)
    fake_clock.before_places(timedelta(seconds=40))
    counter._beat(environment.round)  # writes the first heartbeat, does not start
    assert len(starts.calls) == 1
    fake_clock.before_places(timedelta(seconds=DAEMON_S - 40))
    counter._beat(environment.round)  # daemons due, heartbeat not yet
    assert len(starts.calls) == 2
    assert environment.state()["time"] == "2026-10-05T10:00:40"


def test_daemons_in_their_own_interval_heartbeat_per_tick(environment, starts, fake_clock):
    """Over one tick (`times.tick_s`) the daemons start every `times.daemon_s`, the heartbeat
    only once."""
    counter = tick.Tick(daemons=[environment.daemon()])
    written = []
    for _ in range(TICK_S // DAEMON_S):
        counter.daemons(environment.round)
        written.append(counter.heartbeat(environment.round))
        fake_clock.before_places(timedelta(seconds=DAEMON_S))
    assert len(starts.calls) == TICK_S // DAEMON_S
    assert written.count(True) == 1


def test_no_memory_means_no_heartbeat(environment):
    """Without the company memory it writes nothing and reports nothing."""
    counter = tick.Tick()
    rel_path = environment.memory_rel_path()
    assert counter.heartbeat(environment.round) is False
    assert log.failure_by_products() == []
    environment.memory_back(rel_path)
    assert counter.heartbeat(environment.round) is True


def test_write_failure_in_between_holds_nothing_up(environment, starts, monkeypatch, caplog):
    """If the heartbeat fails in between (volume full), the log warns, the daemons start
    anyway; the next state names it."""
    real = web_folder.state_write
    full = [True]

    def write(folder, content):
        if full[0]:
            raise OSError(errno.ENOSPC, "Laufwerk voll")
        real(folder, content)

    monkeypatch.setattr(web_folder, "state_write", write)
    counter = tick.Tick(daemons=[environment.daemon()])
    with caplog.at_level(logging.INFO, logger="vbkb"):
        counter._beat(environment.round)
    assert len(starts.calls) == 1
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert "overview heartbeat skipped (Laufwerk voll)" in warnings
    full[0] = False
    counter.heartbeat(environment.round, immediately=True)
    texts = [v["text"] for v in environment.state()["incident"]]
    assert any(
        t.startswith("Lebenszeichen der Übersicht nicht geschrieben (Laufwerk voll)") for t in texts
    )
    counter.heartbeat(environment.round, immediately=True)
    assert environment.state()["incident"] == []


def test_failed_pulse_shows_in_same_state(environment, monkeypatch):
    """A failed `_pulse.json` shows up right away in the state of the same round."""

    def denied(*_):
        raise OSError(errno.EACCES, "Zugriff verweigert")

    monkeypatch.setattr(heartbeat.pulse, "write", denied)
    tick.Tick().heartbeat(environment.round, immediately=True)
    texts = [v["text"] for v in environment.state()["incident"]]
    assert any(
        t.startswith("Lebenszeichen im Briefkasten nicht geschrieben (Zugriff verweigert)")
        for t in texts
    )


def test_parallel_threads_write_once_per_tick(environment, monkeypatch):
    """Several threads ask, within the same tick only one writes."""
    real = heartbeat.state_write
    written: list[datetime] = []

    def tally(round_, *, now, by_products=()):
        written.append(now)
        real(round_, now=now, by_products=by_products)

    monkeypatch.setattr(heartbeat, "state_write", tally)
    counter = tick.Tick()
    barrier = threading.Barrier(8)

    def thread():
        barrier.wait()
        counter.heartbeat(environment.round)

    threads = [threading.Thread(target=thread) for _ in range(8)]
    for f in threads:
        f.start()
    for f in threads:
        f.join()
    assert len(written) == 1


# --- AI part: heartbeat with `ai_condition` and page "KI-Kontingent" ---------------------------

AI_PAGE = web_output.AI_PAGE


def _pulse(environment: Environment) -> dict:
    return json.loads((environment.inbox / "_pulse.json").read_text(encoding="utf-8"))


def _load(connector: domain.AiConnector | None = connector_example.CONNECTOR):
    """Loads the test connector for the name from `ai_connector` (or none) and records the names."""
    question: list[str] = []

    def load(name: str) -> domain.AiConnector | None:
        question.append(name)
        return connector

    load.question = question
    return load


def _calculator(
    environment: Environment,
    monkeypatch: pytest.MonkeyPatch,
    calculator: domain.QuotaCalculator = quota_example.CALCULATOR,
) -> None:
    """Chooses the test quota calculator via `ai.quota` and mounts it for this test only: release
    and display of the composed connector come from it."""
    environment.locations.config_change({"ai": {"quota": quota_example.NAME}})
    environment.new_read()
    monkeypatch.setitem(sys.modules, quota_example.MODULE, quota_example.as_module(calculator))


def test_tick_with_connector_writes_ai_condition_and_ai_page(environment, monkeypatch):
    """With the connector named in `ai_connector`,
    `ai_condition` is in the heartbeat (no AI process: "laeuft_nicht", name of the connector and
    the display its quota calculator supplies), the page "KI-Kontingent" is in the web folder and
    the start page links to it."""
    _calculator(environment, monkeypatch)
    load = _load()

    tick.Tick(load=load).heartbeat(environment.round, immediately=True)

    assert load.question == ["claude"]  # the value of `ai.connector` in the config
    condition = _pulse(environment)["ai_condition"]
    assert condition["condition"] == "running_not"
    assert condition["connector"] == {"name": "example", "display": quota_example.DISPLAY}
    assert "KI-Anschluss: example" in (environment.web / AI_PAGE).read_text(encoding="utf-8")
    assert f'href="{AI_PAGE}"' in (environment.web / "index.html").read_text(encoding="utf-8")


def test_ai_condition_ok_while_ai_process_runs(environment):
    """If the AI process holds its lock, the condition is "ok"."""
    lock = locks.take(ai_round.lock_file(environment.locations.work_dir))
    try:
        tick.Tick(load=_load()).heartbeat(environment.round, immediately=True)
    finally:
        locks.release(lock)
    assert _pulse(environment)["ai_condition"]["condition"] == "ok"


def test_connector_with_wait_time_is_listed_under_waiting(environment, monkeypatch):
    """In the tick: if the (composed) connector says no until 12:00 — the
    release comes from its quota calculator —, every class with "bis" and "grund" is listed under
    "wartet"."""
    until = START.replace(hour=12)
    no = quota_example.calculator(no=True, until=until, reason="Fenster voll", recorded=[])
    _calculator(environment, monkeypatch, no)

    tick.Tick(load=_load()).heartbeat(environment.round, immediately=True)

    wait = _pulse(environment)["ai_condition"]["wait"]
    assert wait["request"] == {"until": "2026-10-05T12:00:00", "reason": "Fenster voll"}
    assert wait["maintenance"] == {"until": "2026-10-05T12:00:00", "reason": "Fenster voll"}


def test_no_connector_means_ai_switched_off(environment):
    """If no connector loads (empty or not loadable), the AI is "aus" — in the heartbeat
    and on the page."""
    tick.Tick(load=_load(None)).heartbeat(environment.round, immediately=True)

    condition = _pulse(environment)["ai_condition"]
    assert condition["condition"] == "disabled" and condition["connector"] is None
    page = (environment.web / AI_PAGE).read_text(encoding="utf-8")
    assert "KI abgeschaltet: kein KI-Anschluss eingestellt" in page


def test_without_ai_part_neither_ai_condition_nor_page(environment):
    """Off means off: A tick without loading the connector (AI round off) writes no
    `ai_condition` and no page "KI-Kontingent"."""
    tick.Tick().heartbeat(environment.round, immediately=True)
    assert "ai_condition" not in _pulse(environment)
    assert not (environment.web / AI_PAGE).exists()


def test_ai_page_per_tick_written_only_when_content_changed(environment, fake_clock):
    """The page is built every tick, but written only when its
    content changed; the tick does not rewrite the start page for it."""
    counter = tick.Tick(load=_load())
    counter.heartbeat(environment.round, immediately=True)
    page, index = environment.web / AI_PAGE, environment.web / "index.html"
    beforehand = (page.stat().st_mtime_ns, index.stat().st_mtime_ns)

    fake_clock.before_places(timedelta(seconds=TICK_S))
    assert counter.heartbeat(environment.round) is True

    assert (page.stat().st_mtime_ns, index.stat().st_mtime_ns) == beforehand


def test_next_tick_restores_overview_written_without_ai_part(environment, fake_clock):
    """If a run writes the overview without the AI part (page and card drop out), the next tick
    brings both back."""
    counter = tick.Tick(load=_load())
    counter.heartbeat(environment.round, immediately=True)
    book = ledger.open_ledger(environment.round.start.log_folder)
    web_output.overview_write(environment.round, book=book)
    assert not (environment.web / AI_PAGE).exists()

    fake_clock.before_places(timedelta(seconds=TICK_S))
    counter.heartbeat(environment.round)

    assert (environment.web / AI_PAGE).exists()
    assert f'href="{AI_PAGE}"' in (environment.web / "index.html").read_text(encoding="utf-8")


def test_tick_leaves_the_files_of_the_settings_to_the_run(environment):
    """A changed filter text rebuilds pages with the dossier structure; that would hold up the
    heartbeat."""
    tick.Tick(load=_load()).heartbeat(environment.round, immediately=True)
    assert (environment.web / "index.html").is_file()
    assert not (environment.web.parent / web_folder.DOSSIER_STRUCTURE).exists()
    assert not (environment.web.parent / web_folder.CUSTOMIZATION).exists()


def test_page_waits_for_the_next_tick_while_the_run_writes(environment, fake_clock):
    """While the run writes its web output, the tick leaves the page alone but writes the
    heartbeat at once; the next tick brings the page."""
    counter = tick.Tick(load=_load())
    with web_output.LOCK:
        assert counter.heartbeat(environment.round) is True
    assert not (environment.web / AI_PAGE).exists()
    assert environment.state()["incident"] == []
    assert "ai_condition" in _pulse(environment)

    fake_clock.before_places(timedelta(seconds=TICK_S))
    counter.heartbeat(environment.round)

    assert (environment.web / AI_PAGE).exists()
    assert not web_output.LOCK.locked()


def test_failed_ai_page_shows_in_state_and_is_gone_next_time(environment, fake_clock, monkeypatch):
    """If the page fails in the first round (file locked), the state says
    "Seite KI-Kontingent nicht geschrieben (Datei gesperrt) · …"; the next state has no
    incidents."""
    real = web_folder.page_write
    locked = [True]

    def write(web, name, text):
        if name == AI_PAGE and locked[0]:
            raise OSError(errno.EACCES, "Datei gesperrt")
        return real(web, name, text)

    monkeypatch.setattr(web_folder, "page_write", write)
    counter = tick.Tick(load=_load())
    counter.heartbeat(environment.round, immediately=True)
    texts = [v["text"] for v in environment.state()["incident"]]
    assert texts == [
        "Seite KI-Kontingent nicht geschrieben (Datei gesperrt) · Montag, 5.10., 10:00 Uhr"
    ]
    assert "ai_condition" in _pulse(environment)

    locked[0] = False
    fake_clock.before_places(timedelta(seconds=TICK_S))
    counter.heartbeat(environment.round, immediately=True)
    assert environment.state()["incident"] == []
    assert (environment.web / AI_PAGE).exists()


def test_missing_volume_still_writes_ai_page(environment):
    """Start check: a missing volume does not stop the page "KI-Kontingent"."""
    environment.locations.volume("Projekt").rename(environment.locations.file_store / "rel_path")
    tick.Tick(load=_load()).heartbeat(environment.round, immediately=True)
    assert (environment.web / AI_PAGE).exists()


# --- Really starting ----------------------------------------------------------------------------


def test_start_command_loads_daemon_in_fresh_process(tmp_path, monkeypatch):
    """The command loads the module of the addon in a
    fresh process, in the code folder; its output ends up in its log."""
    monkeypatch.delenv("UV", raising=False)
    environment = Environment(tmp_path)
    assert tick.Tick(daemons=[environment.daemon()]).daemons(environment.round) == ["example"]
    log_file = environment.log_of_daemon()
    end = clock.monotonic() + 60
    while clock.monotonic() < end:
        if addon_example.LINE in log_file.read_text(encoding="utf-8"):
            break
        clock.sleep(0.2)
    lines = log_file.read_text(encoding="utf-8").splitlines()
    assert lines[0].endswith(": Start")
    assert addon_example.LINE in lines[1:]
