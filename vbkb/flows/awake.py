"""Awake hold of the long-lived loops (AI process, service): when the machine is held awake, and
the pause between two rounds, by the wall clock and in steps, so that waking is noticed.
"""

import contextlib
import dataclasses
from collections.abc import Callable
from datetime import datetime, timedelta

from vbkb.base import clock, log, processes
from vbkb.config import settings
from vbkb.rules import time_rule

_log = log.logger(__name__)


@dataclasses.dataclass
class Awake:
    """The awake hold of a long-lived loop (AI process, service): decided by
    `time_rule.stay_awake` before every round and at every step of the pause, with the config
    read last, so that switching the mode of operation works without a restart.

    The hold stays taken as long as the decision stays yes: taken on no to yes, released on yes
    to no, never released and taken again between two steps; the end of the block (also by an
    exception) releases it. Where continuous operation does not hold the machine throughout
    (`processes.held_in_continuous_operation`), the rule of energy saving mode decides there too.
    `addon_end` gives the end of the last addon attempt for the afterglow (only the service has
    one); it is asked only where that rule decides.

    In energy saving mode, where waking is set up (`processes.wake_set_up`), it remembers
    in the process (never on disk) the next planned wake time (`time_rule.next_wake`). Has it
    passed when deciding, that counts as waking: the machine may have slept in a part of the
    round that was not held, and the wake timer woke it there, where no gap of the pause shows.
    A hold that could not be taken raises nothing (`processes.awake_held` warns); the next try comes
    with the next change from no to yes."""

    addon_end: Callable[[settings.Settings], datetime | None] | None = None
    held: bool = dataclasses.field(init=False, default=False)
    wake_at: datetime | None = dataclasses.field(init=False, default=None)
    _stack: contextlib.ExitStack = dataclasses.field(
        init=False, default_factory=contextlib.ExitStack
    )

    def __enter__(self) -> "Awake":
        return self

    def __exit__(self, *error: object) -> None:
        self._stack.close()
        self.held = False

    def decide(self, round_: settings.Settings, *, woke: bool) -> bool:
        """Takes or releases the hold according to the rule; returns the decision. A planned wake
        time passed since the last decision counts as `woke`."""
        saving = time_rule.energy_saving(time_rule.quiet_rest(round_.value))
        woke = self.wake_passed(round_, saving=saving) or woke
        may_sleep = saving or not processes.held_in_continuous_operation()
        end = self.addon_end(round_) if may_sleep and self.addon_end is not None else None
        awake = time_rule.stay_awake(
            saving=may_sleep,
            now=clock.now(),
            last_addon_end=end,
            afterglow=timedelta(minutes=round_.value("times.afterglow_min")),
            woke=woke,
        )
        if awake and not self.held:
            self._stack.enter_context(processes.awake_held())
            self.held = True
        elif not awake and self.held:
            self._stack.close()
            self.held = False
        return awake

    def wake_passed(self, round_: settings.Settings, *, saving: bool | None = None) -> bool:
        """Whether the remembered wake time has passed (a log line); then, and every time, the
        next one is remembered with the config `round_` (none outside energy saving mode or where
        waking is not set up)."""
        if saving is None:
            saving = time_rule.energy_saving(time_rule.quiet_rest(round_.value))
        now = clock.now()
        planned = self.wake_at
        passed = planned is not None and now >= planned
        self.wake_at = None
        if saving and processes.wake_set_up():
            self.wake_at = time_rule.next_wake(now, time_rule.wake_from(round_.value))
        if passed:
            _log.info(
                "Planned wake time %s passed; next round at once, held.", clock.time_fact(planned)
            )
        return passed

    def pause(
        self,
        read: Callable[[], settings.Settings],
        step: Callable[[settings.Settings], object] | None = None,
        *,
        worked: bool = False,
    ) -> bool:
        """The pause of one tick (`times.tick_s`) after a round, in steps of `times.daemon_s`, at
        most `clock.PAUSE_STEP_MAX_S`, by the wall clock (`clock.sleep_until`); `read` reads the
        config anew. Per step: if the gap since the previous step shows that the machine slept
        (`clock.SLEPT_MIN_S`, measured against the step width), the pause ends at once and returns
        True (the next round is the first after waking); otherwise `step` (the due daemons of
        the service), then the decision for the next step. The last step is checked as well: a
        sleep usually lasts far beyond the end of the pause. A planned wake time passed
        (`wake_passed`) ends the pause in the same way. `worked`: the round before got work done,
        the pause is held like the first round after waking. Tick and step width count from the
        config read at the start of the pause."""
        round_ = read()
        step_s = min(round_.value("times.daemon_s"), clock.PAUSE_STEP_MAX_S)
        slept_s = max(2 * step_s, clock.SLEPT_MIN_S)
        deadline = clock.now() + timedelta(seconds=round_.value("times.tick_s"))
        last = clock.now()
        for number, gap in enumerate(clock.sleep_until(deadline, step_s)):
            if gap.total_seconds() > slept_s:
                return self.woke(gap)
            if number:
                round_ = read()
            if self.wake_passed(round_):
                return True
            if step is not None:
                step(round_)
            self.decide(round_, woke=worked)
            last = clock.now()
        gap = clock.now() - last
        return self.woke(gap) if gap.total_seconds() > slept_s else False

    def woke(self, gap: timedelta) -> bool:
        """The machine slept: a log line; the wake time that woke it is not reported again (the
        next decision remembers the next one)."""
        self.wake_at = None
        _log.info("Machine woke after %d s asleep; next round at once.", gap.total_seconds())
        return True
