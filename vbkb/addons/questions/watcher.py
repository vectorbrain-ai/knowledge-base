"""The watcher of a channel of the questions from the road: one cycle.

A cycle goes like this:

1. **Setup complete?** What the channel lacks is told by the channel add-on (`Access.gaps`,
   such as a secret); besides, the watcher itself checks whether the list of authorized
   persons has identifiers and the citation pattern is valid. If something is missing, it
   ends **before fetching** with one line saying what is missing.
2. **Read pointer there?** Otherwise abort with the hint how to create it — the channel is
   not even opened, instead of answering the whole inbox.
3. **Fetch:** everything after the read pointer, in one go (Telegram recognizes all voice
   messages in the process). If even that fails, the run ends without
   deadline.
4. **In order**, one attempt of the add-on type `<channel>_message` per message: latch (list,
   with mail the code; unusable messages never) → remembered answer (dropped and answered
   anew, with a warning, if one of its files has been blocked since; not checked while sending
   is off) → not fetchable/not
   recognizable → fixed hint on the voice message → attachments to the add-on under
   `attachments` → cut out the question → number from a list of several hits (`send`,
   without AI) or AI (`answer`) including checking the originals named (`send`) → remember
   the answer with the checked files → send, only through `answer` (latch d). After every
   settled message the read pointer advances (new row).
5. **Error rule** — "this question" versus "the environment": if the AI is not reachable,
   the message could not be fetched or recognized, or the dispatch is disturbed, the run ends
   at this message, everything behind it waits. Every other error ends it likewise, but with
   the error itself (the service writes it with its trace). If the message has been stuck
   longer than its deadline since its first failure (`questions.deadline_ai_min` for an AI not
   reachable, `questions.deadline_drive_min` for a file store not reachable,
   `questions.deadline_blockade_min` for the dispatch, a message not fetchable and every other
   error), it is given up:
   after "not reachable" and "not fetchable" with "not answerable" to the sender (drive, and
   files that were to be stored: their own fixed texts), otherwise
   without notice. "Too complex" and a failure of the AI at this message itself (such as a
   question that is too long) are no waiting but a hint, without a second attempt;
   a permanently rejected dispatch means skipped.

Into the log of the service (`_channel_<channel>.log`) go the summary of the run, per special
case one line with mark and reason and, on an abort, the message instead of the summary.
Nothing goes to `system`. The remember list of the unknown is kept by the
watcher only where the channel demands it (Telegram), only for text messages; if remembering
fails, it is only a warning.

What the channel add-on provides is in `Access`; what the channel has fetched, it delivers as
`Incoming` (a `channel.Message` with type, name, reason and attachments). As a service the
watcher runs via `run`: the core helper `flows.daemon_run` holds the lock of the service.
"""

from __future__ import annotations

import contextlib
import dataclasses
import enum
import uuid
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.addons import questions
from vbkb.addons.questions import answer, channel, latch, send, state, wording
from vbkb.base import clock, files, log, processes
from vbkb.config import locations, module_directory, secret_store, settings
from vbkb.flows import daemon_run
from vbkb.storage import ledger
from vbkb.tasks import attempt

ITEMS = "whitelist"
ANSWERED = "answered"
SKIPPED = "skipped"
ABANDON = "abandon"
QUIET = "quiet"

_log = log.logger(__name__)


# --- What the channel delivers ----------------------------------------------------------------


class Type(enum.StrEnum):
    """What kind of message the channel has fetched."""

    TEXT = "text"
    LANGUAGE = "language"  # recognized; text = what was recognized, "Understood" before answer
    UNUSABLE = "unusable"  # group, sticker, edited: silent
    WITHOUT_TEXT = "without_text"  # mail without readable text part
    UNREADABLE = "unreadable"  # mail not decomposable (without sender)
    TOO_LONG = "too_long"  # voice message: fixed hint
    NOTHING_UNDERSTOOD = "nothing_understood"
    NOT_RETRIEVABLE = "not_retrievable"
    FETCH_ERROR = "fetch_error"  # could not be fetched or recognized: wait until the deadline


