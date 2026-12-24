"""Tests for `addons.ai_claude` as a whole: the connector through the gate of the core.

Against the stand-in program (never a real `claude`). The connector only starts the session and
reports what it learnt in the answer — the limits of the subscription (`AiLimit`, `5h` with 5
hours, `week` with 7 days), the model, the size sent and the calculated cost; deciding,
recording and displaying is the business of the quota calculator (such as `quota_brake`). Here it
is composed with a calculator that only notes what it gets, as the module directory composes it
in operation.

Cases: both ways of calling read the windows, a timeout writes no windows, the text amount of
the dossier session comes from the core documents and the index, and the model of the "Hallo"
in the log. With `quota_budget` nothing of the subscription is counted.
"""

import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests import ai_claude_tests as tests
from tests.environment import locations as test_locations
from tests.environment import replace_program
from vbkb import cli, domain
from vbkb.addons import ai_claude, quota_budget
from vbkb.addons.ai_claude import call
from vbkb.addons.quota_budget import budget
from vbkb.addons.quota_budget import wording as budget_wording
from vbkb.base import clock, processes
from vbkb.config import module_directory, settings
from vbkb.storage import ai_ledger, ledger, working_copy
from vbkb.tasks import ai_call

DOSSIER = "a1b2c3d4e5f6"
OTHER_DOSSIER = "b1b2c3d4e5f6"
CATEGORY = domain.AiCategory
NOW = datetime(2026, 12, 10, 9, 0)
RESET_5H = NOW + timedelta(hours=2)
RESET_WEEK = NOW + timedelta(days=3)
FIVE_HOURS = timedelta(hours=5)
WEEK = timedelta(days=7)


@pytest.fixture
def locations(tmp_path, monkeypatch):
    monkeypatch.setattr(clock, "now", lambda: NOW)
    return test_locations.fresh_locations(tmp_path / "locations", example=False)


def _round(locations):
    start = settings.start(locations.config)
    return settings.for_round(start, addons=ai_claude.CONNECTOR.settings)


@pytest.fixture
def round_(locations):
    state = _round(locations)
    yield state
    ledger.close(ledger.open_ledger(state.start.log_folder))


@pytest.fixture
def replace(tmp_path, monkeypatch):
    program = replace_program.ReplaceProgram(tmp_path / "replace")
    program.on_path(monkeypatch)
    return program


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


@pytest.fixture
def noted():
    return Noted()


def _call(
    round_,
    noted,
    task_type="documents",
    text="Lies.",
    *,
    category=CATEGORY.MAINTENANCE,
    dossier=DOSSIER,
):
    job = domain.AiJob(task_type=task_type, text=text)
    connector = module_directory.compose(ai_claude.CONNECTOR, noted.calculator)
    return ai_call.call(round_, connector, job, category=category, dossier_id=dossier)


def _preset(replace, *texts, **further):
    replace.preset(*(replace_program.Answer(stdout=t, **further) for t in texts))


def _measure(**values):
    return tests.answer("ok", reset_5h=RESET_5H, reset_week=RESET_WEEK, **values)


def _limit_of(name, used, reset, rejected, length):
    return domain.AiLimit(name=name, used=used, reset=reset, rejected=rejected, length=length)


def _limit(state_week=0.7):
    """A session that the provider rejects in the 5-hour window."""
    window = tests.window(
        state_5h=None,
        reset_5h=RESET_5H,
        state_week=state_week,
        reset_week=RESET_WEEK,
        reject="five_hour",
    )
    return tests.init() + window + tests.result("You've hit your limit", error=True)


# --- Loading --------------------------------------------------------------------------------


def test_core_loads_the_slim_claude_connector():
    """`ai.connector` = `claude` (default) loads this connector through the extension point; it
    brings no `may_launch`, no `display` and no table — that is the quota calculator's."""
    assert cli.ai_connector("claude") is ai_claude.CONNECTOR
    assert ai_claude.CONNECTOR.name == "claude"
    assert ai_claude.CONNECTOR.may_launch is None
    assert ai_claude.CONNECTOR.display is None
    assert ai_claude.CONNECTOR.tables == ()
    assert not hasattr(ai_claude.CONNECTOR, "commands")


