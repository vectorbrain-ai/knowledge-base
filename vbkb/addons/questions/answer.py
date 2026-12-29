"""The answering AI of the questions from the road: build the job, ask the AI through the gate,
read the answer.

- **Job:** `questions.job` with `{question}`, `{company}` (`company.name`), `{memory}`
  (`machine.memory`) and `{language}` (the sentence naming the language of the answer),
  replaced in one pass — foreign braces stay as they are, and what was inserted is not
  replaced again. If `{question}` is missing, it is appended as "Question: …" at the end. The
  form of the answer always comes last (`rules.answer_lines`): it is not part of the setting and
  also counts if the own text of the company asks for another one.
- **Call:** only through `tasks.ai_call`, task type `inquiry`, category request, without
  dossier. The deadline of the session is `questions.answer_time_s`: the connector gets the
  settings of the round, in which only `ai.deadline_s` is the answer time. Which connector
  answers and how, this module does not know.
- **Answer:** paths of files in the block `=== files`, free text below `=== answer`. Without any
  format line everything is text, without files. Nothing is repaired. Empty text without files is
  empty: not an error, the watcher settles the message silently. A JSON object, or format lines
  without readable content, is unusable: it never goes out, the watcher sends the fixed text
  "not answerable" at once. That is no error either, otherwise the message would be tried again.
- **Error rule** (for attempt and deadline in the watcher): "not reachable" — no AI chosen,
  refusal by `may_launch`, error type environment or quota — is `AiNotReachable`; if the
  session fails by itself after the answer time is over, it is "too complex",
  `domain.Timeout`; before that it is an error of this question, `domain.UnitError`.

Nothing is sent, remembered or logged here; the watcher does that.
"""

import dataclasses
import math
import re
from typing import Any

from vbkb import domain
from vbkb.addons import questions
from vbkb.addons.questions import wording
from vbkb.base import clock
from vbkb.rules import answer_lines
from vbkb.tasks import ai_call

TASK_TYPE = "inquiry"
AI_DEADLINE = "ai.deadline_s"
COMPANY = "company.name"
MEMORY = "machine.memory"

_PLACEHOLDER = re.compile(r"\{(question|company|memory|language)\}")
# A JSON object: a brace and a key in quotation marks, also escaped or cut off within or behind the
# key. Mere braces in a sentence are none.
_JSON_OBJECT = re.compile(r'\{\s*\\?"[^"]*(?:"\s*(?::|\Z)|\Z)')
# Format lines inside a value of a JSON object: its end would stand below the text.
_FORM_IN_JSON = re.compile(r'\{\s*\\?"[^"]*"\s*:\s*\\?"[^"]*==')
_FILE_LINE = re.compile(r"\W*file\W*:", re.I)
_TEXT = "answer"
_FILES = answer_lines.Head(
    name="files",
    fields=(
        answer_lines.Field(
            name="file", shape=answer_lines.Shape.LINES, hint=wording.FILE_HINT, once=True
        ),
    ),
    optional=True,
)
_NOT_REACHABLE = frozenset({domain.AiErrorType.ENVIRONMENT, domain.AiErrorType.QUOTA})


class AiNotReachable(domain.Environment):
    """The AI is not reachable; an own class, so that a drive can be told apart from it."""


@dataclasses.dataclass(frozen=True, kw_only=True)
class Answer:
    """What the AI answered: the text and the paths it names for sending (as the memory
    shows them, not yet checked). `unusable`: it answered, but nothing of it may go out."""

    text: str
    files: tuple[str, ...] = ()
    unusable: bool = False

    @property
    def empty(self) -> bool:
        """Nothing to send: no text and no file (also if `unusable`)."""
        return not self.text and not self.files


# --- Job --------------------------------------------------------------------------------------


def job(round_: Any, question: str) -> str:
    """The job for the AI for this question: `questions.job`, then the form of the answer."""
    template = round_.value(questions.JOB)
    values = {
        "question": question,
        "company": round_.value(COMPANY),
        "memory": round_.value(MEMORY),
        "language": wording.language_sentence(),
    }
    text = _PLACEHOLDER.sub(lambda hit: values[hit.group(1)], template)
    if "{question}" not in template:
        text += wording.QUESTION_ATTACHED.format(question=question)
    section = answer_lines.text_section(
        _TEXT, (_FILES,), hint=wording.ANSWER_HINT, rules=wording.ANSWER_RULES
    )
    return "\n".join([text, "", *section])


