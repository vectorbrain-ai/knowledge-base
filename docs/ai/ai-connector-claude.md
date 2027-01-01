# AI connector: Claude

Package `vbkb/addons/ai_claude/`. One of two AI connectors shipped, for companies with a Claude
subscription; the default is the opencode connector ([ai-connector-opencode.md](ai-connector-opencode.md)).
It is chosen with `ai.connector = "claude"` (`vbkb ai-agent`). It reaches the AI by running the
Claude Code CLI program `claude` on the subscription of the local machine and reports, with every
answer, the state of the subscription windows (`AiAnswer.limits`). Whether a session may start
is decided by a separate module, the quota calculator; this connector recommends the quota brake
(`ai.quota = "brake"`, package `vbkb/addons/quota_brake/`), which is described below. The
connector contract, valid for every connector, is on this page too.

The core never imports these packages directly. It talks to the connector only through the calls
of `domain.AiConnector` and to the calculator through `domain.QuotaCalculator`; the module
directory puts both together. All other parts of the core stay the same when one of them changes.

## Purpose and boundary

| Concern | Owner |
|---|---|
| Whether AI is on, which connector, which quota calculator | core: settings `ai.connector` (default `"opencode"`; here `"claude"`) and `ai.quota` (default `"budget"`; here `"brake"`), `vbkb/config/module_directory.py` `connector()`, `calculator()` |
| Choosing the connector, writing its recommended calculator | core: `vbkb ai-agent` (`vbkb/cli/__init__.py` `ai_agent`) |
| Gate: ask, register running session, launch, deregister | core: `vbkb/tasks/ai_call.py` `call()` |
| Category priority (`request` before `maintenance` and `legacy`), lock times after a refusal | core: `vbkb/flows/ai_round.py` (`_may_launch`, `decline`, `locked`), see [ai-round.md](ai-round.md) |
| What an error type means for attempts, circuit breakers, faults | core callers, see [ai-round.md](ai-round.md), [faults-and-alerts.md](faults-and-alerts.md) |
| Starting `claude`, tool profiles, parsing its output, mapping to error types, reporting the limits | connector: `call.py`, `output.py`, `__init__.py` |
| Program/login check | connector: `check.py` |
| Whether a session may start, state of the limits, display text, command `vbkb ai-quota` | quota calculator `brake`: `vbkb/addons/quota_brake/` |

## Entry points

- Loading: `vbkb/config/module_directory.py` `connector(name)` imports `vbkb.addons.ai_<name>` and
  reads the module attribute `CONNECTOR` (must be a `domain.AiConnector`; otherwise AI is off, a
  warning `"AI disabled: …"` is logged, nothing crashes). `vbkb/cli/__init__.py` `ai_connector()`
  only forwards to it. `calculator(name)` does the same for `vbkb.addons.quota_<name>` and
  `CALCULATOR`; `directory()` composes both (see "Quota brake").
- `CONNECTOR` is built at the bottom of `vbkb/addons/ai_claude/__init__.py`:

```python
CONNECTOR = domain.AiConnector(
    name=defaults.NAME,  # "claude"
    launch=launch,
    check=check.check,
    settings=(*defaults.SETTINGS, *check.SETTINGS),
    wording=wording.CATALOG,
    quota="brake",
    admin_page=ADMIN_PAGE,
)
```

It asks no setup questions of its own (`questions` is `None`). Its label in the choice of
`vbkb ai-agent` is `ai_claude.agent_label` ("Claude Code – with a Claude subscription"). `ADMIN_PAGE`
puts its settings on the page `ai` of the admin interface (models and effort per task, login), shown
only while it is chosen; name and sentence of the choice there are `admin.page.ai_claude.title` and
`.intro` ([admin-interface.md](admin-interface.md)).

Core call sites (the composed connector from the module directory):

