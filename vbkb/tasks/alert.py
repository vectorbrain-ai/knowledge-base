"""Alert: mail open faults to the recipients after their deadline, with reminder and all-clear;
the state lives only in the ledger (system log and table `mail`), never in a file next to it.

**Per round** (`round`, in the service after the start check, even if it fails):

1. The check of the AI connector (`check()`), even if mail is off: if it reports something of
   severity fault, "AI connector reports a fault" (`connector`) is open (its text: its
   messages), otherwise over. If the check itself fails, the fault stays as it is (not checked
   is not over), and the other triggers go on. Without a connector nothing is checked.
2. If mail is off (`features.alert.enabled`) or there are no recipients, no mail goes out;
   "mail not sent" (`mail`) is then over. The faults stay open in the system log.
3. Which mails are due is computed by `due_items` from the system log and mails alone (one
   deadline per fault, counted from detection): the first one as soon as the deadline of the
   trigger is reached; after that one reminder per `retry_h` after the last one sent (0 =
   none); when a reported fault is over, the all-clear once (`all_clear`). "Round failed"
   (`round`) and "mail not sent" (`mail`) never go by mail. If the last dispatch failed, it is
   tried again at the earliest `WAIT_TO_FAILURE` later, with the usual subject.
4. Sending goes only through `mail_dispatch`. If a dispatch fails, it is in the ledger and in
   the log, "mail not sent" is open (text: the reason), and nothing more is tried in this
   round; if one succeeds, it is over. None of this aborts the round.

If the ledger is not readable, no mail goes out (otherwise every round would mail anew). The
test mail (`test_mail`) goes out even when the alert is switched off and is not in the ledger.
"""

import dataclasses
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any

from vbkb import domain
from vbkb.base import clock, log
from vbkb.config import settings
from vbkb.render import wording
from vbkb.storage import ledger, mail_dispatch
from vbkb.tasks import faults

SECTION = "features.alert"
SMTP = f"{SECTION}.smtp"
PASSWORD = "STOERMELDUNG_SMTP_PASS"
# What the mail account is for — goes only into the reason of `NotSend` (an error text, English).
PURPOSE = "mail account for fault alerts"
WAIT_TO_FAILURE = timedelta(minutes=60)
# Faults for which the mail brings along the display of the AI connector (such as the
# instructions for logging in again, which only the connector knows).
WITH_DISPLAY = frozenset(
    {
        domain.FaultTrigger.LOGOUT,
        domain.FaultTrigger.HALTED,
        domain.FaultTrigger.AI_FROM,
        domain.FaultTrigger.QUOTA,
        domain.FaultTrigger.CONNECTOR,
    }
)
IMMEDIATELY = "immediately"
DISABLED = "disabled"
MINUTES = "min"
HOURS = "h"

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


@_fixed
class Rules:
    """What the config says about mailing: on, recipients, per trigger the deadline from detection
    (`None`: never), the interval of the reminders (`None`: none) and whether an all-clear is
    sent."""

    enabled: bool
    recipient: tuple[str, ...]
    deadlines: Mapping[domain.FaultTrigger, timedelta | None]
    retry: timedelta | None
    all_clear: bool


@_fixed
class Due:
    """A due mail: for the fault `trigger` with its text and beginning; for the all-clear with
    its end."""

    trigger: domain.FaultTrigger
    mail_type: domain.MailType
    since: datetime
    text: str
    end: datetime | None = None


@_fixed
class _Sequence:
    """A fault from its detection (`begin_id`) to its end (`end`, empty: open)."""

    trigger: domain.FaultTrigger
    begin_id: int
    since: datetime
    text: str
    end: datetime | None = None


# --- Rules from the config --------------------------------------------------------------------


def deadlines(round_: settings.Settings) -> list[tuple[domain.FaultTrigger, str, int]]:
    """Per trigger that can be mailed, when: `immediately`, after `min` or `h` in a row (with the
    number) or `disabled`. "Round failed" and "mail not sent" are missing: never by mail."""
    trigger = domain.FaultTrigger

    def value(name: str) -> Any:
        return round_.value(f"{SECTION}.{name}")

    def switch(name: str) -> tuple[str, int]:
        return (IMMEDIATELY, 0) if value(name) else (DISABLED, 0)

    def figure(name: str, unit: str, null: str) -> tuple[str, int]:
        count = value(name)
        return (unit, count) if count else (null, 0)

    return [
        (trigger.PRECHECK, *figure("precheck_starting_at_min", MINUTES, IMMEDIATELY)),
        (trigger.LOGOUT, *switch("logout")),
        (trigger.HALTED, *figure("halted_starting_at_h", HOURS, DISABLED)),
        (trigger.AI_FROM, *switch("ai_from")),
        (trigger.QUOTA, *switch("quota")),
        (trigger.CONNECTOR, IMMEDIATELY, 0),
        (trigger.ENCRYPTION, IMMEDIATELY, 0),
        (trigger.DAEMON, IMMEDIATELY, 0),
    ]