# --- Call -------------------------------------------------------------------------------------


class _WithAnswerTime:
    """The settings of the round, only with the answer time as the deadline of the AI session."""

    def __init__(self, round_: Any, deadline_s: int) -> None:
        self._round = round_
        self._deadline_s = deadline_s

    def __getattr__(self, name: str) -> Any:
        return getattr(self._round, name)

    def value(self, key: str) -> Any:
        return self._deadline_s if key == AI_DEADLINE else self._round.value(key)


def inquiry(round_: Any, connector: domain.AiConnector | None, text: str) -> str:
    """Asks the AI with the finished job `text` (task type `inquiry`, category request, deadline =
    answer time) and returns its text without surrounding whitespace. Errors per the error
    rule above: `AiNotReachable`, `Timeout` or `UnitError`."""
    deadline_s = round_.value(questions.ANSWER_TIME)
    begin = clock.monotonic()
    result = ai_call.call(
        _WithAnswerTime(round_, deadline_s),
        connector,
        domain.AiJob(task_type=TASK_TYPE, text=text),
        category=domain.AiCategory.REQUEST,
    )
    if result.outcome is ai_call.Outcome.ANSWER:
        return (result.text or "").strip()
    reason = result.reason or wording.WITHOUT_REASON
    if result.outcome is not ai_call.Outcome.ERROR or result.error_type in _NOT_REACHABLE:
        raise AiNotReachable(wording.NOT_REACHABLE.format(reason=reason))
    if clock.monotonic() - begin >= deadline_s:
        raise domain.Timeout(wording.TOO_COMPLEX.format(seconds=deadline_s, reason=reason))
    raise domain.UnitError(wording.FAILED.format(reason=reason))


def answer(round_: Any, connector: domain.AiConnector | None, question: str) -> Answer:
    """The answer of the AI to the question: job from `questions.job`, call via `inquiry`,
    result read. Errors as for `inquiry`."""
    return read(inquiry(round_, connector, job(round_, question)))


# --- Read answer ------------------------------------------------------------------------------


def read(raw: str) -> Answer:
    """The answer from the text of the AI: the free text and the files of the block `=== files`.
    If the closing line is missing, the text counts as it is there; the last line of a block that
    was cut off does not. Without a text, but with words in a wrong place, a file does not go out
    either: they may say something about it."""
    free = answer_lines.read_text(raw, _TEXT, (_FILES,))
    files: tuple[str, ...] = ()
    lost = False
    if free.formatted:
        heads = (_FILES, answer_lines.Head(name=_TEXT, fields=()))
        blocks = answer_lines.read_blocks(free.rest, heads)
        files = tuple(file for data in blocks.of(_FILES.name) for file in data.get("file", ()))
        words = any(not _FILE_LINE.match(line) for line in blocks.dropped)
        lost = not free.text and (words or (blocks.unreadable > 0 and not files))
    if (
        lost
        or (free.formatted and _FORM_IN_JSON.search(raw))
        or any(_JSON_OBJECT.search(part) for part in (free.text, *files))
    ):
        return Answer(text="", unusable=True)
    return Answer(text=free.text, files=files)


# --- Fixed hint "too complex" -----------------------------------------------------------------


def hint_too_complex(round_: Any) -> str:
    """`questions.texts.timeout` with `{minutes}` = answer time in minutes: with no decimals at
    all, otherwise cut to one place (never rounded up), with a comma."""
    seconds = round_.value(questions.ANSWER_TIME)
    if seconds % 60 == 0:
        minutes = str(seconds // 60)
    else:
        minutes = f"{math.floor(seconds / 6) / 10:.1f}".replace(
            ".", wording.text("questions.decimal_mark")
        )
    return questions.setting_text(round_, questions.TIMEOUT).replace("{minutes}", minutes)
