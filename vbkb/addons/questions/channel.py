"""Interface of a channel for questions from the road: fetch, send, mark — and latch d.

Every channel (mail, Telegram, future ones) is a subclass of `Channel` and brings three things:

- `fetch(mark)`: all messages after this mark, in order, as `Message`;
- `newest_mark()`: mark and time of the newest message, for creating the read pointer (with
  an empty inbox the channel's initial mark, never empty);
- `_send(target, text, reference)`: the dispatch itself. A permanently rejected recipient
  reports itself as `domain.UnitError`, a fault (server, network, login) as
  `domain.Environment`;
- `_send_with_attachment(target, text, reference, attachments)`: the same with files
  (originals from the file store), with the same errors. A channel that cannot send files
  leaves it out — then the watcher must not give it any.

**Latch d — reply only to an identifier of the list:** sending goes only through `answer`,
every file too. It normalizes the target, compares it with the list the channel received on
creation, and gives the dispatch only the checked identifier — never an address from the
message (its raw data lie in `reference.facts` only for the reference, such as the id of the
mail). A foreign or empty target is an error,
`TargetNotAllowed`; nothing is sent then, not even a file. `answer` is `final`, and the import
check allows no class outside this module to define a method of this name (`GATE_METHODS`).

Pure interface: no network, no file, no log — the channels and the watcher do that.
"""

import abc
import dataclasses
import types
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, final

from vbkb.addons.questions import latch, wording


class TargetNotAllowed(Exception):
    """An answer was about to go to an identifier that is not on the list or is empty."""


@dataclasses.dataclass(frozen=True, kw_only=True)
class Message:
    """An incoming message, immutable, so that check and dispatch see the same.

    `mark` places it in the channel's inbox (read pointer), `time` is its receiving or sending
    time, `sender` the identifier from the sender field (normalized; empty = no usable sender),
    `text` the text that counts. `facts` are raw data of the channel for the reference of the
    answer; they are copied on creation and are read-only."""

    mark: str
    sender: str
    text: str
    time: str = ""
    facts: Mapping[str, str] = dataclasses.field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "sender", latch.identifier(self.sender))
        object.__setattr__(self, "facts", types.MappingProxyType(dict(self.facts)))


@dataclasses.dataclass(frozen=True, kw_only=True)
class Attachment:
    """A file that goes out with the answer: file name and content."""

    name: str
    content: bytes


class Channel(abc.ABC):
    """A channel with its list of authorized persons; dispatch only through `answer`."""

    def __init__(self, items: Iterable[Mapping[str, Any]]) -> None:
        self.__identifiers = latch.identifiers(items)

    @abc.abstractmethod
    def fetch(self, mark: str) -> Sequence[Message]:
        """All messages after `mark`, in order."""

    @abc.abstractmethod
    def newest_mark(self) -> tuple[str, str]:
        """Mark and time of the newest message (empty inbox: initial mark, never empty)."""

    @abc.abstractmethod
    def _send(self, target: str, text: str, reference: Message) -> None:
        """Sends `text` to the checked identifier `target`, in reference to `reference`.
        Only `answer` calls this."""

    def _send_with_attachment(
        self, target: str, text: str, reference: Message, attachments: tuple[Attachment, ...]
    ) -> None:
        """Sends `text` with `attachments` to the checked identifier `target`. Only `answer` calls
        this; a channel without files does not have it (then a call is a programming error)."""
        raise NotImplementedError(wording.WITHOUT_ATTACHMENTS.format(channel=type(self).__name__))

    @final
    def answer(
        self, target: str, text: str, reference: Message, attachments: Sequence[Attachment] = ()
    ) -> str:
        """Sends `text` (and the `attachments`) to `target` if the normalized identifier is on the
        list; returns the identifier it was sent to. Otherwise `TargetNotAllowed`, nothing sent."""
        check = latch.identifier(target)
        if not check or check not in self.__identifiers:
            raise TargetNotAllowed(
                wording.TARGET_NOT_ALLOWED.format(identifier=check or wording.TARGET_EMPTY)
            )
        if attachments:
            self._send_with_attachment(check, text, reference, tuple(attachments))
        else:
            self._send(check, text, reference)
        return check