def rules(round_: settings.Settings) -> Rules:
    """The rules of the alert from the config of this round."""
    hours = round_.value(f"{SECTION}.retry_h")
    return Rules(
        enabled=round_.value(f"{SECTION}.enabled"),
        recipient=tuple(round_.value(f"{SECTION}.recipient")),
        deadlines={trigger: _deadline(unit, count) for trigger, unit, count in deadlines(round_)},
        retry=timedelta(hours=hours) if hours else None,
        all_clear=round_.value(f"{SECTION}.all_clear"),
    )


def _deadline(unit: str, count: int) -> timedelta | None:
    if unit == MINUTES:
        return timedelta(minutes=count)
    if unit == HOURS:
        return timedelta(hours=count)
    return timedelta(0) if unit == IMMEDIATELY else None


# --- Which mails are due (pure) ---------------------------------------------------------------


def due_items(
    events: Iterable[domain.SystemEvent],
    mails: Iterable[ledger.MailLine],
    now: datetime,
    rules_: Rules,
) -> list[Due]:
    """The due mails from the fault events and the mails so far, the oldest fault first. Per
    trigger only its last fault counts, and of the mails only those after its detection. If the
    last dispatch failed and `WAIT_TO_FAILURE` has not passed, nothing is due."""
    mails = sorted(mails, key=lambda mail: mail.id)
    if mails and not mails[-1].send and now - mails[-1].time < WAIT_TO_FAILURE:
        return []
    due: list[Due] = []
    for sequence in _following(events).values():
        own = [m for m in mails if m.trigger is sequence.trigger and m.id > sequence.begin_id]
        notify = [m for m in own if m.send and m.mail_type is not domain.MailType.ALL_CLEAR]
        mail_type = _mail_type(sequence, own, notify, now, rules_)
        if mail_type is not None:
            due.append(
                Due(
                    trigger=sequence.trigger,
                    mail_type=mail_type,
                    since=sequence.since,
                    text=sequence.text,
                    end=sequence.end,
                )
            )
    return sorted(due, key=lambda f: f.since if f.end is None else f.end)


def _mail_type(
    sequence: _Sequence,
    own: Sequence[ledger.MailLine],
    notify: Sequence[ledger.MailLine],
    now: datetime,
    rules_: Rules,
) -> domain.MailType | None:
    if sequence.end is not None:
        all_clear = any(m.send and m.mail_type is domain.MailType.ALL_CLEAR for m in own)
        if rules_.all_clear and notify and not all_clear:
            return domain.MailType.ALL_CLEAR
        return None
    deadline = rules_.deadlines.get(sequence.trigger)
    if deadline is None:
        return None
    if not notify:
        return domain.MailType.NEW if now - sequence.since >= deadline else None
    if rules_.retry is not None and now - notify[-1].time >= rules_.retry:
        return domain.MailType.REMINDER
    return None


def _following(
    events: Iterable[domain.SystemEvent],
) -> dict[domain.FaultTrigger, _Sequence]:
    """Per trigger the last fault, as `fault_state` reads it: open through "detect", the text from
    the last detecting or changing, over through "past"."""
    last: dict[domain.FaultTrigger, _Sequence] = {}
    for line in sorted(events, key=lambda e: e.id):
        trigger = line.trigger
        if trigger is None:
            continue
        so_far = last.get(trigger)
        open_ = so_far is not None and so_far.end is None
        if line.event is domain.Event.FAULT_DETECT and not open_:
            last[trigger] = _Sequence(
                trigger=trigger, begin_id=line.id, since=line.time, text=line.text or ""
            )
        elif open_ and line.event in (
            domain.Event.FAULT_DETECT,
            domain.Event.FAULT_CHANGE,
        ):
            last[trigger] = dataclasses.replace(so_far, text=line.text or "")
        elif open_ and line.event is domain.Event.FAULT_PAST:
            last[trigger] = dataclasses.replace(so_far, end=line.time)
    return last


# --- Round ------------------------------------------------------------------------------------


def run_round(
    round_: settings.Settings,
    *,
    connector: domain.AiConnector | None = None,
    process: domain.Process | str = domain.Process.SERVICE,
) -> list[ledger.MailLine]:
    """One round of the alert; returns the attempts of this round (sent or failed).
    `connector`: the chosen AI connector, with the keys in `round_`; without it, it is not
    checked."""
    book = ledger.open_ledger(round_.start.log_folder)
    connector_check(book, round_, connector, process=process)
    rules_ = rules(round_)
    if not (rules_.enabled and rules_.recipient):
        faults.alert_close(book, process=process, trigger=domain.FaultTrigger.MAIL)
        return []
    due = due_items(ledger.fault_event(book), ledger.mails(book), clock.now(), rules_)
    if not due:
        return []
    account = _account(round_)
    display = _display(round_, connector, due)
    attempts: list[ledger.MailLine] = []
    for mail in due:
        line = _send(
            book,
            account,
            rules_.recipient,
            round_.value("company.name"),
            mail,
            display if mail.trigger in WITH_DISPLAY else None,
            process,
        )
        attempts.append(line)
        if not line.send:
            break
    return attempts