| Call | Called from |
|---|---|
| `may_launch(settings, category, size_kb, task_type)` (from the quota calculator) | `vbkb/tasks/ai_call.py` `call()`; `vbkb/flows/ai_round.py` `_may_launch()` and `maintenance_wait()` (preliminary question with `PRELIMINARY_QUESTION_KB`); read-only asks for the AI page: `vbkb/tasks/heartbeat.py` `ai_decline()` (all three categories), `vbkb/tasks/web_output.py` (`request`, per pending dossier request); the "hello" pre-test in `vbkb/tasks/circuit_breakers.py` (`HELLO_KB`) |
| `launch(settings, job)` (connector, then `record` of the calculator) | only `vbkb/tasks/ai_call.py` `call()` |
| `display(settings)` (from the quota calculator) | `vbkb/flows/quota_report.py` `quota_report()` (CLI `vbkb ai-run --quota-report`), `vbkb/tasks/heartbeat.py`, `vbkb/tasks/alert.py` `_display()` (mail) |
| `levels(settings)`, `refusal(settings)` (from the quota calculator, optional) | only `vbkb/cli/admin/overview.py` (overview of the admin interface) |
| `check(settings)` (both) | `vbkb/tasks/overall_check.py`; `vbkb/tasks/alert.py` `connector_check()` (fault trigger `domain.FaultTrigger.CONNECTOR`, only severity `FAULT` texts) |
| `agents(settings)` (from the quota calculator, optional; the brake has none) | `vbkb/flows/ai_round.py` `_SideBySide.number()` through `_agents_number()` |

All of them run in whatever process calls them (AI process `vbkb ai-run`, service, overall check,
CLI). The connector holds no state in memory and none on disk; the state of the quota lives in the
calculator (`quota_brake.json`), the running sessions in the `running\ai\*.lock` files.

## The connector contract (`domain.AiConnector`, `vbkb/domain/__init__.py`)

