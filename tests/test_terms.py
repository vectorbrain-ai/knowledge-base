"""Tests for `domain`: fixed data types without behavior and three separate error classes."""

import dataclasses
import enum
import inspect
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from tests import connector_example, quota_example
from vbkb import domain
from vbkb.base import log

TIME = datetime(2026, 12, 7, 8, 15, 3)
TOTAL = "a" * 64
DOSSIER_ID = "0123456789ab"


def _example() -> dict[type, object]:
    """One valid example per data type; a new type without an example is flagged."""
    file = domain.AttemptFile(rel_path="Vertrag/Bauvertrag.pdf", checksum=TOTAL)
    section = domain.AdminSection(
        name="limits",
        fields=(domain.AdminField(key="example_addon.limit"),),
        secrets=("EXAMPLE_PASS",),
    )
    return {
        domain.Case: domain.Case(
            type="Projekt",
            number="1370",
            folder_name="1370_Halle_Nord",
            folder_path=Path("P:/Projekte/1370_Halle_Nord"),
        ),
        domain.Attachment: domain.Attachment(name="Plan.pdf", checksum=TOTAL),
        domain.ManifestEntry: domain.ManifestEntry(
            rel_path="Vertrag/Bauvertrag.pdf",
            name="Bauvertrag.pdf",
            extension="pdf",
            date=TIME,
            size=1234,
            checksum=TOTAL,
            kind="text-pdf",
        ),
        domain.AttemptFile: file,
        domain.AttemptCase: domain.AttemptCase(folder_name="1370_Halle_Nord", state=TOTAL),
        domain.AttemptAi: domain.AttemptAi(step=domain.AiStep.KEY_FACTS, inputs=TOTAL),
        domain.AddonType: domain.AddonType(
            name="example", addon="example_addon", fields=("sender", "message")
        ),
        domain.Daemon: domain.Daemon(
            name="example", addon="example_addon", module="example_addon.daemon"
        ),
        domain.AttemptAddon: domain.AttemptAddon(
            values=(("sender", "platz-1"), ("message", "n-7"))
        ),
        domain.AddonTable: domain.AddonTable(
            name="example_counter", addon="example_addon", columns=("time", "quantity")
        ),
        domain.AddonLine: domain.AddonLine(id=4, values=(("time", "x"), ("quantity", None))),
        domain.AddonSettings: domain.AddonSettings(
            key="example_addon.limit",
            type="figure",
            default=3,
            explanation="Eine Grenze des Beispielpakets.",
            smallest=1,
        ),
        domain.AdminField: domain.AdminField(
            key="example_addon.effort", advanced=True, suggestions=("low", "high")
        ),
        domain.AdminSection: section,
        domain.AdminPage: domain.AdminPage(
            name="example_addon", group="system", order=10, sections=(section,)
        ),
        domain.AiRelease: domain.AiRelease(allowed=False, until=TIME, reason="wait"),
        domain.AiJob: domain.AiJob(task_type="key_facts", text="Lies das."),
        domain.AiLimit: domain.AiLimit(
            name="short", used=40.0, reset=TIME, rejected=False, length=timedelta(hours=1)
        ),
        domain.QuotaLevel: domain.QuotaLevel(
            label="Day", percent=40.0, legacy_mark=80.0, until=TIME
        ),
        domain.AiAnswer: domain.AiAnswer(text="Antwort"),
        domain.CheckFinding: domain.CheckFinding(
            text="Die Anmeldung läuft in 5 Tagen ab.", severity=domain.Severity.WARNING
        ),
        domain.Console: domain.Console(ask=input, say=print),
        domain.AiConnector: connector_example.CONNECTOR,
        domain.QuotaCalculator: quota_example.CALCULATOR,
        domain.Attempt: domain.Attempt(
            id=7,
            type=domain.AttemptType.READ,
            dossier_id=DOSSIER_ID,
            run="vorgang-20261207T081503-a1b2c3",
            beginning=TIME,
            unit=file,
        ),
        domain.OnceMore: domain.OnceMore(
            id=9, dossier_id=DOSSIER_ID, time=TIME, who="PC-07", request="1370.json"
        ),
        domain.SystemEvent: domain.SystemEvent(
            id=11,
            time=TIME,
            process=domain.Process.SERVICE,
            event=domain.Event.FAULT_DETECT,
            trigger=domain.FaultTrigger.PRECHECK,
            text="Datenserver nicht erreichbar",
        ),
        domain.Fault: domain.Fault(
            trigger=domain.FaultTrigger.PRECHECK,
            since=TIME,
            text="Datenserver nicht erreichbar",
        ),
        domain.Finding: domain.Finding(
            identifier="NL-01",
            weight=domain.Weight.IMPORTANT,
            type="Projekt",
            topic="4713 Lagerhalle",
            extra="",
            since=date(2026, 12, 1),
        ),
        domain.Request: domain.Request(
            file="1370.json",
            type=domain.RequestType.HUB,
            case="1370",
            computer="PC-07",
            time=TIME,
            workplace="PC-07_meier",
        ),
    }


