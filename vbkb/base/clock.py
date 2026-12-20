"""Clock, pause and the time fact of the files: local time, ISO without zone, to the second.

Every caller accesses it through the module (`clock.now()`), so that tests can set the clock
in one place.
"""

import time
from datetime import datetime

FORMAT = "%Y-%m-%dT%H:%M:%S"


def now() -> datetime:
    """The wall clock in local time, without zone."""
    return datetime.now()


def monotonic() -> float:
    """Seconds of a clock that never jumps; only for intervals and deadlines.

    `perf_counter` instead of `monotonic`: both never jump, but under Windows (Python 3.12,
    `GetTickCount64`) `monotonic` counts only in steps of 15.6 ms, so that a short pause can be
    measured as 0.
    """
    return time.perf_counter()


def sleep(seconds: float) -> None:
    """Waits the given time."""
    time.sleep(seconds)


def time_fact(moment: datetime) -> str:
    """A point in time as the text of the files; one with a zone is converted to local time."""
    if moment.tzinfo is not None:
        moment = moment.astimezone().replace(tzinfo=None)
    return moment.strftime(FORMAT)


def time_fact_read(text: str) -> datetime:
    """Reads exactly the form of `time_fact`; any other form is a `ValueError`."""
    moment = datetime.strptime(text, FORMAT)
    if time_fact(moment) != text:
        raise ValueError(f"not a time fact of the form {FORMAT}: {text!r}")
    return moment
