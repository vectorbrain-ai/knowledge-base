# AI round (the AI process)

## Purpose

The AI process is a long-running process of its own that does all pending AI work on dossiers, round after round. There is no queue: every round recomputes the task list from inbox, manifests, dossiers, notes, AI cache and ledger (`vbkb/tasks/task_list.py`). Each piece of AI work is one **session** = one ledger attempt of type `ai`. The core never talks to an AI directly; it only calls the connector object (`domain.AiConnector`) through the single gate `vbkb/tasks/ai_call.py`. The Claude connector itself is described in [ai-connector-claude.md](ai-connector-claude.md).

AI work types (`domain.AiStep`): `initial_fill`, `update`, `refill` (dossier session), `key_facts`, `documents` (keywords + facts per document), `parties`, `findings` (filter of the contradictions), `calibration` (manual only). Categories (`domain.AiCategory`, precedence order): `request` > `maintenance` > `legacy`.

What decides the category of work without a request is whether the case is **running** (changed within `times.active_days`, default 7) or **resting**, not the kind of work: running → `maintenance`, resting → `legacy` ("archived cases" in every text people read; exceptions under "Task list" below).

> **New data costs quota.** The `initial_fill` of a running case is `maintenance`: it runs in the quiet window unless a limit or budget is used up, like updates. The limits for archived cases in the quota calculator (with the brake all three limits, with the budget their shares of day and month) hold back only resting cases. They also stop, without a time, when the last successful session reported no usage (no limit with a level to the brake, no cost above 0 to the budget unless both budgets are -1), because then nothing would hold them back; requests and running cases go on. The numbers can be adjusted any day: `vbkb ai-quota` or `vbkb set quota_<name>.<key> <value> --reason "…"` (see [quota-budget.md](quota-budget.md) and [ai-connector-claude.md](ai-connector-claude.md), "Quota brake").

## Entry points

| Entry | Code | Notes |
|---|---|---|
| `vbkb ai-run` | `cli/__init__.py` `ai_run` → `flows/ai_round.py` `launch(config, load=ai_connector)` | endless loop, one round per tick; started from outside (setup / OS scheduler), never by the service |
| `vbkb ai-run --once` | `launch(..., once=True)` | exactly one round |
| `vbkb ai-run --quota-report` | `flows/quota_report.py` `quota_report` | report only, no round, writes nothing |
| `vbkb ai-run --ai-reenable` | `ai_round.ai_reenable` → `circuit_breakers.again_enabled` | lifts circuit breaker 2 by hand |
| `vbkb calibration --case <no> [--dry]` | `cli/__init__.py` `_calibration` → `tasks/calibration.py` `execute` | one manual session, category `maintenance`, outside the AI process |
| tests / trials | `launch(..., rounds=N)`, `run_round(start, load, lock_time)` | |

`--once`, `--quota-report` and `--ai-reenable` exclude each other. Exit codes of `ai-run`: 0 = ran / already running / output; 1 = config missing (`Outcome.IMPOSSIBLE`, or no output possible for the two report switches); 2 = argument error.

`load` (type `ai_round.Load = Callable[[str], AiConnector | None]`) is `cli.ai_connector` → `module_directory.connector(name)` for the name in `ai.connector`. `None` = AI switched off. See [config-and-addons.md](config-and-addons.md).

Other processes that touch this flow only read: the service tick reads `running/ai.lock` and builds the AI quota page (`flows/tick.py` `_ai_part`, `_ai_page_write`; `tasks/heartbeat.py` `ai_decline` asks `may_launch` for each category with `QUERY_KB`, always including `legacy`; `tasks/web_output.py` asks `request` per pending dossier request with its core-document size and uses `task_list.initial_fill_waits` (is an initial fill of a resting case due, level 6; asked only when the page counts an open resting case) to decide whether to show the initial-fill wait line), and the alert round calls `connector.check` / `connector.display` (`tasks/alert.py` `connector_check`, `_display`). See [service.md](service.md), [faults-and-alerts.md](faults-and-alerts.md).

## Process start (`launch`)

1. `settings.start(config)` + `module_directory.for_round(start, ai_load=load)`; `domain.RunImpossible` → `Outcome.IMPOSSIBLE`.
2. `_log_setup`: log file `_ai.log` in the log folder, rotation `machine.log_max_mb`, archive `machine.log_archive` (empty = log folder).
3. Lock `<work_dir>/running/ai.lock` (`lock_file`, `locks.take`, non-blocking). Held by another → `Outcome.OCCUPIED`, notice from `ai_process.occupied` (holder text). `OSError` → `IMPOSSIBLE`.
4. `_Loop.running` calls `run_round` repeatedly; between rounds `Awake.pause` waits one tick (`times.tick_s`) in steps of `times.daemon_s` (at most `clock.PAUSE_STEP_MAX_S` = 60 s). The config is re-read at each step; on failure the last one counts. Without a round limit, finished rounds are not kept in memory.
5. `_Loop.lock_time` (`LockTime = dict[AiCategory, datetime]`) lives only in the process: refusal lock times survive across rounds, not across restarts.

### Keeping the machine awake (`Awake`, `_Round.hold`)