EXAMPLE = _example()


def _own_categories() -> list[type]:
    return [
        value
        for name, value in vars(domain).items()
        if inspect.isclass(value) and value.__module__ == domain.__name__
    ]


def _data_types() -> list[type]:
    return [k for k in _own_categories() if dataclasses.is_dataclass(k)]


# --- Only data types and error classes -----------------------------------------------------


def test_only_data_types_enumerations_and_error_classes():
    """Terms contain nothing else: data type, fixed value list or error class."""
    for category in _own_categories():
        assert (
            dataclasses.is_dataclass(category)
            or issubclass(category, enum.Enum)
            or issubclass(category, BaseException)
        ), category


def test_named_terms_exist():
    """Case, manifest entry, attempt, fault, checker message, request."""
    for name in ("Case", "ManifestEntry", "Attempt", "Fault", "Finding", "Request"):
        assert dataclasses.is_dataclass(getattr(domain, name)), name


def test_every_data_type_has_an_example():
    assert set(_data_types()) == set(EXAMPLE)


# --- Fixed fields (ergebnis_kennt_nur_seine_felder, nachricht_ist_unveraenderlich) ----------


@pytest.mark.parametrize("category", list(EXAMPLE), ids=lambda k: k.__name__)
def test_data_type_is_fixed_immutable_and_created_by_name_only(category):
    """Built fixed: immutable, can only be created with field names."""
    assert category.__dataclass_params__.frozen
    assert all(field.kw_only for field in dataclasses.fields(category))


@pytest.mark.parametrize("category", list(EXAMPLE), ids=lambda k: k.__name__)
def test_mistyped_field_name_fails_on_write(category):
    """A typo in the field name is noticed at once instead of silently creating a new field."""
    value = EXAMPLE[category]
    with pytest.raises(AttributeError):
        value.typo = 1
    assert not hasattr(value, "typo")


@pytest.mark.parametrize("category", list(EXAMPLE), ids=lambda k: k.__name__)
def test_mistyped_field_name_fails_on_creation(category):
    value = EXAMPLE[category]
    fields = {f.name: getattr(value, f.name) for f in dataclasses.fields(category)}
    with pytest.raises(TypeError):
        category(**fields, typo=1)
    with pytest.raises(TypeError):
        category(*fields.values())


@pytest.mark.parametrize("category", list(EXAMPLE), ids=lambda k: k.__name__)
def test_once_created_nothing_can_be_changed(category):
    """Whoever checked a value later sees the same value (check and send)."""
    value = EXAMPLE[category]
    first_one = dataclasses.fields(category)[0].name
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(value, first_one, getattr(value, first_one))