def test_module_directory_composes_it_with_the_chosen_calculator(tmp_path):
    """In operation the core gets the connector composed with the calculator of `ai.quota`."""
    found = module_directory.directory([], "claude", "brake", tmp_path)
    assert found.findings == ()
    assert found.calculator is not None and found.calculator.name == "brake"
    assert found.connector.may_launch is found.calculator.may_launch
    assert found.connector.display is found.calculator.display


# --- What the answer reports ------------------------------------------------------------------


def test_toolless_session_reports_limits_model_and_size(round_, replace, noted):
    """Both windows as `AiLimit` (state in percent, reset, rejection, length), the model of the
    task type and the job in KB; afterwards the running session is deregistered."""
    _preset(replace, _measure())
    result = _call(round_, noted, "documents", "x" * 3000)
    assert result == ai_call.Result(outcome=ai_call.Outcome.ANSWER, text="ok")
    [answer] = noted.answers
    assert answer.text == "ok"
    assert answer.limits == (
        _limit_of("5h", 42.0, RESET_5H, False, FIVE_HOURS),
        _limit_of("week", 70.0, RESET_WEEK, False, WEEK),
    )
    assert (answer.model, answer.sent_kb) == ("claude-haiku-5-5", 3)
    assert ai_ledger.run_end(round_.start.work_dir) == []


def test_dossier_session_counts_the_excerpt(round_, replace, noted):
    """The session with tools also reads the windows; its size is the job plus the excerpt of the
    core documents in the working copy."""
    copy = working_copy.folder(round_.start.work_dir, DOSSIER)
    copy.mkdir(parents=True)
    (copy / working_copy.CORE_DOCUMENTS).write_bytes(b"k" * 6000)
    _preset(replace, _measure(state_5h=0.5))
    _call(round_, noted, "initial_fill", "a" * 100, category=CATEGORY.REQUEST)
    [answer] = noted.answers
    assert (answer.model, answer.sent_kb) == ("sonnet", 6)
    assert answer.limits[0] == _limit_of("5h", 50.0, RESET_5H, False, FIVE_HOURS)


def test_two_sessions_of_one_process_keep_their_dossiers(round_, replace, noted, monkeypatch):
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
        return processes.Result(0, _measure().encode("utf-8"), b"")

    monkeypatch.setattr(call.processes, "run_with_deadline", run)
    results: list[ai_call.Result] = []

    def session(dossier):
        job = domain.AiJob(task_type="initial_fill", text=dossier)
        connector = module_directory.compose(ai_claude.CONNECTOR, noted.calculator)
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


@pytest.mark.parametrize(
    ("result", "cost"),
    [
        (tests.result("ok", cost=0.25), 0.25),
        (tests.result("API Error: 400", error=True, status=400, cost=0.5), 0.5),
        ("", None),
    ],
    ids=["answer", "error", "no result line"],
)
def test_the_answer_carries_the_calculated_cost(round_, replace, noted, result, cost):
    """The amount `claude` calculates in its result line, also of a session that failed; without a
    result line it is unknown. Nobody pays it, so `cost` stays empty."""
    _preset(replace, tests.init() + tests.window() + result)
    _call(round_, noted)
    [answer] = noted.answers
    assert answer.calculated_cost == cost
    assert answer.cost is None


