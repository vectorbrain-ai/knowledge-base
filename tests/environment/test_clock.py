"""Set clock and set file and folder times."""

import threading
import time
import types
from datetime import datetime, timedelta

import pytest

from tests.environment import fake_clock as clock_tool
from tests.environment import locations as location_tool
from vbkb.base import clock as clock_module

START = datetime(2030, 6, 7, 23, 30)  # Friday, at night


def test_clock_stands_still_until_it_is_set():
    fake_clock = clock_tool.FakeClock(START)
    assert fake_clock.now() == START
    time.sleep(0.01)
    assert fake_clock.now() == START
    assert fake_clock.now().weekday() == 4


def test_advance_moves_both_clocks_set_moves_only_the_wall_clock():
    fake_clock = clock_tool.FakeClock(START)
    m0 = fake_clock.monotonic()
    fake_clock.before_places(timedelta(minutes=5))
    assert fake_clock.now() == START + timedelta(minutes=5)
    assert fake_clock.monotonic() == m0 + 300

    fake_clock.places(START - timedelta(hours=1))
    assert fake_clock.now() == START - timedelta(hours=1)
    assert fake_clock.monotonic() == m0 + 300


def test_sleep_does_not_wait_and_is_recorded():
    fake_clock = clock_tool.FakeClock(START)
    beforehand = time.monotonic()
    fake_clock.sleep(3600)
    fake_clock.sleep(1.5)
    assert time.monotonic() - beforehand < 1
    assert fake_clock.now() == START + timedelta(seconds=3601.5)
    assert fake_clock.pauses == [3600, 1.5]


def test_clock_keeps_running_while_work_is_done():
    fake_clock = clock_tool.FakeClock(START, per_query_params=timedelta(seconds=10))
    assert fake_clock.now() == START
    assert fake_clock.now() == START + timedelta(seconds=10)
    assert fake_clock.monotonic() == pytest.approx(20)
    assert fake_clock.now() == START + timedelta(seconds=30)


def test_clock_is_thread_safe():
    fake_clock = clock_tool.FakeClock(START, per_query_params=timedelta(seconds=1))
    seen = []

    def worker():
        for _ in range(200):
            seen.append(fake_clock.now())

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(set(seen)) == 1000


def test_install_replaces_the_time_functions_of_a_module(monkeypatch):
    clock = types.ModuleType("test_time")
    real = datetime.now
    clock.now = real
    clock.monotonic = time.monotonic
    clock.sleep = time.sleep

    fake_clock = clock_tool.FakeClock(START)
    with monkeypatch.context() as m:
        fake_clock.insert(m, clock)
        assert clock.now() == START
        clock.sleep(60)
        assert clock.now() == START + timedelta(minutes=1)
        assert clock.monotonic() == 60
    assert clock.now is real


def test_install_with_a_missing_name_is_rejected(monkeypatch):
    time = types.ModuleType("test_time")
    time.now = datetime.now
    with pytest.raises(AttributeError):
        clock_tool.FakeClock(START).insert(monkeypatch, time)
    clock_tool.FakeClock(START).insert(monkeypatch, time, monotonic=None, sleep=None)
    assert time.now() == START


def test_set_file_and_folder_time(tmp_path):
    folder = tmp_path / "Vorgang"
    folder.mkdir()
    file = folder / "a.txt"
    file.write_text("x", encoding="utf-8")
    time = datetime(2029, 1, 2, 3, 4, 5)
    for path in (file, folder):
        location_tool.time_set(path, time)
        assert datetime.fromtimestamp(path.stat().st_mtime) == time


# --- `clock.sleep_until`: pausing in steps by the wall clock -----------------------------------


def _set(monkeypatch) -> clock_tool.FakeClock:
    fake_clock = clock_tool.FakeClock(START)
    fake_clock.insert(monkeypatch, clock_module)
    return fake_clock


def test_sleep_until_pauses_in_steps_the_last_one_only_to_the_deadline(monkeypatch):
    fake_clock = _set(monkeypatch)
    deadline = START + timedelta(minutes=3, seconds=30)
    gaps = list(clock_module.sleep_until(deadline, 60))
    assert gaps == [
        timedelta(0),
        timedelta(seconds=60),
        timedelta(seconds=60),
        timedelta(seconds=60),
    ]
    assert fake_clock.pauses == [60, 60, 60, 30]
    assert fake_clock.now() == deadline


def test_sleep_until_shows_a_jump_of_the_wall_clock_during_the_sleep(monkeypatch):
    fake_clock = _set(monkeypatch)
    slept = []

    def sleep(seconds):
        fake_clock.sleep(seconds)
        slept.append(seconds)
        if len(slept) == 2:  # the machine sleeps during the second step
            fake_clock.places(START + timedelta(hours=1, minutes=30))

    monkeypatch.setattr(clock_module, "sleep", sleep)
    gaps = []
    for gap in clock_module.sleep_until(START + timedelta(hours=2), 60):
        gaps.append(gap)
        if len(gaps) == 4:
            break
    assert gaps == [
        timedelta(0),
        timedelta(seconds=60),
        timedelta(hours=1, minutes=29),
        timedelta(seconds=60),
    ]


def test_sleep_until_ends_after_the_planned_duration_when_the_wall_clock_goes_back(monkeypatch):
    """The wall clock is set back an hour during the second step (end of summer time): the pause
    still ends after the five minutes planned at the call, by the monotonic clock."""
    fake_clock = _set(monkeypatch)
    slept = []

    def sleep(seconds):
        fake_clock.sleep(seconds)
        slept.append(seconds)
        if len(slept) == 2:
            fake_clock.places(START - timedelta(minutes=58))

    monkeypatch.setattr(clock_module, "sleep", sleep)
    gaps = list(clock_module.sleep_until(START + timedelta(minutes=5), 60))

    assert sum(slept) == 300
    assert fake_clock.pauses == [60] * 5
    assert len(gaps) == 5


def test_sleep_until_stops_at_once_on_break(monkeypatch):
    fake_clock = _set(monkeypatch)
    for _ in clock_module.sleep_until(START + timedelta(hours=1), 60):
        break
    assert fake_clock.pauses == []
    for number, _ in enumerate(clock_module.sleep_until(START + timedelta(hours=1), 60)):
        if number == 1:
            break
    assert fake_clock.pauses == [60]


@pytest.mark.parametrize("before", [timedelta(0), timedelta(seconds=1), timedelta(hours=3)])
def test_sleep_until_with_a_past_deadline_yields_nothing(monkeypatch, before):
    fake_clock = _set(monkeypatch)
    assert list(clock_module.sleep_until(START - before, 60)) == []
    assert fake_clock.pauses == []