| Field | Type | Meaning |
|---|---|---|
| `name` | `str` | value of `ai.connector`; package must be `vbkb.addons.ai_<name>` |
| `launch` | `(settings, AiJob) -> AiAnswer` | `AiJob(task_type, text, dossier_id, category, size_kb)`; the gate fills in `dossier_id` (`None` for work without a dossier), `category` and `size_kb` (the text in KB, a started one counts in full). `AiAnswer` must carry exactly one of `text` or `error_type` (core raises `ValueError` otherwise); `limits`, `model`, `sent_kb`, `cost`, `calculated_cost` optional |
| `may_launch`, `display`, `levels`, `refusal`, `agents` | optional | not delivered by a connector; the module directory sets them from the quota calculator |
| `check` | `(settings) -> Sequence[CheckFinding]` or `None` | `CheckFinding(text, severity)`; `None` = nothing to report |
| `tables` | `tuple[AddonTable, ...]` | own ledger tables (`addon_<name>`), none for this connector |
| `settings` | `tuple[AddonSettings, ...]` | own config keys, registered only when this connector is chosen |
| `wording` | `catalog.Catalog` or `None` | display texts, keys prefixed with the add-on name; the key `<add-on>.agent_label` is the label in the choice of `vbkb ai-agent` (without it: the name) |
| `quota` | `str` | the quota calculator it recommends (a value of `ai.quota`), `""` = none; `vbkb ai-agent` writes it to `ai.quota` when the connector is newly chosen. Here `"brake"` |
| `questions` | `(config_path, console) -> int` or `None` | its own setup questions, asked by `vbkb ai-agent` after the choice; `console` is a `domain.Console(ask, say)` (`ask` raises `EOFError` at the end of the input). Enter keeps a value, a wrong input asks again, only what changed is written (`config.write.set_values`, reason `vbkb ai-agent`); 0 done, otherwise nothing or not all written. `None` here |
| `session_folders` | `(settings) -> tuple[Path, ...]` or `None` | where the AI program keeps the records of its sessions, which hold whole texts; the [permissions check](reconcile.md#permissions-check) looks at who may open them. Here `projects` in the Claude folder. `None` (as with opencode) = "not checkable" |
| `admin_page` | `domain.AdminPage` or `None` | layout of its settings in the admin interface (`into="ai"`); without it they get a simple page |

`AiAnswer` fields besides `text`/`error_type`/`reason`: `limits` (tuple of `AiLimit`), `model`,
`sent_kb`, `cost` (dollars of the session; this connector leaves it empty, the opencode connector
fills it) and `calculated_cost` (dollars that the provider only calculates and nobody pays, such
as for a session covered by a subscription; this connector fills it, also for a failed session;
the budget reads only `cost`). Each is empty if unknown; the core passes them on unread to the
calculator's `record`.

`AiLimit`: `name` (free, here `5h`, `week`), `used` (percent 0–100 or `None`), `reset`
(`datetime` or `None`), `rejected`, `length` (duration of the window).

`domain.QuotaCalculator` (chosen by `ai.quota`, package `vbkb.addons.quota_<name>`, attribute
`CALCULATOR`): `name`; `may_launch(settings, category, size_kb, task_type) -> AiRelease(allowed,
until, reason)` (`task_type` is that of the job, `None` if the question is for no particular
session: preliminary question, AI page); `record(settings, job, answer, begin) -> None` (after
every session; `begin` = time the launch started, taken by the composed `launch`);
`display(settings) -> str`; optional `levels(settings) -> tuple[QuotaLevel, ...]` (`label`, `percent`
used, `legacy_mark` = percent at which archived cases stop, `until`: the bars of the admin interface;
without it only the text of `display` stands there); optional `refusal(settings) -> str` (the sentence
while no session at all may start, empty if nothing is declined); both only read and wait only
briefly; optional `check`; optional `admin_page` (like the connector's, `into="quota"`);
optional `agents(settings) -> int` (how many
sessions may run side by side now; without it one; the core holds the number between 1 and
`domain.AGENTS_AT_MOST`); `tables`, `settings`, `wording` (keys `quota_<name>.…`), `commands`
(`AddonCommand`s, e.g. `ai-quota`, listed before the add-ons' commands). It starts no AI; what it
learns about a session is the job (with `job.dossier_id`, `job.category`, `job.size_kb`) and the
`AiAnswer`. `compose`: `may_launch`/`display`/`levels`/`refusal`/`agents` from the calculator; `launch` = connector
`launch`, then `record` (exception → warning, answer unchanged); `check` = both lists.

Error types (`domain.AiErrorType`), the only failure vocabulary the core understands:

- `environment`: machine, network, login. Does not count as an attempt (exception below).
- `job`: this job failed (including a timeout). Counts as an attempt.
- `quota`: provider accepts nothing now. Does not count; the round waits. Like `environment`,
  it counts when the same unit ends at it again after a "hello" was answered (see
  [ai-round.md](ai-round.md)).

Categories (`domain.AiCategory`): `request`, `maintenance`, `legacy`.

### What another connector must implement

A connector for another AI is a new package `vbkb/addons/ai_<name>/` whose `__init__.py` exposes
`CONNECTOR = domain.AiConnector(...)`, then `ai.connector = "<name>"` in the config. Every folder
`ai_<name>` there is listed by `module_directory.connectors()` and offered by `vbkb ai-agent`.
The opencode connector ([ai-connector-opencode.md](ai-connector-opencode.md)) is a complete
second example: cost instead of limits, own setup questions, write boundary through a generated
configuration. It must:

1. `launch`: accept every task type the core and enabled add-ons send (see table under
   "Task types") and map every failure to `environment` / `job` / `quota`; never raise for
   ordinary provider errors. Return exactly one of `text` or `error_type`. Keep `reason` short
   and human-readable (both shipped connectors cap at 300 chars). With a calculator that brings
   `agents`, `launch` is called from several threads at once.
2. Report what the session taught the quota calculator: the state of the provider's limits in
   `AiAnswer.limits` (`AiLimit`: `name`, `used` in percent or `None`, `reset`, `rejected`,
   `length`) and/or the cost in `AiAnswer.cost` (dollars paid) or `AiAnswer.calculated_cost`
   (dollars only calculated), plus `model` and `sent_kb`. It
   delivers no `may_launch` and no `display`: the quota calculator (`ai.quota`) decides and
   shows the state. The brake works on limits (a provider without limits: requests and
   maintenance run, archived cases halt after the first successful session, see "Quota brake"); the
   budget works on cost ([quota-budget.md](quota-budget.md)).
3. Optionally `check`, `settings`, `wording` (with `<add-on>.agent_label` for the choice),
   `quota` (the calculator that fits what it reports) and `questions` (its setup questions in
   `vbkb ai-agent`). Settings keys must live in the connector's own section (never a core
   section). The name must not start with `ai_` in `features.addons` (that prefix is reserved
   for connectors; `quota_` is reserved for calculators).
4. Write protection is the connector's job: a dossier session (`initial_fill`, `update`,
   `refill`) reads the dossier's working copy and the memory and writes no file (its answer is
   the text of the session); `inquiry` must be read-only; `check` and the core's text steps need
   no tools.

Nothing in the core needs to change; priority, attempts, faults and running-session locks stay
in the core.

## Task types

Defined in `vbkb/addons/ai_claude/defaults.py`.