@pytest.mark.parametrize("category", list(EXAMPLE), ids=lambda k: k.__name__)
def test_same_content_is_equal(category):
    """Equality by value instead of object identity; usable as a key."""
    value = EXAMPLE[category]
    second = dataclasses.replace(value)
    assert second == value and second is not value
    assert hash(second) == hash(value)


def test_attempt_is_open_until_completed_later():
    """An attempt exists before the work; end, result and reason are then empty."""
    attempt = EXAMPLE[domain.Attempt]
    assert attempt.end is None
    assert attempt.result is None
    assert attempt.reason is None
    finished = dataclasses.replace(attempt, end=TIME, result=domain.Result.OK)
    assert finished.result is domain.Result.OK
    assert attempt.end is None


def test_attempt_of_an_addon_kind_without_dossier():
    attempt = domain.Attempt(
        id=3,
        type="example",
        dossier_id=None,
        run="beispiel-20261207T081503-a1b2c3",
        beginning=TIME,
        unit=EXAMPLE[domain.AttemptAddon],
    )
    assert attempt.dossier_id is None


def test_core_knows_only_file_case_and_ai():
    """No add-on in the core: no attempt kind, no unit, no process of an add-on."""
    assert {kind.value for kind in domain.AttemptType} == {
        "read",
        "depth",
        "case",
        "depth_case",
        "ai",
    }


def test_core_names_no_addon():
    """The core runs without add-ons: no module under `vbkb` names mail retrieval
    or messenger; add-ons register only via the extension point."""
    vbkb_folder = Path(domain.__file__).resolve().parent.parent
    hit = [
        str(file.relative_to(vbkb_folder))
        for file in vbkb_folder.rglob("*.py")
        if "addons" not in file.relative_to(vbkb_folder).parts
        and any(
            word in file.read_text(encoding="utf-8").lower() for word in ("telegram", "messenger")
        )
    ]
    assert hit == []


# --- The core knows no AI connector ----------------------------------------------------------

# What is specific to an AI provider: its name and that of its connector, model names, the
# windows of a subscription (5 hours, week), subscription and login token. "Window" alone is a
# word of the core (quiet window, notice board), `secrets.token_hex` a random identifier.
PROVIDER_WORDS = {
    "claude": re.compile(r"claude"),
    "opencode": re.compile(r"opencode"),
    "anthropic": re.compile(r"anthropic"),
    "model": re.compile(r"\b(?:opus|sonnet|haiku)\b"),
    "5-stunden": re.compile(r"\b(?:5|fünf|fuenf)[-_ ]?(?:stunden|h)\b"),
    "window": re.compile(
        r"(?:kontingent|wochen|stunden|abo|nutzungs)[-_]?fenster|fenster_(?:5h|woche|stunden)"
    ),
    "abo": re.compile(r"\babos?\b|abonnement"),
    "token": re.compile(r"\btoken(?!_hex)"),
}

# (file, word) -> (count, reason). The count is exact: the list can only get shorter.
PROVIDER_EXCEPTIONS: dict[tuple[str, str], tuple[int, str]] = {
    ("config/registry.py", "opencode"): (
        1,
        "Default of `ai.connector`: the name of the connector chosen out of the box.",
    ),
    ("domain/__init__.py", "5-stunden"): (
        1,
        "Example for `AiLimit.name` in its docstring (`5h`, `week`): the name is free, the "
        "connector chooses it.",
    ),
}


def _provider_expected() -> dict[tuple[str, str], int]:
    """The core language files name no AI either: they say "your AI"."""
    return {key: count for key, (count, _) in PROVIDER_EXCEPTIONS.items()}


def _provider_hit(vbkb_folder: Path) -> dict[tuple[str, str], int]:
    hit: dict[tuple[str, str], int] = {}
    for file in sorted(vbkb_folder.rglob("*.py")):
        rel = file.relative_to(vbkb_folder)
        if rel.parts[0] == "addons" or "__pycache__" in rel.parts:
            continue
        text = file.read_text(encoding="utf-8").lower()
        for word, pattern in PROVIDER_WORDS.items():
            count = len(pattern.findall(text))
            if count:
                hit[(rel.as_posix(), word)] = count
    return hit


