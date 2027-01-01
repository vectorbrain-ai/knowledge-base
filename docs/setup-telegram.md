# Setting up questions by Telegram

The `telegram` add-on lets released employees send the scan computer a question as a text or voice message to a Telegram bot. The service asks the AI against the memory and answers in the same chat, optionally with the original file attached. A second add-on, `mobile_upload` (last section), also files documents and photos sent this way into the file store.

What the employees do with it is described in [user-guide-telegram.de.md](user-guide-telegram.de.md); it is not repeated here. *Employees* below means whoever may ask: in a company its staff, at home perhaps just you.

## Prerequisites

- **A Telegram bot and its token.** You create the bot yourself with Telegram's own bot service (BotFather); it gives you the token. Keep the token like a password.
- **Outgoing HTTPS** from the scan computer to `api.telegram.org`. The add-on never talks to anything else on the Telegram side, and nothing has to be reachable from outside.
- **The add-on `questions`** must be switched on together with `telegram`; `telegram` does nothing without it.
- **The service running and the scan computer awake.** In energy saving mode a message that arrives while the computer sleeps is answered after it wakes (`vbkb wake-times` shows when). Telegram keeps messages for a bot for at most 24 hours; if the computer sleeps longer, older ones are lost.
- **For voice messages:** the speech recognition library (faster-whisper), installed with the extra `telegram`:

  ```sh
  uv sync --frozen --extra telegram
  ```

  If you installed vbkb without it, `vbkb check` reports a fault ("speech recognition not installed"). Text messages work regardless; voice messages then stay unanswered until the deadline (`questions.deadline_blockade_min`) and the sender gets the "could not be answered" notice. The model (`telegram.language.model`) is loaded the first time a voice message arrives in a run, not at start; whether it has to be fetched from the internet first is decided by the library, not by vbkb.
- **The secrets file** (`machine.secrets_file`) for the token, see [Secrets](tinkerers-guide.md).

## Way 1: admin interface

The admin interface covers everything in this guide except the take-back after a lost phone. The labels are in the language of the installation; the English ones are used below. More on it: [admin-interface.md](ai/admin-interface.md).

