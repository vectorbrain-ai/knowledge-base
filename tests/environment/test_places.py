"""Abort, error, action or recording at a named place."""

import errno
import threading

import pytest

from tests.environment import places

WRITTEN: list[int] = []


def write(number: int) -> int:
    WRITTEN.append(number)
    return number


def work(count: int) -> None:
    """Probe for "mid-case": calls the place several times, catches broadly."""
    for number in range(1, count + 1):
        try:
            write(number)
        except Exception:  # this is exactly what must not swallow an abort
            WRITTEN.append(-number)


class Storage:
    def save(self, value: str) -> str:
        return value.upper()


@pytest.fixture(autouse=True)
def _empty():
    WRITTEN.clear()


PLACE = f"{__name__}.write"


def test_abort_on_third_call_ends_everything_after_it(monkeypatch):
    place = places.feed(monkeypatch, PLACE, on=3)
    with pytest.raises(places.ProcessDies):
        work(5)
    assert WRITTEN == [1, 2]
    assert place.triggered == 1
    assert [a.args for a in place.calls] == [(1,), (2,), (3,)]


def test_once_or_permanently(monkeypatch):
    error = OSError(errno.EIO, "broken")
    with monkeypatch.context() as m:
        places.feed(m, PLACE, error=error, on=2)
        work(4)
    assert WRITTEN == [1, -2, 3, 4]

    WRITTEN.clear()
    places.feed(monkeypatch, PLACE, error=error, on=2, permanent=True)
    work(4)
    assert WRITTEN == [1, -2, -3, -4]


def test_disk_full_is_an_oserror_enospc(monkeypatch):
    places.feed(monkeypatch, PLACE, error=places.disk_full())
    with pytest.raises(OSError) as error:
        write(1)
    assert error.value.errno == errno.ENOSPC


def test_error_class_is_built_anew_for_each_trigger(monkeypatch):
    places.feed(monkeypatch, PLACE, error=KeyboardInterrupt, permanent=True)
    with pytest.raises(KeyboardInterrupt):
        write(1)
    with pytest.raises(KeyboardInterrupt):
        write(2)
    assert WRITTEN == []


def test_action_before_the_call_and_then_continue(monkeypatch):
    order = []
    places.feed(monkeypatch, PLACE, error=None, action=lambda: order.append("rel_path"), on=2)
    for number in (1, 2, 3):
        order.append(write(number))
    assert order == [1, "rel_path", 2, 3]


def test_record_only(monkeypatch):
    place = places.with_write(monkeypatch, PLACE)
    assert write(number=7) == 7
    assert place.calls[0].kwargs == {"number": 7}
    assert place.triggered == 0
    assert WRITTEN == [7]


def test_trap_must_not_be_reached(monkeypatch):
    places.trap(monkeypatch, PLACE)
    with pytest.raises(places.TrapReachable, match="write"):
        work(1)
    assert WRITTEN == []


def test_method_of_a_class(monkeypatch):
    place = places.feed(monkeypatch, f"{__name__}.Storage.save", on=2)
    storage = Storage()
    assert storage.save("a") == "A"
    with pytest.raises(places.ProcessDies):
        storage.save("b")
    assert place.calls[1].args == (storage, "b")


def test_after_the_test_the_place_is_real_again(monkeypatch):
    with monkeypatch.context() as m:
        places.feed(m, PLACE, permanent=True)
        with pytest.raises(places.ProcessDies):
            write(1)
    assert write(2) == 2


def test_in_several_threads_exactly_once(monkeypatch):
    place = places.feed(monkeypatch, PLACE, error=ValueError("once"), on=25)
    error = []

    def thread():
        for number in range(10):
            try:
                write(number)
            except ValueError as e:
                error.append(e)

    threads = [threading.Thread(target=thread) for _ in range(5)]
    for f in threads:
        f.start()
    for f in threads:
        f.join()
    assert len(error) == 1
    assert len(place.calls) == 50
    assert len(WRITTEN) == 49


def test_unknown_place_is_rejected(monkeypatch):
    with pytest.raises(AttributeError):
        places.feed(monkeypatch, f"{__name__}.gives_it_not")
    with pytest.raises(AttributeError):
        places.feed(monkeypatch, "vbkb.gives_it_not.write")
    with pytest.raises(ModuleNotFoundError):
        places.feed(monkeypatch, "gives_it_not.write")
