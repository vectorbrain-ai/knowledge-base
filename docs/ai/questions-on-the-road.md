# Questions from the road: mail, Telegram, mobile upload

## Purpose

Employees on the road send a message (mail or Telegram) to the scan computer. An add-on daemon fetches it, checks the sender against a whitelist, asks the AI one question against the company memory, optionally attaches originals from the file store, and replies on the same channel. Messages with file attachments go instead to the mobile upload, which checks the files and stores them into an existing folder of the file store chosen by the AI.

Four add-ons, all switched on only via `features.addons` (see [config-and-addons.md](config-and-addons.md)):

| Add-on | Package | Role |
|---|---|---|
| `questions` | `vbkb/addons/questions/` | Common part: watcher cycle, latches, AI answer, state, sending originals. No daemon, no add-on type, no command. Does nothing alone. |
| `mail` | `vbkb/addons/mail/` | Channel: IMAP in (read-only), SMTP out. `NEED = ("questions",)`. |
| `telegram` | `vbkb/addons/telegram/` | Channel: Telegram bot over HTTPS, voice recognition. `NEED = ("questions",)`. |
| `mobile_upload` | `vbkb/addons/mobile_upload/` | Accepts attachments (`ATTACHMENTS = accept`). No daemon. `NEED = ("questions",)`. If off, the watcher silently ignores attachments. |

What each add-on exports at the extension point (`vbkb/config/module_directory.py`):

| Add-on | `ADDON_TYPES` | `TABLES` | `daemons` | `COMMANDS` | other |
|---|---|---|---|---|---|
| `questions` | – | `questions_dispatch` (`channel`, `identifier`, `path`, `checksum`, `time`) | – | – | `SETTINGS`, `WORDING`, `check` (fault: invalid `questions.citation_pattern`; warning: `questions.job` still names `JSON` or `"files"`) |
| `mail` | `mail_message` (field `mark`) | `mail_read_pointer` (`mark`, `time`) | `channel_mail` | `mail-check`, `mail-read-pointer` | `check`, `SECRETS` |
| `telegram` | `telegram_message` (field `mark`) | `telegram_read_pointer` (`mark`, `time`) | `channel_telegram` | `telegram-check`, `telegram-read-pointer`, `telegram-look-up`, `release` | `check` (also reports missing speech library), `SECRETS` |
| `mobile_upload` | `mobile_upload_storage` (fields `identifier`, `channel`, `source`, `target`, `checksum`) | – | – | `storage-take-back` | `ATTACHMENTS` |

Each of the four also exports `ADMIN_PAGE`, its page in the admin interface (group `on_the_road`; see [admin-interface.md](admin-interface.md)).

At most one add-on may export `ATTACHMENTS`; `module_directory.Directory.attachments` hands it out.

## Entry points

| Kind | Entry | Code |
|---|---|---|
| Daemon process | `python -m vbkb.addons.mail.daemon` | `vbkb/addons/mail/daemon.py` `main()` → `watcher.run("mail", channel.access, daemon_run.config())` |
| Daemon process | `python -m vbkb.addons.telegram.daemon` | `vbkb/addons/telegram/daemon.py` `main()` → same with Telegram |
| Started by | tick of the service | `vbkb/flows/tick.py` starts each `domain.Daemon` whose lock is free, at most once per `times.daemon_s`; see [service.md](service.md) |
| CLI | `vbkb mail-read-pointer [--new] [--config FILE]` | `vbkb/addons/mail/cli.py` `read_pointer` |
| CLI | `vbkb mail-check [--config FILE]` | `vbkb/addons/mail/cli.py` `channel_check` (IMAP login + folder read-only, SMTP login without sending) |
| CLI | `vbkb telegram-read-pointer [--new]` | `vbkb/addons/telegram/cli.py` `read_pointer` |
| CLI | `vbkb telegram-check` | `getMe` only; no lock; 401 → "key rejected" |
| CLI | `vbkb telegram-look-up` | lists unknown text senders, writes them to the remember list; never answers, never confirms |
| CLI | `vbkb release telegram <identifier> <name>` | appends to `telegram.whitelist` via `config.write.set_values` (no second entry if already listed), removes from remember list; identifier must be digits |
| CLI | `vbkb admin` | admin interface of the whole program in the browser, see [admin-interface.md](admin-interface.md). It shows the pages of the add-ons, sets their secrets (names from `SECRETS`; only written, never shown) and runs `<channel>-check`, `<channel>-read-pointer [--new]`, `telegram-look-up` and `release` of a running add-on in its own process; the log lines are the answer, without those marked `log.COMMAND_LINE`. The unknown senders come from `AdminPage.senders` (Telegram). `storage-take-back` is not offered there |
| CLI | `vbkb storage-take-back <identifier> --since <time>` | `vbkb/addons/mobile_upload/cli.py` `take_back` → adds to `mobile_upload.locked`, then `undo.take_back` |
| Function | `watcher.cycle(access, context)` | one cycle; `watcher.tasks` builds round, ledger, `Context`; `watcher.run` wraps it in `daemon_run.execute` |

