# AI round (the AI process)

## Purpose

The AI process is a long-running process of its own that does all pending AI work on dossiers, round after round. There is no queue: every round recomputes the task list from inbox, manifests, dossiers, notes, AI cache and ledger (`vbkb/tasks/task_list.py`). Each piece of AI work is one **session** = one ledger attempt of type `ai`. The core never talks to an AI directly; it only calls the connector object (`domain.AiConnector`) through the single gate `vbkb/tasks/ai_call.py`. The Claude connector itself is described in [ai-connector-claude.md](ai-connector-claude.md).

AI work types (`domain.AiStep`): `initial_fill`, `update`, `refill` (dossier session), `key_facts`, `documents` (keywords + facts per document), `parties`, `calibration` (manual only). Categories (`domain.AiCategory`, precedence order): `request` > `maintenance` > `legacy`.

> **New data costs quota.** Every `initial_fill` runs in category `legacy`, so the quota calculator holds it back like the old stock (time window plus its legacy limits: with the brake all three limits, with the budget the legacy shares of day and month), but it comes first (level 4 before level 5). Staff questions (`request`) and updates (`maintenance`) run unless a limit or budget is used up. The numbers can be adjusted any day: `vbkb ai-quota` or `vbkb set quota_<name>.<key> <value> --reason "…"` (see [quota-budget.md](quota-budget.md) and [ai-connector-claude.md](ai-connector-claude.md), "Quota brake").

## Entry points

| Entry | Code | Notes |
|---|---|---|
| `vbkb ai-run` | `cli/__init__.py` `ai_run` → `flows/ai_round.py` `launch(config, load=ai_connector)` | endless loop, one round per tick; started from outside (setup / OS scheduler), never by the service |
| `vbkb ai-run --once` | `launch(..., once=True)` | exactly one round |
| `vbkb ai-run --quota-report` | `ai_round.quota_report` | report only, no round, writes nothing |
| `vbkb ai-run --ai-reenable` | `ai_round.ai_reenable` → `circuit_breakers.again_enabled` | lifts circuit breaker 2 by hand |
| `vbkb calibration --case <no> [--dry]` | `cli/__init__.py` `_calibration` → `tasks/calibration.py` `execute` | one manual session, category `maintenance`, outside the AI process |
| tests / trials | `launch(..., rounds=N)`, `run_round(start, load, lock_time)` | |

`--once`, `--quota-report` and `--ai-reenable` exclude each other. Exit codes of `ai-run`: 0 = ran / already running / output; 1 = config missing (`Outcome.IMPOSSIBLE`, or no output possible for the two report switches); 2 = argument error.

`load` (type `ai_round.Load = Callable[[str], AiConnector | None]`) is `cli.ai_connector` → `module_directory.connector(name)` for the name in `ai.connector`. `None` = AI switched off. See [config-and-addons.md](config-and-addons.md).

Other processes that touch this flow only read: the service tick reads `running/ai.lock` and builds the AI quota page (`flows/tick.py` `_ai_part`, `_ai_page_write`; `tasks/heartbeat.py` `ai_decline` asks `may_launch` for each category with `QUERY_KB`, always including `legacy`; `tasks/web_output.py` asks `request` per pending dossier request with its core-document size and uses `task_list.initial_fills` to decide whether to show the initial-fill wait line), and the alert round calls `connector.check` / `connector.display` (`tasks/alert.py` `connector_check`, `_display`). See [service.md](service.md), [faults-and-alerts.md](faults-and-alerts.md).

## Process start (`launch`)