_HINTS = {
    Type.TOO_LONG: questions.TOO_LONG,
    Type.NOTHING_UNDERSTOOD: questions.NOTHING_UNDERSTOOD,
    Type.NOT_RETRIEVABLE: questions.NOT_RETRIEVABLE,
}


@dataclasses.dataclass(frozen=True, kw_only=True)
class Incoming(channel.Message):
    """A fetched message with what the watcher needs to know about it: `type`, `name` (such as the
    @username, for the remember list), `reason` (with `FETCH_ERROR`, what is missing) and
    `attachments` (files the channel has already fetched). A plain `Message` is a text message.
    `forwarding`: a forwarding whose original message did not come as a file — then
    `texts.forwarding_not_store` is added below the upload answer."""

    type: Type = Type.TEXT
    name: str = ""
    reason: str = ""
    attachments: tuple[Path, ...] = ()
    forwarding: bool = False


_FORBIDDEN = frozenset('\\/:*?"<>|')
_DEVICES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{n}" for n in range(1, 10)}
    | {f"LPT{n}" for n in range(1, 10)}
)


LONGEST_NAME_BYTES = 200
"""Maximum bytes (UTF-8) of a name from outside, well below the 255 bytes of a name part under
Linux and the 255 UTF-16 units under Windows (a name never has more units than UTF-8 bytes)."""
_LONGEST_EXTENSION = 20


def _utf8(text: str) -> bytes:
    return text.encode("utf-8")


def _cut(text: str, limit: int) -> str:
    """`text` shortened at the end to at most `limit` bytes UTF-8, at a character boundary."""
    return _utf8(text)[:limit].decode("utf-8", "ignore")


def _harmless(z: str) -> bool:
    """Whether the character may stay in a name: not forbidden, no control character, no single
    surrogate (it has no UTF-8)."""
    return not (z in _FORBIDDEN or ord(z) < 32 or ord(z) == 127 or 0xD800 <= ord(z) <= 0xDFFF)


def secure_name(name: str, replace: str = "file") -> str:
    """A file name from outside as one single, harmless part: only the last part of a way;
    `\\ / : * ? " < > |`, control characters and single surrogates become `_`, a dot and spaces at
    the end are dropped. Longer than `LONGEST_NAME_BYTES` in UTF-8, the stem is shortened at the
    end at a character boundary, the extension stays (both systems alike).
    If nothing remains, `replace` applies; a device name (such as `CON`) gets a `_` before it."""
    last = name.replace("\\", "/").rsplit("/", 1)[-1]
    clean = "".join(z if _harmless(z) else "_" for z in last).rstrip(". ")
    if len(_utf8(clean)) > LONGEST_NAME_BYTES:
        stem, point, extension = clean.rpartition(".")
        if point and stem and len(extension) <= _LONGEST_EXTENSION:
            rest = LONGEST_NAME_BYTES - len(_utf8(extension)) - 1
            clean = f"{_cut(stem, rest)}.{extension}"
        else:
            clean = _cut(clean, LONGEST_NAME_BYTES).rstrip(". ")
    if not clean.strip("."):
        clean = replace
    if clean.split(".", 1)[0].upper() in _DEVICES:
        clean = f"_{clean}"
    return clean


def file_put(folder: Path, mark: str, number: int, name: str, content: bytes) -> Path:
    """Stores a file from a channel safely in the intermediate folder `folder`: per message and
    number a separate subfolder (two attachments of the same name do not overwrite each other),
    the name via `secure_name`, because it comes from outside. Returns the way of the file."""
    subfolder = Path(folder) / f"{secure_name(mark, 'message')}_{number}"
    file = secure_name(name)
    files.folder_create(subfolder, {file: content})
    return subfolder / file


@dataclasses.dataclass(frozen=True, kw_only=True)
class Access:
    """What the channel add-on provides about its channel: name (for add-on type, table, files,
    log), list of authorized persons, how the channel is opened (a context that yields the
    channel and closes the connection), whether it demands the secret code and which, whether it
    remembers unknown senders, what its setup lacks and the size limit of a file in MB (none:
    the channel sends no originals)."""

    channel: str
    items: Sequence[Mapping[str, Any]]
    open: Callable[[], AbstractContextManager[channel.Channel]]
    with_code: bool = False
    secret_code: str = ""
    remember_unknown: bool = False
    gaps: Sequence[str] = ()
    attachment_mb: int | None = None


