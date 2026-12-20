"""Speech recognition of the Telegram channel.

- **Library** `faster-whisper`, only as extra `[telegram]` (`uv sync --extra telegram`). It
  is loaded only here and only with the first voice message of a run; a run without voice
  message never loads it. The library reads the sound itself (PyAV) from the passed content —
  there is no `ffmpeg` of our own.
- **Model** (`telegram.language.model`) on the processor only, loaded at most once per
  `Detect`; the channel builds one per run. The very first time the library loads it from
  the network into the user folder (large, takes a while).
- **Call fixed** (contract test): language set fixed (`telegram.language.language`, no
  automatic detection — it confuses short recordings), beam width (`telegram.language.beam`),
  pause detection (`telegram.language.pause_detect` — otherwise the model invents text on
  silence).
- **Result:** the segments as one text, whitespace collapsed; empty means nothing recognized.
- **Errors** are environment, the message waits until the deadline: if the library is missing
  or cannot be loaded, `SpeechRecognitionMissing`; if the model does not load or the sound is
  unreadable, `DetectError` with the error type of the library. The library is foreign code
  with its own error classes; catching is done only around its two calls.
"""

import dataclasses
import importlib
import importlib.util
import io
from typing import Any

from vbkb import domain
from vbkb.addons.telegram import wording
from vbkb.base import log

DEVICE = "cpu"


class DetectError(domain.Environment):
    """The speech recognition has failed (missing, model does not load, sound unreadable)."""


class SpeechRecognitionMissing(DetectError):
    """The library of the speech recognition is missing or cannot be loaded."""


@dataclasses.dataclass(frozen=True)
class Setting:
    """The values from `telegram.language.*`."""

    language: str
    model: str
    beam: int
    pause_detect: bool


class Detect:
    """Recognizes the text of a voice message from its content; loads the model the first time."""

    def __init__(self, setting: Setting) -> None:
        self.setting = setting
        self._model: Any = None

    def __call__(self, data: bytes) -> str:
        model = self._loaded()
        try:
            sections, _ = model.transcribe(
                io.BytesIO(data),
                language=self.setting.language,
                beam_size=self.setting.beam,
                vad_filter=self.setting.pause_detect,
            )
            text = " ".join(section.text for section in sections)
        except Exception as error:
            raise DetectError(wording.TONE_UNREADABLE.format(reason=_reason(error))) from error
        return " ".join(text.split())

    def _loaded(self) -> Any:
        if self._model is None:
            library = _library()
            try:
                self._model = library.WhisperModel(self.setting.model, device=DEVICE)
            except Exception as error:
                raise DetectError(
                    wording.MODEL_LOAD_NOT.format(model=self.setting.model, reason=_reason(error))
                ) from error
        return self._model


def library_present() -> bool:
    """Whether the library of the speech recognition is installed; only searches, loads nothing."""
    return importlib.util.find_spec("faster_whisper") is not None


def _library() -> Any:
    """The library; if it is missing or its DLL cannot be loaded (blocked, missing runtime:
    `OSError`), `SpeechRecognitionMissing`."""
    try:
        return importlib.import_module("faster_whisper")
    except (ImportError, OSError) as error:
        raise SpeechRecognitionMissing(
            wording.DETECT_MISSING.format(reason=_reason(error))
        ) from error


def _reason(error: BaseException) -> str:
    return f"{type(error).__name__}: {log.error_text(error) or 'no reason'}"
