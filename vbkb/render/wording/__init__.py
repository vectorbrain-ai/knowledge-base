"""Wordings: the fixed texts that staff see — in one place, one key per text.

Here are the entries of the notice board for requests, the incidents and the heartbeat
of the
start page, the texts of the web pages in the form of the recording (also the core part
of the
page "AI quota") and the warning on suspected encryption. The wordings stand per
language in
one language file each (`de.py`, `en.py`, …: `TEXTS` with the same keys, and `NAME`); the files
that are there are the languages (`catalog.languages`); `CORE` is the catalog of the core.
Whoever
needs a text calls `text` with the key and the values of the placeholders — in the
language
that `use` has set. What is composed from values (times, titles, shortening) is
computed by
the functions below; weekdays and time forms are keys too.

Pure: times are passed in, there is no clock and no file.
"""

import textwrap
from collections.abc import Iterable
from datetime import datetime

from vbkb import domain
from vbkb.base import catalog

REASON_CHAR = 200

languages = catalog.languages
use = catalog.use
language = catalog.language

CORE = catalog.Catalog.of_package(__name__)
text = CORE.text

_TITLE_PER_TRIGGER = {
    domain.FaultTrigger.LOGOUT: "fault.logout",
    domain.FaultTrigger.HALTED: "fault.halted",
    domain.FaultTrigger.AI_FROM: "fault.ai_from",
    domain.FaultTrigger.QUOTA: "fault.quota",
    domain.FaultTrigger.CONNECTOR: "fault.connector",
    domain.FaultTrigger.ROUND: "fault.round",
    domain.FaultTrigger.ENCRYPTION: "fault.encryption",
    domain.FaultTrigger.MAIL: "fault.mail",
    domain.FaultTrigger.DAEMON: "fault.daemon",
}


# --- Times ------------------------------------------------------------------------------------


def _day(time: datetime) -> str:
    return text("time.day", weekday=text(f"weekday.{time.weekday()}"), time=time)


def time_text(time: datetime) -> str:
    """ "Freitag, 3.7., 07:45 Uhr", in English with ISO date: weekday, day and time of day."""
    return text("time.clock", day=_day(time))


def time_of_day(time: datetime, now: datetime) -> str:
    """ "10:00" on the same day as `now`, otherwise with short weekday "Do 10:00"."""
    if time.date() == now.date():
        return f"{time:%H:%M}"
    return f"{text(f'weekday_short.{time.weekday()}')} {time:%H:%M}"


def period_text(from_: datetime, until: datetime) -> str:
    """A period; within one day the day appears only once, "Uhr" only at the end."""
    if from_.date() == until.date():
        return text("time.period_same_day", begin=_day(from_), end=until)
    return text("time.period", begin=_day(from_), end=_day(until))


# --- Incidents --------------------------------------------------------------------------------


def shortened(reason: str) -> str:
    """A reason cut to at most `REASON_CHAR` characters; what is longer ends with "…"."""
    if len(reason) <= REASON_CHAR:
        return reason
    return reason[: REASON_CHAR - 1] + "…"


def affected(error_line: Iterable[str]) -> str:
    """The affected places of the startup check, each once: "das Gedächtnis und das
    Laufwerk Projekt". An error line begins with the place, followed by a colon;
    the place names of the set language are recognized (the lines of the startup check)."""
    memory = text("start_check.memory")
    ledger_places = {text("start_check.work_dir"), text("start_check.log_folder")}
    places: list[str] = []
    for line in error_line:
        name = line.partition(":")[0].strip()
        if name == memory:
            place = text("place.memory")
        elif name in ledger_places:
            place = text("place.ledger")
        else:
            place = text("place.volume", type=name)
        if place not in places:
            places.append(place)
    if len(places) < 2:
        return "".join(places)
    return ", ".join(places[:-1]) + text("place.and") + places[-1]


