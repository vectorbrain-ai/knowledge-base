# Faults, alerts and notices

## Purpose

This doc covers how the package records problems and tells people about them:

- **Faults.** System-wide conditions such as "start check failed", "AI halted" or "mail not sent". They are stored only as events in the ledger table `system`. At most one fault is open per trigger.
- **Alert.** Mail to the configured recipients about open faults: first notice after a deadline, reminders, all-clear. It is sent only through `vbkb/storage/mail_dispatch.py`.
- **Notices folder and feedback.** JSON entries on the workstations' notice board that tell a requester what their deep-scan or dossier request is doing.
- **Attempts and tallies.** Every unit of work (file read, case read, AI step, add-on unit) is bracketed in table `attempt`. A pure tally rule counts unsuccessful attempts and gives a unit up after `LIMIT = 2`.

The basic rules:

1. **Impossible run: abort and report.** `domain.RunImpossible` (config, file store, memory, disk, network, setup) derives from `BaseException`, so no per-unit `except Exception` swallows it. Only the flows catch it (`vbkb/flows/run.py`, `vbkb/flows/service.py`, `vbkb/flows/ai_round.py`, `vbkb/flows/reconcile.py`, the add-on CLIs, and `_attempt` in `vbkb/cli/__init__.py`). They report it as a result or fault and end the run or step.
2. **One unreadable file: note it and move on.** A file that fails becomes a `Without` entry with a warning. The rest of the case is read. The failure is one line in `attempt`. The next run tries again only if the tally allows it, and after `LIMIT` unsuccessful runs the content is given up for good.
3. **No self-healing.** Nothing repairs, re-downloads or rewrites around a fault. A fault closes only when the condition is observed to be gone (next round, next check). "AI switched off" (`ai_from`) closes only by hand. A given-up unit stays given up until a `once_more` line for its dossier resets the count.
4. **No state outside the ledger.** Open/closed faults, sent mails and tallies are recomputed from ledger lines on every call. There are no counters or flag files. The only exception is the notices folder, whose entries *are* the state.

## Entry points

| Entry | Code | Process |
|---|---|---|
| Service round: start check, alert, encryption check | `_Round.steps`, `_Round.alert`, `_Round.read`, `_fault` in `vbkb/flows/service.py` | `vbkb service` (`Process.SERVICE`) |
| Daemon outage check | `_outage_notify` in `vbkb/flows/tick.py` | service |
| Notices tick (separate thread `"notify tick"`) | `_NotifyTick.once` in `vbkb/flows/service.py` → `feedback.tick` | service |
| Night reconciliation alert | `_Night.alert` in `vbkb/flows/reconcile.py` → `alert.run_round(..., process=Process.RECONCILE)` | `vbkb reconcile` |
| AI faults (`logout`, `halted`, `ai_from`, `quota`) | `vbkb/tasks/circuit_breakers.py` → `faults.ai_notify` / `faults.ai_close` | `vbkb ai-run` (`Process.AI`) |
| Lift "AI switched off" by hand | `vbkb ai-run --ai-reenable` → `ai_round.ai_reenable` → `circuit_breakers.again_enabled` | `Process.HAND` |
| Test mail | `vbkb test-mail` → `alert.test_mail` | CLI |
| Request feedback | `flows/requests.py` (`dossier_running`, `dossier_wait`, `dossier_finish`, `_Tasks`) → `feedback.notify` | service, AI process, hand |
| Attempt bracket | `attempt.attempt(...)` in `vbkb/tasks/attempt.py` | any |
| Tally | `attempt.tally` / `attempt.tallies`; for AI units `ai_session` (tally without "excused" failures) | any |

## Fault triggers

`domain.FaultTrigger` in `vbkb/domain/__init__.py`. Each writer API accepts only its own set and raises `ValueError` otherwise (`faults._trigger`).