def test_core_names_no_connector():
    """Whatever hangs on an AI provider lives in the connector under `vbkb\\addons\\`: no core
    module names the provider, its connector, a model, the windows of a subscription or a login
    token, except the counted places in `PROVIDER_EXCEPTIONS`."""
    vbkb_folder = Path(domain.__file__).resolve().parent.parent
    assert _provider_hit(vbkb_folder) == _provider_expected()


@pytest.mark.parametrize(
    "line",
    [
        'MODUL = "vbkb.addons.ai_claude"',
        'MODELL = "opus"',
        "# das 5-Stunden-Fenster",
        "WOCHENFENSTER = 7",
        'GRENZE = "fenster_5h"',
        "# Abo der Firma",
        "token = holen()",
        'ANBIETER = "Anthropic"',
    ],
)
def test_guard_finds_provider_specific_words(tmp_path, line):
    """Control sample: every provider word is flagged in a core module, not in the connector."""
    for folder in ("tasks", "addons/ai_test"):
        (tmp_path / folder).mkdir(parents=True)
        (tmp_path / folder / "test.py").write_text(line + "\n", encoding="utf-8")
    assert list(_provider_hit(tmp_path)) and all(
        file == "tasks/test.py" for file, _ in _provider_hit(tmp_path)
    )


@pytest.mark.parametrize(
    "line",
    [
        "times.quiet_window_start = 22",
        "# Einträge im Meldungsfenster",
        "kennung = secrets.token_hex(6)",
        "fenster = range(1, 3)",
    ],
)
def test_guard_lets_words_of_the_core_pass(tmp_path, line):
    (tmp_path / "tasks").mkdir()
    (tmp_path / "tasks" / "test.py").write_text(line + "\n", encoding="utf-8")
    assert _provider_hit(tmp_path) == {}


# --- AI connector as a term ------------------------------------------------------------------


def test_ai_connector_with_four_calls_tables_and_settings():
    """Name, the four calls, plus the tables and keys it brings along, the recommended quota
    calculator and its own setup questions; commands come from the quota calculator, not from
    the connector."""
    fields = {f.name for f in dataclasses.fields(domain.AiConnector)}
    assert fields == {
        "name",
        "may_launch",
        "launch",
        "display",
        "check",
        "tables",
        "settings",
        "wording",
        "quota",
        "questions",
        "admin_page",
        "levels",
        "refusal",
        "agents",
    }
    connector = connector_example.CONNECTOR
    assert all(
        callable(getattr(connector, n)) for n in ("may_launch", "launch", "display", "check")
    )
    assert all(isinstance(t, domain.AddonTable) for t in connector.tables)
    assert all(isinstance(e, domain.AddonSettings) for e in connector.settings)


def test_without_extras_a_connector_is_complete():
    empty = domain.AiConnector(
        name="empty",
        may_launch=lambda e, k, g, t: domain.AiRelease(allowed=True),
        launch=lambda e, a: domain.AiAnswer(text="ok"),
        display=lambda e: "",
    )
    assert empty.tables == () and empty.settings == ()


def test_approval_yes_or_no_with_time_and_reason():
    """No may come without a time; then the round asks again after the re-check deadline."""
    yes = domain.AiRelease(allowed=True)
    assert yes.until is None and yes.reason is None
    without_time_of_day = domain.AiRelease(allowed=False, reason="full")
    assert without_time_of_day.until is None
    assert domain.AiRelease(allowed=False, until=TIME, reason="full").until == TIME


def test_answer_is_text_or_error_kind():
    answer = domain.AiAnswer(text="finished")
    assert answer.error_type is None and answer.reason is None
    error = domain.AiAnswer(error_type=domain.AiErrorType.ENVIRONMENT, reason="Netz weg")
    assert error.text is None


