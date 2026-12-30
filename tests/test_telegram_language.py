"""Add-on `telegram`: speech recognition — never the real model, never a download.

The library `faster_whisper` is represented in every test by a stand-in in `sys.modules`
(`Library`); it records how the model is loaded and called. If it is "not there" in a test,
`None` stands in its place, so that the import fails as without the extra.

Importing the add-on does not load `faster_whisper`; the flow has a fixed language and pause
detection.
"""

import dataclasses
import io
import os
import subprocess
import sys
import tomllib
import types
from typing import Any

import pytest

from tests.environment.telegram_world import BOSS, T0, TelegramWorld
from vbkb.addons.questions import watcher
from vbkb.addons.telegram import channel, language
from vbkb.base import processes
from vbkb.storage import ledger

LIBRARY = "faster_whisper"


@dataclasses.dataclass
class Library:
    """Stand-in for `faster_whisper`: a model that returns the segments and records every
    call; on request loading or reading the audio fails."""

    sections: list[str] = dataclasses.field(default_factory=lambda: ["Stand bei 4711?"])
    loads: list[tuple[tuple[Any, ...], dict[str, Any]]] = dataclasses.field(default_factory=list)
    calls: list[tuple[bytes, dict[str, Any]]] = dataclasses.field(default_factory=list)
    load_error: Exception | None = None
    tone_error: Exception | None = None

    def module(self) -> types.ModuleType:
        library = self
        module = types.ModuleType(LIBRARY)

        class Model:
            def __init__(self, *arguments: Any, **key: Any) -> None:
                library.loads.append((arguments, key))
                if library.load_error is not None:
                    raise library.load_error

            def transcribe(self, tone: io.BytesIO, **key: Any):
                library.calls.append((tone.read(), key))

                def sections():
                    if library.tone_error is not None:
                        raise library.tone_error
                    for text in library.sections:
                        yield types.SimpleNamespace(text=text)

                return sections(), types.SimpleNamespace(language=key.get("language"))

        module.WhisperModel = Model
        return module


@pytest.fixture
def library(monkeypatch) -> Library:
    replace = Library()
    monkeypatch.setitem(sys.modules, LIBRARY, replace.module())
    return replace


@pytest.fixture
def world(tmp_path, monkeypatch):
    world = TelegramWorld.create(tmp_path, monkeypatch)
    yield world
    ledger.close(ledger.open_ledger(world.locations.log_folder))


def _default() -> language.Setting:
    return language.Setting(language="de", model="large-v3-turbo", beam=5, pause_detect=True)


# --- What is passed to the model ------------------------------------------------------------------


def test_call_to_the_model_is_fully_specified(library):
    """Contract test: the configured model is loaded on the processor only; recognition
    uses exactly language, beam width and pause detection — none vanishes silently, none
    is added. The audio goes to the library as a stream (it reads it via PyAV, no
    `ffmpeg`)."""
    language.Detect(_default())(b"OggS-Ton")
    assert library.loads == [(("large-v3-turbo",), {"device": "cpu"})]
    assert library.calls == [(b"OggS-Ton", {"language": "de", "beam_size": 5, "vad_filter": True})]


def test_language_is_fixed_to_german(world, library):
    """Without a setting always German — no automatic detection (it takes short German
    recordings for Dutch or Danish)."""
    channel.detector(world.round())(b"tone")
    ((_, key),) = library.calls
    assert key["language"] == "de"


def test_voice_pause_detection_is_switched_on(world, library):
    """Pause detection is on without a setting, so that the model invents no text during
    silence."""
    channel.detector(world.round())(b"tone")
    ((_, key),) = library.calls
    assert key["vad_filter"] is True and key["beam_size"] == 5
    assert library.loads[0][0] == ("large-v3-turbo",)


def test_settings_come_from_the_config(world, library):
    """Language, model, beam width and pause detection from `telegram.language.*`."""
    world.a_places(
        {
            "telegram": {
                "language": {
                    "language": "en",
                    "model": "small",
                    "beam": 2,
                    "pause_detect": False,
                }
            }
        }
    )
    channel.detector(world.round())(b"tone")
    assert library.loads == [(("small",), {"device": "cpu"})]
    assert library.calls == [(b"tone", {"language": "en", "beam_size": 2, "vad_filter": False})]


# --- Result -------------------------------------------------------------------------------------


def test_transcript_is_assembled_and_trimmed(library):
    """The segments become one text; whitespace at the edges and in between is collapsed."""
    library.sections = ["  Wie ist der Stand ", "\n bei   4711? ", ""]
    assert language.Detect(_default())(b"tone") == "Wie ist der Stand bei 4711?"


def test_nothing_recognized_is_empty(library):
    """Pause detection cuts everything away → no segment → empty (the channel gives the
    notice)."""
    library.sections = []
    assert language.Detect(_default())(b"tone") == ""


def test_model_is_loaded_only_once(library):
    """Per recognition (the channel builds one per run) the model is loaded at most once."""
    detect = language.Detect(_default())
    detect(b"one")
    detect(b"two")
    assert len(library.loads) == 1 and len(library.calls) == 2


def test_without_voice_message_nothing_is_loaded(library):
    language.Detect(_default())
    assert library.loads == []


# --- Errors -------------------------------------------------------------------------------------


def test_missing_package_reports_itself_loudly(monkeypatch):
    """If the library is missing: explicitly `SpeechRecognitionMissing` (environment), not
    "empty"."""
    monkeypatch.setitem(sys.modules, LIBRARY, None)
    with pytest.raises(language.SpeechRecognitionMissing, match="telegram") as error:
        language.Detect(_default())(b"tone")
    assert isinstance(error.value, language.DetectError)