| Task type | Sent by | Model / effort default | Tool profile |
|---|---|---|---|
| `initial_fill` | `vbkb/tasks/dossier_session.py` | `sonnet` / `low` | dossier |
| `update` | dossier session | `opus` / `high` | dossier |
| `refill` | dossier session | setting of `initial_fill` | dossier |
| `key_facts` | `vbkb/tasks/key_facts.py` | `sonnet` / `medium` | none |
| `documents` | `vbkb/tasks/document_ai.py` | `claude-haiku-5-5` / `low` | none |
| `parties` | `vbkb/tasks/parties_ai.py` | `sonnet` / `medium` | none |
| `findings` | `vbkb/tasks/findings_filter.py` | `sonnet` / `low` | none |
| `calibration` | `vbkb/tasks/calibration.py` | `sonnet` / `medium` | none |
| `hello` | `vbkb/tasks/circuit_breakers.py` (`HELLO`, text `"Hallo"`) | setting of `initial_fill` | none |
| `check` | add-ons: judge a foreign text | `opus` / `medium` | none |
| `inquiry` | `vbkb/addons/questions/answer.py` | `sonnet` / `medium` | read-only |

`SETTING_FROM` maps each type to the type whose settings apply. `defaults.model()` raises
`ValueError` for an unknown task type; a model is never guessed.

## Main flow: `launch`

```mermaid
flowchart TD
    A["ai_call.call(): may_launch said yes"] --> B["ai_ledger.login(): lock running/ai/N.lock"]
    B --> C["ai_claude.launch(settings, job)"]
    C --> F["call.launch(): model, work dir, command line"]
    F --> G{"program_find(ai_claude.program)?"}
    G -- no --> H["Run: environment, program_missing"]
    G -- yes --> I["processes.run_with_deadline(job text on stdin, ai.deadline_s)"]
    I -- Timeout --> J["Run: job, ResultType timeout"]
    I -- OSError --> K["Run: environment, start_failed"]
    I -- finished --> L["output.read(stdout): result line + rate-limit windows"]
    L --> M["classify(): answer or error type + ResultType"]
    H --> P
    J --> P
    K --> P
    M --> N["windows -> AiLimit (5h, week), model, sent_kb, calculated_cost"]
    N --> P["return AiAnswer(limits, ...)"]
    P --> Q["ai_ledger.logout() in finally"]
```

Steps (`vbkb/addons/ai_claude/__init__.py` `launch`):

1. `call.launch(settings, job, dossier_id=job.dossier_id)` (see below) returns `call.Run`
   (`answer`, `result_type`, `model_choice`, `window`, `cost`). A dossier-type session without a
   dossier ID is `ValueError`.
2. The windows of the output (`output.Window`) become `domain.AiLimit`s: `5h` with a length of
   5 hours, `week` with 7 days; each with state, reset and `rejected`. `model` and `sent_kb`
   (`AiJob.size_kb`, filled in by the gate) are filled too.
   Only windows `claude` reported appear in `limits`.
3. Return `run.answer` with `limits`, `model`, `sent_kb` and `calculated_cost` (`run.cost`,
   the `total_cost_usd` of the result line; `None` without one); `cost` stays empty. The core
   deregisters the lock in `finally`; the quota calculator takes its record from the job and the
   answer.

The connector keeps no table and no state, and reports the state of every limit it knows; what to
do with it is the calculator's business.

### Starting `claude` (`vbkb/addons/ai_claude/call.py`)

