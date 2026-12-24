"""Tests for `tasks.calibration`: AI proposals for the term lists of the config.

The AI is a test connector
with a given answer in the form of the job (one line `<list>: <term>` per term). Nothing is
entered here: the calibration delivers the checked proposals and the new values of
`supplement.read.<list>`; writing with backup and change log is taken over by
`config.write`.
"""

import dataclasses
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest

from tests import connector_example
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import clock
from vbkb.config import settings
from vbkb.render import ai_jobs, wording
from vbkb.rules import change, series_rule
from vbkb.storage import ledger, manifest
from vbkb.tasks import calibration

TYPE = "Projekt"
NUMBER = 4711
DOSSIER_ID = f"{NUMBER:012x}"
FOLDER_NAME = f"{NUMBER}_Vorgang"
CHANGE = datetime(2026, 11, 20, 9, 0)
NOW = datetime(2026, 11, 23, 10, 0)
RUN = "kalibrierung-20261123T100000-abcdef"
RESULT = domain.Result
V = calibration.Proposal


def _file(rel_path: str, number: int) -> domain.ManifestEntry:
    return domain.ManifestEntry(
        rel_path=rel_path,
        name=rel_path.rsplit("/", 1)[-1],
        extension=rel_path.rsplit(".", 1)[-1],
        date=CHANGE,
        size=10,
        checksum=f"{number:064x}",
        kind="txt",
    )


FILES = (
    *(_file(f"Fotos/IMG_{n:03d}.jpg", n) for n in range(1, 10)),
    _file("Post/m1.eml", 20),
    _file("Post/m2.eml", 21),
    _file("Post/m3.eml", 22),
    _file("Vertrag/geheim_vertrag.pdf", 30),
)
SERIES = manifest.Series(
    rel_path="Fotos",
    count=9,
    period=manifest.Period(from_=date(2026, 1, 1), until=date(2026, 2, 1)),
    pattern=series_rule.pattern("IMG_001.jpg"),
    extension="jpg",
    example=("IMG_001.jpg",),
    sample=("IMG_001.jpg",),
    similar=0.91,
    without_text=True,
    remark=None,
    via_term=False,
)
REJECT = manifest.SeriesReject(rel_path="Post", pattern=series_rule.pattern("m1.eml"), similar=0.5)


def lines(*proposals: str) -> str:
    """An answer of the AI with these lines."""
    return "\n".join(["=== terms", *proposals, "=== end"])


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    posed = FakeClock(NOW)
    posed.insert(monkeypatch, clock)
    return posed


class World:
    """A read case (manifest with series) and a config with term lists."""

    def __init__(self, root: Path, config: dict[str, Any] | None = None) -> None:
        values = {"read": {"series_folder": ["protokoll"], "core_documents": ["Vertrag"]}}
        for part, content in (config or {}).items():
            values.setdefault(part, {}).update(content)
        self.locations = test_locations.fresh_locations(root, example=False, config=values)
        self.round = settings.for_round(settings.start(self.locations.config))
        self.book = ledger.open_ledger(self.round.start.log_folder)
        self.jobs: list[str] = []
        self.categories: list[domain.AiCategory] = []
        header = manifest.Header(
            dossier_id=DOSSIER_ID,
            dossier=f"{NUMBER} Vorgang",
            type=TYPE,
            number=str(NUMBER),
            folder_name=FOLDER_NAME,
            folder_path=Path("P:/Vorgaenge") / FOLDER_NAME,
            folder_time=CHANGE,
            was_read=CHANGE,
            rating=change.rating(self.round.value),
        )
        folder = tuple(
            manifest.Folder(rel_path=rel_path, phase_hint=None, bulk_data_candidate=False)
            for rel_path in ("Fotos", "Post", "Vertrag")
        )
        manifest.write(
            self.round.start.work_dir,
            manifest.Manifest(
                header=header,
                folder=folder,
                files=FILES,
                series_list=(SERIES,),
                series_reject=(REJECT,),
            ),
        )
        self.config_beforehand = self.locations.config.read_bytes()

    def connector(self, text: str | None = None, *, error_type=None) -> domain.AiConnector:
        def may_launch(_state, category, _size, task_type) -> domain.AiRelease:
            self.categories.append(category)
            return domain.AiRelease(allowed=True)

        def launch(_state, job: domain.AiJob) -> domain.AiAnswer:
            self.jobs.append(job.text)
            assert job.task_type == "calibration"
            if error_type is not None:
                return domain.AiAnswer(error_type=error_type, reason="preset")
            return domain.AiAnswer(text=text if text is not None else lines())

        return dataclasses.replace(
            connector_example.connector(), may_launch=may_launch, launch=launch
        )

    def calibration(
        self, answer: Any = None, *, dossier_id: str = DOSSIER_ID, **more: Any
    ) -> calibration.Result:
        text = answer
        if isinstance(answer, dict):
            text = lines(*(f"{name}: {term}" for name, terms in answer.items() for term in terms))
        return calibration.execute(
            self.round,
            self.book,
            self.connector(text, **more),
            dossier_id=dossier_id,
            run=RUN,
            names=lambda _: FOLDER_NAME,
        )

    def unchanged(self) -> bool:
        return self.locations.config.read_bytes() == self.config_beforehand