1. `settings.start(config)` + `module_directory.for_round(start, ai_load=load)`; `domain.RunImpossible` → `Outcome.IMPOSSIBLE`.
2. `_log_setup`: log file `_ai.log` in the log folder, rotation `machine.log_max_mb`, archive `machine.log_archive` (empty = log folder).
3. Lock `<work_dir>/running/ai.lock` (`lock_file`, `locks.take`, non-blocking). Held by another → `Outcome.OCCUPIED`, notice from `ai_process.occupied` (holder text). `OSError` → `IMPOSSIBLE`.
4. Inside `processes.awake_held()` (keeps the machine awake): `_Loop.running` calls `run_round` repeatedly; between rounds `clock.sleep(times.tick_s)` (config re-read each tick; on failure the last value counts). Without a round limit, finished rounds are not kept in memory.
5. `_Loop.lock_time` (`LockTime = dict[AiCategory, datetime]`) lives only in the process: refusal lock times survive across rounds, not across restarts.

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
    WK --> N{"quiet window and no dossier request in inbox?"}
    N -->|yes| M["maintenance_wait: may_launch(MAINTENANCE, 1 KB)"]
    M -->|no| W3["End.WAIT (maintenance), no night list"]
    M -->|yes| TL
    N -->|no| TL["task_list.build"]
    TL --> L{"next item"}
    L -->|none left| F["End.FINISHED"]
    L -->|"non-request item while a request waits"| F
    L -->|"category locked"| W4["End.WAIT (category)"]
    L --> I["item(): still_open, execute step"]
    I -->|"outcome.end"| E["end_to: WAIT (refusal) or CIRCUIT_BREAKER"]
    I --> L
