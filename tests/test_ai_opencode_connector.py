"""Tests for `addons.ai_opencode` as a whole: the connector through the gate of the core.

Against the stand-in program (`ai_opencode_tests.StandIn`, never the real `opencode`). The
connector starts the session and reports in the answer what it learnt — model, size sent, cost
in dollars, no limits; deciding and recording is the business of the quota calculator (here one
that only notes what it gets, composed as the module directory does in operation).
"""

import threading
from datetime import datetime
from pathlib import Path

import pytest

from tests import ai_opencode_tests as rec
from tests.environment import locations as test_locations
from vbkb import cli, domain
from vbkb.addons import ai_opencode
from vbkb.addons.ai_claude import defaults as claude_defaults
from vbkb.addons.ai_opencode import call, defaults
from vbkb.base import clock, processes
from vbkb.config import module_directory, settings
from vbkb.storage import ai_ledger, ledger, working_copy
from vbkb.tasks import ai_call

DOSSIER = "a1b2c3d4e5f6"
OTHER_DOSSIER = "b1b2c3d4e5f6"
MODEL = "provider-x/model-a"
CATEGORY = domain.AiCategory
NOW = datetime(2026, 12, 19, 9, 0)


@pytest.fixture(autouse=True)
def user_config(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "user_config"))


@pytest.fixture
def stand_in(tmp_path):
    return rec.StandIn(tmp_path / "stand_in")


@pytest.fixture
def round_(tmp_path, monkeypatch, stand_in):
    monkeypatch.setattr(clock, "now", lambda: NOW)
    locations = test_locations.fresh_locations(
        tmp_path / "locations",
        config={"ai_opencode": {"program": str(stand_in.program), "model": MODEL}},
        example=False,
    )
    state = settings.for_round(
        settings.start(locations.config), addons=ai_opencode.CONNECTOR.settings
    )
    yield state
    ledger.close(ledger.open_ledger(state.start.log_folder))


class Noted:
    """A quota calculator that lets everything start and notes every answer it gets."""

    def __init__(self):
        self.answers: list[domain.AiAnswer] = []
        self.calculator = domain.QuotaCalculator(
            name="noted",
            may_launch=lambda settings_, category, size, task_type: domain.AiRelease(allowed=True),
            record=lambda settings_, job, answer, begin: self.answers.append(answer),
            display=lambda settings_: "",
        )


def _call(round_, task_type="documents", text="Read.", *, category=CATEGORY.MAINTENANCE):
    noted = Noted()
    job = domain.AiJob(task_type=task_type, text=text)
    connector = module_directory.compose(ai_opencode.CONNECTOR, noted.calculator)
    result = ai_call.call(round_, connector, job, category=category, dossier_id=DOSSIER)
    return result, noted.answers


def test_core_loads_the_opencode_connector():
    assert cli.ai_connector("opencode") is ai_opencode.CONNECTOR
    connector = ai_opencode.CONNECTOR
    assert connector.name == "opencode" and connector.quota == "budget"
    assert connector.may_launch is None and connector.display is None
    assert connector.tables == ()
    assert connector.wording is not None


def test_module_directory_composes_it_with_the_budget(tmp_path):
    found = module_directory.directory([], "opencode", "budget", tmp_path)
    assert found.findings == ()
    assert found.connector.may_launch is found.calculator.may_launch


def test_settings_model_empty_program_per_system():
    by_key = {s.key: s for s in ai_opencode.CONNECTOR.settings}
    assert all(key.startswith("ai_opencode.") for key in by_key)
    assert by_key["ai_opencode.model"].default == ""
    for kind in ("initial_fill", "update", "key_facts", "parties", "calibration", "documents"):
        assert by_key[f"ai_opencode.{kind}.model"].default == ""
    assert by_key["ai_opencode.check.model"].default == ""
    assert by_key["ai_opencode.inquiry.model"].default == ""
    assert "ai_opencode.refill.model" not in by_key and "ai_opencode.hello.model" not in by_key
    program = by_key["ai_opencode.program"]
    assert program.type == "path"
    assert program.by_system == {
        "windows": "opencode",
        "linux": "%HOME%/.opencode/bin/opencode",
    }


def test_task_types_as_in_the_claude_connector():
    assert defaults.SETTING_FROM == claude_defaults.SETTING_FROM
    assert defaults.WITH_TOOL == claude_defaults.WITH_TOOL
    assert defaults.ONLY_READ == claude_defaults.ONLY_READ


def test_answer_reports_model_size_and_cost(round_, stand_in):
    stand_in.preset(rec.ANSWER)
    result, [answer] = _call(round_, "documents", "x" * 3000)
    assert result == ai_call.Result(outcome=ai_call.Outcome.ANSWER, text=rec.ANSWER_TEXT)
    assert answer.model == MODEL and answer.sent_kb == 3
    assert answer.cost == pytest.approx(rec.ANSWER_COST)
    assert answer.limits == ()
    assert ai_ledger.run_end(round_.start.work_dir) == []


def test_dossier_session_counts_the_excerpt(round_, stand_in):
    copy = working_copy.folder(round_.start.work_dir, DOSSIER)
    copy.mkdir(parents=True)
    (copy / working_copy.CORE_DOCUMENTS).write_bytes(b"k" * 6000)
    stand_in.preset(rec.ANSWER)
    _call(round_, "initial_fill", "a" * 100, category=CATEGORY.REQUEST)
    [transcript] = stand_in.calls()
    assert transcript["arguments"][-1] == "vbkb-file"
    assert transcript["work_dir"] == str(copy)


def test_dossier_session_size(round_, stand_in):
    copy = working_copy.folder(round_.start.work_dir, DOSSIER)
    copy.mkdir(parents=True)
    (copy / working_copy.CORE_DOCUMENTS).write_bytes(b"k" * 6000)
    stand_in.preset(rec.ANSWER)
    _, [answer] = _call(round_, "initial_fill", "a" * 100, category=CATEGORY.REQUEST)
    assert answer.sent_kb == 6


def test_two_sessions_of_one_process_keep_their_dossiers(round_, stand_in, monkeypatch):
    """Two dossier sessions of one process at the same time: each runs in the working copy of its
    own dossier."""
    folders = {}
    for dossier in (DOSSIER, OTHER_DOSSIER):
        folders[dossier] = working_copy.folder(round_.start.work_dir, dossier)
        folders[dossier].mkdir(parents=True)
    both = threading.Barrier(2)
    seen: dict[str, Path] = {}

    def run(command, *, input_, work_dir, **further):
        seen[input_] = Path(work_dir)
        both.wait(10)
        return processes.ObservedResult(0, False, None, rec.ANSWER.encode("utf-8"), b"")

    monkeypatch.setattr(call.processes, "run_observed", run)
    results: list[ai_call.Result] = []

    def session(dossier):
        job = domain.AiJob(task_type="initial_fill", text=dossier)
        connector = module_directory.compose(ai_opencode.CONNECTOR, Noted().calculator)
        results.append(
            ai_call.call(round_, connector, job, category=CATEGORY.MAINTENANCE, dossier_id=dossier)
        )

    threads = [threading.Thread(target=session, args=(d,), daemon=True) for d in folders]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
        assert not thread.is_alive()
    assert [r.outcome for r in results] == [ai_call.Outcome.ANSWER] * 2
    assert seen == folders


def test_quota_error_reaches_the_core(round_, stand_in):
    stand_in.preset(rec.FREE_LIMIT, return_value=1)
    _, [answer] = _call(round_)
    assert answer.error_type is domain.AiErrorType.QUOTA and answer.model == MODEL