- `defaults.model(settings, task_type)` → `ModelChoice(model, effort)`.
- `work_dir()`: `inquiry` → `settings.start.memory`; dossier types → `working_copy.folder(work_dir,
  dossier_id)` (`ValueError` without dossier); all others → `<work_dir>\running\ai\` (created if
  missing; it contains no project instruction file).
- `processes.program_find(settings.value("ai_claude.program"))`: a bare name is searched in PATH,
  a path (with `%VAR%` expanded) must exist as a file.
- `processes.run_with_deadline(command, deadline_s=ai.deadline_s, input_=job.text,
  work_dir=…, environment=…)`. The job goes through stdin, never the command line. The
  deadline covers the whole process tree.

Command line built by `command()`; common prefix:
`claude -p --output-format stream-json --verbose --model <model> --effort <effort>`, then:

| Profile | Task types | Extra arguments | Env |
|---|---|---|---|
| dossier | `initial_fill`, `update`, `refill` | `--tools Read,Glob,Grep --strict-mcp-config --safe-mode --setting-sources "" --add-dir <memory> --permission-mode default` | unchanged |
| read-only | `inquiry` | `--tools Read,Glob,Grep --strict-mcp-config --disable-slash-commands --safe-mode --setting-sources "" --no-session-persistence --permission-mode default` | unchanged |
| no tools | everything else | `--tools "" --strict-mcp-config --disable-slash-commands --safe-mode --no-session-persistence` | `DISABLE_PROMPT_CACHING=1` |

Why `--permission-mode default` is explicit: otherwise a mode from the machine's Claude settings
(e.g. `auto`) would apply. No session has a writing tool: a dossier session works in the working
copy, reads the memory via `--add-dir` and answers with its last message; `-p` makes `claude`
reject everything else without asking. Constants: `TOOL_READ`, `WITHOUT_USER_SETTINGS`.

Why `--setting-sources ""` next to `--safe-mode` (`WITHOUT_USER_SETTINGS`): `--safe-mode` drops
CLAUDE.md, hooks and skills of the user profile but keeps the permission rules of
`~/.claude/settings.json`. If the admin gives his own Claude on the scan machine rules for the
memory and the folder above the code folder (the setup writes none), with real `claude` they would
open more to the sessions than the command line does, e.g. reading `secrets.txt`. With no settings file at all
(user, project, local) only the command line and the computer's settings
(`managed-settings.json`) apply. Settings that only stand in the user's `settings.json`
(e.g. a proxy under `env`) do not reach these sessions; they belong in the system environment or
the computer's settings.

### Parsing the output (`vbkb/addons/ai_claude/output.py`)

stdout is stream-JSON: `system`/`init`, `assistant`/`user` per turn, `rate_limit_event`, final
`result`. `events()` scans for every `{"` and `json.JSONDecoder.raw_decode`s from there, so events
glued into the middle of another line are still found; an object counts as event if it has a
string field `type` at any position. Broken fragments are skipped; nonsensical values become
`None`, never an exception.

`read(text)` → `Output(result, window, work)`:

- `result`: last `result` event → `Result(text=result, error=is_error is True,
  status=api_error_status, rounds=num_turns, cost=total_cost_usd, usage)`.
- `window`: per window the last `rate_limit_event.rate_limit_info`. New form: dict
  `unifiedWindows` with `five_hour`/`seven_day` (a `status == "rejected"` window is forced to
  100 %). Old form: single `rateLimitType`. Names are mapped by `WINDOW_NAMES` to `5h` and
  `week`. `utilization` (0–1) × 100 = state in percent; `resetsAt` epoch seconds → naive local
  `datetime`.
- `work`: an `assistant` or `result` event was seen (more than the start line).

### Mapping to error types (`call.classify`)

`notice` = `"<api_error_status> <result text>"` if a result line exists, else raw stdout plus
stderr. Checked in this order:

```mermaid
flowchart TD
    A{"result present and not is_error?"} -- yes --> OK["AiAnswer(text) / ok"]
    A -- no --> B{"_LOGIN matches (401, authenticat, not logged in, /login, invalid api key ...)"}
    B -- yes --> L["environment / logout"]
    B -- no --> C{"_LIMIT matches (429, usage limit, weekly limit, rate limit ...) or a window rejected"}
    C -- yes --> Q["quota / limit"]
    C -- no --> D{"_OVERLOAD (529, overloaded)"}
    D -- yes --> E1["environment / error"]
    D -- no --> N{"_NETWORK (connection error, ECONNREFUSED, getaddrinfo, fetch failed ...)"}
    N -- yes --> E2["environment / error"]
    N -- no --> R{"result line present?"}
    R -- yes --> J["job / error"]
    R -- no --> E3["environment / error (no answer)"]
```

Reasons come from `wording` keys `ai_claude.reason.*` in the configured language, truncated to
`REASON_LENGTH = 300`. `ai_claude.login_account`, if set, is named in a login reason.

`call.ResultType` (only inside `call.Run`, not stored): `ok`, `error`, `limit`, `logout`, `timeout`.

Timeout: `error_type_near_deadline(part_output)` returns `environment` only if partial output is
known and contains no work; with `None` it returns `job`, so an oversized job does not restart
every round. `call.launch` currently always passes `None` (`processes.Timeout` carries no partial
output), so every timeout is `job`.

## Quota brake: `may_launch`, `record`, `display` (`vbkb/addons/quota_brake/`)

The brake is a module of its own, not part of the connector. `ai.quota` chooses the quota
calculator (default `budget`, [quota-budget.md](quota-budget.md); the brake is `ai.quota =
"brake"`, written by `vbkb ai-agent` when the Claude connector is chosen); the module directory loads `vbkb.addons.quota_<name>` and its
`CALCULATOR` (`domain.QuotaCalculator`) and puts it together with the connector: `may_launch` and
`display` come from the calculator, `launch` runs the connector and then calls `record` of the
calculator with the answer. If `record` raises, a warning goes to the log and the answer still
goes back. If the chosen calculator cannot be loaded, is empty or does not fit, the AI stays off
(`connector` empty) and `vbkb check` says why. The brake knows no Claude names: it works on
the `AiLimit`s the connector reports.

Besides these calls the brake brings `levels` and `refusal` (see "Display" below), `check` (see
"Check of the brake" below), its `ADMIN_PAGE` (the three numbers, on the page `quota`) and the command
`vbkb ai-quota`. It brings no `agents`, so with it the AI round runs one session after the other. Its
`may_launch` takes `task_type` as part of the contract and uses neither it nor the size.

Three settings, in percent (`quota_brake.*`, `quota_brake/defaults.py`):

| Key | Default | Meaning |
|---|---|---|
| `quota_brake.legacy_share_5h` | 50 | archived cases start only while the shortest limit is below this |
| `quota_brake.legacy_share_day` | 2 | share of the longest limit archived cases may use per 24 hours from the start of their window |
| `quota_brake.legacy_week_limit` | 80 | from this level of the longest limit archived cases stop |

"5-hour window" = the reported limit with the shortest `length`, "week" = the longest; with only
one limit both are the same. The brake holds back only `legacy`; `request` and `maintenance`
stop only at a rejecting or full limit. Only the reported level is compared with the number.

> **What `legacy` is.** The category of the archived cases, as every text for people calls them. The core decides by whether a case is running or resting
> (`times.active_days`, default 7), not by the kind of work (`vbkb/tasks/task_list.py` `Level`):
> the steps of a running case, its initial fill included, are `maintenance`; those of a resting
> case are `legacy`, except what a new note raises. Never prepared resting cases are taken only
> with `ai.legacy_prepare` (default on) and, if `ai.legacy_prepare_from` names a day, not when
> their last change is before it; prepared ones also without it, so the heartbeat always
> asks `legacy`. The three numbers can be adjusted any day: in the admin interface
> (page Quota), with `vbkb ai-quota`, or
> `vbkb set quota_brake.<key> <value> --reason "…"` (see below).

Release (`brake.decide`), the first matching rule decides:

```mermaid
flowchart TD
    A["may_launch(settings, category, size_kb, task_type)"] --> B{"a limit rejects (not expired)?"}
    B -- yes --> NO1["no, every category, until its reset"]
    B -- no --> C{"a limit is full (>= 100 %)?"}
    C -- yes --> NO2["no, every category, until its reset"]
    C -- no --> D{"category request or maintenance?"}
    D -- yes --> YES["yes"]
    D -- no --> S{"last successful session without any level?"}
    S -- yes --> NO8["no, without a time"]
    S -- no --> E{"inside the window for archived cases?"}
    E -- no --> NO3["no, until the next window start"]
    E -- yes --> F{"any limit known?"}
    F -- no --> G{"AI session running?"}
    G -- yes --> NO4["no, without a time"]
    G -- no --> YES
    F -- yes --> H{"longest >= legacy_week_limit?"}
    H -- yes --> NO5["no, until its reset"]
    H -- no --> I{"shortest >= legacy_share_5h?"}
    I -- yes --> NO6["no, until its reset"]
    I -- no --> J{"day's share used >= legacy_share_day?"}
    J -- yes --> NO7["no, until the next day"]
    J -- no --> YES
```

Details:

- Window for archived cases (`brake.rest(settings)` → `time_rule.legacy_from`, checked with
  `time_rule.in_quiet_window`): if `times.legacy_window_start` differs from
  `times.legacy_window_end` (both default 0), these hours, all day on `times.legacy_rest_days`
  and on holidays (`times.holiday`); `times.rest_days` then do not count. Otherwise the quiet
  window: `times.quiet_window_start` to `times.quiet_window_end`, all day on `times.rest_days`
  and holidays. It may lie in the daytime.
- A limit whose `reset` is in the past (without `reset`: measured + `length`) counts as empty
  and not rejected.
- The "day" of the daily share is 24 hours from the start of the window for archived cases, not from
  midnight: its key is the date of (now − its start hour). Window 22–6, 1.5 % used at
  23:30, request at 01:00 with a share of 2 % → same day, 0.5 % left.
- Search for the next window start: hour by hour, at most 8 days, otherwise no time.
- Refusal reasons come from the texts of the package (`quota_brake.rejects`, `.full`,
  `.silent`, `.outside_window`, `.outside_window_own` for archived cases with hours of their own,
  `.unknown_running`, `.week_limit`, `.share_5h`, `.share_day`), with level and number where
  there is one.
- Running sessions: `len(ai_ledger.run_end(work_dir))`. The asking session is not yet registered.

### State file and `record`

The state is the JSON file `quota_brake.json` in the work folder (`settings.start.work_dir`),
rewritten whole and atomically under a short lock. Content: per limit `used`, `measured`,
`reset`, `rejected`, `length`; the day key and `legacy_used` (percent of the longest limit used
by archived cases on that day); a short series of marks of the longest limit (name, length, at most 20
marks of `used`/`measured`/`reset`; a series of another name or length starts anew); `silent`
(the last successful session reported no limit with a level). Read-modify-write
happens under the short lock `quota_brake.lock` next to it. A missing file means "no known state";
an unreadable one (also a broken series) is logged as a warning and replaced at the next write.

After every session `record` stores the reported limits (only the ones reported). A limit
reported without a level (`used` is `None`) keeps the stored level and its `measured` while the
same window runs (same `reset`, not expired); unknown never overwrites known. After a
`legacy` session (`job.category`) the growth of the
longest limit since the last mark measured at or before the session's `begin` is added to
`legacy_used` (fallen state → the new state; the earlier mark's window expired meanwhile → the new
state; no mark or no level before → nothing); sessions running at the same time count too. A day
change resets it to 0. Longest limit not reported → no series/growth update.

Every successful session, of any category, sets `silent` anew: true if it reported no limit with
a level (a kept level does not count). A failed session leaves it.

### Check of the brake

`check(settings)` (`quota_brake/__init__.py`) returns one fault (`quota_brake.check.silent`) while
`silent` is set: archived cases are halted, requests and maintenance go on. It ends with the next
successful session that reports a level; if only archived cases are left, a dossier request triggers one.

### Display

`display(settings)` returns the text for the AI page, the heartbeat and `vbkb ai-run
--quota-report`: every stored limit (shortest first) with level and reset, the three numbers,
the day's share used and allowed, and whether archived cases run or why they are paused (the reason of
`decide` for `legacy`). The core adds its own part above it (see [ai-round.md](ai-round.md),
`quota_report`).