```

Steps (`_Round.expire` → `_Round.work` → `_Round.item`):

1. **Config.** `settings_read` = `module_directory.read(start, ai_load=load)`; returns settings including the connector's and add-ons' keys plus the connector. Error → `End.QUIET` (log line `[AI] Config: …`).
2. **Start check** `start_check.check(location, volumes=False)`: memory, work folder, ledger only. Findings → `End.QUIET`; the service is the one that enters the fault.
3. **Ledger** `ledger.open_ledger(log_folder, tables=connector.tables)`.
4. **Circuit breakers** `circuit_breakers.situation(round, book, observe)` (see below). DISABLED, LOGOUT/WAIT without hello, or unanswered hello end the round.
5. **Work.** `run = run.run_identifier("ai_round")`; `features(round)` builds `Features` (switches and values for all steps, once per round). If `REQUEST` is locked → `End.WAIT`.
6. **Night gate.** If `time_rule.in_quiet_window(now, deep_scan_trace.rest(round))` and no `RequestType.HUB` request lies in the inbox: `maintenance_wait` first honours a running `maintenance` lock time (`End.WAIT`), then asks `may_launch(round, MAINTENANCE, PRELIMINARY_QUESTION_KB=1)` through `circuit_breakers.protected`. A "no" ends the round before `task_list.build` (which would read all dossiers).
7. **Task list** `task_list.build(round, book, now=, switch=, run=)`; levels: 1 requests + fresh requested deep scans (`FRESH` = 3 days) → `request`; at night 2 maintenance (documents/key facts of active or raised cases, update, parties), 3 refill → `maintenance`; 4 every initial fill (`Level.INITIAL_FILL`, also of active or raised cases) and 5 documents/key facts of resting cases → `legacy`. Level 5, and the initial fill of a resting, not raised case, only if `ai.legacy_prepare`. Within a level: documents, key facts, update, initial fill, refill, parties; most recently changed case first. Details of due rules: `tasks/task_list.py` docstring.
8. **Per item:**
   - Before a non-request item, the inbox is checked again: a waiting dossier request stops maintenance/legacy (`End.FINISHED`, log `A request is waiting`).
   - `locked(item.category)` → `End.WAIT`.
   - `task_list.still_open(...)` re-checks the dossier fresh (state may have changed since the list was built); an initial fill may become an update and vice versa. Level of the re-checked item (`_level_again`): a request stays `request`, the same step keeps its level, a changed step takes the level of the new step (initial fill → `legacy` through the brake, update → `maintenance`). `None` → skip. With `end` set (request without session: `End.PREPARE`/`EMPTY`/`NOT_POSSIBLE`) → `request_finish`, no AI.
   - First item of a request → `requests.dossier_running` ("running").
   - `protected_execute(item, execute)`: dispatch by step (table below). Program error → `Result.ERROR` for this item only; `ledger.NotReadable` propagates and fails the round.
   - If `fresh.last` and the item belongs to a request → `sequence_end`.
   - After `OK` of `initial_fill`/`update`: `parties_afterwards` → `parties_ai.after_dossier_session` (same dossier, same category, own attempt, if parties are due).
   - `outcome.end` → `end_to`.
9. **End** `_Round.end(kind, …)`: every request touched but not finished is set back to "wartet"; if the end is AI-related (`_ai_wait`), *every* dossier request in the inbox gets the reason. Returns `Round(end, edit, category, until, reason)`.

`run_round` never raises: any exception outside an item → `End.FAILED` (log `[AI] Round failed`), then `end(FAILED)` resets requests.

### Step dispatch (`_Round.execute`)

| Step | Function | Session shape |
|---|---|---|
| `documents` | `tasks/document_ai.py` `execute` → `edit` | several sessions (one per bundle); `halt` ends the round |
| `key_facts` | `tasks/key_facts.py` `execute` | one session, JSON answer, no tools |
| `parties` | `tasks/parties_ai.py` `execute` | one session, JSON answer, no tools |
| `initial_fill` / `update` / `refill` | `tasks/dossier_session.py` `execute` | one session; AI writes parts into a working copy |

`_from_session` maps `ai_session.Session` to `_Outcome`: `end = session.round_end` (circuit breaker opened, refusal, or no connector), `circuit_breaker = session.circuit_breaker is not None`.

## Talking to the connector

The core uses exactly four calls on the composed connector (`domain.AiConnector`): `may_launch(settings, category, size_kb) -> AiRelease(allowed, until, reason)`, `launch(settings, AiJob(task_type, text)) -> AiAnswer(text | error_type, reason, limits)`, `display(settings) -> str` (passed through unread), `check(settings) -> Sequence[CheckFinding]` (optional; used by alert / overall check, not by the round). The connector itself only launches the AI and reports what it learnt: the state of each limit in `AiAnswer.limits` and/or the cost in `AiAnswer.cost` (plus `model`, `sent_kb`); `may_launch` and `display` come from the quota calculator chosen by `ai.quota` (default `budget`, see [quota-budget.md](quota-budget.md); `brake` with the Claude connector, see [ai-connector-claude.md](ai-connector-claude.md)), which also keeps the quota state (budget: `quota_budget.json`, brake: `quota_brake.json` in the work folder) and gets `record(settings, job, answer, begin)` after every session. The module directory composes both (`module_directory.compose`); the core keeps no quota state. Without a loadable calculator the AI stays off.

Wrapping layers around `may_launch`, outermost first as seen by a step:

1. `circuit_breakers.protected(book, c)` (applied in `ai_session.execute`, `hello`, `maintenance_wait`): if `may_launch` raises → fault `QUOTA` ("quota calculator faulty") opened; `request` is allowed anyway, `maintenance`/`legacy` get `allowed=False` with reason `ai.quota_faulty`. A successful non-request call closes `QUOTA`.
2. `_Round.observe` = connector with `may_launch` replaced by `_Round._may_launch`: every refusal (or exception for non-request) calls `decline` → `lock_time[category] = until` or `now + ai.new_check_min` minutes, and records `self.refusal`.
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
    AS->>G: AiJob, category, size_kb
    G->>C: "may_launch(settings, category, size)"
    alt refused
        C-->>G: "AiRelease(allowed=False, until, reason)"
        G-->>AS: Outcome.WAIT
        AS-->>S: "Result.ENVIRONMENT, round_end"
    else allowed
        G->>L: login(dossier_id, category)
        G->>C: "launch(settings, job)"
        C-->>G: "AiAnswer(text | error_type)"
        G->>L: logout
        G-->>AS: ANSWER / ERROR(error_type)
        AS->>S: evaluate(answer.text)
        S-->>AS: "value or UnitError"
        AS-->>S: "Session(result, circuit_breaker, ...)"
    end
```