@dataclasses.dataclass(frozen=True, kw_only=True)
class Context:
    """What a cycle gets from the service: the round (with the keys of `questions`), the ledger
    (with add-on type and table of the channel), the AI connector and the function of the
    add-on that accepts attachments (none: attachments are silently ignored)."""

    round: Any
    book: ledger.Ledger
    connector: domain.AiConnector | None
    attachments: Callable[[AttachmentJob], str] | None = None


@dataclasses.dataclass(frozen=True, kw_only=True)
class AttachmentJob:
    """What the add-on under `attachments` gets for a message of an authorized person with
    attachments; it returns the text that goes to the sender (empty: nothing)."""

    round: Any
    connector: domain.AiConnector | None
    book: ledger.Ledger
    run: str
    channel: str
    identifier: str
    text: str
    files: tuple[Path, ...]
    message: Incoming


@dataclasses.dataclass(frozen=True, kw_only=True)
class Balance:
    """What a cycle has done; `mark` is the read pointer afterwards, `abort` the message if it
    stopped before the end."""

    channel: str
    mark: str = ""
    seen: int = 0
    answered: int = 0
    skipped: int = 0
    abandon: int = 0
    quiet: int = 0
    abort: str = ""


class Incomplete(Exception):
    """The channel is not completely set up (when creating the read pointer).

    The text is an error text (English); `gaps` are the gaps alone, for the frame of the
    display in the catalog of the add-on."""

    def __init__(self, channel: str, gaps: str) -> None:
        self.gaps = gaps
        super().__init__(wording.INCOMPLETE.format(channel=channel, gaps=gaps))


class _NotAnswerable(domain.Environment):
    """Message not fetchable or recognizable: waits `questions.deadline_blockade_min`, after that
    "not answerable"."""


class _AiNotReachable(_NotAnswerable):
    """AI not reachable: waits `questions.deadline_ai_min`, after that "not answerable", for files
    to be stored the fixed text that nothing was filed."""


class _DriveNotAvailable(_NotAnswerable):
    """File store (data server, drive) not reachable: waits `questions.deadline_drive_min`, after
    that the fixed drive text, for files to be stored the one that nothing was filed."""


class _SendFault(domain.Environment):
    """Fault when sending: waits `questions.deadline_blockade_min`, after that give up without
    notice."""


class _Wait(Exception):
    """The run ends at this message; the text is the line for the log."""


@dataclasses.dataclass(frozen=True)
class _Run:
    access: Access
    context: Context
    identifier: str
    type: domain.AddonType

    @property
    def name(self) -> str:
        return self.access.channel

    @property
    def round(self) -> Any:
        return self.context.round

    @property
    def log_folder(self) -> Path:
        return self.context.round.start.log_folder


# --- Setup ------------------------------------------------------------------------------------


def _channel_gaps(access: Access) -> list[str]:
    """What the channel lacks: what the channel add-on reports, plus a list without identifier."""
    gaps = list(access.gaps)
    if not latch.identifiers(access.items):
        gaps.append(wording.text("questions.missing", setting=f"{access.channel}.{ITEMS}"))
    return gaps


def _gaps(access: Access, round_: Any) -> list[str]:
    """What the channel and `questions` lack; this includes an invalid citation pattern."""
    return _channel_gaps(access) + [
        wording.text(
            "questions.pattern_invalid",
            setting=questions.CITATION_PATTERN,
            place=place,
            expression=expression,
            reason=reason,
        )
        for place, expression, reason in questions.invalid_pattern(
            round_.value(questions.CITATION_PATTERN)
        )
    ]


# --- Cycle ------------------------------------------------------------------------------------