`levels(settings)` gives the measured limits as numbers, shortest first: an expired one is 0, a
rejected one without a level 100, one never reported with a level is left out. `legacy_mark` is
`legacy_share_5h` at the shortest and `legacy_week_limit` at the longest limit (a single limit: the
lower of both). `refusal(settings)` is the sentence "The provider declines: …" with the end of the
longest rejection, empty without one.

### Command `vbkb ai-quota` (`quota_brake/command.py`)

First the warning, framed, lines of at most 80 columns, from the core (`ai_quota.warning` in
the core texts), then the brake's sentence on the three numbers (`quota_brake.command.numbers`),
then one question per number with the value in force as
default, then the start and end hour of the quiet window (`times.quiet_window_*`). Hours of
their own for archived cases (`times.legacy_window_*`) are listed with the values, not asked. Only what
changed is written (`config.write.set_values`, reason `vbkb ai-quota`), then a hint line such as
`vbkb set quota_brake.legacy_week_limit 100`; a change takes effect from the next
round. `--show` (also without a console on stdin) only shows the warning and the values; `--config FILE`
names the config. Questions: 0–100 for the three numbers (share_day decimal, point or comma), 0–23
for window start/end; Enter keeps the value, invalid input repeats the question. If the config does
not choose this calculator (`ai.quota` ≠ `brake`), nothing is asked or written. Return codes: 0
done, 1 nothing written (config unreadable, brake not chosen, write failed), 2 wrong call. The setup
scripts call `vbkb ai-agent` first, then this command.