CLI exit codes: 0 ok / help, 1 abort with message, 2 argument error. All commands except `telegram-check`, `mail-check` and `storage-take-back` take the daemon lock; if a watcher is running they end with "busy" (1).

Daemon files (log folder = `round.start.log_folder`, work dir = `start.work_dir`):

- log `_channel_mail.log` / `_channel_telegram.log` (tick writes `Start`, `daemon_run.execute` writes `End`; a crash writes `Work aborted (...)` plus traceback, exit 1)
- lock `running\channel_mail.lock` / `running\channel_telegram.lock` in the work dir (`channel.lock_file`)
- environment set by the tick: `VBKB_LOG_FILE`, `VBKB_DAEMON_LOCK`, `VBKB_DAEMON_CONFIG`

Config and secrets are read anew per cycle.

## Main flow: one watcher cycle

`vbkb/addons/questions/watcher.py` `cycle`:

```mermaid
flowchart TD
    A["tick starts daemon channel_<name>"] --> B["watcher.tasks: read config, module_directory, open ledger"]
    B -->|"add-on not in features.addons"| Z1["warning NOT_ENABLED, no cycle"]
    B --> C["cycle: _gaps (channel gaps, empty whitelist, invalid citation pattern)"]
    C -->|"gaps"| Z2["log RUNNING_NOT, abort before fetch"]
    C --> D["state.read_pointer from <channel>_read_pointer"]
    D -->|"none"| Z3["log NONE_MARK: create read pointer first"]
    D --> E["access.open(), channel.fetch(mark): all messages after mark"]
    E -->|"domain.Environment"| Z4["log FETCH_FAILED, abort, no deadline"]
    E --> F["for each Incoming in order: _a = attempt <channel>_message"]
    F --> G["_edit: settle message"]
    G -->|"answered / skipped / abandon / quiet"| H["state.read_pointer_set: new row"]
    H --> F
    G -->|"_Wait (environment within deadline)"| Z5["log WAIT, run ends here; rest waits"]
    G -->|"other error within deadline"| Z6["passes through: daemon_run logs Work aborted"]
    G -->|"deadline expired"| I["_abandon: optional 'not answerable' notice"]
    I --> H
    F -->|"all done"| S["log SUMMARY"]
```

A fetch that brings messages keeps the computer awake (`processes.awake_held`) until the cycle ends. A sleeping computer fetches nothing; wake times and the afterglow after a message (`times.afterglow_min`) are described in [service.md](service.md).

`_edit(run, open_, incoming)`, in this order:

1. `Type.WITHOUT_TEXT` / `Type.UNREADABLE` only log a line (`NO TEXT`, `UNREADABLE`) and continue (they fail the latch later because text/sender are empty).
2. **Latch b/c** `latch.authorized(sender, items, with_code=..., text=..., secret_code=...)`. Fails, or `Type.UNUSABLE` → `_unknown_remember` (Telegram text messages only) → `quiet` reason `latch`. No reply, ever.
3. **Remembered answer** `state.remember_answer(log_folder, channel, mark)`: if present for this mark, send it again (no second AI call). First `_blocked_since` checks its files with `send.blocked`: if one has been blocked since, the remembered answer is dropped, the log says `REMEMBERED PATH REFUSED` (warning) and the message is answered anew. While sending is off this is not checked: no file goes out then, but the old text does.
4. `Type.FETCH_ERROR` → raise `_NotAnswerable` (waits).
5. `Type.TOO_LONG` / `NOTHING_UNDERSTOOD` / `NOT_RETRIEVABLE` → fixed text `questions.texts.*`, sent with reason = type value.
6. **Cut question** `latch.question(text, questions.citation_pattern, secret_code)`: cut from the first line matching a pattern, remove secret code, collapse whitespace.
7. **Attachments** present and an `ATTACHMENTS` add-on loaded → `_attachments` → `AttachmentJob` to `mobile_upload.accept`; its text is the reply. `answer.AiNotReachable` → `_AiNotReachable`; any other `domain.Environment` is the file store → `_DriveNotAvailable`; `domain.UnitError` → `_ai_failed` as in step 10. If `incoming.forwarding`, append `questions.texts.forwarding_not_store`, also if no file was filed. Attachments without the add-on: ignored, message treated as question.
8. Empty question → `quiet` reason `none_question`.
9. **Selection** `send.selection(query, question)`: question starts with a number (`(\d{1,3})\.?` followed by whitespace/end) of a remembered list of this identifier, within `questions.send.selection_min` → that file, no AI.
10. Else **AI** `answer.answer(round, connector, question)`. `domain.Timeout` → `answer.hint_too_complex` sent with reason `timeout` (no retry). `domain.Environment` → `_AiNotReachable` (waits). `domain.UnitError` (the AI failed at this message itself, such as a question that is too long) → `_ai_failed`: `questions.texts.not_answerable` at once with reason `ai_failed`, no second attempt, log `AI FAILED` with the cause. `Answer.unusable` → the same text with reason `unusable`. With files in the answer and sending active → `send.plan(query, files)`; its text is appended after the AI text. With files and sending not active, `questions.sending_off` is appended instead.
11. Empty text → `quiet` reason `none_answer`.
12. `Type.LANGUAGE` (recognized voice) → prefix `questions.texts.understood` with `{text}`.
13. `_remember_and_send`: `state.answer_remember` (atomic) **before** sending, then `_send`.