| Trigger | Meaning | Writer API (`vbkb/tasks/faults.py`) | Opened/closed by |
|---|---|---|---|
| `precheck` | start check failed (config, location) | `notify`/`close` (`TRIGGERS`) | `flows/service.py` `_Round.steps` / `_fault` |
| `round` | sweep/poll failed or program error in round | `notify`/`close` | `_Round.read`: open on `Outcome.FAILED`/`IMPOSSIBLE`, close on `Outcome.FINISHED` |
| `encryption` | suspicion of encryption | `notify`/`close` | `faults.suspicion_check` |
| `daemon` | an add-on daemon crashed or is stuck (one fault for all; when that counts: [service.md](service.md#outage-detection-like-systemd-daemon_runoutage)) | `notify`/`close` | `flows/tick.py` `_outage_notify`, checked every `times.daemon_s` |
| `logout` | AI logged out | `ai_notify`/`ai_close` (`AI_TRIGGERS`) | closed by `circuit_breakers.ai_answer`; **nothing opens it yet**: the connectors recognise a login problem but report it as `environment` (`AiErrorType` has no type of its own), so a failed session opens `halted` (mail only after `features.alert.halted_starting_at_h`), and a login the Claude connector's `check()` finds missing or expired opens `connector` (mail immediately). Otherwise only read by `situation`, heartbeat, alert |
| `halted` | AI halted (circuit breaker 1) | `ai_notify`/`ai_close` | opened by `circuit_breakers.halted` (from `ai_session`, text names the dossier), closed by `ai_answer`. While it is open its first text stays: `halted` reports nothing more, even if several sessions fail at the same time |
| `ai_from` | AI switched off (circuit breaker 2) | `ai_notify`/`ai_close` | opened by `circuit_breakers.sequence_check` (3 different dossiers failed in a row at dossier steps), closed only by `again_enabled` (`Process.HAND`) |
| `quota` | quota calculator faulty: `may_launch` raised, for example because it does not accept `task_type`. An `agents` that raises or returns no whole number is only a log warning (one agent) | `ai_notify`/`ai_close` | `circuit_breakers.protected`, around the calls of the AI round; closed by a maintenance or legacy call that succeeds |
| `connector` | AI connector's `check()` reports severity `fault` | `alert_notify`/`alert_close` (`ALERT_TRIGGERS`) | `alert.connector_check` |
| `mail` | alert could not send a due mail | `alert_notify`/`alert_close` | `alert._send`, `alert.run_round` |

Note: `faults.AI_TRIGGERS` includes `quota`. `fault_state.AI_TRIGGERS` (the ones that *shut the AI down*) is only `logout`, `halted`, `ai_from`. `fault_state.HELLO_TRIGGERS` = `logout`, `halted`.

## Fault lifecycle

A fault exists only as events in the `system` table. Columns: `id, time, process, event, trigger, run, run_type, text`. Events come from `domain.Event`:

- `fault_detect`: opens the fault. The module docstrings call this "erkannt".
- `fault_change`: the text changed while the fault is open ("geändert").
- `fault_past`: closes the fault ("vorbei").

Only changes are written. If nothing changed, nothing is written, so the table grows with changes, not with rounds.

```mermaid
flowchart TD
    A["caller: notify(book, process, trigger, text)"] --> B["fault_state.open_fault(ledger.fault_event(book), trigger)"]
    B -->|none open| C["event_enter: fault_detect + text"]
    B -->|open, text differs| D["event_enter: fault_change + text"]
    B -->|open, same text| E["write nothing, return None"]
    F["caller: close(book, process, trigger)"] --> G{"open?"}
    G -->|yes| H["event_enter: fault_past"]
    G -->|no| I["write nothing, return None"]
```

Reading is in `vbkb/rules/fault_state.py` (pure, takes events in):

- `_history(events)` sorts by `id`. A `fault_detect` with nothing open opens a `domain.Fault(trigger, since, text)`. A `fault_detect`/`fault_change` while one is open keeps `since` and replaces `text`. A `fault_change` with nothing open is ignored. `fault_past` pops the open fault into a `Finish(trigger, begin, end, text)`.
- `open_ones(events)`: dict trigger → `Fault`, oldest `since` first.
- `open_fault(events, trigger)`: one `Fault` or `None`.
- `finish(events, since)`: faults that ended at or after `since`, newest first. The heartbeat uses it for "fixed" incidents.
- `ai_shut_down(events)`: true if any of `logout`/`halted`/`ai_from` is open.
- `hello_allowed(events)`: true if `logout` or `halted` is open and `ai_from` is not.

Consumers of the fault state:

- `tasks/heartbeat.py`: `_pulse.json` key `"faults"` (all open faults except `mail`, see `NOT_IN_PULSE`), `_state.js` incidents, `ai_condition`.
- `tasks/circuit_breakers.situation`.
- `flows/ai_round.quota_report`.
- `alert.due_items`.
- `rules/tally_rule` (crash excuse, see below).

### Suspicion of encryption

`faults.suspicion_check(book, process, last, share_percent)` runs in each service round whose start check passed, after requests and reading (`_Round.steps`; not after a failed start check). It works like this:

- `ledger.last_reading(book, last)` counts the last `last` finished `read`/`depth` attempts with result `ok`/`error`/`timeout`, returned as `(read, failed)`. Open attempts and `environment` attempts are excluded.
- If fewer than `last` attempts exist, it closes `encryption` and returns `None`.
- If `100*failed/read > share_percent` (strictly greater), it notifies with `wording.text("suspicion.warning", share=..., last=..., count=...)`. The share is formatted by `_percent`: one decimal, comma separator, no `,0` (for example `"41,7"`, `"30"`). If share or count changes, that produces a `fault_change`.
- Otherwise it closes the fault.
- A unit that has been given up is not read again, so it is not counted again.

## Alert (mail)

Code: `vbkb/tasks/alert.py`. State lives only in the ledger: fault events in `system` and dispatches in table `mail` (`id, time, trigger, mail_type, result ('send'|'failed'), error`).

```mermaid
flowchart TD
    R["alert.run_round(round_, connector, process)"] --> L["ledger.open_ledger(log_folder)"]
    L --> CC["connector_check: connector.check(round_) -> severity fault texts"]
    CC -->|texts| CN["alert_notify connector"]
    CC -->|none| CX["alert_close connector"]
    CC -->|check raised| CK["log error, leave fault as is"]
    CN --> RU["rules(round_)"]
    CX --> RU
    CK --> RU
    RU -->|"not enabled or no recipient"| M0["alert_close mail; return []"]
    RU --> DI["due_items(fault_event, mails, now, rules)"]
    DI -->|empty| E0["return []"]
    DI --> AC["_account: mail_dispatch.account(round_, 'features.alert.smtp', password_name='STOERMELDUNG_SMTP_PASS')"]
    AC --> DP["_display: connector.display(round_) if a due non-all-clear mail has a WITH_DISPLAY trigger"]
    DP --> LOOP["for each Due: _send"]
    LOOP -->|"mail_dispatch.send ok"| OK["mail_enter send=True; alert_close mail"]
    LOOP -->|NotSend| NS["log error; mail_enter send=False error=reason; alert_notify mail text=reason; stop loop"]
```

### What is due (`due_items`, pure)

- Mails are sorted by `id`. If the last mail failed and `now - last.time < WAIT_TO_FAILURE` (60 min), nothing is due. After that, the retry goes out with the normal subject.
- `_following(events)` gives the last fault sequence per trigger (`_Sequence`: `begin_id`, `since`, `text`, `end`). Only mails with `id > begin_id` belong to it.
- `_mail_type` decides:
  - **Fault over** (`end` set): `ALL_CLEAR`, if `rules.all_clear` is on, at least one non-all-clear mail was sent for this sequence, and no all-clear was sent yet.
  - **Fault open, nothing sent yet**: `NEW` once `now - since >= deadline`. A deadline of `None` means never mail.
  - **Fault open, already sent**: `REMINDER` if `rules.retry` is set and `now - last_sent >= retry`.
- The result is sorted by `since` (open faults) or `end` (all-clears).
- `round` and `mail` are not in `deadlines()`, so they are never mailed.

### Deadlines per trigger (`deadlines(round_)`)

| Trigger | Setting | Mapping |
|---|---|---|
| `precheck` | `features.alert.precheck_starting_at_min` (default 60) | N>0: N minutes; 0: immediately |
| `halted` | `features.alert.halted_starting_at_h` (default 72) | N>0: N hours; 0: disabled |
| `ai_from` | `features.alert.ai_from` (bool) | immediately / disabled |
| `quota` | `features.alert.quota` (bool) | immediately / disabled |
| `logout`, `connector`, `encryption`, `daemon` | — | always immediately |

The deadline is counted from the fault's first detection (`since`), not from the last change.

`WITH_DISPLAY` lists `logout`, `halted`, `ai_from`, `quota` and `connector`. For these triggers the mail body includes `connector.display(round_)` (for example re-login instructions that only the connector knows), never in an all-clear. If display or check raises, `_foreign` catches the `Exception`: the display is then missing and a warning goes to the log. Base exceptions pass through.

Subject and body come from `wording.mail_subject`, `wording.mail_title` and `wording.mail_text`. Catalog keys are `alert.subject`, `alert.preamble.*` and `alert.text.<trigger>` in `vbkb/render/wording/<lang>.py`. A `NEW` mail has no preamble. See [rendering.md](rendering.md).

### Failure behavior of the alert

- If one dispatch fails, the loop breaks: nothing more is tried in this round. `mail` is opened with the reason. Within the same round, `mail` closes again as soon as a send succeeds.
- `run_round` itself never raises for `NotSend`. An unreadable ledger raises out of `open_ledger`. The callers (`_Round.alert`, `_Night.alert`) catch `(Exception, RunImpossible)` and log `"Alert skipped: ..."` / `"[Reconcile] Alert skipped: ..."`. So no mail goes out without a readable ledger.
- The alert runs even after a failed start check, as long as the config is readable.
- `mail` is excluded from `_pulse.json` (`heartbeat.NOT_IN_PULSE`). It still appears in `_state.js` incidents and in the overview of the admin interface, which shows every open fault ([admin-interface.md](admin-interface.md)).

### Test mail

`alert.test_mail(round_)` (CLI `vbkb test-mail`) sends to all recipients even if `features.alert.enabled` is false. The body is `wording.test_mail_text(enabled, deadlines(round_))`. It is **not** written to the ledger. `NotSend` propagates to the CLI, which prints `cli.test_mail.not_sent`.

## Mail dispatch

`vbkb/storage/mail_dispatch.py` is the only SMTP code. It uses the standard library (`smtplib`, `ssl`, `email`).

- `Account`: `host, port, encryption ('ssl'|'starttls'), user, sender ('' → user), deadline_s, secrets_file, password_name, purpose`. `account(round_, section, password_name=, purpose=)` reads `<section>.host/.port/.encryption/.user/.sender/.deadline_s`. The secrets file location comes from `secret_store.location(round_)`.
- `send(account, recipients, subject, text)` sends one dispatch to all recipients.
  - Unknown encryption raises `ValueError`, because that is a program/config error.
  - These raise `NotSend` with a human-readable reason: missing host (`"Mail server missing (smtp.host is empty)"`), missing user, no recipients, missing password (`"Password missing — ..."` via `secret_store.missing_error`), and any `OSError`/`SMTPException`, with the reason taken from `_reason`.
- `NotSend` subclasses `domain.Environment`. Inside an attempt bracket it therefore counts as `environment`, never as a unit failure.
- Encryption is always on, with a verified certificate (`ssl.create_default_context()`). `ssl` means `SMTP_SSL`. `starttls` means `SMTP`, then `ehlo`, `starttls` and `ehlo` again.
- `answer_send(account, recipient, subject, text, reference=, attachments=)` sends a reply to exactly one recipient, with `In-Reply-To`/`References` headers. If every refused recipient code is ≥500, it raises `RecipientReject` (a subclass of `NotSend`). Used by the road add-ons, see [questions-on-the-road.md](questions-on-the-road.md).
- `login_check(account)` logs in and out without sending (connection test).
- The password name for the alert is `STOERMELDUNG_SMTP_PASS`, and the account section is `features.alert.smtp`.

## Notices folder and feedback

### Storage: `vbkb/storage/notice_folder.py`

- Folder: `features.notices.folder`, relative to the inbox. If empty, it is `notice_folder.default(inbox)` = `<inbox>/_notices`.
- One subfolder per workstation, `<MACHINE>_<USER>`. The name must match `IDENTIFIER` (`^[A-Za-z0-9_.-]{1,80}$`, not `.`/`..`).
- Own core entries are named `anf-<type>-<case>.json`, where `type` comes from `domain.RequestType` (`deep_scan`, `hub`). Case names containing `\ / : * ? " < > |` or control characters raise `ValueError` (`_file_name`).
- Lock: `<work_dir>/running/notices.lock` (`lock_file`), taken via `locks.short`. If it is busy, `locks.Occupied` is re-raised.
- Writes are atomic and whole (`files.write_json`). `write`/`delete` log a warning (`"Notice folder: entry ... not written/deleted (...)"`) and return `False` on `OSError`. The run goes on.
- `own(folder)` lists all `anf-*` entries. `content` is `None` if the file is not a JSON object.
- Add-on API: `addon_entries`, `addon_write`, `addon_delete` work with the prefix `<lowercase-alnum>-` (never `anf-`). They take the same lock, but **raise `OSError`** to the caller instead of logging.
- Any other file in the folder is never listed, written or deleted by core code.

### Logic: `vbkb/tasks/feedback.py`

Feedback works only if the building block `notices` is enabled (`features.notices.enabled`). Otherwise `target()` returns `None` and nothing is written, not even a folder.

- `Target(folder, lock, sender, valid, wait)`:
  - `sender` = `features.notices.sender`, or else `wording.text("feedback.sender")`.
  - `valid` = 3 × `times.tick_s`, in energy saving mode plus the time to the next planned wake time (`rules/time_rule.py` `until_wake`, also used by `heartbeat.alarm_min`), if waking is set up. It counts from the `now` passed to `target()`, so a target is formed anew for each write.
  - `wait` = `service`: waiting entries are written only from long-running processes.
- The entry schema is fixed German, because a notice window reads it (none ships with vbkb; the skill `vbkb-deep-scan` reads deep-scan entries on request): `art`, `titel`, `text`, `absender`, `zeit`, `gueltig_bis`. Kinds are `meldung` (waiting), `hinweis` (result) and `stoerung` (waiting on AI `logout`/`ai_from`). Waiting entries carry `gueltig_bis`; results do not.
- `State`:
  - waiting states: `wait`, `running`, plus the dossier-only AI waits `quota`, `not_reachable`, `logout`, `ai_from`;
  - result states: `finished`, `empty` (dossier only), `not_find`, `error`, `disabled`, `several`.
  - Requesting an AI wait state for a `deep_scan` request raises `ValueError`.
- `notify(target, request, state, now=, count=, folder=, reason=, since=, until=, account=)` writes to `request.workplace` and to every workstation that has a *waiting* entry for the same type and case. It returns the number written. For a dossier, `error` with a reason starting with `side_sheets.not_possible()` is rewritten to `dossier.twice_failed` + `dossier.line_of_dossier`.
- `tick(target, inbox_location, now, active, retain)` runs from the service's notices thread every `times.tick_s` and once after every round of the service:
  1. Per request in the inbox:
     - building block off (`active[type]` false): write `disabled` (skipped if an identical `art/titel/text` entry already stands);
     - otherwise, if `wait` and a workplace is set: backfill a missing `wait` entry.
  2. Per own entry:
     - a waiting entry without a matching request is deleted;
     - a waiting entry with an active type gets `gueltig_bis` renewed;
     - a result older than `retain` (`features.notices.retain_days`) is deleted.
- The result entry is written **before** the request is acknowledged (`requests.dossier_finish`). Feedback never acknowledges.
- `target_from_heartbeat(block, inbox_location, work_dir)` builds a target from the `notices` block of `_pulse.json` (`enabled`, `sender`, `valid_min`, `folder`) for a process other than the service. The open core has no caller for it.

Request flow details: [requests.md](requests.md). Service thread: [service.md](service.md).

## Attempts and tallies

### Bracket: `vbkb/tasks/attempt.py`

`with attempt.attempt(book, kind=, dossier_id=, run=, unit=) as entry:`

- `__enter__` calls `ledger.attempt_begin`, so the line is on disk before any work is done.
- `__exit__` maps the outcome to `domain.Result` exactly once. It **never swallows** an exception (it returns `False`).

| Outcome of the block | `result` |
|---|---|
| no exception | `ok` |
| `domain.Environment`, `domain.RunImpossible`, `locks.Occupied` | `environment` (never counts) |
| `domain.Timeout` (subclass of `UnitError`) | `timeout` |
| any other `Exception` | `error` |
| other `BaseException` (crash, Ctrl+C) | nothing written: the attempt stays open |

`reason` = `"<ErrorType>: <text>"`, or only the type if there is no text.

Tables: `attempt(id, type, dossier_id, run, beginning, end, result, reason)`, plus a unit table per core type: `attempt_file(rel_path, checksum)`, `attempt_case(folder_name, state)`, `attempt_ai(step, inputs)`, and add-on tables. A `once_more(id, dossier_id, time, who, request)` line resets counting for one dossier. See [data-and-storage.md](data-and-storage.md).

### Rule: `vbkb/rules/tally_rule.py` (pure)

`LIMIT = 2`. Nothing is stored: the count is recomputed from the lines every time.

```mermaid
flowchart TD
    T["tally(kind, dossier_id, unit, attempts, once_more, events, run)"] --> K["_key: unit identity"]
    K --> O["own attempts of that key, by id"]
    O --> F{"per attempt: _failure"}
    F -->|"result error/timeout"| U["Failure(error|timeout, time=end)"]
    F -->|"result None, other run, no fault_detect between it and next other-run attempt, not a case type"| CR["Failure(crashed, time=beginning); suspicion=True"]
    F -->|"ok / environment / own open"| SKIP["not counted"]
    U --> P{"id > last once_more of dossier?"}
    CR --> P
    P -->|yes| PR["per_run[run] = failure (one per run)"]
    P -->|no| SKIP2["ignored for count; suspicion still set"]
    PR --> R["Tally(failures, suspicion); abandon = len(failures) >= LIMIT"]
```

Unit identity (`_key`):

- `read`/`depth`: `(type, checksum)`, across all paths and dossiers, because one content is one unit. `attempt.tallies` therefore loads file attempts with `dossier_id=None`.
- `case`/`depth_case`: `(type, dossier_id, folder_name, state)`.
- `ai`: `(type, dossier_id, step, inputs)`.
- add-on type: `(name, dossier_id, frozenset(values))`.

Counting rules:

- Only `error`, `timeout` and crashes count. `environment` never counts.
- A crash is an open attempt from a different run. It does not count if a `fault_detect` was written between it and the next attempt of another run, because then the abort is blamed on the environment.
- Open attempts of case types never count as crashes: the crash is carried by the file attempt.
- Failures are counted at most once per run, and only after the dossier's last `once_more` line.
- `suspicion` is set by any crash, including one before `once_more`. Suspect contents are read singly, before the parallel batch, so that another crash does not take other files down with it (`read_pipeline`).

Further pure functions:

- `environment_retry(...)`: true if the unit already ended `environment` after the last `once_more` and the latest fault event since then is a `fault_past`. In that case a renewed environment problem is blamed on the unit itself. Used by `tasks/ai_session._retry` with `HELLO_TRIGGERS` events, and only if no other AI session ran beside the attempt (`ai_session._beside`).
- `first_one_fail(...)`: start of the first non-`ok` attempt since the last `ok`, counting `environment` and crashes of other runs. This is for deadline-based logic instead of counting; used by `addons/questions/state.py`.
- `failures(...)` / `fix(...)`: case types only, otherwise `ValueError`.
  - `failures` lists cases that reached `LIMIT` unsuccessful runs at one state (`Failed(dossier_id, folder_name, since, reason)`).
  - `fix` lists cases that were failed and later got an `ok` (`Fix`).
  - They feed the `_pulse.json` key `"failed"`, the `_state.js` incidents (`tasks/heartbeat.py`) and reconciliation (`flows/reconcile.py`).

Where tallies decide:

- `tasks/read_pipeline.py`: if the content is given up, the file becomes a `Without` with `"unreadable — given up after N unsuccessful attempts (<type>)"` and no attempt is made. Suspects are read singly, the rest in parallel.
- `tasks/case_read.py`: a case given up at its state is logged `"given up at this state — not touched."` and is not read.
- `tasks/deep_scan.py`: same rule for `depth`/`depth_case`.
- `tasks/ai_session.py`: a tally that excludes failures `circuit_breakers.excused` marks. The failures of the sequence that tripped circuit breaker 2 do not count against their dossiers.
- `tasks/task_list.py` `documents_given_up`: whether the documents step of a dossier is given up. `tasks/document_errors.py` then writes the line `_Parts/errors.md` in the dossier and removes it once that no longer holds; a `once_more` by hand or by request removes it at once (`run.errors_clear`).

### File read failure path (rule 2 in practice)

`_Engine.attempt` in `tasks/read_pipeline.py` is the one place that catches per file:

1. The work runs inside `attempt.attempt(...)`.
2. An inner `Exception` is classified by `_classify(error, path)` into `Environment`, `Timeout` or a unit error.
3. The bracket records the result.
4. The outer handler catches `(Environment, UnitError)` and returns a `Without`, via `_without`. Warnings by error type:
   - `Timeout`: `"took too long — <reason>"`;
   - `Environment`: `"<reason> — not remembered, stays open for the next run"`;
   - else: `"could not be read — <reason>"`.
5. A log line `"Read: <rel_path> — <warning>"` is written, and the case continues with the next file.
6. Base exceptions (including `RunImpossible`) pass through to the flow.

## Settings that steer it

| Key | Used by |
|---|---|
| `features.alert.enabled` (default false), `.recipient` (list, default empty), `.retry_h` (default 24; 0 = no reminders), `.all_clear` (default true) | `alert.rules` |
| `features.alert.precheck_starting_at_min`, `.halted_starting_at_h`, `.ai_from`, `.quota` | `alert.deadlines` |
| `features.alert.smtp.host/.port/.encryption/.user/.sender/.deadline_s` (defaults: empty, 465, `ssl`, empty, empty, 30 s); secret `STOERMELDUNG_SMTP_PASS` | `mail_dispatch.account` |
| `company.name` | mail subject |
| `suspicion.last` (default 1000), `suspicion.share_percent` (default 2.0) | `faults.suspicion_check` |
| `features.notices.enabled`, `.folder`, `.sender`, `.retain_days` (default 7) | `feedback.target`, `feedback.tick` |
| `times.tick_s` | notices tick interval; validity = 3 ticks, in energy saving mode after the next planned wake time |
| `times.daemon_stuck_min` (default 60), `times.daemon_s` (default 60, interval of the check) | `daemon` fault (`flows/tick.py`) |
| `times.incident_days` (default 7) | how long fixed faults show in `_state.js` |

Defaults and descriptions: `vbkb/config/config_reference.json`. See [config-and-addons.md](config-and-addons.md).

## Interaction across processes

```mermaid
sequenceDiagram
    participant S as service round
    participant AI as AI process
    participant L as ledger (system, mail, attempt)
    participant M as mail_dispatch / SMTP
    participant H as heartbeat (_pulse.json, _state.js)
    S->>L: notify/close precheck, round, encryption, daemon
    AI->>L: ai_notify/ai_close logout, halted, ai_from, quota
    S->>L: alert.run_round: connector_check, read fault_event + mails
    S->>M: send due mails
    M-->>S: ok or NotSend
    S->>L: mail_enter, alert_notify/close mail
    S->>H: heartbeat reads open faults and failed cases
```

## Where to change what

| File | Responsibility |
|---|---|
| `vbkb/tasks/faults.py` | the only writer of fault events; trigger sets per caller; encryption suspicion |
| `vbkb/rules/fault_state.py` | the only rule for open/finished faults; AI shut-down and hello rules |
| `vbkb/tasks/alert.py` | due computation, deadlines per trigger, sending loop, test mail |
| `vbkb/storage/mail_dispatch.py` | SMTP, password lookup, `NotSend`/`RecipientReject` |
| `vbkb/storage/ledger.py` | tables `system`, `mail`, `attempt*`, `once_more`; `fault_event`, `last_reading`, `mail_enter` |
| `vbkb/storage/notice_folder.py` | file names, lock, atomic write/delete of notice entries |
| `vbkb/tasks/feedback.py` | notice schema, states → texts, tick maintenance |
| `vbkb/tasks/attempt.py` | result classification of an attempt; ledger-backed `tally`/`tallies` |
| `vbkb/rules/tally_rule.py` | `LIMIT`, unit identity, crash and once-more rules, failed/fixed cases |
| `vbkb/tasks/circuit_breakers.py` | when AI faults open/close |
| `vbkb/domain/__init__.py` | `FaultTrigger`, `Event`, `MailType`, `Result`, `RunImpossible`, `Environment`, `UnitError`, `Timeout` |
| `vbkb/render/wording/<lang>.py` | `alert.*`, `suspicion.warning`, `daemon.*`, `dossier.*`, `deep_scan.*` texts |

To add a fault trigger, you need to:

1. extend `domain.FaultTrigger`;
2. add it to the right trigger set in `faults.py`;
3. add a deadline in `alert.deadlines` (or leave it out to mean never mailed), plus a config key, its reference entry and its field on the page "Fault alerts" of the admin interface (`vbkb/cli/admin/pages.py`), if it is to be adjustable;
4. add the `alert.text.<trigger>` wording in every language;
5. optionally add it to `WITH_DISPLAY` or `NOT_IN_PULSE`.

## Related docs

- [overview.md](overview.md): overall flow
- [service.md](service.md): service round, tick, add-on daemons (`daemon` fault)
- [ingest.md](ingest.md): runs, `RunImpossible` handling in `flows/run.py`
- [ai-round.md](ai-round.md): circuit breakers, AI faults
- [ai-connector-claude.md](ai-connector-claude.md): `check()` and `display()` of the connector
- [requests.md](requests.md): when feedback states are written
- [reconcile.md](reconcile.md): alert in the night run, failed cases
- [data-and-storage.md](data-and-storage.md): ledger schema
- [rendering.md](rendering.md): mail and incident wording, `_state.js`
- [config-and-addons.md](config-and-addons.md): settings
- [admin-interface.md](admin-interface.md): overview with the open faults, page "Fault alerts"
- [questions-on-the-road.md](questions-on-the-road.md): `answer_send`, `login_check`