def connector_check(
    book: ledger.Ledger,
    round_: settings.Settings,
    connector: domain.AiConnector | None,
    *,
    process: domain.Process | str = domain.Process.SERVICE,
) -> None:
    """Aligns "AI connector reports a fault" with the check of the connector: open with the texts
    of its messages of severity fault, otherwise over. A connector without a check has nothing
    to report; if it fails, the fault stays as it is."""
    if connector is None:
        return
    texts, reason = _foreign(lambda: _fault_text(connector, round_))
    if reason is not None:
        _log.error("Check of AI connector %s failed: %s", connector.name, reason)
        return
    trigger = domain.FaultTrigger.CONNECTOR
    if texts:
        faults.alert_notify(book, process=process, trigger=trigger, text="\n".join(texts))
    else:
        faults.alert_close(book, process=process, trigger=trigger)


def _fault_text(connector: domain.AiConnector, round_: settings.Settings) -> list[str]:
    """The texts of the check messages of the connector with severity fault."""
    check = connector.check
    if check is None:
        return []
    return [m.text for m in check(round_) if m.severity == domain.Severity.FAULT]


def _display(
    round_: settings.Settings,
    connector: domain.AiConnector | None,
    due: Iterable[Due],
) -> str | None:
    """The display of the connector, only if a mail needs it; if it fails, it is missing."""
    if connector is None:
        return None
    all_clear = domain.MailType.ALL_CLEAR
    if not any(f.trigger in WITH_DISPLAY and f.mail_type is not all_clear for f in due):
        return None
    display, reason = _foreign(lambda: str(connector.display(round_)))
    if reason is not None:
        _log.warning("Display of AI connector %s missing in the mail: %s", connector.name, reason)
    return display


def _send(
    book: ledger.Ledger,
    account: mail_dispatch.Account,
    recipient: Sequence[str],
    company: str,
    mail: Due,
    display: str | None,
    process: domain.Process | str,
) -> ledger.MailLine:
    """Send a mail and enter it; open or close "mail not sent"."""
    new = mail.mail_type is domain.MailType.NEW
    subject = wording.mail_subject(
        company, wording.mail_title(mail.trigger, mail.text), None if new else mail.mail_type
    )
    text = wording.mail_text(
        mail.trigger,
        mail.text,
        mail.since,
        mail_type=mail.mail_type,
        end=mail.end,
        display=None if mail.mail_type is domain.MailType.ALL_CLEAR else display,
    )
    trigger_mail = domain.FaultTrigger.MAIL
    try:
        mail_dispatch.send(account, recipient, subject, text)
    except mail_dispatch.NotSend as error:
        reason = str(error) or type(error).__name__
        _log.error("Fault notice not sent (%s): %s", subject, reason)
        line = ledger.mail_enter(
            book, trigger=mail.trigger, mail_type=mail.mail_type, send=False, error=reason
        )
        faults.alert_notify(book, process=process, trigger=trigger_mail, text=reason)
        return line
    _log.info("Fault notice sent: %s", subject)
    line = ledger.mail_enter(book, trigger=mail.trigger, mail_type=mail.mail_type, send=True)
    faults.alert_close(book, process=process, trigger=trigger_mail)
    return line


def _foreign(tasks: Callable[[], Any]) -> tuple[Any, str | None]:
    """Run code of the AI connector (check, display): the result, or on an error none and
    "<error type>: <text>". Base exceptions pass through."""
    try:
        return tasks(), None
    except Exception as error:
        return None, f"{type(error).__name__}: {log.error_text(error)}"


# --- Test mail --------------------------------------------------------------------------------


def test_mail(round_: settings.Settings) -> None:
    """Sends the test mail to all recipients, even if the alert is off: that sending works, whether
    the alert is on and when which trigger is reported.
    `mail_dispatch.NotSend` if it does not go out; it is not in the ledger."""
    rules_ = rules(round_)
    subject = wording.mail_subject(round_.value("company.name"), wording.text("alert.test.title"))
    text = wording.test_mail_text(rules_.enabled, deadlines(round_))
    mail_dispatch.send(_account(round_), rules_.recipient, subject, text)


def _account(round_: settings.Settings) -> mail_dispatch.Account:
    """The mail account of the alert; what it is for (`PURPOSE`, English) appears only in the reason
    of `mail_dispatch.NotSend` when the password is missing."""
    return mail_dispatch.account(round_, SMTP, password_name=PASSWORD, purpose=PURPOSE)