## Check (`vbkb/addons/ai_claude/check.py`)

`check(settings)` reads only, never starts `claude`. Order and severity:

| Finding | Severity | Condition |
|---|---|---|
| program missing | fault | `processes.program_find(ai_claude.program)` is `None` |
| login missing | fault | env `CLAUDE_CODE_OAUTH_TOKEN` empty and no `<ai_claude.folder>/.credentials.json` |
| day invalid | warning | `ai_claude.token_create` not empty and not `YYYY-MM-DD` |
| login expired | fault | today ≥ `token_create + token_valid_days` |
| login expires soon | warning | within `token_early_warning_days` |

Permission rules in Claude's settings are not checked: no session has a writing tool, so no rule
can let it write. Whether the program itself can write into the memory is found by the start check
of the core (`vbkb/tasks/start_check.py`). The new-login hint text depends on the system
(`ai_claude.check.new_login` / `new_login_linux`).

## Settings that steer it

Connector keys live under `ai_claude.*` and are registered only when this connector is chosen
(generated reference: `vbkb/addons/ai_claude/config_reference.json`, Linux variant
`config_reference_linux.json`; do not edit by hand). The three numbers of the brake are under
`quota_brake.*` (see above).

| Key | Default | Effect |
|---|---|---|
| `ai_claude.<type>.model`, `.effort` | see task-type table | per type in `_DEFAULTS` |
| `ai_claude.token_create`, `token_valid_days`, `token_early_warning_days` | `""`, 365, 30 | login expiry check |
| `ai_claude.login_account` | `""` | account named in login messages |
| `ai_claude.program` | Windows `claude`, Linux `%HOME%/.local/bin/claude` | program path |
| `ai_claude.folder` | `%USERPROFILE%/.claude` / `%HOME%/.claude` | Claude user folder |