`ai_call.call` details: no connector → `Outcome.DISABLED`; size defaults to the job's UTF-8 length in KB rounded up (`_size`); the question is asked *before* the ledger login so the own session does not count as running; an answer with both or neither of `text`/`error_type` → `ValueError` (program error).

### Classification in `ai_session.execute`

| Call result | Attempt result | Side effect |
|---|---|---|
| answer, `evaluate` ok | `ok` | `Session.value` = evaluate's return |
| answer, `evaluate` raises `UnitError` | `error` | circuit breaker 2 check (dossier steps) |
| error type `job` | `error`; `timeout` if elapsed ≥ `ai.deadline_s` | circuit breaker 2 check |
| error type `environment`/`quota` | `environment` (does not count) | circuit breaker 1 `halted` opened with the dossier name |
| error type `environment`/`quota`, same unit already ended at environment and a hello was answered since (`tally_rule.environment_retry`) | `error` | dossier is the cause; no new fault |
| refusal (`wait`) or no connector (`disabled`) | `environment` | no fault; `round_end` |
| other exception | `error` (attempt context) and re-raised | circuit breaker 2 check |

`ai_session.tally` counts a unit's attempts minus those excused by circuit breaker 2. A step given up after two failures at the same `inputs` writes the dossier line "Nicht möglich: …" (`dossier_session._abandon`, `key_facts._abandon`); parties never.

## Circuit breakers (`vbkb/tasks/circuit_breakers.py`)

State lives only in the ledger's system events (`fault_state.open_ones(ledger.fault_event(book))`); writing via `tasks/faults.py` with `Process.AI`.

- **Circuit breaker 1 — `FaultTrigger.HALTED`** ("AI halted"): opened by `halted()` when a session ends at the AI (environment/quota). While open, each round sends only `HELLO` = `AiJob(task_type="hello", text="Hallo")`, size `HELLO_KB` = 1, category `request`, no dossier, no attempt (`ai_session.hello`). A non-empty answer → `ai_answer` closes `HELLO_TRIGGERS` (`halted`, `logout`). If `may_launch` refuses, the round ends as `WAIT` (requests show the quota wait) instead of "not reachable".
- **`FaultTrigger.LOGOUT`** ("KI abgemeldet"): separate condition, same hello mechanics; ends as `End.LOGOUT`. Currently nothing opens it: the Claude connector reports a login problem as `environment` (`ResultType.logout` only in its own result type), so it opens `halted`. The branches stay for a connector/interface that can tell them apart.
- **Circuit breaker 2 — `FaultTrigger.AI_FROM`** ("AI switched off"): `sequence_check` after each failed dossier step. `SEQUENCE_LIMIT` = 3 *different* dossiers failing (`error`/`timeout`) in a row in `DOSSIER_STEPS` (`initial_fill`, `update`, `refill`, `key_facts`) since the last `ok` of a dossier step and since the last AI_FROM. `documents`, `parties`, `calibration` and environment results neither count nor reset. Attempts belonging to a request (last `once_more` line of the dossier names a request and no dossier session succeeded since) do not count. Those three failures are `excused` (do not count against their dossiers). Lifted only by `vbkb ai-run --ai-reenable`.
- **`FaultTrigger.QUOTA`** (quota calculator faulty): see `protected` above.

`situation()` result: `Condition.FREE | NOT_REACHABLE | WAIT | LOGOUT | DISABLED`, plus `hello`, `until`, `reason`.

## Jobs sent to the AI (`vbkb/render/ai_jobs.py`)

Pure renderer: everything passed in, nothing read or written, nothing provider-specific. Jobs are plain text (Markdown-like); answers are lines, read by `rules.answer_lines`, and the program builds the data from them; only in the jobs that fill the working copy of a dossier does the AI write JSON files. Jobs name a case by number or folder name, never by dossier ID; domain words come only from config (lists, hints, `features.facts.case`, `features.parties.case_genitive`). Every job ends with `language_line()` ("Write all text values in <language>.").

