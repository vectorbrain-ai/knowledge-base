"""Tests for `storage.ai_ledger`: running AI sessions under `running\\ai\\<no>.lock`."""

import os
import signal
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import clock, locks
from vbkb.storage import ai_ledger

CODE_FOLDER = Path(__file__).resolve().parent.parent
START = datetime(2026, 12, 10, 23, 15, 0)
DOSSIER_1 = "0123456789ab"
DOSSIER_2 = "ba9876543210"


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    posed = FakeClock(START)
    posed.insert(monkeypatch, clock)
    return posed


@pytest.fixture
def work_dir(tmp_path: Path, fake_clock: FakeClock):
    folder = tmp_path / "tasks"
    folder.mkdir()
    yield folder
    # What a test has not deregistered must not disturb the next one.
    for lock in list(locks._held.values()):
        if str(folder) in str(lock.path):
            locks.release(lock)


def _lock(work_dir: Path, num: int) -> Path:
    return work_dir / "running" / "ai" / f"{num}.lock"


def test_without_folder_nothing_runs(work_dir):
    assert ai_ledger.run_end(work_dir) == []
    assert not (work_dir / "running").exists()


def test_login_counts_and_logout_no_longer_counts(work_dir):
    """A session registers at the start and deregisters at the end."""
    login = ai_ledger.login(work_dir, dossier_id=DOSSIER_1, category=domain.AiCategory.REQUEST)
    assert login.num == 1
    assert _lock(work_dir, 1).is_file()
    session = ai_ledger.run_end(work_dir)[0]
    assert session.num == 1
    assert session.dossier_id == DOSSIER_1
    assert session.category is domain.AiCategory.REQUEST
    assert session.since == START
    assert session.process == os.getpid()
    ai_ledger.logout(login)
    assert ai_ledger.run_end(work_dir) == []
    assert _lock(work_dir, 1).is_file(), "liegen gebliebene Dateien werden nicht aufgeräumt"


def test_logout_twice_is_silent(work_dir):
    login = ai_ledger.login(work_dir, dossier_id=None, category="maintenance")
    ai_ledger.logout(login)
    ai_ledger.logout(login)
    assert ai_ledger.run_end(work_dir) == []


def test_session_without_dossier(work_dir):
    """Work without a dossier (parties or "hello", say) carries no dossier ID."""
    ai_ledger.login(work_dir, dossier_id=None, category="legacy")
    session = ai_ledger.run_end(work_dir)[0]
    assert session.dossier_id is None
    assert session.category is domain.AiCategory.LEGACY


def test_task_type_and_size_are_entered(work_dir):
    ai_ledger.login(
        work_dir, dossier_id=DOSSIER_1, category="maintenance", task_type="documents", size_kb=80
    )
    ai_ledger.login(work_dir, dossier_id=DOSSIER_2, category="request")
    first, second = ai_ledger.run_end(work_dir)
    assert (first.task_type, first.size_kb) == ("documents", 80)
    assert (second.task_type, second.size_kb) == (None, None)


@pytest.mark.parametrize("further", ["", ', "task_type": 7, "size_kb": "much"'])
def test_a_file_without_them_is_still_read(work_dir, further):
    """An entry of an older version names neither task type nor size; both stay empty, also if
    something else stands there."""
    login = ai_ledger.login(work_dir, dossier_id=None, category="legacy")
    _lock(work_dir, login.num).write_text(
        '4711 2026-12-10T01:00:00\n{"dossier_id": "0123456789ab", "category": "maintenance"'
        + further
        + "}",
        encoding="utf-8",
    )
    [session] = ai_ledger.run_end(work_dir)
    assert (session.process, session.dossier_id) == (4711, DOSSIER_1)
    assert session.category is domain.AiCategory.MAINTENANCE
    assert (session.task_type, session.size_kb) == (None, None)