def test_the_budget_counts_nothing_of_the_subscription(locations, replace):
    """With `quota_budget` a session of `claude` is one without cost, whatever amount its result
    line names: a failed one leaves no trace, after a successful one nothing is spent, legacy is
    halted and the check reports it."""
    start = settings.start(locations.config)
    calculator = quota_budget.CALCULATOR
    round_ = settings.for_round(start, addons=(*ai_claude.CONNECTOR.settings, *calculator.settings))
    connector = module_directory.compose(ai_claude.CONNECTOR, calculator)
    job = domain.AiJob(task_type="documents", text="Lies.")
    failed = tests.result("API Error: 400", error=True, status=400, cost=0.5)
    _preset(replace, tests.init() + failed, tests.init() + tests.result("ok", cost=0.25))

    result = ai_call.call(round_, connector, job, category=CATEGORY.MAINTENANCE)
    assert result.outcome is ai_call.Outcome.ERROR
    assert not budget.path(start.work_dir).exists()

    result = ai_call.call(round_, connector, job, category=CATEGORY.MAINTENANCE)
    assert result.outcome is ai_call.Outcome.ANSWER
    state = budget.read(start.work_dir)
    assert (state.day_usd, state.month_usd, state.silent) == (0.0, 0.0, True)
    assert connector.may_launch(round_, CATEGORY.LEGACY, 1, None) == domain.AiRelease(
        allowed=False, reason=budget_wording.text("quota_budget.silent")
    )
    assert connector.may_launch(round_, CATEGORY.REQUEST, 1, None).allowed
    [finding] = calculator.check(round_)
    assert finding.text == budget_wording.text("quota_budget.check.silent")
    assert finding.severity is domain.Severity.FAULT


def test_excerpt_only_counts_for_a_session_with_tools(round_, replace, noted):
    """A session without tools sends only the job, even with an excerpt in the working copy."""
    copy = working_copy.folder(round_.start.work_dir, DOSSIER)
    copy.mkdir(parents=True)
    (copy / working_copy.CORE_DOCUMENTS).write_bytes(b"k" * 6000)
    _preset(replace, _measure())
    _call(round_, noted, "documents", "a" * 100)
    [answer] = noted.answers
    assert answer.sent_kb == 1


def test_rejected_window_is_full_and_rejected(round_, replace, noted):
    """A rejection in the 5-hour window: error type quota, the window with 100 % (as `claude`
    reports it through `output`) and `rejected`; the week as reported."""
    _preset(replace, _limit(state_week=0.705))
    assert _call(round_, noted).error_type is domain.AiErrorType.QUOTA
    [answer] = noted.answers
    assert answer.error_type is domain.AiErrorType.QUOTA
    assert answer.limits == (
        _limit_of("5h", 100.0, RESET_5H, True, FIVE_HOURS),
        _limit_of("week", 70.5, RESET_WEEK, False, WEEK),
    )


def test_session_without_windows_reports_no_limits(round_, replace, noted):
    _preset(replace, tests.answer("ohne Fenster").replace(tests.window(), ""))
    _call(round_, noted, "hello", "Hallo", category=CATEGORY.REQUEST, dossier=None)
    [answer] = noted.answers
    assert answer.limits == ()
    assert (answer.model, answer.sent_kb) == ("sonnet", 1)


def test_aborted_session_reports_no_limits(round_, replace, noted):
    replace.missing()
    result = _call(round_, noted)
    assert result.error_type is domain.AiErrorType.ENVIRONMENT
    [answer] = noted.answers
    assert answer.error_type is domain.AiErrorType.ENVIRONMENT
    assert answer.limits == ()
    assert answer.model == "claude-haiku-5-5"
    assert ai_ledger.run_end(round_.start.work_dir) == []


def test_timeout_reports_no_limits(locations, replace, noted):
    locations.config_change({"ai": {"deadline_s": 1}})
    round_ = _round(locations)
    _preset(replace, _measure(), stuck_s=20)
    assert _call(round_, noted).error_type is domain.AiErrorType.JOB
    [answer] = noted.answers
    assert answer.limits == ()
    ledger.close(ledger.open_ledger(round_.start.log_folder))


def test_connector_keeps_no_state(round_, replace):
    """Without the calculator the connector writes nothing of its own: no consumption table, no
    state file in the working folder."""
    _preset(replace, _measure())
    answer = ai_claude.CONNECTOR.launch(round_, domain.AiJob(task_type="documents", text="Lies."))
    assert answer.text == "ok" and len(answer.limits) == 2
    work_dir = round_.start.work_dir
    assert not [p for p in work_dir.rglob("*") if p.name.startswith(("ai_claude", "quota_"))]
    book = ledger.open_ledger(round_.start.log_folder)
    raw = sqlite3.connect(book.path)
    try:
        tables = {n for (n,) in raw.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        raw.close()
        ledger.close(book)
    assert not [name for name in tables if name.startswith("ai_claude")]