| Job function | Used by | Answer shape |
|---|---|---|
| `initial_fill`, `update`, `refill` | `dossier_session._prepare` | AI writes part files into the working copy; checked by `dossier_session._check` |
| `key_facts` | `key_facts.execute` | a block `=== <part>` per part and `=== uncertain`, then `=== end` |
| `document_job` | `document_ai._questions` | a block `=== <entry number>` per document, then `=== end` |
| `parties` | `parties_ai.execute` | a block `=== party` per party and `=== contradictions`, then `=== end` |
| `calibration` | `calibration.execute` | a block `=== terms` with `<list>: <term>` per term, then `=== end` |

`ai_jobs.version(FactsValue)` = first 12 hex chars of SHA-256 over the rendered facts part (documents + notes) and a fixed text; the answer shape does not count. Stored facts with another version are re-asked; changing lists, hints, reference or the fixed wording therefore re-reads all documents' facts.

`ai_jobs.bundle(documents, max_documents, max_char)`: bundles by count and characters, one document per checksum, an oversized document alone.

### Documents (`vbkb/tasks/document_ai.py`)

Per case (`edit`): reads manifest, dossier state, notes, AI cache. An entry is open for **keywords** if keywords are on, the dossier has `deep_scan_state`, the text is non-empty and the checksum has no keyword line; open for **facts** if facts are on and there is no line, or the line was based on the truncated beginning and full text now exists, or the line's `job` version differs. Notes are open for facts only. Empty-text documents are stored as facts `{}` without AI. Text = deep-scan full text if non-empty, else ingest beginning (see [deep-scan.md](deep-scan.md)). Groups `both`, `keywords`, `facts`, `notes` are bundled (`Values.bundle_max_documents` = 30, `bundle_max_char` = 80 000); one `ai_session` per bundle (step `documents`, task type `documents`). Missing entries are asked once more, then saved as "without". A failed bundle stays open; a halt ends the run. Afterwards the quote-total look-up (`_look_up`, types from `features.facts.total_from`), then document index and dossier web page are rewritten. Date and term validation: `facts_check` (dates must appear in the document text; template date fields near the read day are marked `[K<n>: not a real date]` and discarded).

### Key facts (`vbkb/tasks/key_facts.py`)

Builds the facts list from all documents' and notes' cached facts (`facts_list_of_dossier`), asks one JSON session, validates every part with `page_shape.value_check` (one bad place → `UnitError`, nothing adopted), adopts via `dossier_publish.change` under the dossier lock (state keys incl. fingerprint, `facts_missing`, `facts_uncertain` ≤ `UNCERTAIN_AT_MOST` = 5, `facts_from_notes`, `facts_not_adopt`, correction read position), then web page. `only_advance` items advance the correction read position without AI.

### Parties (`vbkb/tasks/parties_ai.py`)

Requires `features.parties.enabled` and an occurrence search in the manifest. Occurrences (postal codes with place, mail addresses, mail headers) are found at ingest time by `tasks/parties_occurrences.py` `find` (called from `tasks/case_read.py`; see [ingest.md](ingest.md)). Without occurrences: empty list created, no AI. Otherwise one session with template (`features.parties.template`), fields (`features.parties.fields`), known parties; answer validated strictly; new entries/contradictions appended, `_Parties.md` generated, base `parties_base` set, web page. A broken list is never overwritten. Parties never trigger circuit breaker 2 and never write "Nicht möglich".

### Calibration (`vbkb/tasks/calibration.py`)

Manual, via CLI. Job carries series, rejected series, folder terms, thresholds (`read.threshold_series`, `read.threshold_series_folder`, `read.series_similar`), term lists with examples (`ai.calibration.example.<list>`, empty = first three). Proposals are checked (`proposal_check`: only `LISTS`, length ≥ `MINIMUM` = 3, case-insensitive duplicates); the CLI writes valid terms to `supplement.read.<list>` via `config.write.term_add` unless `--dry`. Category `maintenance`; uses the connector without the round's observer.