@pytest.fixture
def world(tmp_path: Path, fake_clock: FakeClock) -> World:
    return World(tmp_path)


def test_calibration_runs_as_upkeep(world: World):
    """The calibration started by hand runs in the category "Pflege"."""
    world.calibration({})
    assert world.categories == [domain.AiCategory.MAINTENANCE]


def test_valid_proposals_and_their_supplement(world: World):
    """Valid proposals, separate as supplement; the list itself stays; the supplement takes
    effect at the end of the list; the trigger names the case."""
    result = world.calibration(
        {"series_folder": ["raw_data"], "never_series_file_word": ["Nachtrag"]}
    )
    assert result.result is RESULT.OK and result.error is None
    assert result.valid == (
        V("series_folder", "raw_data"),
        V("never_series_file_word", "Nachtrag"),
    )
    assert result.trigger == f"Kalibrierung am Vorgang {FOLDER_NAME}"
    new = calibration.supplement(world.round, result.valid)
    assert new == {
        "supplement.read.series_folder": ["raw_data"],
        "supplement.read.never_series_file_word": ["Nachtrag"],
    }
    assert world.unchanged()
    world.locations.config_change({"supplement": {"read": {"series_folder": ["raw_data"]}}})
    round_ = settings.for_round(settings.start(world.locations.config))
    assert round_.value("read.series_folder") == ["protokoll", "raw_data"]


def test_supplement_is_appended_to_the_existing_one(tmp_path: Path, fake_clock: FakeClock):
    """Terms already supplemented stay in front; the new one is added."""
    world = World(tmp_path, {"supplement": {"read": {"series_folder": ["old"]}}})
    result = world.calibration({"series_folder": ["new"]})
    new = calibration.supplement(world.round, result.valid)
    assert new == {"supplement.read.series_folder": ["old", "new"]}


def test_duplicate_is_reported_not_written(world: World):
    """Already in the effective list (only upper/lower case differs) — duplicate,
    nothing new; twice in the answer counts once."""
    result = world.calibration({"series_folder": ["PROTOKOLL", "neu1", "NEU1"]})
    assert result.valid == (V("series_folder", "neu1"),)
    assert result.duplicates == (V("series_folder", "PROTOKOLL"), V("series_folder", "NEU1"))
    all_ = (*result.valid, *result.duplicates)
    assert calibration.supplement(world.round, all_) == {"supplement.read.series_folder": ["neu1"]}


def test_unknown_array_and_too_short_term_are_rejected(world: World):
    """Every rejected term is shown with its reason; only the valid one ("good") stays. A list
    without a term says nothing."""
    result = world.calibration(
        {
            "fantasie": ["word"],
            "threshold_series": ["eight: nine"],
            "series_folder": ["ab", "", "(none)", "good"],
        }
    )
    assert result.valid == (V("series_folder", "good"),)
    assert [(a.items, a.term, a.reason) for a in result.reject] == [
        ("series_folder", "ab", wording.text("calibration.too_short", minimum=3)),
        ("series_folder", "(none)", wording.text("calibration.empty")),
        ("fantasie", "word", wording.text("calibration.unknown_list")),
        ("threshold_series", "eight: nine", wording.text("calibration.none_term_list")),
    ]


def test_only_unknown_lists_are_rejected_not_a_failure(world: World):
    """Nothing valid, but the operator sees what the AI suggested; Markdown is left out."""
    result = world.calibration(lines("- **fantasie:** word", "- other: thing"))
    assert result.result is RESULT.OK and result.valid == ()
    unknown = wording.text("calibration.unknown_list")
    assert [(a.items, a.term, a.reason) for a in result.reject] == [
        ("fantasie", "word", unknown),
        ("other", "thing", unknown),
    ]


def test_unreadable_lines_are_shown_with_reason(world: World):
    """A line without a list name, and one of a known list below a foreign heading: neither is
    entered, both are shown whole."""
    result = world.calibration(
        lines("series_folder: raw_data", "readings", "=== notes", "core_documents: Gutachten")
    )
    assert result.valid == (V("series_folder", "raw_data"),)
    unreadable = wording.text("calibration.unreadable")
    assert [(a.items, a.term, a.reason) for a in result.reject] == [
        ("?", "readings", unreadable),
        ("?", "=== notes", unreadable),
        ("core_documents", "Gutachten", wording.text("calibration.other_form")),
    ]