def test_ai_terms_without_provider_specifics():
    """Answer, approval, job and error kinds know no model, window or token. Exceptions:
    `AiAnswer.model` (which model answered, free text for the quota calculator); `AiLimit`
    carries `reset` by design and is not checked here."""
    allowed = {domain.AiAnswer: {"model"}}
    for category in (
        domain.AiConnector,
        domain.QuotaCalculator,
        domain.AiRelease,
        domain.AiJob,
        domain.AiAnswer,
    ):
        names = {f.name for f in dataclasses.fields(category)} - allowed.get(category, set())
        assert not names & {"model", "window", "token", "reset", "fill_level"}, category


def test_manifest_entry_empty_fields():
    """What only some files have (mail, series, archive, OCR) is empty until it is set."""
    entry = EXAMPLE[domain.ManifestEntry]
    assert entry.truncated is False
    assert entry.ocr_pages == ()
    assert entry.attachments == ()
    for field in (
        "phase_hint",
        "text_source",
        "warning",
        "remark",
        "series",
        "archive",
        "dimension_inch",
        "subject",
        "sender",
        "date_mail",
    ):
        assert getattr(entry, field) is None, field


def test_manifest_entry_without_text():
    """The text is in the text cache, never in the manifest."""
    names = {f.name for f in dataclasses.fields(domain.ManifestEntry)}
    assert "text" not in names
    assert {"rel_path", "date", "size", "checksum"} <= names


def test_broken_request_without_machine_and_time():
    """A broken job counts as a case only with its file name."""
    request = domain.Request(file="broken.json", type=domain.RequestType.DEEP_SCAN, case="broken")
    assert request.computer is None
    assert request.time is None
    assert request.workplace is None


# --- Fixed value lists ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("items", "values"),
    [
        (domain.Result, {"ok", "error", "timeout", "environment"}),
        (
            domain.AttemptType,
            {"read", "depth", "case", "depth_case", "ai"},
        ),
        (
            domain.AiStep,
            {
                "initial_fill",
                "update",
                "refill",
                "key_facts",
                "documents",
                "parties",
                "calibration",
            },
        ),
        (domain.Process, {"service", "ai", "reconcile", "hand"}),
        (
            domain.Event,
            {
                "run_begin",
                "run_finish",
                "fault_detect",
                "fault_change",
                "fault_past",
                "dossier_refill",
            },
        ),
        (
            domain.FaultTrigger,
            {
                "precheck",
                "logout",
                "halted",
                "ai_from",
                "quota",
                "connector",
                "round",
                "encryption",
                "mail",
                "daemon",
            },
        ),
        (domain.MailType, {"new", "reminder", "all_clear"}),
        (domain.RequestType, {"deep_scan", "hub"}),
        (domain.Weight, {"important", "hint"}),
        (domain.Severity, {"hint", "warning", "fault"}),
        (domain.AiCategory, {"request", "maintenance", "legacy"}),
        (domain.AiErrorType, {"environment", "job", "quota"}),
    ],
    ids=lambda x: x.__name__ if inspect.isclass(x) else None,
)
def test_value_lists_as_in_the_format(items, values):
    """The words go into the ledger and the files like this; there are no others."""
    assert {member.value for member in items} == values
    assert all(isinstance(member, str) and member == member.value for member in items)
    with pytest.raises(ValueError):
        items("unknown")


def test_every_value_list_is_checked():
    check = {
        domain.Result,
        domain.AttemptType,
        domain.AiStep,
        domain.Process,
        domain.Event,
        domain.FaultTrigger,
        domain.MailType,
        domain.RequestType,
        domain.Weight,
        domain.Severity,
        domain.AiCategory,
        domain.AiErrorType,
    }
    assert {k for k in _own_categories() if issubclass(k, enum.Enum)} == check


def test_mistyped_value_fails_at_once():
    with pytest.raises(AttributeError):
        _ = domain.Result.OKAY