`Awake` (`flows/awake.py`, shared with the service) decides before every round and at every step of the pause whether the machine is held awake; modes, wake-ups and the wake plan are described in [service.md](service.md#staying-awake-and-waking). In continuous operation under Windows it is always held. For the AI process, in energy saving mode and under Linux in either mode:

- Held are the first round after the start or after waking and, after a round that got work done (`Round.worked`), the pause and the next round. `worked` means: at least one item succeeded and got something done, and the round ended `End.FINISHED`. Failed work alone, a refusal or a fault does not count.
- `_Round.hold` also holds the machine from the first item really worked on to the end of the items. A round that only finds items locked or done does not take it. The hold is always taken by the thread of the round (`hold_take`), because Windows notes it per thread; an agent in a thread of its own only reports the work.
- There is no afterglow; that belongs to the service.

## Main flow of one round

```mermaid
flowchart TD
    A["run_round: settings_read (config + connector)"] -->|RunImpossible| Q["End.QUIET"]
    A --> B["start_check.check(volumes=False)"]
    B -->|findings| Q
    B --> C["ledger.open_ledger (+ connector.tables)"]
    C --> D["circuit_breakers.situation"]
    D -->|"no connector / ai_from open"| DIS["End.DISABLED"]
    D -->|"halted/logout open, may_launch says no"| W1["End.WAIT (request) / End.LOGOUT"]
    D -->|"halted/logout open, allowed"| H["ai_session.hello ('Hallo')"]
    H -->|no answer| NR["End.NOT_REACHABLE / End.LOGOUT"]
    H -->|answered: faults closed| WK
    D -->|FREE| WK["work(): locked(REQUEST)?"]
    WK -->|locked| W2["End.WAIT (request)"]
    WK --> N{"task_list.open_categories"}
    N -->|"quiet window, no dossier request in inbox"| M["maintenance_wait: may_launch(MAINTENANCE, 1 KB)"]
    M -->|no| W3["End.WAIT (maintenance), no list"]
    M -->|yes| RO
    N -->|"only hours for archived cases, no dossier request in inbox"| ML["maintenance_wait: may_launch(LEGACY, 1 KB)"]
    ML -->|yes| RO
    ML -->|no| TLO["task_list.build without archived cases"]
    TLO --> S
    N -->|otherwise| RO{"open refill orders, and maintenance or legacy may start?"}
    RO -->|yes| RW["dossier_refill.work: note the parts, enter the events"]
    RW -->|"location gone"| Q
    RW --> TL
    RO -->|no| TL["task_list.build"]
    TL --> S{"quota calculator brings agents?"}
    S -->|yes| P["_SideBySide.run: groups of items, one thread each"]
    P --> PE["End.FINISHED / WAIT / CIRCUIT_BREAKER / FAILED"]
    S -->|no| L{"next item"}
    L -->|none left| F["End.FINISHED, or End.WAIT (legacy) if archived cases were refused before the list"]
    L -->|"non-request item: list older than 1 h, or a request waits"| F
    L -->|"time of the category is over: skip"| L
    L -->|"category locked"| W4["End.WAIT (category)"]
    L --> I["item(): still_open, execute step (documents, key facts, dossier session, parties or filter)"]
    I -->|"outcome.end"| E["end_to: WAIT (refusal) or CIRCUIT_BREAKER"]
    I --> L
```

Steps (`_Round.expire` → `_Round.work` → `_Agent.item`):

1. **Config.** `settings_read` = `module_directory.read(start, ai_load=load)`; returns settings including the connector's and add-ons' keys plus the connector. Error → `End.QUIET` (log line `[AI] Config: …`).
2. **Start check** `start_check.check(location, volumes=False)`: memory, work folder, ledger only. Findings → `End.QUIET`; the service is the one that enters the fault.
3. **Ledger** `ledger.open_ledger(log_folder, tables=connector.tables)`.
4. **Circuit breakers** `circuit_breakers.situation(round, book, observe)` (see below). DISABLED, LOGOUT/WAIT without hello, or unanswered hello end the round.
5. **Work.** `run = run.run_identifier("ai_round")`; `ai_features.features(round)` builds `Features` (switches and values for all steps, once per round). If `REQUEST` is locked → `End.WAIT`.
6. **Time gate.** `task_list.open_categories(round, now)` says whose time it is: `request` always, `maintenance` in the quiet window, `legacy` in the quiet window or in the hours for archived cases (see "Hours" below). If no `RequestType.HUB` request lies in the inbox, `maintenance_wait` asks before any dossier is read: for `maintenance` in the quiet window, for `legacy` if only the hours for archived cases are open. It first honours a running lock time, then asks `may_launch(round, category, PRELIMINARY_QUESTION_KB=1, None)` through `circuit_breakers.protected`. Without a task type a calculator may answer more strictly than for the real session. A "no" locks the category like any refusal; for `maintenance` it ends the round (`End.WAIT`) before `task_list.build`; a "no" for `legacy` builds the list without archived cases, and the round ends as `End.WAIT` (legacy) after its items. With a pending request nothing is asked, but in the hours for archived cases a known `legacy` lock also leaves these out.
   - **Refill orders** (`_Round.refill_orders`): if the quiet window or the hours for archived cases are open and nothing was refused, the open orders are carried out now, before the list and before any session, see "Refill orders" below. If a request is pending, `maintenance_wait` is asked here after all, but only if there are open orders; after a "no" they stay for a later round. A location that is gone meanwhile → `End.QUIET`.
7. **Task list** `task_list.build(round, book, now=, switch=, run=, legacy=)`, see "Task list" below. Dossiers in `List.errors` get their `errors.md` aligned (see "Given-up documents"), those in `List.not_possible` their line "Nicht möglich: …" (`_Round.line_align`, see "Classification" below).
8. **Per item**, with one agent (with several see "Several agents side by side"):
   - Before a non-request item: if the list is older than `LIST_AGE` = 1 hour, the round ends and the next one builds it anew; if the time of the category is over (`has_time`), the item is skipped, because items behind it may still have time; if a dossier request waits in the inbox, the round ends (`End.FINISHED`, log `A request is waiting`).
   - `locked(item.category)` → `End.WAIT`.
   - `task_list.still_open(...)` re-checks the dossier fresh (state may have changed since the list was built); an initial fill may become an update and vice versa. Level of the re-checked item (`_level_again`): a request stays `request`, the same step keeps its level, a changed step takes the level of the new step; whether the case is running is read from the category of the item. `None` → skip. With `end` set (request without session: `End.PREPARE`/`EMPTY`/`NOT_POSSIBLE`) → `request_finish`, no AI.
   - First item of a request → `requests.dossier_running` ("running").
   - `protected_execute(item, execute)`: dispatch by step (table below). Program error → `Result.ERROR` for this item only; `ledger.NotReadable` propagates and fails the round.
   - If `fresh.last` and the item belongs to a request → `sequence_end`.
   - After `OK` of `initial_fill`/`update`: `parties_afterwards` → `parties_ai.after_dossier_session` (same dossier, same category, own attempt, if parties are due, the category still has time and the round is not closing).
   - `outcome.end` → `end_to`.
9. **End** `_Round.end(kind, …)`: every request touched but not finished is set back to "wartet"; if the end is AI-related (`_ai_wait`), *every* dossier request in the inbox gets the reason. Returns `Round(end, edit, category, until, reason, worked)`.

`run_round` never raises: any exception outside an item → `End.FAILED` (log `[AI] Round failed`), then `end(FAILED)` resets requests.

### Several agents side by side

Used only if the quota calculator brings `agents`; otherwise one agent (`_Agent`) works through the list in the thread of the round, as in step 8. `_SideBySide` (`flows/ai_round.py`) runs in the thread of the round, keeps the list and starts the agents; `ai_agents.Pool` (`flows/ai_agents.py`) runs each `_Agent` in a daemon thread of its own.

- **Number.** `agents(settings)` is asked again whenever an agent could start beside others, and held between 1 and `domain.AGENTS_AT_MOST` = 20. An exception or an unusable value counts as 1, with one warning per round. If the number falls, nobody is stopped; only no further agent starts.
- **Group.** An agent takes all items of one dossier in one category (`_groups`), in the order of the list, and checks each as in step 8. Never two agents on one dossier. Groups start in the order of their first item (`next_group`): one whose time is over is dropped, one whose dossier is busy is passed over; a locked category or a waiting request holds up everything behind it. Nothing of `maintenance` or `legacy` starts while a dossier request lies in the inbox.
- **Closing** (`_Closing`). The thread of the round looks at least every `STEP_S` = 2 s for reasons to close: list older than `LIST_AGE` (stops requests too), a request waiting while other work runs or would be next (stops only `maintenance` and `legacy`), an open circuit breaker, a refusal with nobody else working, an error. Then no further session begins, not even the next one of a running step; running sessions finish and count. What was not begun is no failure and locks nothing.
- **Refusal beside other agents.** Nothing is locked. The refused agent stops, and all of its dossier that is left waits for the next round; a request shows "wartet" again. The next agent begins only when another agent is through with its dossier, or nobody works any more.
- **End.** The round ends when nobody works and nothing may begin: an error (`End.FAILED`) goes before a circuit breaker, that before a refusal, that before `End.FINISHED`.
- **Requests** run side by side too. One that arrives during the round is taken up by the next round: after `LIST_AGE` at the latest, plus the running sessions and the pause.

What the agents share (lock times, requests, results, reasons to close) lies in `_Round` and changes only under `_Round.guard`; `_Round.post` keeps their access to request files apart.

### Task list (`vbkb/tasks/task_list.py`)

| Level | What | Category | Open |
|---|---|---|---|
| 1 | dossier requests; documents of cases that were read for a deep scan request at most `FRESH` = 3 days ago | `request` | always |
| 2 | running: documents, key facts, update, parties, filter; of a resting case only what is raised | `maintenance` | quiet window |
| 3 | running: refill | `maintenance` | quiet window |
| 4 | running: initial fill | `maintenance` | quiet window |
| 5 | resting, already prepared (had its initial fill): all steps | `legacy` | quiet window or hours for archived cases |
| 6 | resting, never prepared: initial fill | `legacy` | same, only with `ai.legacy_prepare` and not from before the cutoff date |
| 7 | resting, never prepared: documents, key facts | `legacy` | as level 6 |

**Cutoff date** (`ai.legacy_prepare_from`, `time_rule.before_cutoff`; empty = none): a case whose newest file is older than this day is left out of levels 6 and 7 and keeps its full text only. The day itself counts as new. Running, prepared and requested cases are not affected, and a note still raises documents and key facts to level 2.

Raised to level 2 are documents and key facts as long as a note is not yet read or not yet incorporated into the key facts, and the update as long as a correction is open. Within a level: documents, key facts, update, initial fill, refill, parties, filter; most recently changed case first. Details of due rules: `tasks/task_list.py` docstring.

**Lines with an id in the notes.** A dated correction that begins with the id of a contradiction settles or reopens it (form: [memory-interface.md](../memory-interface.md#_notesmd)). `rules/findings.py` (`Marks`) decides what else it does; of several lines on one entry only the latest counts:

| Line | Source of facts (documents, key facts) | Correction for the AI parts (update) |
|---|---|---|
| `[id] text` | yes | yes |
| `[id?] text` | no | yes |
| `[id-] text`, an earlier line, or one without text | no | no |

The id is cut off before the text goes into a job. A line that is no source of facts counts as read. If nothing else is due, the key facts step then runs without AI (`only_advance`): it advances the read position and rebuilds the page.

### Refill orders (`vbkb/tasks/dossier_refill.py`)

An entry of `dossier.refill` (`part` = file name of a snippet or `header`, `mark` = free text) orders that this part is written anew in all finished dossiers. The program notes the part once in the state of each dossier (field `rewrite` in `_Parts/state.json`, a list of part names), without AI; the old content stays. A noted part is due like a missing one, as long as the shape has it (`marked`): `refill` for AI parts and header, `key_facts` for parts with source `facts`. The step that delivers the part replaces it and takes it off the note in the same change (`done`). Who enters orders: `vbkb set`, the admin interface ([config-and-addons.md](config-and-addons.md)) or a person in the config file.

- **Open** (`open_orders`) is an order without a system event `dossier_refill` whose text is `[part, mark]`. A done entry may stay; a new `mark` is a new order. Passed over without an event: a part the shape does not have, `header` without `dossier.header_fields`, and every order while the shape is invalid (`vbkb check` reports all three).
- **Noted** (`work`, `_to_mark`) are the parts that are there, in all dossiers with a manifest, through `dossier_publish.change`, then the web page. Before the initial fill only parts with source `facts` are noted; dossiers without documents are not touched.
- **Done.** The events are entered after all dossiers. If the work breaks off or a location is gone, there is none, and the next round repeats it. A dossier that cannot be changed gets a warning in the log and no note, and does not hold up the event.
- **Waiting for manifests.** If no dossier has a manifest (work folder created anew) but the memory holds finished dossiers or others with something to note, the order waits. The waiting ends with the first manifest: dossiers still without one then get no note, until a new `mark` orders it again.
- **New attempts.** The `inputs` of `refill` and `key_facts` contain the marks of the orders for their missing or noted parts (`_Context.parts_inputs`), so a part given up earlier is tried again after a new order. Removing the entry of a part that is still to be written changes the `inputs` too.
- **Until then the old text stays**, also while the AI is off, not reachable or has given up the step. The page shows it without unknown fields; a part whose content is invalid in the shape of today says "not captured yet", as without an order. The steps follow the levels above: a resting case gets its new text only as `legacy` or with a request, a never prepared one only on request while `ai.legacy_prepare` is off or if it is from before the cutoff date.

### Hours

- **Quiet window**: `times.quiet_window_start` to `times.quiet_window_end`, all day on `times.rest_days` and `times.holiday`.
- **Hours for archived cases** (`time_rule.legacy_from`): `times.legacy_window_start` to `times.legacy_window_end`, all day on `times.legacy_rest_days` and `times.holiday`. Start equal to end (default) = no hours of their own, the quiet window applies with its rest days. Running cases always keep to the quiet window; resting ones may start in either. The task list only opens the levels; the calculator also refuses `legacy` outside them.
- The time also counts before every session (`_Agent._may_launch`): if it is over, no further session begins. A running session is finished, what it stored stays, the rest waits for the next window. No failure, no fault, no lock, and the round goes on with the next item.

### Step dispatch (`_Agent.execute`)

| Step | Function | Session shape |
|---|---|---|
| `documents` | `tasks/document_ai.py` `execute`, then `document_errors.align` | several sessions (one per bundle); `halt` ends the round, unless only the time was over, the round is closing or the agent was refused beside others |
| `key_facts` | `tasks/key_facts.py` `execute` | one session, no tools |
| `parties` | `tasks/parties_ai.py` `execute` | one session, no tools |
| `findings` | `tasks/findings_filter.py` `execute` | one session, no tools |
| `initial_fill` / `update` / `refill` | `tasks/dossier_session.py` `execute` | one session; AI only reads, the program builds the parts |

All answers come in lines, see "Answers in lines".

`_from_session` maps `ai_session.Session` to `_Outcome`: `end = session.round_end` (circuit breaker opened, refusal, or no connector), `circuit_breaker = session.circuit_breaker is not None`. `protected_execute` takes `end` back if the step was only stopped (time over, round closing, refused beside other agents).

## Talking to the connector

The core uses exactly five calls on the composed connector (`domain.AiConnector`):

- `may_launch(settings, category, size_kb, task_type) -> AiRelease(allowed, until, reason)`; `task_type` is that of the job, `None` if the question is for no particular session (preliminary question, AI page, waiting line of a request)
- `launch(settings, AiJob(task_type, text, dossier_id, category, size_kb)) -> AiAnswer(text | error_type, reason, limits, …)`; the gate fills in `dossier_id`, `category` and `size_kb`
- `display(settings) -> str` (passed through unread)
- `check(settings) -> Sequence[CheckFinding]` (optional; used by alert / overall check, not by the round)
- `agents(settings) -> int` (optional; how many sessions may run side by side now, see "Several agents side by side")

The connector itself only launches the AI and reports what it learnt: the state of each limit in `AiAnswer.limits` and/or the cost in `AiAnswer.cost`, or in `AiAnswer.calculated_cost` if nobody pays the amount (plus `model`, `sent_kb`); `may_launch`, `display` and `agents` come from the quota calculator chosen by `ai.quota` (default `budget`, see [quota-budget.md](quota-budget.md); `brake` with the Claude connector, see [ai-connector-claude.md](ai-connector-claude.md)), which also keeps the quota state (budget: `quota_budget.json`, brake: `quota_brake.json` in the work folder) and gets `record(settings, job, answer, begin)` after every session. The module directory composes both (`module_directory.compose`); the core keeps no quota state. Without a loadable calculator the AI stays off.

Wrapping layers around `may_launch`, outermost first as seen by a step:

1. `circuit_breakers.protected(book, c)` (applied in `ai_session.execute`, `hello`, `maintenance_wait`): if `may_launch` raises → fault `QUOTA` ("quota calculator faulty") opened; `request` is allowed anyway, `maintenance`/`legacy` get `allowed=False` with reason `ai.quota_faulty`. A successful non-request call closes `QUOTA`.
2. `_Agent.observe` = connector with `may_launch` replaced by `_Agent._may_launch`: if the time of the category is over or the round is closing, it says no without asking and without a lock (`time_over`); every refusal (or exception for non-request) calls `_Round.decline`. If no other agent works, that sets `lock_time[category] = until` or `now + ai.new_check_min` minutes, and the agent keeps the refusal, with which the round ends. Beside other agents nothing is locked and the agent stops (`set_aside`).
3. The real connector.

`locked(category)` returns the max lock of the category and all higher-ranked ones (`_RANK`): a waiting request blocks everything below it. Expired locks are dropped.

```mermaid
sequenceDiagram
    participant S as "Step (e.g. key_facts)"
    participant AS as "ai_session.execute"
    participant G as "ai_call.call"
    participant L as "ai_ledger (running/ai/N.lock)"
    participant C as "Connector"
    S->>AS: job(), evaluate(), inputs, category
    AS->>AS: "attempt.attempt (ledger, type ai)"
    AS->>G: AiJob, category, dossier_id
    G->>G: "fill in dossier_id, category, size_kb"
    G->>C: "may_launch(settings, category, size_kb, task_type)"
    alt refused
        C-->>G: "AiRelease(allowed=False, until, reason)"
        G-->>AS: Outcome.WAIT
        AS-->>S: "Result.ENVIRONMENT, round_end"
    else allowed
        G->>L: login(dossier_id, category, task_type, size_kb)
        G->>C: "launch(settings, job)"
        C-->>G: "AiAnswer(text | error_type)"
        G->>L: logout
        G-->>AS: ANSWER / ERROR(error_type)
        AS->>S: evaluate(answer.text)
        S-->>AS: "value or UnitError"
        AS-->>S: "Session(result, circuit_breaker, ...)"
    end
```

`ai_call.call` details: no connector → `Outcome.DISABLED`; the size is the job's UTF-8 length in KB rounded up, and the gate fills it in as `AiJob.size_kb` for connector and calculator; the question is asked *before* the ledger login so the own session does not count as running; question and login happen under one lock (`_gate`), so the next thread that asks already sees this session as running; an answer with both or neither of `text`/`error_type` → `ValueError` (program error).

### Classification in `ai_session.execute`

| Call result | Attempt result | Side effect |
|---|---|---|
| answer, `evaluate` ok | `ok` | `Session.value` = evaluate's return |
| answer, `evaluate` raises `UnitError` | `error` | circuit breaker 2 check (dossier steps) |
| error type `job` | `error`; `timeout` if elapsed ≥ `ai.deadline_s` | circuit breaker 2 check |
| error type `environment`/`quota` | `environment` (does not count) | circuit breaker 1 `halted` opened with the dossier name |
| error type `environment`/`quota`, same unit already ended at environment, a hello was answered since (`tally_rule.environment_retry`) and no other AI attempt ran beside this one (`_beside`) | `error` | dossier is the cause; no new fault |
| refusal (`wait`) or no connector (`disabled`) | `environment` | no fault; `round_end` |
| other exception | `error` (attempt context) and re-raised | circuit breaker 2 check |

`ai_session.tally` counts a unit's attempts minus those excused by circuit breaker 2. For missing or noted parts the `inputs` of `refill` and `key_facts` include the `mark` of their refill orders. A step given up after two failures at the same `inputs` writes the dossier line "Nicht möglich: …" (`dossier_session._abandon`, `key_facts._abandon`); parties and filter never, documents write `errors.md` instead. If a step (any but documents, parties and filter) is given up and the dossier has no line, because the process ended, or one that fits no given-up step in the ledger, the next round that reads the dossier for its list writes the right one (`dossier_session.line_align` for `List.not_possible`). A successful dossier or key-facts session removes the line; if another step is still given up after the key facts, its line is written at once.

Failures are assessed and reported under one lock (`ai_session._report`), so sessions failing at the same time open a fault only once.

### Given-up documents (`vbkb/tasks/document_errors.py`)

`_Parts\errors.md` holds one line (`side_sheets.errors`: number of documents and notes, day and reason of the last failure) exactly as long as the documents step of the dossier is given up (`task_list.documents_given_up`; the look-up of totals does not count). The program writes it, never the AI. `align` brings it in line after every documents step, and at the start of a round for the dossiers in `List.errors`. `clear` removes it when someone asks anew: a read by hand, a deep-scan request and a dossier request, after their `once_more` line (`flows/run.py` `errors_clear`). Every change rebuilds the case page and web page.

## Circuit breakers (`vbkb/tasks/circuit_breakers.py`)

State lives only in the ledger's system events (`fault_state.open_ones(ledger.fault_event(book))`); writing via `tasks/faults.py` with `Process.AI`.

- **Circuit breaker 1 — `FaultTrigger.HALTED`** ("AI halted"): opened by `halted()` when a session ends at the AI (environment/quota); an open fault keeps its first text. While open, each round sends only `HELLO` = `AiJob(task_type="hello", text="Hallo")`, size `HELLO_KB` = 1, category `request`, no dossier, no attempt (`ai_session.hello`). A non-empty answer → `ai_answer` closes `HELLO_TRIGGERS` (`halted`, `logout`). If `may_launch` refuses, the round ends as `WAIT` (requests show the quota wait) instead of "not reachable".
- **`FaultTrigger.LOGOUT`** ("KI abgemeldet"): separate condition, same hello mechanics; ends as `End.LOGOUT`. Currently nothing opens it: the Claude connector reports a login problem as `environment` (`ResultType.logout` only in its own result type), so it opens `halted`. The branches stay for a connector/interface that can tell them apart.
- **Circuit breaker 2 — `FaultTrigger.AI_FROM`** ("AI switched off"): `sequence_check` after each failed dossier step. `SEQUENCE_LIMIT` = 3 *different* dossiers failing (`error`/`timeout`) in a row in `DOSSIER_STEPS` (`initial_fill`, `update`, `refill`, `key_facts`) since the last `ok` of a dossier step and since the last AI_FROM. "In a row" goes by the end of the attempts, not by their beginning; open ones do not count, and an attempt still running when the AI is switched off belongs to the next sequence. The order comes from the clock (whole seconds): if it is set back, the order can be wrong until the old time is reached again. `documents`, `parties`, `findings`, `calibration` and environment results neither count nor reset. Attempts belonging to a request (last `once_more` line of the dossier names a request and no dossier session succeeded since) do not count. Those three failures are `excused` (do not count against their dossiers). Lifted only by `vbkb ai-run --ai-reenable`.
- **`FaultTrigger.QUOTA`** (quota calculator faulty): see `protected` above.

`situation()` result: `Condition.FREE | NOT_REACHABLE | WAIT | LOGOUT | DISABLED`, plus `hello`, `until`, `reason`.

## Jobs sent to the AI (`vbkb/render/ai_jobs.py`)

Pure renderer: everything passed in, nothing read or written, nothing provider-specific. Jobs are plain text (Markdown-like); answers are lines, read by `rules.answer_lines`, and the program builds the data from them; the AI never writes files. Jobs name a case by number or folder name, never by dossier ID; domain words come only from config (lists, hints, `features.facts.case`, `features.parties.case_genitive`). Every job contains `language_line()` ("Write all text values in <language>.").

| Job function | Used by | Answer shape |
|---|---|---|
| `initial_fill`, `update` | `dossier_session._prepare` | a block `=== <part>` per AI part and `=== header`, if there is something to report `=== findings` as the last block, then `=== end`; the update only the blocks that change |
| `refill` | `dossier_session._prepare` | a block `=== <part>` per missing or noted part (also `=== header`), then `=== end`; no findings |
| `key_facts` | `key_facts.execute` | a block `=== <part>` per part and, if there is something to report, `=== findings`, then `=== end` |
| `document_job` | `document_ai._questions` | a block `=== <entry number>` per document, then `=== end` |
| `parties` | `parties_ai.execute` | a block `=== party` per party and, if there is something to report, `=== findings` (without `resolved` and `touched`), then `=== end` |
| `findings_filter` | `findings_filter.execute` | a block `=== <entry number>` per finding with `show: yes or no \| reason`, then `=== end` |
| `calibration` | `calibration.execute` | a block `=== terms` with `<list>: <term>` per term, then `=== end` |

`ai_jobs.version(FactsValue)` = first 12 hex chars of SHA-256 over the rendered facts part (documents + notes) and a fixed text; the answer shape does not count. Stored facts with another version are re-asked; changing lists, hints, reference or the fixed wording therefore re-reads all documents' facts.

The jobs of the dossier session, the key facts and the parties list their fields one per line (`field_description`): name, type, caption, instruction, allowed terms. The caption (`caption`) is left out if it is empty or only repeats the name; `CAPTION_RULE` tells the AI to answer with the name, never the caption. The document job carries no captions. A changed caption alone makes no AI step due: it is in no `inputs` and not in `version`, and it brings no refill order. In `dossier.page` or `dossier.header_fields` it does change the rating, so ingest reads every case again and rebuilds the page with the new caption, without AI ([ingest.md](ingest.md)).

`ai_jobs.bundle(documents, max_documents, max_char)`: bundles by count and characters, one document per checksum, an oversized document alone.

### Answers in lines (`vbkb/rules/answer_lines.py`)

An answer consists of blocks: a head `=== <entry number>` or `=== <name>`, below it one line `<field>: <part> | <part>` per fact; `=== end` closes the answer. One field table (`Field`, `Head`) yields both the answer section of the job and the reader, so they cannot drift apart: `section` / `read` for numbered entries, `block_section` / `read_blocks` for named blocks (in `vbkb/rules/page_lines.py`, `page_head` makes a head from page-shape fields and `page_lines` shows today's content in the same form). The module knows no field by name.

- An unreadable line, or a term not in its value list, drops out alone. The log names only the number, because the lines hold document content.
- Neither a known head nor `=== end` → `UnitError`. Only `=== end` is a valid answer without content.
- `=== end` missing means the answer broke off (`end` false, `cut_off` = last block); the very last line then counts as unreadable. `Blocks` also reports `missing`, `lost` (nothing readable in it), `mixed` (several entries in one block) and `misplaced` lines.
- `read_beside` reads one block, asked for as the last one, apart from the others: whatever is wrong in it shows only in its own result. The dossier session reads `=== findings` this way. If the answer broke off there, the blocks before it are whole.
- What an incomplete answer means is decided by each step, below.

### Documents (`vbkb/tasks/document_ai.py`)

Per case (`execute`): reads manifest, dossier state, notes, AI cache. What is open is decided by `task_list.open_questions`, for documents with text only: a document is open for **keywords** if its checksum has no keyword line; open for **facts** if facts are on and there is no line, or the version in the line's `job` differs, or, for a core document (`document_rule.core_documents`), the keyword list or one of the values that chose the excerpt of a long text differs, or only the first and the last date counted (below). `job` = `ai_jobs.version`, for a long text followed by `:` and `word_places.edition` of the list and the values of its `word_places.Room` (order, case and repeated words do not count). If only the earliest and the latest date counted, the fixed mark `dates` (`document_ai.ONLY_FIRST_AND_LAST`) stands behind the `:` instead, also for a short text; so the content is read again once it is that of a core document, here or in another dossier. Core documents have the room `task_list.core_room` (`features.facts.core_passages_char`, `core_passage_before_char`, `core_passage_after_char`), all others and the notes `features.facts.passages_char` with 200 characters on both sides; a change of the latter applies to what is read after it. A long document that becomes a core document later is read again, because its edition is that of the other room. Notes are open for facts only. Text = the whole text from the text cache; the job carries an excerpt of it (`document_ai.extract`). No cut goes through a number, amount or date written in digits, with a minus before or after it (`word_places.number_at`, which looks for its ends 40 characters to each side of the cut); a date with the name of its month is not protected. The same holds for the text of the look-up below and for the beginning of a core document in the dossier job. Groups `both`, `keywords`, `facts`, `notes` are bundled (`Values.bundle_max_documents` = 30, `bundle_max_char` = 80 000); one `ai_session` per bundle (step `documents`, task type `documents`). Missing entries, and the one in which the answer broke off, are asked once more, then saved as "without"; if there are facts of an earlier reading, these are saved again with the new `job` instead (`total_look_up` and `model` stay, one log line), whatever made the document open; if the second answer breaks off before the last document too, what is readable is stored, but the attempt failed and the rest stays open. A failed bundle stays open; a halt ends the run. The dates that count are calculated inside the attempt, before the AI is called: a program error there is a failed attempt that costs nothing. Like any program error it ends the documents step for this round; the other open bundles wait for the next one. After two such failures the step is given up; correcting `features.facts.date_patterns` or `features.facts.months` does not reopen it, only a new request or a change in the open documents does. After a failed attempt at the same `inputs` the bundles run in reverse order, so that a bad first bundle does not hold up the others.

Afterwards the quote-total look-up (`_look_up`): documents of a type from `features.facts.total_from` without an amount are asked once about amounts with more of their text (up to `look_up_max_char`), by the same rules for missing entries. `task_list.look_up_due` decides which ones, for the step and for the task list: a look-up left open makes the documents step due again on its own (item without `documents`), also if the open documents are given up. Then document index and dossier web page are rewritten. Date and term validation: `facts_check` (dates must appear in the document text; template date fields near the read day are marked `[K<n>: not a real date]` and discarded; for net and for a postponement `yes`, `ja`, `true`, `1` and `j` count as yes, everything else as no: `facts_list.yes`). From 15 different dates (`timeline_starting_at`) only the earliest and the latest count, except in a core document, where all do (`date_rule.marks`). The start of a period that names its year only at the end (`15.03.-17.03.2026`, `15 to 17 March 2026`) counts too (`date_rule.range_starts`): between both stands a dash or one of `features.facts.range_words`, the year is that of the end, or the one before if the month of the start is later in the year. Such starts do not count towards the 15 dates and are left out in a timeline.

### Dossier session (`vbkb/tasks/dossier_session.py`)

The core documents stand in the job itself, in the section "Core documents" between "Files" and "Parts" (`ai_jobs.core_extract`): each with its number (rank among all core documents of the dossier), date, path, its beginning (`document_rule.BEGINNING_CHAR`) and, from the rest, the places of the company's keywords (`word_places.find`, same room as for the facts of core documents: `task_list.core_room`). Whole blocks count towards `ai.core_document_max_kb`; the first new document always goes in, one that no longer fits is skipped. Skipped ones and, for the update, those already in the base are only named under "Further core documents". The AI only reads: the working copy holds nothing but `core_texts/<number>.txt` (`working_copy.texts_write`), the whole text of each core document that is not complete in the job. For the update the job shows today's content of the parts it may change, in answer lines. The refill job shows the content so far of its parts only if the AI does not see everything they were written from: not all core documents fit into the extract, or the state `base` names one that is gone. What no longer fits the fields of today stands below it under its old name. If the AI wrote into the real dossier, the snapshot restores it and the session is an error (`findings.json` is not part of the snapshot, others may add to it at any time). Otherwise `_check` builds the parts from the answer:

- **Initial fill, refill** (`_delivered`): every part that came completely is adopted; what is missing, or where the answer broke off, is left to the refill. A part whose content so far was shown is adopted only if its block is undamaged and not empty; otherwise old content and note stay, with a warning in the log. No part at all → `UnitError`. Adopted parts go off the note of the [refill orders](#refill-orders-vbkbtasksdossier_refillpy) in the same change.
- **Update** (`_changed`, `_supplement`): all or nothing. No closing line (unless the answer broke off in the findings and a part or the header came before them), misplaced lines or a block without anything readable → `UnitError`. A block not named stays; in a named block a field not named keeps its content, one named without a value is emptied, a list is replaced (removed entries go to the log). In a block with unreadable lines nothing is emptied, lists only grow, and a changed text is a `UnitError`. A part never becomes empty. Fields the config no longer knows drop out of a changed part (names in the log), except in a part noted for the refill, which may still need them; the note stays.
- **Findings** (`_found`, initial fill and update): what is unreadable or without evidence in this block is only counted in the log and never costs the parts.
- **Incorporated is only what stood in the job.** Initial fill and update set `base` to all core documents without the new ones that did not fit; the refill leaves `base` alone except that what did not fit leaves it. The rest is thereby due as an `update` by itself, and `still_not_incorporated` shows it. It comes to an end: as long as there are new documents, every initial fill and update takes at least one (an update only because of a correction has none), and every successful refill delivers at least one part. An update without a part it may write starts no AI and sets `base` to all core documents (`_without_ai`). A failed session changes nothing in the state.

Adoption via `dossier_publish` under the dossier lock, then the web page.

### Key facts (`vbkb/tasks/key_facts.py`)

Builds the facts list from all documents' and notes' cached facts (`task_list.facts_list_of`), asks one session, reads the answer with `answer_check` (a part missing or without anything readable, a findings block without anything readable, or no closing line → `UnitError`, nothing adopted; a head without lines is an empty part), adopts via `dossier_publish.change` under the dossier lock (state keys incl. fingerprint, `facts_missing`, `facts_from_notes`, `facts_not_adopt`, correction read position; the written parts go off the note `rewrite`; the [findings](#findings-in-the-answers-vbkbrulesfindingspy)), then web page. `only_advance` items advance the correction read position without AI.

The facts list (`rules/facts_list.py`, `compose`):

- **Numbered documents.** Every document a fact names has a number (`FactsList.documents`); the job lists them with date, type and path, and the findings of the answer refer to these numbers. The numbers do not count for the fingerprint.
- **Notes go before documents**, the newest note before older ones. A deviating value of a document stays in the list beside the note, with the remark `NOTE_DIFFERS`, because it may be about something else: the AI enters it only then, otherwise it only compares it for the findings. A deviating value of an older note drops out; a value of a document is removed only by a revocation in a newer note.

### Parties (`vbkb/tasks/parties_ai.py`)

Requires `features.parties.enabled` and an occurrence search in the manifest. Occurrences (postal codes with place, mail addresses, mail headers) are found at ingest time by `tasks/parties_occurrences.py` `find` (called from `tasks/case_read.py`; see [ingest.md](ingest.md)). Without occurrences: empty list created, no AI. Otherwise one session with template (`features.parties.template`), fields (`features.parties.fields`), known parties, known findings. An unreadable line or unknown role drops out alone; no closing line, nothing readable of the parties although something was there, several parties in one block, or unreadable findings → `UnitError`, nothing written, base stays. Only `=== end` = nothing new. New entries appended, the findings (their document numbers are those of the occurrences in the job, `occurrence_sort`) inserted into `_Parts/findings.json` in the same change, `_Parties.md` generated if there are parties, base `parties_base` set, web page. A broken list is never overwritten. Parties never trigger circuit breaker 2 and never write "Nicht möglich".

### Findings in the answers (`vbkb/rules/findings.py`)

Initial fill, update, key facts and parties also report contradictions between documents and unclear places. Their jobs carry the definition (`ai_jobs.FINDING_DEFINITION`) and the entries already known (`findings_section`, open ones first, at most `KNOWN_MAX_KB` = 20). The program checks the block (`findings.accept`) and writes the result into `_Parts/findings.json` in the same change as the parts, into the list read under the lock (`dossier_publish.findings_part`). Format of the file and the states of an entry: [memory-interface.md](../memory-interface.md#_parts). Workstations hand in findings of their own; `tasks/findings_intake.py` enters them in the service, without AI.

- **New** (`contradiction`, `unclear`): a line without a document number of the job or without a value, or with the same value of the same document twice, drops out alone and is only counted. An entry is recognized by the same kind, subject and values and a shared document (`insert`); reported again it is not doubled, and a resolved one is open again.
- **`resolved`** (not for parties) resolves a known entry only if its document is newer than every place and all dates are known. Otherwise, and for a line **`touched`**, the entry stays open and names the document (on the page "see also"). A document that is itself a place of the entry drops out.
- **An unreadable or broken-off block** costs nothing else in the dossier session. For key facts and parties the attempt fails and nothing is adopted; the parties are that strict even with a single unreadable line of the findings.

### Filter of the contradictions (`vbkb/tasks/findings_filter.py`)

Due in a filled dossier as long as an open finding of `_Parts/findings.json` has no judgement by the filter text of today (`findings.to_judge`, `dossier.findings_filter`; empty = never); settled, reopened and resolved ones are not judged. A judgement by another text hides nothing (`findings.judged_by`); after a change of the text the next run rebuilds the pages ([rendering.md](rendering.md)), so everything open is shown until it is judged again, also if the step is given up. The state (`inputs`) is the filter text and the ids. The job holds only the filter text and the numbered findings. A finding without a readable line gets the judgement "show" with an empty reason, otherwise the step would come again in every round; no closing line or nothing readable → `UnitError`, nothing written. A request does not wait for it; it never triggers circuit breaker 2 and never writes "Nicht möglich".

### Calibration (`vbkb/tasks/calibration.py`)

Manual, via CLI. Job carries series, rejected series, folder terms, thresholds (`read.threshold_series`, `read.threshold_series_folder`, `read.series_similar`), term lists with examples (`ai.calibration.example.<list>`, empty = first three). Proposals are checked (`proposal_check`): only `LISTS`, one term per line (a comma or semicolon in it → rejected), length ≥ `MINIMUM` = 3, no placeholder for "nothing" (`PLACEHOLDERS`), case-insensitive duplicates; quotation marks and the like around a whole term are taken off first. Rejected terms and unreadable lines are shown to the operator with the reason. No closing line or no `terms` block → `UnitError`. The CLI writes valid terms to `supplement.read.<list>` via `config.write.term_add` unless `--dry`. Category `maintenance`; uses the connector without the round's observer.

### Quote search (not AI)

`vbkb/tasks/quote_search.py` matches a new case to its predecessor by identical file checksums. It uses no AI and compares all cases at the end of a sweep (`flows/run.py` `link`), not after an interruption or if a volume was gone after listing or a case could not be read; see [ingest.md](ingest.md).

## Cache (`vbkb/storage/ai_cache.py`)

Ledger tables `keyword` and `fact`, keyed by 64-hex content checksum; append-only, last line per checksum wins. `keywords_load` / `facts_load` take `checksums`: the documents step and the key facts load only the lines of their own dossier. Without it they load everything on each call, as the task list does, also in `still_open` (before every item), `given_up`, `documents_given_up` and `not_possible_lines`. `Keywords(checksum, keywords, without, model, date)`; `Facts(checksum, facts, job, total_look_up, model, date)`. `model` = connector name. Unparsable JSON in a line → `ValueError`, never skipped. Because the key is the content checksum, identical files across cases share keywords/facts. Schema: [data-and-storage.md](data-and-storage.md).

## Locks, files and ledger tables touched

| Item | Path / table | Writer |
|---|---|---|
| process lock | `<work_dir>/running/ai.lock` | `ai_round.launch` |
| running sessions | `<work_dir>/running/ai/<n>.lock` (n = 1..999, smallest free; text: pid, time, JSON `{"dossier_id", "category", "task_type", "size_kb"}`) | `ai_ledger.login` / `logout`; only held locks count, stale files are ignored |
| log | `<log_folder>/_ai.log` | |
| attempts | ledger attempts, type `ai`, unit `AttemptAi(step, inputs)` | `ai_session` via `tasks/attempt.py` |
| faults | system events `halted`, `logout`, `ai_from`, `quota` | `circuit_breakers` |
| refill orders done | system events `dossier_refill` (process `ai`) | `dossier_refill` |
| parts still to be written anew | field `rewrite` in `_Parts/state.json` of the dossier | `dossier_refill` enters, `dossier_session` and `key_facts` take off |
| cache | ledger tables `keyword`, `fact` | `document_ai` |
| connector tables | `connector.tables` | connector |
| working copy | `<work_dir>/running/session/<dossier ID>/`: only `core_texts/` for the AI to read, always discarded | `dossier_session` |
| given-up documents | `_Parts\errors.md` in the dossier | `document_errors` |
| contradictions | `_Parts/findings.json` in the dossier | `dossier_session`, `key_facts`, `parties_ai`; judgements: `findings_filter` |
| dossier, web page, `_Parties.md` | dossier folder | via `dossier_publish` (see [rendering.md](rendering.md)) |
| request feedback | inbox request files | `flows/requests.py` (see [requests.md](requests.md)) |

## Dossier requests during a round

States written via `flows/requests.py`: first item → "running" (`dossier_running`); last item (`last=True`): `OK` → "ist aufbereitet" (`State.FINISHED`), or "nicht möglich" (`State.ERROR`) if a step other than documents, parties and filter is given up (`task_list.given_up`); last step itself given up now → "nicht möglich"; item with `End.EMPTY` → "ist noch leer". A step given up before is skipped and does not hold up the rest; if nothing is left to do, the same rule decides between the two ends. Given-up documents alone therefore end as "ist aufbereitet"; `errors.md` names them. The reason of "nicht möglich" is the dossier line "Nicht möglich: …", or rebuilt from the failure via `side_sheets.edit`. Otherwise the request stays and is set back to "wartet" at round end. AI-related round ends (`_ai_wait`): `WAIT` on category `request` → `State.QUOTA` ("wartet auf KI-Kontingent [bis …]"), `NOT_REACHABLE` → "KI gerade nicht erreichbar", `LOGOUT` → "KI abgemeldet", `DISABLED` → "KI abgeschaltet".

## Settings that steer it

| Key | Effect |
|---|---|
| `ai.connector` | connector name (default `opencode`; `claude` for a Claude subscription); empty/unloadable = AI off |
| `ai.quota` | quota calculator name (default `budget`; `brake` with `claude`); empty/unloadable/not fitting = AI off with a check message |
| `ai.new_check_min` | lock duration after a refusal without time (default 30) |
| `ai.deadline_s` | `job` error after this many seconds counts as `timeout` (default 7200) |
| `ai.legacy_prepare` | enables levels 6 and 7 (resting cases never prepared) and the forecast (default on); prepared resting cases (level 5) run without it |
| `ai.legacy_prepare_from` | cutoff date for levels 6 and 7 (default empty = none), see "Task list" |
| `read.core_documents` | which documents are core documents, and their order (`document_rule.core_documents`) |
| `ai.core_document_max_kb` | at most this much text from the core documents in the job of a dossier session (default 150); 100 at most for models with a small context window (about 128,000 tokens) |
| `ai.skill_initial_fill`, `ai.skill_refresh` | method skill named in dossier jobs |
| `ai.calibration.example.<list>` | calibration examples |
| `times.tick_s` | pause between rounds (default 300) |
| `times.daemon_s` | step width of the pause (default 60) |
| `times.quiet_window_start`, `times.quiet_window_end`, `times.rest_days`, `times.holiday` | quiet window (`time_rule.quiet_rest`); all seven rest days = energy saving mode |
| `times.legacy_window_start`, `times.legacy_window_end`, `times.legacy_rest_days` | hours for archived cases (defaults 0, 0, Saturday and Sunday: no hours of their own) |
| `times.active_days` | running vs. resting case (levels 2–4 vs. 5–7, default 7) |
| page shape section with source `facts` | facts / key facts switch |
| `dossier.refill` | refill orders (`part`, `mark`; default none) |
| `features.parties.*` | parties switch, template, fields, case word |
| `dossier.findings_filter` | filter text for the contradictions (default empty = no filter step, all are shown) |
| `features.facts.*` | term lists, rules, hints, months, date patterns, `total_from`; `keywords` and the room for their places in long texts (`core_passages_char`, `core_passage_before_char`, `core_passage_after_char`, `passages_char`) |
| `company.name`, `company.tag` | own company line in jobs |
| `machine.log_max_mb`, `machine.log_archive` | `_ai.log` rotation |

## Quota report (`quota_report`)

Reads config, ledger, inbox and all dossiers; prints: connector name, open AI faults (`HELLO_TRIGGERS` + `ai_from`), running sessions with dossier, category and task by name (`ai.category.*`, `ai.step.*`) and start (`ai_ledger.run_end`), pending dossier requests, running cases not prepared yet with the text size of their core documents (of each only the beginning, `web_output.core_document_kb`), dossiers to be refilled (an AI part or the header missing, or any part noted by a refill order; both without cases that have no documents), archived cases filled/open with forecast (successful `initial_fill` attempts of the last `REPORT_DAYS` = 7 days; "paused" if `ai.legacy_prepare` is off; with a cutoff date the cases before it are counted apart as "full text only", not as open), given-up dossiers; then `connector.display(round)` verbatim.

## Failure behavior

- Config/locations missing at round start → `End.QUIET`; start check findings → `End.QUIET`.
- Memory, work folder or log folder gone while refill orders are carried out → `End.QUIET`, no event; the next round repeats them.
- Program error in an item → that item `Result.ERROR` (logged with traceback); the round continues.
- `ledger.NotReadable` or any error outside an item → `End.FAILED`, with several agents only once nobody works any more; requests reset to "wartet". The process continues with the next tick.
- Refusal, unless other agents work (then see "Several agents side by side") → round ends cleanly (`End.WAIT`), nothing counted, no fault; category and all lower ones locked until `until` or `ai.new_check_min`. A refusal of `legacy` before the list only leaves archived cases out.
- Time of the category over → no refusal: nothing locked or counted, remaining work waits for the next window.
- `errors.md` or a missing line "Nicht möglich: …" cannot be written → warning; the next list names the dossier again.
- Keeping the machine awake fails → a warning (`processes.awake_held`), the work goes on.
- Circuit breaker opened in a session → `End.CIRCUIT_BREAKER`.
- Process killed mid-session: the `<n>.lock` of every running session is released by the OS, their attempts stay open in the ledger; the working copy is discarded on the next session of that dossier.

## Where to change what

| File | Responsibility |
|---|---|
| `vbkb/flows/ai_round.py` | process loop, round control (`_Round`), work on the items (`_Agent`), several agents (`_SideBySide`), category locks, request feedback, re-enable |
| `vbkb/flows/awake.py` | awake hold and pause of the AI process and the service (`Awake`) |
| `vbkb/flows/quota_report.py` | quota report |
| `vbkb/flows/ai_agents.py` | threads side by side, one per dossier (`Pool`); knows neither AI nor round |
| `vbkb/tasks/ai_features.py` | switches and values of the AI steps from the config (`Features`, `features`) |
| `vbkb/tasks/task_list.py` | what is due, levels, ordering, `open_categories`, `still_open`, `given_up`, `documents_given_up`, `not_possible_lines`, `look_up_due`, `initial_fill_waits` (yes/no for the AI page) |
| `vbkb/tasks/dossier_refill.py` | refill orders: which are open, noting the parts (`marked`, `done`), event |
| `vbkb/rules/time_rule.py` | quiet window, hours for archived cases, cutoff date, energy saving mode, `stay_awake` |
| `vbkb/rules/answer_lines.py` | form of the answers: section of the job and reader |
| `vbkb/rules/page_lines.py` | fields of the page shape in the answer lines: head of a block, today's content as lines |
| `vbkb/rules/date_rule.py` | days and months named in a text, which of them count (`marks`) |
| `vbkb/rules/facts_list.py` | facts list: precedence, remarks, document numbers, fingerprint; what counts as yes (`yes`) |
| `vbkb/base/text_form.py` | forms of a text and an amount for comparing; the fingerprints depend on them |
| `vbkb/rules/findings.py` | contradictions: recognizing, accepting, resolving, lines with an id in the notes, what is to be judged |
| `vbkb/rules/word_places.py`, `vbkb/rules/document_rule.py` | places of the company's keywords in a long text; which documents are core documents |
| `vbkb/tasks/document_errors.py` | `errors.md` for given-up documents |
| `vbkb/config/module_directory.py` | loads connector (`ai_<name>`) and calculator (`quota_<name>`), `compose` |
| `vbkb/tasks/ai_session.py` | attempt wrapper, result classification, hello, tally |
| `vbkb/tasks/ai_call.py` | the only gate to the connector |
| `vbkb/tasks/circuit_breakers.py` | breakers 1/2, guard around the quota calculator |
| `vbkb/tasks/document_ai.py` | keywords + facts per document, bundles, date validation, total look-up |
| `vbkb/tasks/key_facts.py` | key-facts session and adoption |
| `vbkb/tasks/parties_ai.py`, `vbkb/tasks/parties_occurrences.py` | parties session; occurrence search at ingest |
| `vbkb/tasks/findings_filter.py` | filter of the contradictions by the text of the company |
| `vbkb/tasks/dossier_session.py` | initial fill / update / refill with working copy |
| `vbkb/tasks/calibration.py` | calibration job and proposal check |
| `vbkb/render/ai_jobs.py` | all job texts, facts version, bundling |
| `vbkb/storage/ai_cache.py` | `keyword` / `fact` tables |
| `vbkb/storage/ai_ledger.py` | running-session locks |
| `vbkb/domain` | `AiConnector`, `QuotaCalculator`, `AiRelease`, `AiJob`, `AiAnswer`, `AiStep`, `AiCategory`, `AiErrorType`, `AGENTS_AT_MOST` |

Adding a new AI step: add to `domain.AiStep`, due rule + rank in `task_list`, a task module calling `ai_session.execute`, a job in `ai_jobs` with its heads or fields for `answer_lines`, dispatch in `_Agent.execute`; decide whether it joins `circuit_breakers.DOSSIER_STEPS`.

## Related docs

[overview.md](overview.md) · [service.md](service.md) · [ingest.md](ingest.md) · [requests.md](requests.md) · [reconcile.md](reconcile.md) · [config-and-addons.md](config-and-addons.md) · [rendering.md](rendering.md) · [faults-and-alerts.md](faults-and-alerts.md) · [data-and-storage.md](data-and-storage.md) · [ai-connector-opencode.md](ai-connector-opencode.md) · [ai-connector-claude.md](ai-connector-claude.md) · [quota-budget.md](quota-budget.md)