`_send`: reads attachment bytes via `send.read` (`file_store.content_read`), calls `open_.answer(...)` (latch d). `domain.UnitError` (permanent reject) → forget answer, `skipped`. `domain.Environment` → `_SendFault` (waits). Success → `state.answer_forget`, `send.remark` (row per file into `questions_dispatch`, log `SENT`). Result: reason non-empty → `abandon` (hints count as given up), else `answered`.

## One message from arrival to answer

Mail, question with request for an original (demo project P-2026-014).

```mermaid
sequenceDiagram
    participant T as "tick (service process)"
    participant D as "daemon channel_mail (own process)"
    participant I as "IMAP server"
    participant L as "ledger"
    participant AI as "tasks.ai_call / AI connector"
    participant FS as "file store"
    participant S as "SMTP server"
    T->>D: start (lock free), env VBKB_LOG_FILE, VBKB_DAEMON_LOCK, VBKB_DAEMON_CONFIG
    D->>D: daemon_run.execute takes lock running/channel_mail.lock
    D->>L: state.read_pointer(mail_read_pointer)
    D->>I: login, SELECT folder readonly, UID SEARCH after pointer
    I-->>D: UID FETCH BODY.PEEK[] (nothing marked read)
    D->>D: imap_mailbox.split, Incoming(mark "UID:validity:arrival")
    D->>L: attempt mail_message (unit mark) opened
    D->>D: latch.authorized (whitelist + GEHEIMCODE in text)
    D->>D: latch.question (cut citation, remove code)
    D->>AI: inquiry: task type inquiry, category request, ai.deadline_s = questions.answer_time_s
    AI-->>D: === files with file: Projects/P-2026-014 .../02 Quotation/Q26-0087 Rev B Quotation Grand Spa Hotel.docx, === answer with text
    D->>FS: send.plan: rel_path_check, places of the way, blocked, file_under, size limit
    D->>L: today_send count in questions_dispatch vs questions.send.per_day
    D->>D: state.answer_remember (questions/answer_mail.json)
    D->>FS: send.read (content_read)
    D->>S: channel.answer -> latch d -> mail_dispatch.answer_send "Re: subject"
    D->>D: state.answer_forget
    D->>L: questions_dispatch row (channel, identifier, path, checksum, time)
    D->>L: attempt closed OK, new row mail_read_pointer
    D->>D: log SUMMARY, daemon_run writes End, release lock
```

## Latches (who may ask, where replies go)

`vbkb/addons/questions/latch.py`, `vbkb/addons/questions/channel.py`:

- **Identifier** normalization: `latch.identifier` = `strip().lower()`. Mail sender: `latch.sender` takes the address from the `From` field. Telegram: the chat id as text.
- **Latch b (whitelist)**: `<channel>.whitelist`, list of `{identifier, name}`. Empty identifier never authorized; empty list lets nobody through (and the watcher reports it as a gap).
- **Latch c (secret code)**: mail only (`Access.with_code=True`). Secret `GEHEIMCODE` must appear verbatim anywhere in the text (subject not passed). No code set → nobody authorized. Telegram: no code.
- **Latch d (reply target)**: `Channel.answer` is `@final`; compares normalized target with the identifiers the channel got at construction; otherwise `TargetNotAllowed`, nothing sent. The import check forbids other classes defining `answer` (`GATE_METHODS`). Channels implement only `_send` / `_send_with_attachment`.
- Unauthorized senders get no reply and no notice.

## Channel: mail

`vbkb/addons/mail/channel.py`, `vbkb/addons/mail/imap_mailbox.py`:

- IMAP: `IMAP4_SSL` only (no STARTTLS), default cert check, timeout `mail.imap.deadline_s`. Folder `mail.imap.folder` selected `readonly`; fetch `(UID INTERNALDATE BODY.PEEK[])`. Never moves, flags, deletes. Any failure, also an invalid server name or a login name, password or folder with other than ASCII characters (the message never contains the value) → `MailboxError` (`domain.Environment`) → cycle ends `FETCH_FAILED`, no deadline.
- **Read pointer** `Mark` text `"UID:validity:arrival"` (`_MARK = (\d+):(\d*):(\d*)`). Read by UID (`uid_to`). If UIDVALIDITY changed: continue by arrival time (`uid_since`, warning `NEW_NUMBERED`), or by UID if pointer has no arrival time (warning `NEW_NUMBERED_WITHOUT_TIME`). Any other form → `ValueError` (`MARK_UNREADABLE`), not guessed. A mail without INTERNALDATE inherits the predecessor's.
- **Text** (`split`): first `text/plain` part of a multipart (HTML-only → no text); a single-part text mail is its content (HTML as source text); single PDF/image/forwarded mail → no text. Unknown charset → UTF-8 with replacement. Split error → `Type.UNREADABLE`, empty sender. No text → `Type.WITHOUT_TEXT`.
- **Attachments**: `iter_attachments()`; nameless → `attachment_<n>`; inline images in `multipart/related` with Content-ID skipped; `multipart/signed` → only signed payload; attached mail → raw bytes as `<subject>.eml`, plus its own attachments one level deep. Stored with `watcher.file_put` into a `TemporaryDirectory` that lives as long as the opened channel.
- **Forwarding**: subject starts with a `mail.forwarding_prefix` entry (casefold) and no `.eml`/`.msg` attachment → `Incoming.forwarding=True`.
- **Reply**: `mail_dispatch.answer_send` via SMTP SSL (`mail.smtp.*`, password `SMTP_PASS`), subject `answer_subject` = `"Re: "` + subject (not doubled), reference = `Message-ID`. Sender `mail.smtp.sender` or login. `mail_dispatch.RecipientReject` → `domain.UnitError` (skipped). Originals as attachments, size limit `mail.attachment_mb`.
- Setup gaps (`channel.gaps`): `mail.imap.host`, `mail.imap.user`, `mail.smtp.host`, `mail.smtp.user`, whitelist entries without identifier, secrets `IMAP_PASS`, `SMTP_PASS`, `GEHEIMCODE` (names only, never values). `remember_unknown=False`.

## Channel: Telegram

`vbkb/addons/telegram/channel.py`, `bot.py`, `language.py`:

- **Bot**: HTTPS only to `https://api.telegram.org`, one request per call, timeout `telegram.deadline_s`. Key `TELEGRAM_TOKEN`: one with a sign no key has (`KEY_SIGNS`) is not sent at all; every piece of it from `PART` = 6 signs on is erased (`***`) from every error text. Failure → `TelegramError(status)` (`domain.Environment`).
- **Fetch**: `getUpdates` limit 100, `timeout 0`, confirms nothing. **Confirm** (`_done_confirm`) inside `fetch`: everything below the smallest new update number (or all seen if none new) — i.e. only what earlier cycles already settled.
- **Read pointer** `Mark` text `"number:send_time"` (`_MARK = (\d+):(\d*)`), start `"0:"`. `is_new`: by `(send_time, number)`; without send time only by number. Detects restarted numbering (warning `NEW_BEGIN`). New updates sorted by send time, then number.
- **What counts**: only `chat.type == "private"`. Text from anyone (latch decides). Voice / document / photo only from whitelisted senders; everything else (group, edited, sticker, location, files of unknown senders) → `Type.UNUSABLE`, nothing downloaded.
- **Files**: document by its name, photo largest edition as `photo_<number>.jpg`; caption is the text. `getFile` HTTP 400/404 → `NOT_RETRIEVABLE`; other error → `FETCH_ERROR` (waits).
- **Voice** (all recognized during fetch, before first answer): `duration > telegram.language.max_duration_s` → `TOO_LONG` (no download); 400/404 → `NOT_RETRIEVABLE`; recognition via `language.Detect` (`faster-whisper`, extra `[telegram]`, `device="cpu"`, model loaded lazily once per run, `language`, `beam_size`, `vad_filter` from `telegram.language.*`). Empty → `NOTHING_UNDERSTOOD`; any `DetectError` incl. `SpeechRecognitionMissing` → `FETCH_ERROR`. Success → `Type.LANGUAGE`.
- **Reply**: `sendMessage` in pieces ≤ 4096 chars (`bot.pieces`), then each original via `sendDocument`. HTTP 400/403 → `domain.UnitError` (skipped); else environment.
- **Remember list** (`remember_unknown=True`): unknown text senders → `questions/unknown_telegram.json`; onboarding: `telegram-look-up` then `release telegram <id> <name>`.
- Setup gaps: whitelist entries without identifier, `TELEGRAM_TOKEN`.

## Answer by AI

`vbkb/addons/questions/answer.py`:

- Job from `questions.job` (default `wording.JOB`), placeholders `{question}`, `{company}` (`company.name`), `{memory}` (`machine.memory`), `{language}` ("Answer in <language>."), replaced in one regex pass. Missing `{question}` → appended `"\n\nQuestion: ..."`. The answer form (`answer_lines.text_section`, `wording.ANSWER_RULES`) is always appended last, not part of the setting; it says that it applies even if the text above asks for another form. `questions.check` warns if `questions.job` still names `JSON` or `"files"`.
- The answer form asks for each requested document with its path as the memory shows it (folder of the case from the memory root, then the path of the original as in the document index), never the data server path `folder_path`. The program checks the files after the answer and tells the sender itself, so the AI writes nothing about an attachment.
- The default job limits the answer to the memory and names dossiers, project pages and project notes, not the full-text sheets. A case without a dossier (not prepared yet, or before the cutoff date `ai.legacy_prepare_from`, see [ai-round.md](ai-round.md)) has only its full texts, the document index, the notes and a case page without sections there.
- Call only via `tasks.ai_call.call`, task type `inquiry`, `domain.AiCategory.REQUEST`, no dossier; settings proxy `_WithAnswerTime` overrides `ai.deadline_s` with `questions.answer_time_s`. Connector details: [ai-connector-claude.md](ai-connector-claude.md).
- Error rule: not an answer / error type `ENVIRONMENT` or `QUOTA` / no connector → `answer.AiNotReachable`, a `domain.Environment` of its own, so that a drive can be told apart (this includes a refusal by `may_launch`, which also hits category `request` when a provider limit rejects or is full, or a budget is used up: the message waits for `questions.deadline_ai_min`, then `not_answerable`, for an upload `ai_not_filed`); error after answer time elapsed → `domain.Timeout`; else `domain.UnitError`.
- `read` (`answer_lines.read_text`, rest via `read_blocks`): lines `file: <path>` in the block `=== files`, free text below `=== answer` up to the next known head or `=== end`. No format line at all → whole text, no files. `=== end` missing → text counts as it is. Nothing repaired. JSON object (brace plus quoted key) in text or path, or format lines without readable content → `Answer.unusable`: never sent, `questions.texts.not_answerable` at once.

## Sending originals

`vbkb/addons/questions/send.py`. Active only if `questions.send.enabled` and channel has `attachment_mb` (`send.active`); otherwise nothing is searched, and an answer that names files gets the line `questions.sending_off`.

