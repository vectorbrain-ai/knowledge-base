"""Open, change and close faults in the system log; plus the suspicion of encryption.

A fault stands in the system log exactly through its changes: "erkannt" on opening, "geändert"
when its text changes, "vorbei" on closing. The same state writes nothing, so the ledger grows
with changes, not with rounds. Whether a fault is open is computed solely by `fault_state` from
the system log; only writing is done here. `notify`/`close` take the triggers of the service
(precheck, round, encryption, failure of a package service), `ai_notify`/`ai_close` those of the
AI (logged out, halted, switched off, quota calculator), `alert_notify`/`alert_close` those of
the alert
("AI connector reports a fault" from the check of the connector, "Mail nicht verschickt") — one
place per fault that opens and closes it.

The suspicion is the share of failed among the last `last` read attempts, whenever they
were. If it is above `share_percent`, the fault "Verschlüsselung" is open, with share and number
in the text; if they change, the fault changes; if it is below again, it is over. If there are
not yet `last` read attempts, no check is made. No distinction is made whether the files are
new, changed or renamed. Files that stay unreadable are not read again and therefore not counted
again.
"""

from vbkb import domain
from vbkb.render import wording
from vbkb.rules import fault_state
from vbkb.storage import ledger

TRIGGERS = frozenset(
    {
        domain.FaultTrigger.PRECHECK,
        domain.FaultTrigger.ROUND,
        domain.FaultTrigger.ENCRYPTION,
        domain.FaultTrigger.DAEMON,
    }
)
AI_TRIGGERS = frozenset(
    {
        domain.FaultTrigger.LOGOUT,
        domain.FaultTrigger.HALTED,
        domain.FaultTrigger.AI_FROM,
        domain.FaultTrigger.QUOTA,
    }
)
ALERT_TRIGGERS = frozenset({domain.FaultTrigger.CONNECTOR, domain.FaultTrigger.MAIL})


def notify(
    book: ledger.Ledger,
    *,
    process: domain.Process | str,
    trigger: domain.FaultTrigger | str,
    text: str,
) -> domain.SystemEvent | None:
    """Records the fault with this text: opens it ("erkannt") if it is not open, writes "geändert"
    if the text is a different one, otherwise nothing (`None`)."""
    return _notify(book, process, _trigger(trigger, TRIGGERS), text)


def close(
    book: ledger.Ledger,
    *,
    process: domain.Process | str,
    trigger: domain.FaultTrigger | str,
) -> domain.SystemEvent | None:
    """Writes "vorbei" if the fault is open; otherwise nothing (`None`)."""
    return _close(book, process, _trigger(trigger, TRIGGERS))


def ai_notify(
    book: ledger.Ledger,
    *,
    process: domain.Process | str,
    trigger: domain.FaultTrigger | str,
    text: str,
) -> domain.SystemEvent | None:
    """Like `notify`, for the faults of the AI (`AI_TRIGGERS`)."""
    return _notify(book, process, _trigger(trigger, AI_TRIGGERS), text)


def ai_close(
    book: ledger.Ledger,
    *,
    process: domain.Process | str,
    trigger: domain.FaultTrigger | str,
) -> domain.SystemEvent | None:
    """Like `close`, for the faults of the AI; "KI abgeschaltet" is closed only by a human."""
    return _close(book, process, _trigger(trigger, AI_TRIGGERS))


def alert_notify(
    book: ledger.Ledger,
    *,
    process: domain.Process | str,
    trigger: domain.FaultTrigger | str,
    text: str,
) -> domain.SystemEvent | None:
    """Like `notify`, for the faults of the alert (`ALERT_TRIGGERS`)."""
    return _notify(book, process, _trigger(trigger, ALERT_TRIGGERS), text)


def alert_close(
    book: ledger.Ledger,
    *,
    process: domain.Process | str,
    trigger: domain.FaultTrigger | str,
) -> domain.SystemEvent | None:
    """Like `close`, for the faults of the alert."""
    return _close(book, process, _trigger(trigger, ALERT_TRIGGERS))


def _notify(
    book: ledger.Ledger,
    process: domain.Process | str,
    trigger: domain.FaultTrigger,
    text: str,
) -> domain.SystemEvent | None:
    so_far = fault_state.open_fault(ledger.fault_event(book), trigger)
    if so_far is None:
        event = domain.Event.FAULT_DETECT
    elif so_far.text != text:
        event = domain.Event.FAULT_CHANGE
    else:
        return None
    return ledger.event_enter(book, process=process, event=event, trigger=trigger, text=text)


def _close(
    book: ledger.Ledger,
    process: domain.Process | str,
    trigger: domain.FaultTrigger,
) -> domain.SystemEvent | None:
    if fault_state.open_fault(ledger.fault_event(book), trigger) is None:
        return None
    return ledger.event_enter(book, process=process, event=domain.Event.FAULT_PAST, trigger=trigger)


def suspicion_check(
    book: ledger.Ledger,
    *,
    process: domain.Process | str,
    last: int,
    share_percent: float,
) -> int | None:
    """Counts the failed among the last `last` read attempts and adjusts the fault
    "Verschlüsselung" accordingly; returns the number, `None` as long as there are fewer attempts
    (then no check is made). Above `share_percent` (not equal) the fault is open, otherwise
    an open one is closed."""
    was_read, failed = ledger.last_reading(book, last)
    trigger = domain.FaultTrigger.ENCRYPTION
    if was_read < last:
        close(book, process=process, trigger=trigger)
        return None
    share = 100 * failed / was_read
    if share > share_percent:
        text = wording.text("suspicion.warning", share=_percent(share), last=was_read, count=failed)
        notify(book, process=process, trigger=trigger, text=text)
    else:
        close(book, process=process, trigger=trigger)
    return failed


def _percent(share: float) -> str:
    """One decimal place with a comma, whole numbers without: "30", "41,7"."""
    return f"{share:.1f}".removesuffix(".0").replace(".", ",")


def _trigger(
    trigger: domain.FaultTrigger | str, allowed: frozenset[domain.FaultTrigger]
) -> domain.FaultTrigger:
    trigger = domain.FaultTrigger(trigger)
    if trigger not in allowed:
        raise ValueError(f"Fault {trigger.value!r} does not belong to this run")
    return trigger