### Quote search (not AI)

`vbkb/tasks/quote_search.py` matches a new case to its predecessor by identical file checksums. It uses no AI and runs at the end of an ingest run (`flows/run.py` `afterwards`); see [ingest.md](ingest.md).

## Cache (`vbkb/storage/ai_cache.py`)

Ledger tables `keyword` and `fact`, keyed by 64-hex content checksum; append-only, last line per checksum wins. `keywords_load` / `facts_load` load everything once per run. `Keywords(checksum, keywords, without, model, date)`; `Facts(checksum, facts, job, full, total_look_up, model, date)`. `model` = connector name. Unparsable JSON in a line → `ValueError`, never skipped. Because the key is the content checksum, identical files across cases share keywords/facts. Schema: [data-and-storage.md](data-and-storage.md).

## Locks, files and ledger tables touched

| Item | Path / table | Writer |
|---|---|---|
| process lock | `<work_dir>/running/ai.lock` | `ai_round.launch` |
| running sessions | `<work_dir>/running/ai/<n>.lock` (n = 1..999, smallest free; text: pid, time, JSON `{"dossier_id", "category"}`) | `ai_ledger.login` / `logout`; only held locks count, stale files are ignored |
| log | `<log_folder>/_ai.log` | |
| attempts | ledger attempts, type `ai`, unit `AttemptAi(step, inputs)` | `ai_session` via `tasks/attempt.py` |
| faults | system events `halted`, `logout`, `ai_from`, `quota` | `circuit_breakers` |
| cache | ledger tables `keyword`, `fact` | `document_ai` |
| connector tables | `connector.tables` | connector |
| working copy | `working_copy` per dossier, always discarded | `dossier_session` |
| dossier, web page, `_Parties.md` | dossier folder | via `dossier_publish` (see [rendering.md](rendering.md)) |
| request feedback | inbox request files | `flows/requests.py` (see [requests.md](requests.md)) |

## Dossier requests during a round

States written via `flows/requests.py`: first item → "running" (`dossier_running`); last item (`last=True`): `OK` and not given up → "ist aufbereitet" (`State.FINISHED`); given up → "nicht möglich" (`State.ERROR`, reason = dossier line "Nicht möglich: …" or rebuilt via `side_sheets.edit`); item with `End.EMPTY` → "ist noch leer". Otherwise the request stays and is set back to "wartet" at round end. AI-related round ends (`_ai_wait`): `WAIT` on category `request` → `State.QUOTA` ("wartet auf KI-Kontingent [bis …]"), `NOT_REACHABLE` → "KI gerade nicht erreichbar", `LOGOUT` → "KI abgemeldet", `DISABLED` → "KI abgeschaltet".

## Settings that steer it

| Key | Effect |
|---|---|
| `ai.connector` | connector name (default `opencode`; `claude` for a Claude subscription); empty/unloadable = AI off |
| `ai.quota` | quota calculator name (default `budget`; `brake` with `claude`); empty/unloadable/not fitting = AI off with a check message |
| `ai.new_check_min` | lock duration after a refusal without time (default 30) |
| `ai.deadline_s` | `job` error after this many seconds counts as `timeout` (default 7200) |
| `ai.legacy_prepare` | enables level 5 (resting cases), the initial fill of resting cases and the forecast |
| `ai.core_document_max_kb` | core-document extract size for dossier sessions |
| `ai.skill_initial_fill`, `ai.skill_refresh` | method skill named in dossier jobs |
| `ai.calibration.example.<list>` | calibration examples |
| `times.tick_s` | pause between rounds |
| `times.quiet_window_start`, `times.quiet_window_end`, `times.rest_days`, `times.holiday` | night window (`deep_scan_trace.rest`) |
| `times.active_days` | active vs. resting case (level 2 vs. 4) |
| `features.deep_scan.enabled` | keywords switch (`Switch.keywords`) |
| page shape section with source `facts` | facts / key facts switch |
| `features.parties.*` | parties switch, template, fields, case word |
| `features.facts.*` | term lists, rules, hints, months, date patterns, `total_from` |
| `company.name`, `company.tag` | own company line in jobs |
| `machine.log_max_mb`, `machine.log_archive` | `_ai.log` rotation |