def cycle(access: Access, context: Context) -> Balance:
    """A cycle of the channel; returns the balance. An error that is neither environment nor
    deadline passes through (the messages before it are settled)."""
    name = access.channel
    balance = Balance(channel=name)
    gaps = _gaps(access, context.round)
    if gaps:
        return _abort(balance, wording.RUNNING_NOT.format(channel=name, gaps="; ".join(gaps)))
    table = state.read_pointer_table(name)
    pointer = state.read_pointer(context.book, table)
    if pointer is None:
        return _abort(balance, wording.NONE_MARK.format(channel=name))
    balance = dataclasses.replace(balance, mark=pointer.mark)
    now = clock.now()
    run = _Run(
        access=access,
        context=context,
        identifier=f"{name}-{now:%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:6]}",
        type=state.message_type(name),
    )
    with contextlib.ExitStack() as stack:
        try:
            open_ = stack.enter_context(access.open())
            incoming_items = list(open_.fetch(pointer.mark))
        except domain.Environment as error:
            text = wording.FETCH_FAILED.format(channel=name, reason=log.error_text(error))
            return _abort(balance, text)
        balance = dataclasses.replace(balance, seen=len(incoming_items))
        if incoming_items:
            stack.enter_context(processes.awake_held())
        for incoming in incoming_items:
            try:
                result = _a(run, open_, incoming)
            except _Wait as wait:
                return _abort(balance, str(wait))
            state.read_pointer_set(context.book, table, incoming.mark, incoming.time)
            balance = dataclasses.replace(
                balance, mark=incoming.mark, **{result: getattr(balance, result) + 1}
            )
    _log.info(
        wording.SUMMARY.format(
            channel=name,
            seen=balance.seen,
            answered=balance.answered,
            skipped=balance.skipped,
            abandon=balance.abandon,
            quiet=balance.quiet,
            mark=balance.mark,
        )
    )
    return balance


def _abort(balance: Balance, text: str) -> Balance:
    _log.error(text)
    return dataclasses.replace(balance, abort=text)


def _a(run: _Run, open_: channel.Channel, incoming: channel.Message) -> str:
    """A message as an attempt; returns how it was settled. If it waits, `_Wait`; an error within
    the deadline that is not an environment passes through."""
    book = run.context.book
    try:
        with attempt.attempt(
            book,
            kind=run.type.name,
            dossier_id=None,
            run=run.identifier,
            unit=state.message_free_folder(incoming.mark),
        ):
            return _edit(run, open_, _as_incoming(incoming))
    except Exception as error:
        if isinstance(error, _DriveNotAvailable):
            deadline = questions.DEADLINE_DRIVE
        elif isinstance(error, _AiNotReachable):
            deadline = questions.DEADLINE_AI
        else:
            deadline = questions.DEADLINE
        minutes = run.round.value(deadline)
        if not state.deadline_expire(book, run.type, incoming.mark, minutes, run=run.identifier):
            if isinstance(error, (_NotAnswerable, _SendFault)):
                raise _Wait(
                    wording.WAIT.format(
                        channel=run.name,
                        mark=incoming.mark,
                        reason=log.error_text(error),
                        minutes=minutes,
                    )
                ) from error
            raise
        return _abandon(run, open_, _as_incoming(incoming), error)


def _as_incoming(message: channel.Message) -> Incoming:
    if isinstance(message, Incoming):
        return message
    return Incoming(
        mark=message.mark,
        sender=message.sender,
        text=message.text,
        time=message.time,
        facts=message.facts,
    )