def fault_title(trigger: domain.FaultTrigger, base_text: str) -> str:
    """The title of a fault as on the start page; for the startup check it names the
    affected places from the error lines of the `base_text`. For suspected encryption
    the `base_text` is the whole warning and also the title (it appears exactly once like
    this)."""
    if trigger is domain.FaultTrigger.PRECHECK:
        return text("fault.precheck", affected=affected(base_text.splitlines()))
    if trigger is domain.FaultTrigger.ENCRYPTION and base_text:
        return shortened(base_text)
    return text(_TITLE_PER_TRIGGER[trigger])


def _with_reason(trigger: domain.FaultTrigger, reason: str) -> str:
    title = fault_title(trigger, reason)
    if not reason or trigger is domain.FaultTrigger.ENCRYPTION:
        return title
    single_line = "; ".join(line for line in reason.splitlines() if line)
    return text("incident.with_reason", title=title, reason=shortened(single_line))


def incident_open(trigger: domain.FaultTrigger, reason: str, since: datetime) -> str:
    """An open fault: "<title> (<reason>) · since <time>"; without a reason only the title."""
    return text("incident.open", title=_with_reason(trigger, reason), time=time_text(since))


def incident_fix(trigger: domain.FaultTrigger, reason: str, begin: datetime, end: datetime) -> str:
    """A fixed fault: "fixed: <title> (<reason>) · <from> – <to>"."""
    return text(
        "incident.fix",
        title=_with_reason(trigger, reason),
        period=period_text(begin, end),
    )


def _reason_single_line(reason: str | None) -> str:
    if not reason:
        return text("incident.without_reason")
    return shortened("; ".join(line for line in reason.splitlines() if line) or reason)


def case_open(folder: str, reason: str | None, since: datetime) -> str:
    """A case that failed twice: "<folder>: not read in, failed twice
    (<reason>) · since <time>"."""
    return text(
        "incident.case_failed",
        folder=folder,
        reason=_reason_single_line(reason),
        time=time_text(since),
    )


def case_fix(folder: str, reason: str | None, begin: datetime, end: datetime) -> str:
    """The same case after a successful read: "fixed: … · <from> – <to>"."""
    return text(
        "incident.case_fix",
        folder=folder,
        reason=_reason_single_line(reason),
        period=period_text(begin, end),
    )


def by_product(what: str, reason: str, time: datetime) -> str:
    """A file that could not be written in the round: with the time of day of the round,
    without "since" and never "fixed"."""
    return text(
        "incident.not_written",
        what=what,
        reason=_reason_single_line(reason),
        time=time_text(time),
    )


def ai_wait(reason: str | None, until: datetime | None) -> str:
    """A refusal by the AI connector: "waiting until <time> (<reason>)", without a time of day
    "waiting (<reason>)"; without a reason "no details", a long reason shortened."""
    reason_text = _reason_single_line(reason)
    if until is None:
        return text("ai.wait", reason=reason_text)
    return text("ai.wait_until", time=time_text(until), reason=reason_text)


def ledger_not_readable(error: str) -> str:
    """The first incident when the ledger cannot be read."""
    return text("incident.ledger_not_readable", error=shortened(error))


# --- Warning of `vbkb ai-quota` ---------------------------------------------------------------

QUOTA_WARNING_WIDTH = 80
QUOTA_WARNING_FRAME = "#"


def quota_warning() -> list[str]:
    """The warning of `vbkb ai-quota`, one source for every quota calculator: an empty line, a
    frame of characters, the warning wrapped inside the frame, the frame, an empty line. What a
    calculator says about its own numbers is its own text. No line is wider than
    `QUOTA_WARNING_WIDTH`."""
    edge = QUOTA_WARNING_FRAME * 2
    inner = QUOTA_WARNING_WIDTH - 2 * (len(edge) + 1)
    border = QUOTA_WARNING_FRAME * QUOTA_WARNING_WIDTH
    framed = [
        f"{edge} {line.ljust(inner)} {edge}" for line in _wrapped(text("ai_quota.warning"), inner)
    ]
    return [
        "",
        border,
        *framed,
        border,
        "",
    ]


