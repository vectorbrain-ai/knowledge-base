"""Set clock and set file and folder times."""

import threading
import time
import types
from datetime import datetime, timedelta

import pytest

from tests.environment import fake_clock as clock_tool
from tests.environment import locations as location_tool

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