def _edit(run: _Run, open_: channel.Channel, incoming: Incoming) -> str:
    """The way of a message up to the dispatch."""
    access, round_ = run.access, run.round
    if incoming.type is Type.WITHOUT_TEXT:
        _log.info(wording.WITHOUT_TEXT.format(channel=run.name, mark=incoming.mark))
    if incoming.type is Type.UNREADABLE:
        _log.info(wording.UNREADABLE.format(channel=run.name, mark=incoming.mark))
    if incoming.type is Type.UNUSABLE or not latch.authorized(
        incoming.sender,
        access.items,
        with_code=access.with_code,
        text=incoming.text,
        secret_code=access.secret_code,
    ):
        _unknown_remember(run, incoming)
        return _quiet(run, incoming, "latch")
    remember = state.remember_answer(run.log_folder, run.name, incoming.mark)
    if remember is not None and _blocked_since(run, incoming, remember.files):
        state.answer_forget(run.log_folder, run.name)
        remember = None
    if remember is not None:
        _log.info(wording.REMEMBER.format(channel=run.name, mark=incoming.mark))
        files = tuple(Path(file) for file in remember.files)
        return _send(run, open_, incoming, remember.answer, remember.reason, files)
    if incoming.type is Type.FETCH_ERROR:
        raise _NotAnswerable(incoming.reason or wording.WITHOUT_REASON)
    if incoming.type in _HINTS:
        hint = questions.setting_text(round_, _HINTS[incoming.type])
        return _remember_and_send(run, open_, incoming, hint, incoming.type.value)
    secret_code = access.secret_code if access.with_code else ""
    question = latch.question(incoming.text, round_.value(questions.CITATION_PATTERN), secret_code)
    if _to_store(run, incoming):
        return _attachments(run, open_, incoming, question)
    if not question:
        return _quiet(run, incoming, "none_question")
    query = _send_query(run, incoming)
    dispatch = _without_environment(send.selection, query, question) if query else None
    if dispatch is not None:
        text = dispatch.text
    else:
        try:
            result = answer.answer(round_, run.context.connector, question)
        except domain.Timeout:
            hint = answer.hint_too_complex(round_)
            return _remember_and_send(run, open_, incoming, hint, "timeout")
        except domain.Environment as error:
            raise _AiNotReachable(log.error_text(error)) from error
        except domain.UnitError as error:
            return _ai_failed(run, open_, incoming, error)
        if result.unusable:
            hint = questions.setting_text(round_, questions.NOT_ANSWERABLE)
            return _remember_and_send(run, open_, incoming, hint, "unusable")
        dispatch = send.Dispatch()
        if query is not None and result.files:
            dispatch = _without_environment(send.plan, query, result.files)
        elif result.files:
            # The AI was told that the program says whether a file is attached.
            dispatch = send.Dispatch(text=wording.text("questions.sending_off"))
        text = "\n\n".join(part for part in (result.text, dispatch.text) if part)
    if not text:
        return _quiet(run, incoming, "none_answer")
    if incoming.type is Type.LANGUAGE:
        understood = questions.setting_text(round_, questions.UNDERSTOOD)
        text = understood.replace("{text}", incoming.text) + "\n\n" + text
    return _remember_and_send(run, open_, incoming, text, "", dispatch.files)


def _blocked_since(run: _Run, incoming: Incoming, files: Sequence[str]) -> bool:
    """Whether a file of the remembered answer was blocked after the answer was remembered; the
    message is then answered anew, and the log names the file. While sending is off no file goes
    out, then the file store is not asked."""
    if not send.active(run.round, run.access.attachment_mb):
        return False
    for file in files:
        if _without_environment(send.blocked, run.round, Path(file)):
            _log.warning(
                wording.REMEMBER_BLOCKED.format(
                    channel=run.name, mark=incoming.mark, identifier=incoming.sender, path=file
                )
            )
            return True
    return False


def _send_query(run: _Run, incoming: Incoming) -> send.Query | None:
    """For whom originals would be sent — none if sending is off or the channel sends no files."""
    attachment_mb = run.access.attachment_mb
    if attachment_mb is None or not send.active(run.round, attachment_mb):
        return None
    return send.Query(
        round=run.round,
        book=run.context.book,
        log_folder=run.log_folder,
        channel=run.name,
        identifier=incoming.sender,
        attachment_mb=attachment_mb,
    )


def _without_environment(call: Callable[..., Any], *arguments: Any) -> Any:
    """Calls the sending; if the file store is not reachable, the message waits like with an
    unreachable AI, but with its own deadline and its own text after it."""
    try:
        return call(*arguments)
    except domain.Environment as error:
        raise _DriveNotAvailable(log.error_text(error)) from error


def _to_store(run: _Run, incoming: Incoming) -> bool:
    """Whether the message has files and an add-on accepts them."""
    return bool(incoming.attachments) and run.context.attachments is not None