def _wrapped(sentence: str, width: int) -> list[str]:
    """The sentence in lines of at most `width` columns, broken only between words."""
    return textwrap.wrap(sentence, width, break_on_hyphens=False, break_long_words=False)


# --- Mails of the alert -----------------------------------------------------------------------


def date_time(time: datetime) -> str:
    """Day and time of day for mails: German with dots, English with ISO date."""
    return text("time.date_time", time=time)


def date_text(time: datetime) -> str:
    """Only the day: German with dots, English as ISO date."""
    return text("time.date", time=time)


def mail_title(trigger: domain.FaultTrigger, base_text: str) -> str:
    """The title of a fault in the subject: as on the start page, only the startup check in
    lowercase ("kommt nicht an … heran")."""
    if trigger is domain.FaultTrigger.PRECHECK:
        return text("alert.title.precheck", affected=affected(base_text.splitlines()))
    return fault_title(trigger, base_text)


def mail_subject(company: str, title: str, mail_type: domain.MailType | None = None) -> str:
    """ "[Wissensdatenbank <company>] Scan-Rechner: <title>", for reminder and all-clear with
    "Erinnerung:" or "behoben:" before the title; without a company name only
    "[Wissensdatenbank]"."""
    preamble = "" if mail_type is None else text(f"alert.preamble.{mail_type.value}")
    return text(
        "alert.subject", company=f" {company}" if company else "", preamble=preamble, title=title
    )


def mail_text(
    trigger: domain.FaultTrigger,
    base_text: str,
    since: datetime,
    *,
    mail_type: domain.MailType,
    end: datetime | None = None,
    display: str | None = None,
) -> str:
    """The text of a mail about a fault: what is going on and since when, with reason (for the
    startup check the error lines); a reminder says up front that it persists; an all-clear
    names
    the period up to `end`. `display`: the display of the AI connector, appended unread. At
    the
    end it always says that the scan computer sends the mail by itself."""
    parts: list[str] = []
    if mail_type is domain.MailType.ALL_CLEAR:
        title = fault_title(trigger, base_text)
        period = period_text(since, end if end is not None else since)
        parts.append(text("alert.fix", title=title, period=period))
        own = f"alert.fix.{trigger.value}"
        if CORE.has(own):
            parts.append(text(own))
    else:
        if mail_type is domain.MailType.REMINDER:
            parts.append(text("alert.reminder"))
        parts.append(
            text(
                f"alert.text.{trigger.value}",
                time=date_time(since),
                reason=base_text or text("incident.without_reason"),
                affected=affected(base_text.splitlines()),
            )
        )
    if display:
        parts.append(text("alert.display", display=display))
    parts.append(text("alert.fuss"))
    return "\n\n".join(parts) + "\n"


def test_mail_text(
    enabled: bool, deadlines: Iterable[tuple[domain.FaultTrigger, str, int | None]]
) -> str:
    """The text of the test mail: that sending works, whether the alert is on, and per trigger
    when it is reported. `deadlines`: per trigger the unit (`immediately`, `min`, `h`,
    `off`) and
    the number for it."""
    lines = []
    for trigger, unit, count in deadlines:
        if trigger is domain.FaultTrigger.PRECHECK:
            title = text("alert.test.precheck")
        else:
            title = fault_title(trigger, "")
        if unit in ("min", "h"):
            when = text(f"alert.test.to_{unit}", count=count)
        else:
            when = text(f"alert.test.{unit}")
        lines.append(text("alert.test.trigger", title=title, when=when))
    parts = [
        text("alert.test.text", triggers="\n".join(lines)),
        text("alert.test.enabled" if enabled else "alert.test.is_from"),
        text("alert.fuss"),
    ]
    return "\n\n".join(parts) + "\n"
