"""Tests for `tasks.findings_filter`: the AI judges the open contradictions of a dossier by the
filter text of the company. When the step is due stands in `test_task_list`."""

import dataclasses
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests import connector_example
from tests.environment.fake_clock import FakeClock
from tests.test_task_list import NIGHT, STEP, World, fake_clock  # noqa: F401 - fixture
from vbkb import domain
from vbkb.rules import findings
from vbkb.storage import dossier_parts, dossier_sheets, ledger
from vbkb.tasks import ai_session, dossier_publish, findings_filter

NUMBER = 3301
RESULT = domain.Result
FILTER = "Sums from 100 € on count."
CHECKSUM = findings.filter_checksum(FILTER)
OLD = findings.Judgement(show=False, reason="old", checksum=findings.filter_checksum("old"))


def _finding(id_: str, **more: Any) -> findings.Finding:
    place = findings.Place(checksum="", rel_path="Vertrag.txt", date="", value=f"Wert {id_}")
    return findings.Finding(
        id=id_,
        kind=findings.UNCLEAR,
        subject=f"Punkt {id_}",
        places=(place,),
        what="",
        found_by="key_facts",
        found_on="2026-11-20",
        **more,
    )


FIRST, SECOND = _finding("a00000"), _finding("b00000", filter=OLD)


class Dossier:
    """A filled dossier with contradictions and an AI that gives the answers in turn."""

    def __init__(self, world: World) -> None:
        self.world = world
        self.dossier_id = world.dossier(NUMBER, filled=True)
        self.jobs: list[domain.AiJob] = []
        self.during: Callable[[], None] = lambda: None
        self.write(FIRST, SECOND)

    def write(self, *items: findings.Finding) -> None:
        self.world.parts(NUMBER, {dossier_parts.FINDINGS: findings.dump(items)})

    def findings(self) -> tuple[findings.Finding, ...]:
        parts = dossier_parts.read(self.world.folder(NUMBER), [dossier_parts.FINDINGS]).parts
        return findings.load(parts[dossier_parts.FINDINGS])

    def session(self, answer: str, run: str = "run-1") -> ai_session.Session | None:
        def launch(_state, job: domain.AiJob) -> domain.AiAnswer:
            self.jobs.append(job)
            self.during()
            return domain.AiAnswer(text=answer)

        [item] = self.world.items(NIGHT).item
        assert item.step is STEP.FINDINGS
        return findings_filter.execute(
            self.world.round,
            self.world.book,
            dataclasses.replace(connector_example.connector(), launch=launch),
            item,
            run=run,
            names=lambda _: "Vorgang",
        )


@pytest.fixture
def dossier(tmp_path: Path, fake_clock: FakeClock):  # noqa: F811 - fixture
    world = World(tmp_path, fake_clock, {"dossier": {"findings_filter": FILTER}})
    yield Dossier(world)
    ledger.close(world.book)


def _judged(item: findings.Finding, show: bool, reason: str) -> findings.Finding:
    judgement = findings.Judgement(show=show, reason=reason, checksum=CHECKSUM)
    return dataclasses.replace(item, filter=judgement)


def test_every_finding_gets_its_judgement(dossier):
    session = dossier.session("=== 1\nshow: no | only a | spelling\n=== 2\nshow: Yes. |\n=== end")
    assert session.result is RESULT.OK
    assert dossier.findings() == (
        _judged(FIRST, False, "only a | spelling"),
        _judged(SECOND, True, ""),
    )
    [job] = dossier.jobs
    assert job.task_type == "findings"
    assert FILTER in job.text and "Punkt a00000" in job.text and "Punkt b00000" in job.text
    assert dossier.world.items(NIGHT).item == ()
    folder = dossier.world.folder(NUMBER)
    assert (folder / dossier_sheets.PAGE).is_file() and (folder / dossier_sheets.WEB_PAGE).is_file()


def test_only_what_is_to_judge_goes_into_the_job(dossier):
    resolved = findings.Resolved(rel_path="Vertrag.txt", reason="names it", on="2026-11-20")
    done = _judged(_finding("c00000"), False, "small")
    dossier.write(_finding("d00000", resolved=resolved), done, FIRST)
    dossier.session("=== 1\nshow: no | small\n=== end")
    assert "Punkt a00000" in dossier.jobs[0].text
    assert "Punkt c00000" not in dossier.jobs[0].text
    assert "Punkt d00000" not in dossier.jobs[0].text
    assert dossier.findings()[2] == _judged(FIRST, False, "small")


@pytest.mark.parametrize("left_out", ["", "=== 2\n", "=== 2\nshow: perhaps | who knows\n"])
def test_a_finding_without_answer_is_shown_and_not_asked_again(dossier, left_out):
    session = dossier.session(f"=== 1\nshow: no | small\n{left_out}=== end")
    assert session.result is RESULT.OK
    assert dossier.findings() == (_judged(FIRST, False, "small"), _judged(SECOND, True, ""))
    assert dossier.world.items(NIGHT).item == ()


@pytest.mark.parametrize(
    "answer",
    [
        "No idea.",
        "=== end",
        "=== 1\nshow: nein | klein\n=== end",
        "=== 1\nshow: no | small\n=== 2\nshow: no | sm",  # broken off
    ],
)
def test_unusable_answer_changes_nothing_and_is_tried_twice(dossier, answer):
    for run in ("run-1", "run-2"):
        assert dossier.session(answer, run).result is RESULT.ERROR
    assert dossier.findings() == (FIRST, SECOND)
    assert dossier.world.items(NIGHT).item == ()
    assert dossier_parts.read(dossier.world.folder(NUMBER)).edit is None


def test_given_up_after_a_new_text_the_page_shows_all(dossier):
    for run in ("run-1", "run-2"):
        dossier.session("No idea.", run)
    folder, values = dossier.world.folder(NUMBER), dossier_publish.values(dossier.world.round)
    dossier_publish.maintain(folder, dossier_id=dossier.dossier_id, values=values)
    page = (folder / dossier_sheets.PAGE).read_text(encoding="utf-8")
    assert "Wert a00000" in page and "Wert b00000" in page


def test_finding_entered_during_the_session_stays(dossier):
    third = _finding("c00000")
    dossier.during = lambda: dossier.write(FIRST, SECOND, third)
    dossier.session("=== 1\nshow: no | small\n=== 2\nshow: no | small\n=== end")
    assert dossier.findings()[2] == third
    [item] = dossier.world.items(NIGHT).item
    assert item.step is STEP.FINDINGS


def test_nothing_left_to_judge_asks_nobody(dossier):
    [item] = dossier.world.items(NIGHT).item
    dossier.write()
    end = findings_filter.execute(
        dossier.world.round, dossier.world.book, None, item, run="run-1", names=str
    )
    assert end is None


def test_another_step_is_an_error(dossier):
    [item] = dossier.world.items(NIGHT).item
    with pytest.raises(ValueError):
        findings_filter.execute(
            dossier.world.round,
            dossier.world.book,
            None,
            dataclasses.replace(item, step=STEP.PARTIES),
            run="run-1",
            names=str,
        )