def _attachments(run: _Run, open_: channel.Channel, incoming: Incoming, question: str) -> str:
    """The message with attachments goes to the add-on that accepts it; its answer like an
    answer. If its AI is not reachable, it waits like a question; every other environment error
    is the file store, with the deadline of the drive."""
    job = AttachmentJob(
        round=run.round,
        connector=run.context.connector,
        book=run.context.book,
        run=run.identifier,
        channel=run.name,
        identifier=incoming.sender,
        text=question,
        files=incoming.attachments,
        message=incoming,
    )
    try:
        text = run.context.attachments(job).strip()
    except answer.AiNotReachable as error:
        raise _AiNotReachable(log.error_text(error)) from error
    except domain.Environment as error:
        raise _DriveNotAvailable(log.error_text(error)) from error
    except domain.UnitError as error:
        return _ai_failed(run, open_, incoming, error)
    if not text:
        return _quiet(run, incoming, "none_answer")
    if incoming.forwarding:
        text = f"{text}\n\n{questions.setting_text(run.round, questions.FORWARDING_NOT_STORE)}"
    return _remember_and_send(run, open_, incoming, text, "")


def _ai_failed(
    run: _Run, open_: channel.Channel, incoming: Incoming, error: domain.UnitError
) -> str:
    """The AI failed at this message itself (such as a question that is too long): the hint "not
    answerable" (for files to be stored: nothing filed) at once, without a second attempt; the log
    names the reason."""
    _log.warning(
        wording.AI_FAILED.format(channel=run.name, mark=incoming.mark, text=log.error_text(error))
    )
    if _to_store(run, incoming):
        hint = wording.template(questions.AI_NOT_FILED)
    else:
        hint = questions.setting_text(run.round, questions.NOT_ANSWERABLE)
    return _remember_and_send(run, open_, incoming, hint, "ai_failed")


def _quiet(run: _Run, incoming: Incoming, reason: str) -> str:
    _log.info(wording.QUIET.format(channel=run.name, mark=incoming.mark, reason=reason))
    return QUIET


def _unknown_remember(run: _Run, incoming: Incoming) -> None:
    """Remembers the sender of a text message who is not on the list — only where the channel
    demands it. If writing fails, it is only a warning (the remember list is a help)."""
    access = run.access
    if not access.remember_unknown or incoming.type is not Type.TEXT:
        return
    if latch.on_list(incoming.sender, access.items):
        return
    try:
        state.unknown_remember(run.log_folder, run.name, incoming.sender, incoming.name)
    except OSError as error:
        _log.warning(wording.NOT_REMEMBER.format(channel=run.name, reason=log.error_text(error)))


def _remember_and_send(
    run: _Run,
    open_: channel.Channel,
    incoming: Incoming,
    text: str,
    reason: str,
    files: Sequence[Path] = (),
) -> str:
    """Remembers answer or hint with checked files before sending (then a dispatch error costs no
    second AI run) and sends."""
    state.answer_remember(
        run.log_folder,
        run.name,
        incoming.mark,
        text,
        reason=reason,
        files=[str(file) for file in files],
    )
    return _send(run, open_, incoming, text, reason, tuple(files))


def _send(
    run: _Run,
    open_: channel.Channel,
    incoming: Incoming,
    text: str,
    reason: str,
    files: tuple[Path, ...] = (),
) -> str:
    """Sends to the checked sender, with the files (only while sending is on; each one sent is
    afterwards in `questions_dispatch`). Permanently rejected: skipped; fault: wait. A hint
    (`reason`) counts as given up, an answer as answered."""
    if not send.active(run.round, run.access.attachment_mb):
        files = ()
    attachments = _without_environment(send.read, files) if files else ()
    try:
        target = open_.answer(incoming.sender, text, incoming, attachments=attachments)
    except domain.UnitError as error:
        state.answer_forget(run.log_folder, run.name)
        _log.info(
            wording.SKIPPED.format(channel=run.name, mark=incoming.mark, text=log.error_text(error))
        )
        return SKIPPED
    except domain.Environment as error:
        raise _SendFault(log.error_text(error)) from error
    state.answer_forget(run.log_folder, run.name)
    if attachments:
        send.remark(
            run.context.book,
            channel_name=run.name,
            identifier=target,
            mark=incoming.mark,
            files=files,
            attachments=attachments,
        )
    if reason:
        _log.info(wording.ABANDON.format(channel=run.name, mark=incoming.mark, reason=reason))
        return ABANDON
    return ANSWERED