def test_several_sessions_by_number_and_free_number_is_reused(work_dir):
    first = ai_ledger.login(work_dir, dossier_id=DOSSIER_1, category="maintenance")
    secondary = ai_ledger.login(work_dir, dossier_id=DOSSIER_2, category="request")
    assert (first.num, secondary.num) == (1, 2)
    assert [(s.num, s.dossier_id) for s in ai_ledger.run_end(work_dir)] == [
        (1, DOSSIER_1),
        (2, DOSSIER_2),
    ]
    ai_ledger.logout(first)
    assert [s.num for s in ai_ledger.run_end(work_dir)] == [2]
    third = ai_ledger.login(work_dir, dossier_id=DOSSIER_1, category="maintenance")
    assert third.num == 1
    assert ai_ledger.run_end(work_dir)[0].category is domain.AiCategory.MAINTENANCE


def test_leftover_entry_does_not_count(work_dir):
    """The entry of a crashed process does not count; its number becomes free."""
    old = _lock(work_dir, 1)
    old.parent.mkdir(parents=True)
    old.write_text(
        '4711 2026-12-10T01:00:00\n{"dossier_id": "0123456789ab", "category": "pflege"}',
        encoding="utf-8",
    )
    assert ai_ledger.run_end(work_dir) == []
    new = ai_ledger.login(work_dir, dossier_id=DOSSIER_2, category="maintenance")
    assert new.num == 1
    assert [s.dossier_id for s in ai_ledger.run_end(work_dir)] == [DOSSIER_2]


def test_foreign_files_in_the_folder_are_not_sessions(work_dir):
    folder = work_dir / "running" / "ai"
    folder.mkdir(parents=True)
    for name in ("notiz.txt", "x.lock", "01.lock", "0.lock", "1.lock.tmp", "1000.lock"):
        (folder / name).write_text("irgendwas", encoding="utf-8")
    assert ai_ledger.run_end(work_dir) == []
    assert ai_ledger.login(work_dir, dossier_id=None, category="maintenance").num == 1


def test_held_lock_without_entry_counts_with_empty_fields(work_dir):
    """Whoever is just registering already counts: lock held, dossier and category not there yet."""
    lock = locks.take(_lock(work_dir, 3))
    assert lock is not None
    try:
        session = ai_ledger.run_end(work_dir)[0]
    finally:
        locks.release(lock)
    assert session.num == 3
    assert session.category is None
    assert session.dossier_id is None
    assert session.process == os.getpid()


@pytest.mark.parametrize(
    ("dossier_id", "category"),
    [
        ("keine-id", "maintenance"),
        ("", "maintenance"),
        (DOSSIER_1, "dringend"),
        (DOSSIER_1.upper(), "maintenance"),
    ],
)
def test_invalid_details_register_nothing(work_dir, dossier_id, category):
    with pytest.raises(ValueError):
        ai_ledger.login(work_dir, dossier_id=dossier_id, category=category)
    assert not (work_dir / "running").exists()


HOLDER = """
import os
import sys
from pathlib import Path
from vbkb.storage import ai_ledger
ai_ledger.login(Path(sys.argv[1]), dossier_id=sys.argv[2], category="legacy")
print("ready", os.getpid(), flush=True)
sys.stdin.readline()
"""


def test_session_of_another_process_counts_until_it_ends(work_dir):
    """Only a held lock counts — even if the process ends without deregistering.

    The holder reports its own process number: under Windows `python.exe` of a virtual
    environment can be a launcher that runs the interpreter as a child process."""
    process = subprocess.Popen(
        [sys.executable, "-c", HOLDER, str(work_dir), DOSSIER_2],
        cwd=CODE_FOLDER,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        word, holder = process.stdout.readline().split()
        assert word == "ready"
        run_end = ai_ledger.run_end(work_dir)
        assert [(s.num, s.dossier_id, s.process) for s in run_end] == [(1, DOSSIER_2, int(holder))]
        assert run_end[0].category is domain.AiCategory.LEGACY
        own = ai_ledger.login(work_dir, dossier_id=DOSSIER_1, category="maintenance")
        assert own.num == 2
        assert len(ai_ledger.run_end(work_dir)) == 2
        os.kill(int(holder), signal.SIGTERM)
        process.wait(timeout=60)
        assert [s.num for s in ai_ledger.run_end(work_dir)] == [2]
    finally:
        process.kill()
        process.wait(timeout=60)
        process.stdin.close()
        process.stdout.close()
        process.stderr.close()