# --- Error classes -------------------------------------------------------------------------

ERROR_CATEGORIES = (
    domain.RunImpossible,
    domain.Environment,
    domain.UnitError,
)


def test_exactly_these_error_classes():
    own = {k for k in _own_categories() if issubclass(k, BaseException)}
    assert own == {*ERROR_CATEGORIES, domain.Timeout}


@pytest.mark.parametrize("a", ERROR_CATEGORIES, ids=lambda k: k.__name__)
@pytest.mark.parametrize("b", ERROR_CATEGORIES, ids=lambda k: k.__name__)
def test_error_classes_are_unrelated(a, b):
    """Whoever catches one class never catches one of the others."""
    if a is not b:
        assert not issubclass(a, b)
        assert not (set(a.__mro__) & set(b.__mro__)) - {BaseException, Exception, object}


def test_timeout_is_not_unreachable():
    """A timeout counts as an attempt at the unit; "unreachable" never."""
    assert issubclass(domain.Timeout, domain.UnitError)
    assert not issubclass(domain.Timeout, domain.Environment)
    with pytest.raises(domain.Timeout):
        try:
            raise domain.Timeout("KI nach 600 s beendet")
        except domain.Environment:
            pytest.fail("Umgebung hat eine Zeitüberschreitung gefangen")
    try:
        raise domain.Timeout("pdftotext nach 120 s beendet")
    except domain.UnitError as error:
        assert str(error) == "pdftotext nach 120 s beendet"


def test_error_classes_are_not_technical_errors():
    """Classification is explicit when raising, never via inheritance from `OSError`."""
    for category in (*ERROR_CATEGORIES, domain.Timeout):
        assert not issubclass(category, OSError)
        assert not issubclass(category, ImportError)


@pytest.mark.parametrize(
    "cause",
    [
        PermissionError(13, "Zugriff verweigert"),
        FileNotFoundError(2, "Datei fehlt"),
        ConnectionResetError(104, "Netz weg"),
        TimeoutError("Zeitüberschreitung des Systems"),
        ModuleNotFoundError("No module named 'fitz'"),
    ],
    ids=["locked", "missing", "netz", "system_time", "library"],
)
def test_access_errors_are_passed_on_as_environment(cause):
    """Access errors and a missing library go up as environment, the cause stays attached."""
    with pytest.raises(domain.Environment) as caught:
        try:
            raise cause
        except (OSError, ImportError) as error:
            raise domain.Environment(f"am Rechner: {error}") from error
    assert caught.value.__cause__ is cause
    assert not isinstance(caught.value, domain.UnitError)


def test_run_impossible_passes_through_broad_catching():
    """Only the flows catch it; an `except Exception` below lets it through."""
    assert issubclass(domain.RunImpossible, BaseException)
    assert not issubclass(domain.RunImpossible, Exception)
    with pytest.raises(domain.RunImpossible):
        try:
            raise domain.RunImpossible("Gedächtnis nicht erreichbar")
        except Exception:
            pytest.fail("`except Exception` hat LaufUnmoeglich gefangen")


def test_run_impossible_passes_through_a_byproduct():
    """A failed byproduct never costs the case, but an impossible run ends."""
    log.forget_by_products()
    with pytest.raises(domain.RunImpossible):
        with log.by_product("Webseite", __name__):
            raise domain.RunImpossible("Gedächtnis nicht erreichbar")
    assert log.failure_by_products() == []


def test_missing_secret_aborts_before_fetching():
    """A setup gap is not an error of one message: the run ends, nothing is answered, and broad
    catching per message does not stop that."""
    answered = []

    def watcher(messages):
        for message in messages:
            try:
                if message == "first":
                    raise domain.RunImpossible("Geheimnis `telegram.token` fehlt")
                answered.append(message)
            except Exception:
                continue

    with pytest.raises(domain.RunImpossible, match="Geheimnis"):
        watcher(["first", "secondary"])
    assert answered == []