@pytest.mark.parametrize("term", ["a1x, b2x, c3x", "a1x;b2x", '["a1x", "b2x"]', '"a1x", "b2x"'])
def test_several_terms_in_one_line_are_rejected_whole(world: World, term):
    """An enumeration would never match a name as one term; it is not split either, because a
    folder name may contain a comma."""
    result = world.calibration(lines(f"core_documents: {term}", "core_documents: Gutachten"))
    assert result.valid == (V("core_documents", "Gutachten"),)
    several = wording.text("calibration.several_terms")
    assert [(a.items, a.term, a.reason) for a in result.reject] == [
        ("core_documents", term, several)
    ]


def test_term_with_comma_from_the_own_list_is_a_duplicate(tmp_path: Path, fake_clock: FakeClock):
    """A person may enter a name with a comma; if the AI repeats it, it is known."""
    world = World(tmp_path, {"read": {"series_folder": ["Fotos, alt"]}})
    result = world.calibration({"series_folder": ["fotos, alt"]})
    assert result.duplicates == (V("series_folder", "fotos, alt"),)
    assert result.valid == () and result.reject == ()


@pytest.mark.parametrize(
    "form",
    [
        '"{}"',
        "'{}'",
        "„{}“",
        "„{}”",
        "“{}”",
        "”{}”",
        "‚{}‘",
        "‘{}’",
        "«{}»",
        "»{}«",
        "‹{}›",
        "›{}‹",
        "`{}`",
        "**{}**",
        "<{}>",
        '**"{}"**',
        "` {} `",
    ],
)
def test_pair_around_a_term_is_taken_off(world: World, form):
    """Also before the check for duplicates and for the length."""
    result = world.calibration(
        {"core_documents": [form.format(term) for term in ("Gutachten", "Vertrag", "ab")]}
    )
    assert result.valid == (V("core_documents", "Gutachten"),)
    assert result.duplicates == (V("core_documents", "Vertrag"),)
    assert [(a.term, a.reason) for a in result.reject] == [
        (form.format("ab"), wording.text("calibration.too_short", minimum=3))
    ]


@pytest.mark.parametrize(
    "term",
    [
        "<term>",
        '"<term>"',
        "<none>",
        "none",
        "None.",
        "(none).",
        "empty",
        "keine",
        "n/a",
        "...",
        "---",
        '""',
    ],
)
def test_placeholder_is_no_term(world: World, term):
    """What stands for "nothing" and the template of the job are not entered."""
    result = world.calibration({"core_documents": [term]})
    assert result.valid == ()
    assert [(a.term, a.reason) for a in result.reject] == [
        (term, wording.text("calibration.empty"))
    ]


@pytest.mark.parametrize(
    "term",
    [
        "*.dwg",
        "*_final*",
        "**/tmp/**",
        "C# == x",
        "Teil: A",
        "#12",
        "Men's",
        '"A" und "B"',
        "__alt__",
        "keine Angabe",
        "x < y > z",
        "term",
        "Stand 1. Mai",
        "alt `neu` alt",
    ],
)
def test_special_characters_in_a_term_stay(world: World, term):
    """Only a pair around the whole term goes, also where a rejected line is shown."""
    result = world.calibration(lines(f"core_documents: {term}", f"fantasie: {term}"))
    assert result.valid == (V("core_documents", term),)
    assert [(a.items, a.term) for a in result.reject] == [("fantasie", term)]


@pytest.mark.parametrize(
    "line",
    [
        "`core_documents`: *.dwg",
        "`core_documents: *.dwg`",
        "`core_documents:` *.dwg",
        "1. core_documents: *.dwg",
        "2) **core_documents:** *.dwg",
    ],
)
def test_known_list_in_another_form_says_so(world: World, line):
    """The reader does not know the form, but for the operator the line looks right: the reason
    says what is wrong with it."""
    result = world.calibration(lines(line, "series_folder: raw_data"))
    assert result.valid == (V("series_folder", "raw_data"),)
    assert [(a.items, a.term, a.reason) for a in result.reject] == [
        ("core_documents", "*.dwg", wording.text("calibration.other_form"))
    ]


def test_repeated_block_loses_nothing(world: World):
    """One block per list instead of one for all: every term counts."""
    result = world.calibration(
        "=== terms\nseries_folder: raw_data\n=== terms\ncore_documents: Gutachten\n=== end"
    )
    assert result.valid == (V("series_folder", "raw_data"), V("core_documents", "Gutachten"))
    assert result.reject == ()