- `rel_path_check`: refuses `empty`, `absolute` (incl. leading `\` or `/`, UNC), `outside` (drive), `up` (`..`). Non-empty refusals log `PATH REFUSED` as warning (security).
- **Places of a way** (`_candidates`, `_places`): the AI sees memory paths and server paths and may mix them. In front may stand the folder of the memory, the dossier folder or type of a source, or the last parts of the path of a volume. The way is tried from each volume and from the root of its drive or share, and as a way in the memory:
  - dossier: the place from its `key.json` (`dossier_key.read`); if that lies under no volume of the source (the drive has changed), `folder_name` under each volume of the source. A way with the dossier folder in front means only this place, if it has a usable one; if no file is there and the memory folder stood in front, the way also counts as written.
  - free folders (source without dossier folder): the name of a further volume in front, and loose files (`dossier_assignment.loose_name`).

  All readings count; different files give the list. An unreadable memory is `domain.Environment`.
- At each place: it must lie under its volume, then `blocked`, then accepted only if `file_store.file_under(volume, path)`, then the size: too large (> `attachment_mb` × 1,000,000) → refused. Under Windows a path with a colon has no candidate.
- **`blocked(round, path)`: what reading in leaves out never goes out.** A folder above the file hits `exclude` of its source or `storage.blocklist` (`name_rule.checker`, the check of reading in), or the file name is in `read.ignore_file_names` or that of an Office lock file (`file_store.ignored`). Files in the program's own folders on a volume (memory, inbox …) never go out either. A volume that is gone holds up the originals of the others only if a person has locked or excluded something, or if an own folder lies on it. The path as written and the resolved one both count (`file_store.folders_to`). If a volume has locks by folder identifier and a folder does not show its own, it counts as blocked. Which cases are read at all (`without_number`, `only_known`, `starting_at_year`) is no block.
- **Deepest volume:** only the blocks of the deepest volume that contains the file count (of all, if several are the same folder). So a block does not apply to a folder below it that is entered as a source of its own; that one needs its own block.
- A blocked file is answered like a missing one (`questions.reason.missing`) and is not looked up, so nobody can tell whether it exists; only the log has `PATH REFUSED … : blocked` (warning). If the same path is free on another volume, that file goes out. The check runs again for a number from a list and for a remembered answer; a new block applies from the next cycle on.
- One hit → `_one`: check `today_send` against `questions.send.per_day` (count from `questions_dispatch`, calendar day); text `questions.hit` names name, date, case folder. Several → `_list`: numbered list, `state.selection_remember` → `questions/selection_<channel>.json`. None → list of searched volumes and reasons. If only some paths bring nothing, the block `questions.partly` with path and reason follows the hit or the list (`_partly`).
- Unreachable volume/file (as soon as any volume has blocks: any volume) or unreadable memory → `domain.Environment` → `_DriveNotAvailable` (deadline `questions.deadline_drive_min`, then fixed text `questions.texts.drive_unavailable`).

## Mobile upload

`vbkb/addons/mobile_upload/intake.py` `accept`:

```mermaid
flowchart TD
    A["AttachmentJob from watcher"] --> B{"identifier in mobile_upload.locked?"}
    B -->|"yes"| R1["reply mobile_upload.locked, log LOCKED, no AI"]
    B -->|"no"| C["file_check.reason per file"]
    C -->|"refused"| R2["line 'Not filed: name - reason'"]
    C -->|"ok"| D{"today_store >= mobile_upload.per_day?"}
    D -->|"yes"| R3["all refused: upper_limit"]
    D -->|"no"| E["answer.inquiry with wording.JOB: target folder as line folder:"]
    E -->|"Timeout"| R4["all refused: too_long"]
    E -->|"AiNotReachable"| W["passes up: watcher waits deadline_ai_min, then texts.ai_not_filed"]
    E -->|"UnitError"| X["passes up: watcher replies texts.ai_not_filed (ai_failed)"]
    E --> F["_target: path check + _hits under all volumes"]
    F -->|"volume not readable"| V["passes up: watcher waits deadline_drive_min, then texts.drive_not_filed"]
    F -->|"no folder named, path invalid, folder missing"| R5["all refused"]
    F -->|"several places, message names not exactly one"| R6["all refused: several_folders names the places"]
    F -->|"one place"| G["per file: attempt mobile_upload_storage, file_store.store (never overwrite)"]
    G --> H["line 'Filed: full path', log STORED"]
```

- `file_check.reason`: never macro Office (`MACRO_EXTENSIONS`, `vbaProject.bin` inside Zip, `_VBA_PROJECT`/`Macros` in OLE compound), never executables (`EXECUTABLE` extensions or `MZ` header); extension required and in `mobile_upload.file_type`; size ≤ `mobile_upload.max_mb` MB. ZIP never unpacked (only the directory read). No virus check.
- AI job (`wording.JOB`) points at `_Folder_Directory.txt` (`web_folder.FOLDER_DIRECTORY`) in the memory; reply block `=== target` with one line `folder: <relative folder>` and `=== end`; empty `folder:` = no certain fit. `_folder`: missing `=== end`, a second folder, a damaged block or a misplaced line = no target named. A folder is never created.
- **Path check** (`_target`): `_from_volume` turns a full path under a volume into the way from the deepest such volume; then `send.rel_path_check` as for sending (another absolute path, a drive, `..` → refused, warning `TARGET REFUSED`).
- **Places** (`_hits`): the way is looked for under every volume, from the volume and from the root of its drive or share; the way of each folder found, counted from its volume, is tried under all volumes too. A folder reached over several volumes counts once. A full path the AI named that leads to none of the places gives "folder missing", not the same way on another drive. If the way is found nowhere and is not blocked, and a place from the memory stands in front (type, dossier folder, end of a volume path: `send.behind_known_places`), the rest must exist at the place named; then it counts under all volumes (`_behind_place`).
- **Several places** (`_meant`): the message text decides, never the AI, also if it names a drive (mail: the cut body, not the subject). A full path copied into the text counts first; otherwise a folder or drive name that only one place has (whole words, without case and umlaut form; single letters, addresses and the parts of a date do not count). The list of places or drives quoted from an earlier reply is dropped (`_without_quote`). Not exactly one → nothing is stored (`mobile_upload.reason.several_folders`). A single place needs no mention.
- **Blocked folders** (`mobile_upload.blocked_folders`): on (default), the blocks of reading in do not count for the target (the folder directory leaves locked and excluded folders out all the same, see [ingest.md](ingest.md)). Off, a place where `send.blocked` hits is not looked up and is never used: log `TARGET REFUSED … blocked`; if the message names it, or no other place is left, the reply is that the folder does not exist. Whatever the switch says, the program's own folders (memory, inbox, work and log folder, also under another name and with everything below them) are never a target: same reply, same log line. If it cannot be told whether the target lies in one of them, because a server does not answer, the message waits as with a missing drive (an inbox outside the memory whose server is gone counts by its path alone). Both are asked again right before storing.
- **Unreadable volume:** every volume is searched, so one that cannot be read raises `domain.Environment` and nothing is stored, also not on the others. The watcher takes it for `_DriveNotAvailable`: the message waits `questions.deadline_drive_min`, then `questions.texts.drive_not_filed`.
- Store: `file_store.store(file, folder/file.name, root=volume.path)`. `TargetPresent` → `present`; `Forbidden` → `forbidden`; `NotWritable` → `write_permission`. Each failure is a reply line, not a wait.
- Upper limit counted from successful `mobile_upload_storage` attempts (`intake.today_store`) per channel and identifier; it is also re-applied per file while storing a batch (rest refused `upper_limit`). Refused files (file check) do not stop the others; one target folder serves all accepted files of a message.
- Reply lines (catalog, en): `Filed: {path}` / `Not filed: {name} — {reason}`; de: `Abgelegt: {path}` / `Nicht abgelegt: {name} — {reason}`.

**Undo** (`vbkb/addons/mobile_upload/undo.py`, via `vbkb storage-take-back <identifier> --since YYYY-MM-DD|YYYY-MM-DDThh:mm[:ss]`): first enters the identifier in `mobile_upload.locked` (`write.set_values`, reason `REASON_LOCK`), then for each successful storage of that identifier (all channels) with attempt start ≥ since: unchanged checksum → `file_store.remove` into `<log folder>\mobile_upload\quarantine\<%Y-%m-%d_%H%M%S>\` (on name clash into subfolder `<attempt id>`); changed → listed only; missing → listed only.

## Locks, files and ledger tables touched

| Item | Location / name | Writer |
|---|---|---|
| Daemon lock | `<work dir>\running\channel_<channel>.lock` | `daemon_run.execute`, CLI commands |
| Daemon log | `<log folder>\_channel_<channel>.log` | tick (`Start`), watcher lines, `daemon_run` (`End`) |
| Read pointer | ledger table `<channel>_read_pointer` (youngest row counts; new row per settled message) | `state.read_pointer_set` |
| Message attempts | add-on type `<channel>_message`, unit field `mark`, no dossier | `watcher._a` via `tasks.attempt` |
| Dispatch log | ledger table `questions_dispatch` | `send.remark` |
| Storage attempts | add-on type `mobile_upload_storage` | `intake._a` |
| Remembered answer | `<log folder>\questions\answer_<channel>.json` `{"mark","answer","reason"?,"files"?}` | written before send, deleted after send or abandon |
| Selection | `<log folder>\questions\selection_<channel>.json` `{"<identifier>": {"time","files"}}` | `send._list` |
| Remember list | `<log folder>\questions\unknown_<channel>.json` `[{identifier,name,last,count}]`, max 50 | Telegram only |
| Quarantine | `<log folder>\mobile_upload\quarantine\<time>\` | `undo` |
| Intermediate folder | OS temp dir per opened channel | `watcher.file_put` (subfolder `<mark>_<n>`, name via `secure_name`) |

Broken JSON in the state folder counts as missing. Ledger details: [data-and-storage.md](data-and-storage.md).

## Settings that steer it

| Key | Default | Effect |
|---|---|---|
| `questions.job` | `wording.JOB` | AI job template, without the answer form |
| `questions.answer_time_s` | 180 | AI deadline per question (also mobile upload) |
| `questions.deadline_ai_min` | 5 | wait while AI unreachable |
| `questions.deadline_drive_min` | 5 | wait while file store unreachable (sending and filing) |
| `questions.deadline_blockade_min` | 60 | wait for send faults, fetch errors, other errors |
| `questions.texts.{timeout,not_answerable,too_long,nothing_understood,not_retrievable,understood,forwarding_not_store}` | `""` = catalog text of configured language | fixed replies |
| `questions.citation_pattern` | from `texts/<lang>.py` `DEFAULTS` | quote cut regexes, one line each |
| `questions.send.enabled` / `.per_day` / `.selection_min` | true / 20 / 30 | originals (`per_day` 0 = no file is sent; `selection_min` in minutes) |
| `machine.admin_idle_min` (core) | 30 | minutes without use after which `vbkb admin` closes |
| `times.daemon_s` | 60 | interval at which the tick starts the channel daemons |
| `times.afterglow_min` | 15 | energy saving mode (Linux: always): the computer stays awake this long after an addon attempt ends, see [service.md](service.md) |
| `mail.whitelist`, `mail.imap.{host,user,port=993,folder=INBOX,deadline_s=30}`, `mail.smtp.{host,user,port=465,sender,deadline_s=30}`, `mail.attachment_mb=20`, `mail.forwarding_prefix=["WG:","Fwd:","FW:","Wtr:","TR:"]` | | mail channel |
| `telegram.whitelist`, `telegram.deadline_s=30`, `telegram.language.{max_duration_s=40,language=de,model=large-v3-turbo,beam=5,pause_detect=true}`, `telegram.attachment_mb=50` | | Telegram channel |
| `mobile_upload.file_type` (default pdf, doc, docx, xls, xlsx, ppt, pptx, jpg, jpeg, png, gif, tif, tiff, bmp, webp, heic, dwg, dxf, zip, eml, msg), `.max_mb=50`, `.per_day=50` (0 = every file refused), `.blocked_folders=true`, `.locked=[]` | | upload |

Secrets (secrets file via `secret_store`): `IMAP_PASS`, `SMTP_PASS`, `GEHEIMCODE`, `TELEGRAM_TOKEN`. Generated references: `vbkb/addons/*/config_reference.json` (do not edit by hand).

## Failure behavior

| Situation | Exception class in watcher | Deadline key | After deadline |
|---|---|---|---|
| Fetch of whole inbox fails | – | none | cycle ends `FETCH_FAILED`, retried next tick |
| AI unreachable / quota | `_AiNotReachable` | `questions.deadline_ai_min` | question: `questions.texts.not_answerable`; upload: fixed `questions.texts.ai_not_filed`; `abandon` |
| File store or memory unreachable (send); file store unreachable (upload) | `_DriveNotAvailable` | `questions.deadline_drive_min` | fixed `questions.texts.drive_unavailable`; upload: fixed `questions.texts.drive_not_filed` |
| Message not fetchable / not recognized (`FETCH_ERROR`) | `_NotAnswerable` | `questions.deadline_blockade_min` | `not_answerable` |
| Send fault (network, server) | `_SendFault` | `questions.deadline_blockade_min` | abandoned silently, reason `dispatch_permanent` |
| Permanent recipient reject | `domain.UnitError` in `_send` | – | `skipped` immediately |
| AI too slow | `domain.Timeout` | – | hint `questions.texts.timeout` (`{minutes}`), no retry |
| AI answer unusable (JSON, format lines without content) | none (`Answer.unusable`) | – | `not_answerable` at once, reason `unusable`, no retry |
| AI failed at this message itself (question or upload) | `domain.UnitError` from the AI call | – | `not_answerable` (upload: `ai_not_filed`) at once, reason `ai_failed`, no retry, log `AI FAILED` |
| Any other error | passes through | `questions.deadline_blockade_min` | abandoned silently, reason `error` |

Deadline start = first failed attempt of this mark since its last success (`state.deadline_begin` → `rules.tally_rule.first_one_fail`). While waiting, the read pointer stays; this message and all later ones wait (log `WAIT`). The deadline of a later message starts only with its own first attempt, after the one before it is settled; with the AI blocked, the messages are given up one after the other, each after its own deadline. An unexpected error inside the deadline aborts the daemon (`Work aborted` + traceback); the tick restarts it next time. Daemon outages are reported by the tick; see [faults-and-alerts.md](faults-and-alerts.md). Nothing in these add-ons writes to the `system` log.

Log line formats (English, fixed) are in `vbkb/addons/questions/wording.py` (`SUMMARY`, `QUIET`, `ABANDONED`, `SKIPPED`, `AI FAILED`, `REMEMBERED`, `REMEMBERED PATH REFUSED`, `WAIT`, `SENT`, `PATH REFUSED`, `SELECTION`, `UPPER LIMIT`), `mail/wording.py`, `telegram/wording.py`, `mobile_upload/wording.py` (`STORED`, `NOT STORED`, `LOCKED`, `TARGET REFUSED`).

## Where to change what

| File | Responsibility |
|---|---|
| `vbkb/addons/questions/__init__.py` | setting keys and defaults, `questions_dispatch`, `check`, `setting_text` |
| `vbkb/addons/questions/watcher.py` | cycle, message types (`Type`), `Incoming`, `Access`, error/deadline rule, `secure_name`, `file_put`, `create_read_pointer` |
| `vbkb/addons/questions/latch.py` | whitelist, secret code, question cutting |
| `vbkb/addons/questions/channel.py` | channel interface, latch d (`answer`) |
| `vbkb/addons/questions/answer.py` | AI job with answer form, call, reading the lines, "too complex" text |
| `vbkb/addons/questions/send.py` | path checks, blocked folders and names, search under volumes, selection, per-day limit, dispatch log |
| `vbkb/addons/questions/state.py` | read pointer, deadlines, JSON state files |
| `vbkb/addons/<name>/__init__.py` `ADMIN_PAGE` | page of each add-on in the admin interface; the rest is in `vbkb/cli/admin/` ([admin-interface.md](admin-interface.md)) |
| `vbkb/addons/questions/wording.py`, `texts/*.py` | job default, log lines; reply texts per language |
| `vbkb/addons/mail/channel.py` | mail access, read pointer form, attachments, forwarding, reply |
| `vbkb/addons/mail/imap_mailbox.py` | IMAP connection, read-only fetch, MIME split |
| `vbkb/addons/mail/cli.py` | `mail-check`, `mail-read-pointer` |
| `vbkb/addons/telegram/channel.py` | Telegram access, read pointer, what counts, files, voice, reply |
| `vbkb/addons/telegram/bot.py` | HTTP calls, pieces, key erasure |
| `vbkb/addons/telegram/language.py` | speech recognition |
| `vbkb/addons/telegram/cli.py` | check, read pointer, look-up, release |
| `vbkb/addons/mobile_upload/intake.py` | accept flow, AI target, choice among several places, storing |
| `vbkb/addons/mobile_upload/file_check.py` | file type, macro, executable, size rules |
| `vbkb/addons/mobile_upload/undo.py`, `cli.py` | take-back and quarantine |

A new channel: subclass `questions.channel.Channel` (`fetch`, `newest_mark`, `_send`, optional `_send_with_attachment`), provide `access(round, secrets_file) -> watcher.Access`, export `NEED`, `ADDON_TYPES = (state.message_type(name),)`, `TABLES = (state.read_pointer_table(name),)`, `daemons`, and a daemon module calling `watcher.run`. Channel name must match `[a-z][a-z0-9_]*`.

## Related docs

- [overview.md](overview.md) — overall flow
- [service.md](service.md) — service, tick, add-on daemons
- [config-and-addons.md](config-and-addons.md) — config, settings, extension point, `vbkb check`
- [admin-interface.md](admin-interface.md) — `vbkb admin`: pages, passwords, actions, unknown senders
- [ai-connector-claude.md](ai-connector-claude.md) — the AI connector behind `tasks.ai_call`
- [data-and-storage.md](data-and-storage.md) — ledger, attempts, add-on tables, file store
- [faults-and-alerts.md](faults-and-alerts.md) — daemon outages, faults
- [requests.md](requests.md) — inbox requests (other request path)