Core keys used: `ai.connector`, `ai.quota`, `ai.deadline_s` (7200), `times.quiet_window_start`
(22), `times.quiet_window_end` (6), `times.rest_days` ([5, 6]), `times.holiday`,
`times.legacy_window_start`/`_end` (0), `times.legacy_rest_days` ([5, 6]), and indirectly
`ai.new_check_min` (core retry after refusal without time). Paths from `settings.start`:
`memory`, `work_dir`, `log_folder`. See [config-and-addons.md](config-and-addons.md).

## Locks and files touched

- Reads `<work_dir>\running\ai\<N>.lock` via `ai_ledger.run_end()` (written by the core gate).
- Runs non-tool sessions in `<work_dir>\running\ai\`; dossier sessions in the dossier's working
  copy; `inquiry` in the memory.
- Reads `<ai_claude.folder>\.credentials.json` (existence only).
- The brake writes `<work_dir>\quota_brake.json` (see above).

## Failure behavior

- Program missing / cannot start → `environment`; the answer carries no limits.
- The quota calculator raising in `record` → warning in the log; the answer still goes back
  unchanged.
- Exception in `may_launch` → `ai_round._may_launch` locks `maintenance` and `legacy` for the recheck
  period (not while other agents work) and re-raises; `circuit_breakers.protected` catches it: fault `quota` opened, `request`
  allowed anyway, `maintenance` and `legacy` refused without a time (see [ai-round.md](ai-round.md)).
- A `quota` answer with a rejected limit makes every later `may_launch` of the brake refuse until
  that limit's reset (rule 1).
- A successful session without any level halts archived cases and is reported as a fault ("Check of the
  brake").
- Unknown task type → `ValueError` (programming error).

## Where to change what

| File | Responsibility |
|---|---|
| `vbkb/addons/ai_claude/__init__.py` | `launch`, `CONNECTOR`, `ADMIN_PAGE`, translation of the windows into limits |
| `vbkb/addons/ai_claude/call.py` | command line, tool profiles, work dir, env, error classification regexes |
| `vbkb/addons/ai_claude/output.py` | stream-JSON parsing, window names |
| `vbkb/addons/ai_claude/check.py` | overall-check findings |
| `vbkb/addons/ai_claude/defaults.py` | task types, models, setting keys, token state |
| `vbkb/addons/ai_claude/wording.py`, `texts/*.py` | texts per language (`en`, `en_gb`, `de`, `es`) |
| `vbkb/addons/quota_brake/__init__.py` | `CALCULATOR`, `ADMIN_PAGE`, `may_launch`, `record`, `check`, `display`, `levels`, `refusal` |
| `vbkb/addons/quota_brake/brake.py` | rules, state file, display of the brake |
| `vbkb/addons/quota_brake/command.py` | `vbkb ai-quota` |
| `vbkb/addons/quota_brake/defaults.py` | the three settings `quota_brake.*` |
| `vbkb/config/module_directory.py` | `connector()`, `calculator()`, `compose()` |
| `vbkb/tasks/ai_call.py` | core gate (not connector-specific) |

## Related docs

- [ai-connector-opencode.md](ai-connector-opencode.md): the default connector, a second example of the contract
- [quota-budget.md](quota-budget.md): the default quota calculator, counting cost
- [overview.md](overview.md): where the AI process sits in the whole system
- [ai-round.md](ai-round.md): the AI round that calls the gate, priorities, quota report
- [service.md](service.md): service and heartbeat that show the display
- [faults-and-alerts.md](faults-and-alerts.md): connector fault trigger, alert mail with display
- [config-and-addons.md](config-and-addons.md): extension point, `ai.connector`, `ai.quota`, add-on settings
- [admin-interface.md](admin-interface.md): pages of connector and calculator, quota bars of the overview
- [data-and-storage.md](data-and-storage.md): ledger, add-on tables, `running\ai` locks
- [questions-on-the-road.md](questions-on-the-road.md): the `inquiry` task type in use