def test_rejected_terms_are_not_logged(world: World, caplog: pytest.LogCaptureFixture):
    """The log only counts: the lines contain words of the case."""
    with caplog.at_level("DEBUG"):
        result = world.calibration(lines("series_folder: raw_data", "fantasie: secretword"))
    assert len(result.reject) == 1
    assert "1 rejected" in caplog.text and "secretword" not in caplog.text


def test_hand_only_lists_are_not_supplemented(world: World):
    """Mail extensions, ignored files and extensions of own work are supplemented only
    by `vbkb set`."""
    result = world.calibration({"mail_extensions": ["xyz"], "ignore_file_names": ["desk.ini"]})
    assert result.valid == ()
    assert {a.reason for a in result.reject} == {wording.text("calibration.none_term_list")}
    assert "mail_extensions" not in calibration.LISTS
    assert {"series_folder", "core_documents", "always_ingest"} <= set(calibration.LISTS)


@pytest.mark.parametrize(
    "text",
    [
        "Meine Vorschläge: rohdaten.",
        '{"series_folder": ["raw_data"]}',
        "series_folder: raw_data\n=== end",
        "=== end",
        "",
    ],
    ids=["running_text", "json", "without_heading", "only_closing_line", "empty"],
)
def test_unreadable_answer_is_a_failure(world: World, text):
    """Without the heading or without any line of the form — failure, nothing proposed, config
    unchanged."""
    result = world.calibration(text)
    assert result.result is RESULT.ERROR and result.error
    assert result.valid == () and world.unchanged()


@pytest.mark.parametrize("ending", ["", "\ncore_doc", "\ncore_documents: Gutach", "\n=== en"])
def test_answer_that_broke_off_is_a_failure(world: World, ending):
    """Without the closing line — failure; what was readable before is not proposed either."""
    result = world.calibration(f"=== terms\nseries_folder: raw_data{ending}")
    assert result.result is RESULT.ERROR and result.error
    assert result.valid == result.duplicates == result.reject == () and world.unchanged()


def test_empty_answer_is_no_failure(world: World):
    """No proposals — no failure, nothing."""
    result = world.calibration({})
    assert result.result is RESULT.OK and result.error is None
    assert result.valid == result.duplicates == result.reject == ()


def test_answer_in_a_code_block(world: World):
    """The answer in a code block is read, also behind a byte order mark."""
    result = world.calibration(f"\ufeff```text\n{lines('series_folder: rohdaten')}\n```")
    assert result.valid == (V("series_folder", "rohdaten"),)


def test_job_has_sort_result_and_lists_but_no_file_list(tmp_path: Path, fake_clock: FakeClock):
    """The job carries series, rejected candidates (with count), folder terms and the term
    lists with examples from the config — never the file list."""
    world = World(tmp_path, {"ai": {"calibration": {"example": {"series_folder": ["Messwerte"]}}}})
    world.calibration({})
    [text] = world.jobs
    assert f"- Fotos: 9 files, pattern {SERIES.pattern}, similarity 0.91" in text
    assert f"- Post: 3 files, pattern {REJECT.pattern}, similarity 0.50" in text
    assert "- Vertrag" in text and "- series_folder: protokoll\n  Examples: Messwerte" in text
    assert "- core_documents: Vertrag\n  Examples: Vertrag" in text
    assert "secret_contract" not in text and "IMG_002" not in text
    assert "mail_extensions" not in text


def test_job_and_reader_know_the_same_lists(world: World):
    """An answer exactly as the job shows it is read: one line per list that may be supplemented."""
    world.calibration({})
    [text] = world.jobs
    example = text.split("## Answer")[1]
    for name in calibration.LISTS:
        assert f"\n{name}: <term>\n" in example
    answer = lines(*(f"{name}: new term" for name in calibration.LISTS))
    result = world.calibration(answer)
    assert result.valid == tuple(V(name, "new term") for name in calibration.LISTS)
    assert ai_jobs.TERMS == "terms"


def test_missing_case_gives_a_clear_error(world: World):
    """There is no manifest for the dossier — clear message, the AI is not asked."""
    result = world.calibration({"series_folder": ["x"]}, dossier_id=f"{9999:012x}")
    assert result.result is None
    assert result.error == wording.text("calibration.without_manifest")
    assert world.jobs == []


def test_halt_error_halts_and_enters_nothing(world: World):
    """Limit — halt, nothing proposed, config unchanged."""
    result = world.calibration(error_type=domain.AiErrorType.QUOTA)
    assert result.stop and result.result is RESULT.ENVIRONMENT
    assert result.valid == () and world.unchanged()


def test_supplements_only_for_calibratable_lists(world: World):
    """A foreign list in the proposals is a program error (`ValueError`)."""
    with pytest.raises(ValueError):
        calibration.supplement(world.round, [V("mail_extensions", "xyz")])