1. **Start it:** `vbkb admin`, on Windows a double-click on `vbkb_admin.cmd`. It opens in the browser, is reachable only on the scan computer itself and closes with its button ("Close the administration"), with Ctrl+C in its window, or after `machine.admin_idle_min` minutes without use (default 30). On a server without a browser: `ssh -L 8765:127.0.0.1:8765 <user>@<host>`, then `vbkb admin --no-browser --port 8765` there and open the address it prints on your own computer.
2. **Enter the file for the passwords** if there is none yet: page "Computer and folders", section "Further locations", field "File with passwords" (`machine.secrets_file`), a path outside the config folder. Without a saved entry the token cannot be set.
3. **Switch the add-on on:** open the page "Telegram" (area "On the road") and use the switch at its top. "Questions and answers" (`questions`) switches itself on with it. Adjust the other values if you need to (see [Settings](#settings)); some appear only with the switch "Advanced".
4. **Save:** "Review and save" shows old and new values and asks for a reason; then "Save". If the config has changed in the meantime, nothing is saved; "Reload and keep my changes" takes your entries along.
5. **Set the token:** section "Connection", field "Key of the bot" (`TELEGRAM_TOKEN`), then "Set". That saves at once, without "Review and save". The value is only written to the secrets file and never shown; the page then says "set".
6. **Check the connection:** press "Check connection" in the section "Check and start". It asks the bot for its name and reads nothing. A rejected token is reported as such.
7. **Release the first person** (at least one has to be on the list before the read pointer can be created):
   1. The person opens the bot and sends it a **text message** (nothing else is noticed from unknown senders).
   2. In the section "Who may ask" press "Look in Telegram". "Unknown senders" lists each sender with identifier, name and when it was last seen. The look-up only reads; it never answers and confirms nothing.
   3. Check the name against the person, then press "Release" in that row. The name field is prefilled with the Telegram name; change it if you like (it is for people only). The sender is on the whitelist ("People allowed") from the next run and removed from the table.
8. **Create the read pointer:** press "Create read pointer" and confirm the question with "Yes". Everything that reached the bot before this moment is **never answered**; the service only handles what comes after the pointer. Without a pointer nothing is fetched (`vbkb check` reports it). If one exists already, nothing happens. "Create read pointer anew" starts again at the newest message, so questions received since the last run stay unanswered.

Everyone else is released later as in step 7. The service answers with a delay: it starts the watcher at most once per `times.daemon_s` (default 60 seconds). A new release or a question therefore takes about a minute to take effect.

## Way 2: settings file and commands

The same without the admin interface. Switch the add-on on and release the first person in the config:

```json
"features": { "addons": ["questions", "telegram"] },
"telegram": { "whitelist": [{ "identifier": "123456789", "name": "Me" }] }
```

The identifier is the numeric chat id as text. Put the token into the secrets file, one line per secret:

```
# vbkb secrets
TELEGRAM_TOKEN=…
```

Then:

| Step | Command | What it does |
|---|---|---|
| Check | `vbkb telegram-check` | Asks the bot for its name (`getMe`). Needs only the token; reads and confirms nothing. Reports "key rejected" if Telegram refuses the token. |
| Read pointer | `vbkb telegram-read-pointer [--new]` | Sets the pointer at the newest message at the bot (or at the beginning if there is none). Everything received before stays unanswered. An existing pointer stays unless you pass `--new`. |
| Look up | `vbkb telegram-look-up` | Lists everyone who wrote a text message and is not on the whitelist: one line per identifier with name, and writes them to the remember list. Needs only the token (also with an empty whitelist). Answers nothing, confirms nothing. |
| Release | `vbkb release telegram <identifier> <name>` | Appends `{identifier, name}` to `telegram.whitelist` and takes the identifier from the remember list. The identifier must be digits only; a name is required. Already listed: no second entry. |

Afterwards run `vbkb check`; it names what is still missing (a whitelist entry without identifier, the token, an empty whitelist, the read pointer, the speech recognition) and warns if a `questions.job` of your own still asks for JSON or names `"files"`. The commands (except `telegram-check`) take the lock of the service; if the watcher is just working they end with a hint, and you try again in a minute. The name shown by the look-up is the `@username` if the person has one, otherwise first and last name; the identifier is what counts.

## Settings

All keys sit in the config; the admin interface offers them on the page "Telegram", those common to all channels on the page "Questions and answers". Explanations of every key are in `vbkb/addons/telegram/config_reference.json`.

| Key | Default | Meaning |
|---|---|---|
| `telegram.whitelist` | `[]` | Released senders: `identifier` (digits, as text) and `name`. Required. |
| `telegram.deadline_s` | 30 | Time limit of each call to Telegram, in seconds |
| `telegram.language.max_duration_s` | 40 | Longest voice message that is evaluated; longer ones are not downloaded and get the "too long" notice |
| `telegram.language.language` | `de` | Language of the recognition (fixed, no automatic detection) |
| `telegram.language.model` | `large-v3-turbo` | Model of the speech recognition (runs on the processor) |
| `telegram.language.beam` | 5 | Search width of the recognition |
| `telegram.language.pause_detect` | `true` | Pause detection; prevents invented text during silence |
| `telegram.attachment_mb` | 50 | Largest original that is sent back (1 MB = 1,000,000 bytes); Telegram accepts at most 50 MB from bots |

Sending originals is common to all channels:

| Key | Default | Meaning |
|---|---|---|
| `questions.send.enabled` | `true` | Off: text answers only |
| `questions.send.per_day` | 20 | Files per person and day |
| `questions.send.selection_min` | 30 | Minutes during which answering with a number picks a file from a list of hits |

**Not sent** is what is excluded from reading in: files in folders under `exclude` of a source or on the blocklist (`storage.blocklist`), and file names in `read.ignore_file_names`. The answer is the same as for a file that does not exist; only the log says `PATH REFUSED … : blocked`. A new block applies from the next run of the watcher on. **A block does not reach into a folder below it that is entered as a source of its own:** there the block has to be entered again.

Waiting times when something is unreachable (`questions.deadline_ai_min`, `questions.deadline_drive_min`, `questions.deadline_blockade_min`) and the fixed reply texts (`questions.texts.*`, empty = text of the configured language) are described in the questions reference. `questions.answer_time_s` (default 180) limits the AI time per question, after which the sender is told to ask more narrowly.

## Testing end to end

1. `vbkb check` shows no fault; `vbkb telegram-check` names the bot.
2. Release yourself as described above.
3. Send the bot a question as a text message from your own account, naming the case, e.g. "Who is the contact person for order P-2026-014?".
4. Wait a minute or two. The answer arrives in the same chat. Voice messages work the same; the answer starts with the recognized text.
5. Where to look: the log `_channel_telegram.log` in the log folder (the service writes `Start`, the watcher its summary and the waiting or refusal lines, `End` at the close). A line `AI FAILED mark=…` means the AI failed at this very message: the sender gets "could not be answered" at once and it is not tried again. A crash is logged as `Work aborted` with the trace; the next tick restarts the watcher.

Answers come mainly from the dossiers and project pages. A case that has no dossier (not prepared by the AI yet, or old and before the cutoff date `ai.legacy_prepare_from`) may get a thin answer or none.

What silence means: a sender who is not on the whitelist gets **no reply, ever**, not even an error. The same holds for group chats, edited messages, stickers, locations, and for voice messages, documents and photos from unknown senders (nothing is downloaded). If a released person gets no answer, first check the whitelist entry (identifier is the chat id, digits only), then the read pointer, then the log.

## Removing an employee

Delete the entry from `telegram.whitelist` — in the admin interface on the page "Telegram" under "People allowed" ("Remove entry", then "Review and save"), or in the config file. From the next run on the person gets no reply. The code has no separate command for this; `vbkb release` only adds.

## Filing from the road (`mobile_upload`)

With `mobile_upload` switched on, released senders can send a document or photo with a caption saying where it belongs ("file this as a contract under order P-2026-014"); the AI picks an existing folder of the file store and the file goes there. It is the only part of vbkb that writes into the file store.

**Where a file goes**

- **The same folder exists more than once** (for example on two drives): the caption decides, not the AI. Name the drive, or a folder above that only one of the places has, or the full path. If the caption does not point to exactly one place, nothing is stored; the answer lists the places, and you send the file again with the place in the caption.
- A **full path** under one of your drives may be named.
- **A drive is not reachable:** nothing is filed, also not on the other drives. The message waits `questions.deadline_drive_min` minutes (default 5), then the sender is told that nothing was filed and has to send it again.

**Setting it up**

1. **Write permission.** The account the scan computer runs under needs write permission on the file server. Without it, the sender is told "no write permission on the data server" and nothing is stored.
2. **Switch it on:** in the admin interface at the top of the page "Upload from the road", or add `"mobile_upload"` to `features.addons` (it needs `questions` and a channel). If it is off, the watcher ignores attachments silently and treats the message as a plain question.
3. **Settings** (in the admin interface on the page "Upload from the road"):

   | Key | Default | Meaning |
   |---|---|---|
   | `mobile_upload.file_type` | pdf, doc, docx, xls, xlsx, ppt, pptx, jpg, … (see `vbkb/addons/mobile_upload/config_reference.json`) | Accepted extensions, without dot. Office with macros and executables are never accepted even if listed; ZIP is stored but never unpacked. No virus check. |
   | `mobile_upload.max_mb` | 50 | Largest file |
   | `mobile_upload.per_day` | 50 | Uploads per identifier, channel and calendar day (0: nothing is filed) |
   | `mobile_upload.blocked_folders` | `true` | On: files may also go into folders that are blocked or excluded from reading in (the folder directory does not list them). Off: nothing is stored there; the sender is told that the folder does not exist, and only the log names the reason. The program's own folders, such as the memory, are never a target, whatever this says. |
   | `mobile_upload.locked` | `[]` | Identifiers whose attachments are never filed |

   **Leave the folder directory on: `features.folder_directory.enabled` = `true`** (default on). The AI picks the target from `_Folder_Directory.txt` in the memory, and only this switch writes that file. Without it every file comes back as *not filed*. A folder is never created, an existing file is never overwritten.
4. **Lost phone:**

   ```sh
   vbkb storage-take-back <identifier> --since 2026-12-01
   ```

   `--since` is a date (from midnight) or `YYYY-MM-DDThh:mm[:ss]`. The command first enters the identifier into `mobile_upload.locked` (so nothing more is filed from it), then goes through everything that identifier stored since then, on all channels: files still unchanged are moved out of the file store into the **quarantine folder** `<log folder>\mobile_upload\quarantine\<date_time>\` (on a name clash into a subfolder named after the attempt); files that were edited since are only listed ("changed", stay where they are, check by hand); files no longer there are listed as missing. The summary line gives the counts and the quarantine folder. To unlock someone later, remove the identifier from `mobile_upload.locked`, in the admin interface under "Locked people" on the page "Upload from the road". An entry made there by hand only locks; it takes nothing back.

For Telegram, the identifier to give is the **chat id** (digits) as in the whitelist.