def test_blocked_dll_means_speech_recognition_missing(monkeypatch):
    """A blocked or missing DLL of the library (app control, missing VC
    runtime) comes as `OSError` on loading; this too means "speech recognition missing"."""
    real = language.importlib.import_module

    def load(name, *args, **kwargs):
        if name == LIBRARY:
            raise OSError(4551, "Eine Anwendungssteuerungsrichtlinie hat diese Datei blockiert")
        return real(name, *args, **kwargs)

    monkeypatch.setattr(language.importlib, "import_module", load)
    with pytest.raises(language.SpeechRecognitionMissing, match="OSError"):
        language.Detect(_default())(b"tone")


def test_model_does_not_load_is_a_recognition_error(library):
    """Model does not load → error on the message (waits until the
    deadline), with the error type of the library."""
    library.load_error = RuntimeError("Modell nicht gefunden")
    with pytest.raises(language.DetectError, match="RuntimeError: Modell nicht gefunden"):
        language.Detect(_default())(b"tone")


def test_unreadable_audio_file_is_a_recognition_error(library):
    """Audio unreadable (the error comes only when reading the segments)."""
    library.tone_error = ValueError("kein Ton")
    with pytest.raises(language.DetectError, match="ValueError: kein Ton"):
        language.Detect(_default())(b"broken")


# --- In the channel -----------------------------------------------------------------------------


def test_all_voice_messages_are_recognized_when_fetching(world, library):
    """Two voice messages and a text question — both recognized before
    the first message is answered, with one model; the content from Telegram goes to the
    recognition."""
    world.telegram.language(b"Ton-eins", date=T0)
    world.telegram.text("Frage", date=T0 + 1)
    world.telegram.language(b"Ton-zwei", date=T0 + 2)
    with channel.access(world.round(), world.secrets_file).open() as open_:
        one, question, two = open_.fetch("0:")
    assert [e.type for e in (one, question, two)] == [
        watcher.Type.LANGUAGE,
        watcher.Type.TEXT,
        watcher.Type.LANGUAGE,
    ]
    assert one.text == two.text == "Stand bei 4711?" and one.sender == str(BOSS)
    assert [tone for tone, _ in library.calls] == [b"Ton-eins", b"Ton-zwei"]
    assert len(library.loads) == 1


def test_too_long_loads_neither_audio_nor_model(world, library):
    """Too long → notice without a download; the model is not loaded for it."""
    world.telegram.language(duration=41, date=T0)
    with channel.access(world.round(), world.secrets_file).open() as open_:
        (incoming,) = open_.fetch("0:")
    assert incoming.type is watcher.Type.TOO_LONG
    assert library.loads == [] and world.telegram.methods("getFile") == []


def test_library_error_becomes_fetch_error_of_the_message(world, library):
    """Model does not load → the message carries the error (waits until the deadline), the
    text question before it gets through."""
    library.load_error = OSError("Platte voll")
    world.telegram.text("Frage", date=T0)
    world.telegram.language(date=T0 + 1)
    with channel.access(world.round(), world.secrets_file).open() as open_:
        question, voice = open_.fetch("0:")
    assert question.type is watcher.Type.TEXT
    assert voice.type is watcher.Type.FETCH_ERROR
    assert voice.reason.startswith("DetectError:") and "OSError: Platte voll" in voice.reason


# --- Loading only when needed ---------------------------------------------------------------------


def test_module_import_does_not_load_faster_whisper():
    """A run without a voice message does not load the heavy library: add-on, channel, speech
    recognition and daemon import without `faster_whisper` even being looked for."""
    program = "\n".join(
        [
            "import sys",
            "class Wache:",
            "    def find_spec(self, name, pfad=None, ziel=None):",
            f"        if name.split('.')[0] == {LIBRARY!r}:",
            "            raise SystemExit('geladen: ' + name)",
            "sys.meta_path.insert(0, Wache())",
            "import vbkb.addons.telegram",
            "import vbkb.addons.telegram.channel",
            "import vbkb.addons.telegram.language",
            "import vbkb.addons.telegram.daemon",
            "print('without')",
        ]
    )
    run = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", program],
        cwd=processes.code_folder(),
        env=dict(os.environ),
        capture_output=True,
        timeout=120,
    )
    assert run.returncode == 0, run.stderr.decode("utf-8", "replace")
    assert run.stdout.decode("utf-8").strip() == "without"


def test_library_is_an_extra_telegram():
    """`faster-whisper` only as extra `[telegram]`, not in the fixed dependencies."""
    file = processes.code_folder() / "pyproject.toml"
    project = tomllib.loads(file.read_text(encoding="utf-8"))["project"]
    assert not any("whisper" in a for a in project["dependencies"])
    assert any(a.startswith("faster-whisper") for a in project["optional-dependencies"]["telegram"])


def test_the_sound_library_fits_the_speech_recognition():
    """`faster-whisper` 1.2.1 opens the sound with an argument that PyAV 19 no longer knows: every
    voice message fails. Before raising either, try a real voice message."""
    lock = tomllib.loads((processes.code_folder() / "uv.lock").read_text(encoding="utf-8"))
    version = {p["name"]: p.get("version", "") for p in lock["package"]}
    assert version["faster-whisper"] == "1.2.1"
    assert int(version["av"].split(".")[0]) < 19
