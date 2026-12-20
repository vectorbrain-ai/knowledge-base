# Quota calculator: budget

Package `vbkb/addons/quota_budget/`. The default quota calculator (`ai.quota = "budget"`),
recommended by the opencode connector ([ai-connector-opencode.md](ai-connector-opencode.md)). It
decides whether an AI session may start from what the sessions cost (`AiAnswer.cost`, US dollars)
against a daily and a monthly budget. It starts no AI and knows no provider: a connector that
reports no cost costs nothing here.

It is a `domain.QuotaCalculator` like the quota brake (contract and `compose` in
[ai-connector-claude.md](ai-connector-claude.md#the-connector-contract-domainaiconnector-vbkbdomain__init__py)):
the module directory loads `vbkb.addons.quota_budget` and its `CALCULATOR`; `may_launch` and
`display` of the composed connector come from it, and after every `launch` the composed connector
calls its `record` with the answer. If `record` raises, a warning goes to the log and the answer
still goes back.

## Entry points

`CALCULATOR` at the bottom of `vbkb/addons/quota_budget/__init__.py`:

```python
CALCULATOR = domain.QuotaCalculator(
    name=defaults.NAME,  # "budget"
    may_launch=may_launch,
    record=record,
    display=display,
    settings=defaults.SETTINGS,
    wording=wording.CATALOG,
    commands=(module_directory.AddonCommand(name="ai-quota", addon="quota_budget", function=command.run, …),),
)
```

| Call | Does |
|---|---|
| `may_launch(settings, category, size)` | `budget.decide(category, budget.read(work_dir), clock.now(), budget.budget(settings), budget.rest(settings))`; the size is not used |
| `record(settings, job, answer, begin)` | `budget.record(work_dir, answer.cost, clock.now(), times.quiet_window_start)` |
| `display(settings)` | `budget.display(...)` with the same inputs as `may_launch` |
| command `vbkb ai-quota` | `command.run` |

No `check`, no tables. Callers of `may_launch`/`display` are those of every calculator (table in
[ai-connector-claude.md](ai-connector-claude.md#entry-points)).

## Settings

`quota_budget.*` (`quota_budget/defaults.py`), registered only when this calculator is chosen
(generated reference `vbkb/addons/quota_budget/config_reference.json`; do not edit by hand):

| Key | Type | Default | Meaning |
|---|---|---|---|
| `quota_budget.day_usd` | decimal ≥ 0 | 2 | what the sessions may cost per day; 0 = no limit |
| `quota_budget.month_usd` | decimal ≥ 0 | 20 | what they may cost per calendar month; 0 = no limit |
| `quota_budget.legacy_share_day` | 0–100 | 50 | percent of the daily budget up to which legacy starts |
| `quota_budget.legacy_month_limit` | 0–100 | 80 | percent of the monthly budget from which legacy stops |

Core keys used: `times.quiet_window_start`, `times.quiet_window_end`, `times.rest_days`,
`times.holiday`; `settings.start.work_dir`.

## Day and month

- **Day**: 24 hours from the start of the time window, not from midnight, like the brake: its
  key is the date of (now − `times.quiet_window_start` hours) (`time_rule.day_key`); it ends at
  `time_rule.next_day`.
- **Month**: the calendar month (`month_key` = its first day; `next_month` = midnight of the
  first of the next month).
- A new day or month starts at 0 (`spent_day`, `spent_month` compare the stored key with now).

### Shared helpers (`vbkb/rules/time_rule.py`)

Time window and day are not copied: the brake and the budget use the same pure helpers of the
rules layer. `Rest(start, end, rest_days, holiday)` holds the `times.*` settings (built by
`budget.rest(settings)` and `brake.rest(settings)`); `is_rest_day`, `in_quiet_window` (rest days
and holidays count as whole window; a window may run over midnight), `day_key`, `next_day`,
`next_window_start` (searched per started hour, at most `SEARCH_AT_MOST` = 8 days ahead, else
`None`). The import check allows both calculators exactly this
module of the rules layer (`rules.time_rule`) next to `domain` and a few `base` modules.

## State file and lock

`<work_dir>\quota_budget.json` (`budget.path`), JSON:

```json
{"day": "2026-12-18", "day_usd": 0.42, "month": "2026-12", "month_usd": 7.15}
```

- `read(work_dir)` → `State(day, day_usd, month, month_usd)`. Missing → empty state (nothing
  spent). Unreadable (broken JSON, wrong type, negative amount, bad date) → warning in the log,
  counts as empty; the next `record` writes it anew.
- `record(work_dir, cost, now, day_start)`: `cost is None` → nothing, the file is not touched.
  Otherwise, under the short lock `<work_dir>\quota_budget.lock` (`locks.short`): read, add the
  cost to the running day and month (a new day or month starts at 0), round to `DIGITS = 6`,
  write whole and atomically (`files.write_json`). The work folder is created if missing.
- Sessions running at the same time each add their own cost; the lock keeps the sums whole.

## Release: `may_launch` (`budget.decide`)

The first matching rule decides. A budget of 0 is never reached (`_reached`).

```mermaid
flowchart TD
    A["may_launch(settings, category, size)"] --> B{"month >= month_usd?"}
    B -- yes --> NO1["no, every category, until the first of the next month"]
    B -- no --> C{"day >= day_usd?"}
    C -- yes --> NO2["no, every category, until the next day"]
    C -- no --> D{"category request or maintenance?"}
    D -- yes --> YES["yes"]
    D -- no --> E{"inside the time window?"}
    E -- no --> NO3["no, until the next window start"]
    E -- yes --> F{"day >= legacy_share_day % of day_usd?"}
    F -- yes --> NO4["no, until the next day"]
    F -- no --> G{"month >= legacy_month_limit % of month_usd?"}
    G -- yes --> NO5["no, until the next month"]
    G -- no --> YES
```

`request` (staff questions, dossier requests) and `maintenance` run until a budget is used up;
`legacy` is every initial fill plus the old stock (see [ai-round.md](ai-round.md)). A session
already running is not stopped when the budget is reached; the cost of a session is known only
after it, so the last session of a day can go beyond the budget. Refusal reasons come from the
texts of the package (`quota_budget.month_full`, `.day_full`, `.outside_window`, `.legacy_day`,
`.legacy_month`), with spent amount, budget and share.

## Display (`budget.display`)

Text for the AI page, the heartbeat and `vbkb ai-run --quota-report`, lines separated by line
breaks: a title (`quota_budget.display.title`), today and this month as spent of budget (or
"no limit" for 0), and whether initial fill and legacy run now or wait, with the reason of
`decide` for `legacy` and, if known, until when (`time_fact`: today only the time, else weekday).
Amounts are formatted by the catalog (`quota_budget.usd`). The core adds its own part above it
(see [ai-round.md](ai-round.md), `quota_report`).

## Command `vbkb ai-quota` (`quota_budget/command.py`)

1. Reads the config like `vbkb set` does (`--config FILE`, else the usual location), with the
   keys of connector, calculator and switched-on add-ons. If the composed directory has no
   calculator `budget`, nothing is asked or written (`quota_budget.command.not_chosen`), 1.
2. The warning of the core (`render.wording.quota_warning`, key `ai_quota.warning`).
3. `--show`, or no console on stdin: the valid values (daily, monthly budget, time window) and the
   "later" line, return 0.
4. Otherwise one question each, the valid value as default: daily budget, monthly budget (US
   dollars, decimal with point or comma, 0 = no limit), then start and end of the heavy work
   (full hour 0–23, `times.quiet_window_start`/`_end`). Enter keeps the value, invalid input
   repeats the question.
5. Only what changed is written (`config.write.set_values`, reason `vbkb ai-quota`), then a hint
   line with `vbkb set quota_budget.day_usd 0` (= no limit); a change takes effect from the next
   round.

The two legacy shares are not asked; they are set with `vbkb set quota_budget.<key> <value>
--reason "…"`. Return codes: 0 done, 1 nothing written (config unreadable, budget not chosen,
write failed), 2 wrong call. The setup scripts call `vbkb ai-agent` first, then `vbkb ai-quota`.

## Failure behavior

- Unreadable state file → counts as nothing spent, warning; replaced at the next write.
- Unknown cost (`None`, e.g. the Claude connector or an aborted start) → nothing recorded.
- `record` raising → warning in the log, the answer goes back unchanged (`compose`).
- Exception in `may_launch` → handled by the core like for every calculator (fault `quota`,
  `request` allowed, see [ai-round.md](ai-round.md)).

## Where to change what

| File | Responsibility |
|---|---|
| `vbkb/addons/quota_budget/__init__.py` | `may_launch`, `record`, `display`, `CALCULATOR` |
| `vbkb/addons/quota_budget/budget.py` | rules, state file, day and month, display |
| `vbkb/addons/quota_budget/command.py` | `vbkb ai-quota` |
| `vbkb/addons/quota_budget/defaults.py` | the four settings `quota_budget.*` |
| `vbkb/addons/quota_budget/wording.py`, `texts/*.py` | texts per language (`en`, `en_gb`, `de`, `es`) |
| `vbkb/rules/time_rule.py` | time window, day, next window start (shared with the brake) |

Helpers in `budget.py` by task:

| Task | Names |
|---|---|
| Limits from the settings | `budget.budget` → `budget.Budget`; `budget.rest` → `time_rule.Rest` |
| State file | `budget.FILE_NAME`, `budget.LOCK_NAME`, `budget.path`, `budget.read`, `budget.write`, `budget._from_json`, `budget._to_json`, `budget._amount` |
| Periods | `budget.month_key`, `budget.next_month`, `budget.spent_day`, `budget.spent_month` |
| Decision | `budget.decide`, `budget._reached`, `budget._no`, `budget._YES`, `budget.FULL` |
| Display | `budget.display`, `budget._spent_line`, `budget.dollars`, `budget.percent`, `budget.time_fact`, `budget.WEEKDAY` |

In `command.py`: `command.run`, `command.QUESTIONS` (`command.Question`), `command._questions`,
`command._answer`, `command._parse`, `command._current`, `command._shown`, `command._later`,
`command._console`; names of the settings in `defaults.py` (`defaults.NAME`, `defaults.ADDON`,
`defaults.DAY_USD`, `defaults.MONTH_USD`, `defaults.LEGACY_SHARE_DAY`,
`defaults.LEGACY_MONTH_LIMIT`).

## Related docs

- [ai-connector-opencode.md](ai-connector-opencode.md): the connector that reports the cost
- [ai-connector-claude.md](ai-connector-claude.md): calculator contract, `compose`, the quota brake
- [ai-round.md](ai-round.md): categories, refusal locks, quota report
- [config-and-addons.md](config-and-addons.md): `ai.quota`, `vbkb set`, CLI command table
- [service.md](service.md): heartbeat that shows the display
