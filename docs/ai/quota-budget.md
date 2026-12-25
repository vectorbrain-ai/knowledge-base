# Quota calculator: budget

Package `vbkb/addons/quota_budget/`. The default quota calculator (`ai.quota = "budget"`),
recommended by the opencode connector ([ai-connector-opencode.md](ai-connector-opencode.md)). It
decides whether an AI session may start from what the sessions cost (`AiAnswer.cost`, US dollars)
against a daily and a monthly budget. It starts no AI and knows no provider: a connector that
reports no cost adds nothing to the sums, and archived cases are then halted (rule 5 of the release).
Only `cost` is read, never `AiAnswer.calculated_cost` (an amount that nobody pays); a session
that brings only the latter counts as one without a cost.

It is a `domain.QuotaCalculator` like the quota brake (contract and `compose` in
[ai-connector-claude.md](ai-connector-claude.md#the-connector-contract-domainaiconnector-vbkbdomain__init__py)):
the module directory loads `vbkb.addons.quota_budget` and its `CALCULATOR`; `may_launch`,
`display`, `levels` and `refusal` of the composed connector come from it, and after every `launch` the composed connector
calls its `record` with the answer. If `record` raises, a warning goes to the log and the answer
still goes back. It brings no `agents`, so the AI round runs one session after another (see
[ai-round.md](ai-round.md)).

## Entry points

`CALCULATOR` at the bottom of `vbkb/addons/quota_budget/__init__.py`:

```python
CALCULATOR = domain.QuotaCalculator(
    name=defaults.NAME,  # "budget"
    may_launch=may_launch,
    record=record,
    display=display,
    levels=levels,
    refusal=refusal,
    check=check,
    settings=defaults.SETTINGS,
    wording=wording.CATALOG,
    admin_page=ADMIN_PAGE,
    commands=(module_directory.AddonCommand(name="ai-quota", addon="quota_budget", function=command.run, …),),
)
```

| Call | Does |
|---|---|
| `may_launch(settings, category, size, task_type)` | `budget.decide(category, budget.read(work_dir), clock.now(), budget.budget(settings), budget.rest(settings), own_window=budget.own_window(settings))`; size and task type are not used |
| `record(settings, job, answer, begin)` | `budget.record(work_dir, answer.cost, clock.now(), budget.rest(settings).start, succeeded=answer.error_type is None)` |
| `check(settings)` | one `Severity.FAULT` finding (`quota_budget.check.silent`) while archived cases are halted (`budget.halted`), else nothing |
| `display(settings)` | `budget.display(...)` with the same inputs as `may_launch` |
| `levels(settings)` | today and this month as `QuotaLevel` for the bars of the admin interface: percent of the budget, `legacy_mark` = the share for archived cases, `until` = next day or month. A budget of -1 has no level, one of 0 is full without a time |
| `refusal(settings)` | the reason that holds even `request` (a budget used up or set to 0), else empty; whether the provider declines is not known here |
| command `vbkb ai-quota` | `command.run` |

No tables. `ADMIN_PAGE` puts the four settings on the page `quota` of the admin interface, shown only while
this calculator is chosen ([admin-interface.md](admin-interface.md)). Callers of the functions are those of every calculator (table in
[ai-connector-claude.md](ai-connector-claude.md#entry-points)).

## Settings

`quota_budget.*` (`quota_budget/defaults.py`), registered only when this calculator is chosen
(generated reference `vbkb/addons/quota_budget/config_reference.json`; do not edit by hand):

| Key | Type | Default | Meaning |
|---|---|---|---|
| `quota_budget.day_usd` | decimal ≥ 0, or -1 | 2 | what the sessions may cost per day; -1 = no limit, 0 = spend nothing |
| `quota_budget.month_usd` | decimal ≥ 0, or -1 | 20 | what they may cost per calendar month; -1 = no limit, 0 = spend nothing |
| `quota_budget.legacy_share_day` | 0–100 | 50 | percent of the daily budget up to which archived cases start |
| `quota_budget.legacy_month_limit` | 0–100 | 80 | percent of the monthly budget from which archived cases stop |

Core keys used: `times.quiet_window_start`, `times.quiet_window_end`, `times.rest_days`,
`times.holiday`, `times.legacy_window_start`, `times.legacy_window_end`,
`times.legacy_rest_days`; `settings.start.work_dir`.

**Window for archived cases** (`budget.rest` → `time_rule.legacy_rest`): with
`times.legacy_window_start` equal to `…_end` (default) it is the time window with its rest days
and holidays; otherwise they have hours of their own, free all day on `times.legacy_rest_days`
and the holidays (`budget.own_window`), and the rest days do not count.

## Day and month

- **Day**: 24 hours from the start of the window for archived cases, not from midnight, like the brake: its
  key is the date of (now − start hour) (`time_rule.day_key`); it ends at
  `time_rule.next_day`.
- **Month**: the calendar month (`month_key` = its first day; `next_month` = midnight of the
  first of the next month).
- A new day or month starts at 0 (`spent_day`, `spent_month` compare the stored key with now).

### Shared helpers (`vbkb/rules/time_rule.py`)

Time window and day are not copied: the brake and the budget use the same pure helpers of the
rules layer. `Rest(start, end, rest_days, holiday)` holds a window (built by
`budget.rest(settings)` and `brake.rest(settings)`, for archived cases through `legacy_rest`);
`is_rest_day`, `in_quiet_window` (rest days
and holidays count as whole window; a window may run over midnight), `day_key`, `next_day`,
`next_window_start` (searched per started hour, at most `SEARCH_AT_MOST` = 8 days ahead, else
`None`). The import check allows both calculators exactly this
module of the rules layer (`rules.time_rule`) next to `domain` and a few `base` modules.

## State file and lock

`<work_dir>\quota_budget.json` (`budget.path`), JSON:

```json
{"day": "2026-12-18", "day_usd": 0.42, "month": "2026-12", "month_usd": 7.15, "silent": false}
```

- `read(work_dir)` → `State(day, day_usd, month, month_usd, silent)`. Missing → empty state
  (nothing spent). Unreadable (broken JSON, wrong type, negative amount, bad date) → warning in
  the log, counts as empty; the next `record` writes it anew. A file without `silent` counts as
  not silent.
- `silent`: the last successful session (any category) reported no cost or 0.
- `record(work_dir, cost, now, day_start, succeeded=)`: failed session without cost → nothing,
  the file is not touched. Otherwise, under the short lock `<work_dir>\quota_budget.lock`
  (`locks.short`): read, add the cost (unknown counts as 0) to the running day and month (a new
  day or month starts at 0), round to `DIGITS = 6`, set `silent` anew if the session succeeded
  (a failed one keeps it), write whole and atomically (`files.write_json`). The work folder is
  created if missing.
- Sessions running at the same time each add their own cost; the lock keeps the sums whole.

## Release: `may_launch` (`budget.decide`)

The first matching rule decides. A budget of -1 is never reached (`_reached`).

```mermaid
flowchart TD
    A["may_launch(settings, category, size, task_type)"] --> Z{"day_usd or month_usd = 0?"}
    Z -- yes --> NO0["no, every category, no time"]
    Z -- no --> B{"month >= month_usd?"}
    B -- yes --> NO1["no, every category, until the first of the next month"]
    B -- no --> C{"day >= day_usd?"}
    C -- yes --> NO2["no, every category, until the next day"]
    C -- no --> D{"category request or maintenance?"}
    D -- yes --> YES["yes"]
    D -- no --> H{"halted: silent and not both budgets -1?"}
    H -- yes --> NOH["no, no time"]
    H -- no --> E{"inside the window for archived cases?"}
    E -- no --> NO3["no, until the next window start"]
    E -- yes --> F{"day >= legacy_share_day % of day_usd?"}
    F -- yes --> NO4["no, until the next day"]
    F -- no --> G{"month >= legacy_month_limit % of month_usd?"}
    G -- yes --> NO5["no, until the next month"]
    G -- no --> YES
```

`request` (staff questions, dossier requests) and `maintenance` run until a budget is used up;
`legacy` is the work on archived (resting) cases (see [ai-round.md](ai-round.md)). A session
already running is not stopped when the budget is reached; the cost of a session is known only
after it, so the last session of a day can go beyond the budget. Refusal reasons come from the
texts of the package (`quota_budget.zero`, `.month_full`, `.day_full`, `.silent`,
`.outside_window`, `.outside_window_own` with hours of their own, `.legacy_day`,
`.legacy_month`), where fitting with spent amount, budget, share or hours.

**Halt** (`budget.halted`): without a reported cost nothing would hold archived cases back. It ends when a
successful session reports a cost above 0 (staff questions and running cases go on and can do
that; a dossier request triggers one) or both budgets are -1. With a budget of 0 there is no
halt, nothing runs anyway. While halted, `check` reports the fault, so it shows in `vbkb check`
and in the fault of the connector check ([faults-and-alerts.md](faults-and-alerts.md)).

## Display (`budget.display`)

Text for the AI page, the heartbeat and `vbkb ai-run --quota-report`, lines separated by line
breaks: a title (`quota_budget.display.title`), today and this month as spent of budget (or
"no limit" for -1), and whether archived cases run now or wait, with the reason of
`decide` for `legacy` and, if known, until when (`time_fact`: today only the time, else weekday).
Amounts are formatted by the catalog (`quota_budget.usd`). The core adds its own part above it
(see [ai-round.md](ai-round.md), `quota_report`).

## Command `vbkb ai-quota` (`quota_budget/command.py`)

1. Reads the config like `vbkb set` does (`--config FILE`, else the usual location), with the
   keys of connector, calculator and switched-on add-ons. If the composed directory has no
   calculator `budget`, nothing is asked or written (`quota_budget.command.not_chosen`), 1.
2. The warning of the core (`render.wording.quota_warning`, key `ai_quota.warning`).
3. `--show`, or no console on stdin: the valid values (daily, monthly budget, time window, the
   hours for archived cases only if they have their own) and the "later" line, return 0.
4. Otherwise one question each, the valid value as default: daily budget, monthly budget (US
   dollars, decimal with point or comma, -1 = no limit, 0 = spend nothing), then start and end of
   the heavy work (full hour 0–23, `times.quiet_window_start`/`_end`). The hours for archived
   cases are not asked. Enter keeps the value, invalid input repeats the question.
5. Only what changed is written (`config.write.set_values`, reason `vbkb ai-quota`), then a hint
   line with `vbkb set quota_budget.day_usd -1` (= no daily limit); a change takes effect from the
   next round.

The two shares for archived cases are not asked; they are set in the admin interface or with `vbkb set quota_budget.<key> <value>
--reason "…"`. Return codes: 0 done, 1 nothing written (config unreadable, budget not chosen,
write failed), 2 wrong call. The setup scripts only show: `vbkb ai-agent --show`, then
`vbkb ai-quota --show`; the values are set with the two commands before the setup or any time
later.

## Failure behavior

- Unreadable state file → counts as nothing spent, warning; replaced at the next write.
- Failed session with unknown cost (e.g. an aborted start) → nothing recorded.
- Successful session with unknown cost or 0 → `silent`, archived cases halted unless both budgets are -1.
- `record` raising → warning in the log, the answer goes back unchanged (`compose`).
- Exception in `may_launch` → handled by the core like for every calculator (fault `quota`,
  `request` allowed, see [ai-round.md](ai-round.md)).

## Where to change what

| File | Responsibility |
|---|---|
| `vbkb/addons/quota_budget/__init__.py` | `may_launch`, `record`, `check`, `display`, `levels`, `refusal`, `ADMIN_PAGE`, `CALCULATOR` |
| `vbkb/addons/quota_budget/budget.py` | rules, state file, day and month, display |
| `vbkb/addons/quota_budget/command.py` | `vbkb ai-quota` |
| `vbkb/addons/quota_budget/defaults.py` | the four settings `quota_budget.*` |
| `vbkb/addons/quota_budget/wording.py`, `texts/*.py` | texts per language (`en`, `en_gb`, `de`, `es`) |
| `vbkb/rules/time_rule.py` | time window, day, next window start (shared with the brake) |

Helpers in `budget.py` by task:

| Task | Names |
|---|---|
| Limits from the settings | `budget.budget` → `budget.Budget`; `budget.rest` → `time_rule.Rest`; `budget.own_window` |
| State file | `budget.FILE_NAME`, `budget.LOCK_NAME`, `budget.path`, `budget.read`, `budget.write`, `budget._from_json`, `budget._to_json`, `budget._amount` |
| Periods | `budget.month_key`, `budget.next_month`, `budget.spent_day`, `budget.spent_month` |
| Decision | `budget.decide`, `budget.halted`, `budget._reached`, `budget._no`, `budget._YES`, `budget.FULL` |
| Display | `budget.display`, `budget._spent_line`, `budget.dollars`, `budget.percent`, `budget.time_fact`, `budget.WEEKDAY` |

In `command.py`: `command.run`, `command.QUESTIONS` (`command.Question`), `command._questions`,
`command._answer`, `command._parse`, `command._current`, `command._shown`, `command._later`,
`command._console`; names of the settings in `defaults.py` (`defaults.NAME`, `defaults.ADDON`,
`defaults.DAY_USD`, `defaults.MONTH_USD`, `defaults.LEGACY_SHARE_DAY`,
`defaults.LEGACY_MONTH_LIMIT`, `defaults.UNLIMITED` = -1).

## Related docs

- [ai-connector-opencode.md](ai-connector-opencode.md): the connector that reports the cost
- [ai-connector-claude.md](ai-connector-claude.md): calculator contract, `compose`, the quota brake
- [ai-round.md](ai-round.md): categories, refusal locks, quota report
- [config-and-addons.md](config-and-addons.md): `ai.quota`, `vbkb set`, CLI command table
- [admin-interface.md](admin-interface.md): page Quota, bars of the overview
- [service.md](service.md): heartbeat that shows the display