def _abandon(run: _Run, open_: channel.Channel, incoming: Incoming, error: Exception) -> str:
    """The deadline of this message is over: after "not reachable" or "not fetchable" the hint
    "not answerable" or the fixed text for drive and files (if it cannot be sent, without it),
    otherwise without notice."""
    state.answer_forget(run.log_folder, run.name)
    reason, text = "error", f"{type(error).__name__}: {log.error_text(error)}"
    if isinstance(error, _SendFault):
        reason, text = "dispatch_permanent", log.error_text(error)
    if isinstance(error, _NotAnswerable):
        reason, text = "deadline_expire", log.error_text(error)
        try:
            to_store = _to_store(run, incoming)
            if isinstance(error, _DriveNotAvailable):
                key = questions.DRIVE_NOT_FILED if to_store else questions.DRIVE_UNAVAILABLE
                hint = wording.template(key)
            elif isinstance(error, _AiNotReachable) and to_store:
                hint = wording.template(questions.AI_NOT_FILED)
            else:
                hint = questions.setting_text(run.round, questions.NOT_ANSWERABLE)
            open_.answer(incoming.sender, hint, incoming)
        except (domain.UnitError, domain.Environment) as dispatch:
            reason, text = "dispatch_permanent", log.error_text(dispatch)
    _log.info(
        wording.ABANDON_WITH.format(channel=run.name, mark=incoming.mark, reason=reason, text=text)
    )
    return ABANDON


# --- Create read pointer ----------------------------------------------------------------------


def create_read_pointer(
    access: Access, book: ledger.Ledger, *, new: bool = False
) -> state.ReadPointer | None:
    """Puts the read pointer on the newest message of the channel (empty inbox: its initial mark);
    everything up to then stays unanswered. An existing one stays without `new` (then `None`,
    the channel is not opened). If the setup lacks something: `Incomplete`, nothing written."""
    gaps = _channel_gaps(access)
    if gaps:
        raise Incomplete(access.channel, "; ".join(gaps))
    table = state.read_pointer_table(access.channel)
    if not new and state.read_pointer(book, table) is not None:
        return None
    with access.open() as open_:
        mark, time_text = open_.newest_mark()
    return state.read_pointer_set(book, table, mark, time_text)


# --- As service -------------------------------------------------------------------------------


def tasks(
    addon: str,
    access: Callable[[Any, Path | None], Access],
    config: Path | None = None,
) -> Balance | None:
    """A cycle of the channel add-on `addon` with the config `config` (none: the one at the usual
    location), read like a round. `access` builds the access of the channel from round and
    secrets file. If the add-on is off or the config not readable, there is no cycle, only a
    line (`None`)."""
    location = Path(config) if config is not None else locations.config_default()
    try:
        start = settings.start(location)
        round_, directory = module_directory.read(start)
        if addon not in {enabled.name for enabled in directory.addons}:
            _log.warning(wording.NOT_ENABLED.format(addon=addon, key=module_directory.ENABLED))
            return None
        book = ledger.open_ledger(
            start.log_folder, addons=directory.addon_types, tables=directory.tables
        )
        try:
            return cycle(
                access(round_, secret_store.location(round_)),
                Context(
                    round=round_,
                    book=book,
                    connector=directory.connector,
                    attachments=directory.attachments,
                ),
            )
        finally:
            ledger.close(book)
    except domain.RunImpossible as error:
        _log.error(wording.NONE_CYCLE.format(reason=log.error_text(error)))
        return None


def run(
    addon: str,
    access: Callable[[Any, Path | None], Access],
    config: Path | None = None,
) -> int:
    """A cycle via the core helper of the service (lock, "End"); return value of the process."""
    return daemon_run.execute(lambda: tasks(addon, access, config))