## Quota report (`quota_report`)

Reads config, ledger, inbox and all dossiers; prints: connector name, open AI faults (`HELLO_TRIGGERS` + `ai_from`), running sessions (`ai_ledger.run_end`), pending dossier requests, resting cases filled/open with forecast (successful `initial_fill` attempts of the last `REPORT_DAYS` = 7 days; "paused" if `ai.legacy_prepare` is off), given-up dossiers; then `connector.display(round)` verbatim.

## Failure behavior

- Config/locations missing at round start → `End.QUIET`; start check findings → `End.QUIET`.
- Program error in an item → that item `Result.ERROR` (logged with traceback); the round continues.
- `ledger.NotReadable` or any error outside an item → `End.FAILED`; requests reset to "wartet". The process continues with the next tick.
- Refusal → round ends cleanly (`End.WAIT`), nothing counted, no fault; category and all lower ones locked until `until` or `ai.new_check_min`.
- Circuit breaker opened in a session → `End.CIRCUIT_BREAKER`.
- Process killed mid-session: the `<n>.lock` is released by the OS, the attempt stays open in the ledger; working copy is discarded on the next session of that dossier.

## Where to change what

| File | Responsibility |
|---|---|
| `vbkb/flows/ai_round.py` | process loop, round control, category locks, request feedback, quota report, re-enable |
| `vbkb/tasks/task_list.py` | what is due, levels, ordering, `still_open`, `given_up`, `initial_fills` (count for the AI page) |
| `vbkb/config/module_directory.py` | loads connector (`ai_<name>`) and calculator (`quota_<name>`), `compose` |
| `vbkb/tasks/ai_session.py` | attempt wrapper, result classification, hello, tally |
| `vbkb/tasks/ai_call.py` | the only gate to the connector |
| `vbkb/tasks/circuit_breakers.py` | breakers 1/2, guard around the quota calculator |
| `vbkb/tasks/document_ai.py` | keywords + facts per document, bundles, date validation, total look-up |
| `vbkb/tasks/key_facts.py` | key-facts session and adoption |
| `vbkb/tasks/parties_ai.py`, `vbkb/tasks/parties_occurrences.py` | parties session; occurrence search at ingest |
| `vbkb/tasks/dossier_session.py` | initial fill / update / refill with working copy |
| `vbkb/tasks/calibration.py` | calibration job and proposal check |
| `vbkb/render/ai_jobs.py` | all job texts, facts version, bundling |
| `vbkb/storage/ai_cache.py` | `keyword` / `fact` tables |
| `vbkb/storage/ai_ledger.py` | running-session locks |
| `vbkb/domain` | `AiConnector`, `AiRelease`, `AiJob`, `AiAnswer`, `AiStep`, `AiCategory`, `AiErrorType` |

Adding a new AI step: add to `domain.AiStep`, due rule + rank in `task_list`, a task module calling `ai_session.execute`, a job in `ai_jobs`, dispatch in `_Round.execute`; decide whether it joins `circuit_breakers.DOSSIER_STEPS`.

## Related docs

[overview.md](overview.md) · [service.md](service.md) · [ingest.md](ingest.md) · [deep-scan.md](deep-scan.md) · [requests.md](requests.md) · [reconcile.md](reconcile.md) · [config-and-addons.md](config-and-addons.md) · [rendering.md](rendering.md) · [faults-and-alerts.md](faults-and-alerts.md) · [data-and-storage.md](data-and-storage.md) · [ai-connector-opencode.md](ai-connector-opencode.md) · [ai-connector-claude.md](ai-connector-claude.md) · [quota-budget.md](quota-budget.md)
