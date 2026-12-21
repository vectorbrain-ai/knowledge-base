"""Clock, pause and the time fact of the files: local time, ISO without zone, to the second.

Every caller accesses it through the module (`clock.now()`), so that tests can set the clock
in one place.
"""

import time
from collections.abc import Iterator
from datetime import datetime, timedelta

FORMAT = "%Y-%m-%dT%H:%M:%S"
# A gap between two steps of `sleep_until` longer than twice the step, and at least this long,
# means the machine slept in between (a step itself never lasts that long while awake)
SLEPT_MIN_S = 120.0
# The longest step of a pause, whatever `times.daemon_s` says: Windows puts a machine woken by a
# wake timer without user input back to sleep after about 2 min, so the waking must be noticed
# before that (it shows only at the end of the step that slept)
PAUSE_STEP_MAX_S = 60.0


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


def sleep_until(deadline: datetime, step_s: float) -> Iterator[timedelta]:
    """Pauses until `deadline` by the wall clock (`now`), in steps of at most `step_s` seconds;
    the last step only up to `deadline`. A deadline already past yields nothing.

    Before each step it yields the wall clock time since the previous yield (0 the first time);
    much more than one step means the machine slept in between. The caller acts on each yield
    (start due daemons, take or leave the awake hold for the next step) and may stop at once with
    `break`. The sleep of a step runs only on the next `next()`, so an awake hold the caller keeps
    open across the yield (for instance in a `contextlib.ExitStack`) encloses that sleep.

    Steps by the wall clock instead of one long `sleep`: under Windows `time.sleep` does not
    reliably count the time the machine slept, so a single long pause can last far beyond its
    deadline; measured against the wall clock after every step, that does not matter.

    The pause also ends at the latest after the duration planned at the call (`deadline - now()`)
    by `monotonic`: if the wall clock is set back (end of summer time, by hand), the pause does
    not grow by that much. A wall clock set forward ends it early, like a sleep.
    """
    previous = now()
    limit = monotonic() + (deadline - previous).total_seconds()
    while (moment := now()) < deadline and monotonic() < limit:
        yield moment - previous
        previous = now()
        left = limit - monotonic()
        # The caller's work may have run past the deadline: then no negative pause
        sleep(max(0.0, min(step_s, (deadline - previous).total_seconds(), left)))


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
