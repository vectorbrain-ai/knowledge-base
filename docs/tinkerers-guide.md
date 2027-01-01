# Tinkerer's guide

Everything you can switch on beyond the defaults, and a few things you can build yourself. All of
it goes into the config (`_Config/pipeline/config.json`); every key with its default and an
explanation is in [configuration.md](configuration.md), as JSON in
`vbkb/config/config_reference.json` (Linux: `config_reference_linux.json`), the keys of an add-on
in `vbkb/addons/<add-on>/config_reference.json`.

After every change: `vbkb check`. It changes nothing and names what is wrong. A single value can
also be set from the command line, with a reason that goes into the log:

```sh
vbkb set features.parties.enabled true --reason "try the parties list"
```

Or change it in the browser, in the [admin interface](#admin-interface).

None of this is supported by VectorBrain. You are on your own machine, at your own risk — and
reports of what breaks are welcome.

## Which machine

The scan machine can be the file server itself, any spare computer standing around, a virtual
server — or the computer you work on, with the files on a local data disk and everything on one
machine (setting up by hand with the demo data runs like this; for a computer that sleeps now and
then see [Energy saving mode and waking](#energy-saving-mode-and-waking)). Either way it needs read access to the files, and its work and log folders must not lie
below a folder of the file server.

It does not need to be big. Two things take time:

- **The first reading in** reads every case completely, the most recently changed first, and
  recognizes the text of scans. This needs no AI, only computing power: with a large stock it takes
  several days, with a very large one longer, on a faster machine less. After that only what is new
  or changed is read.
- **Writing the dossiers** depends on how much AI your budget or your subscription allows, however
  fast the machine is — with a local model, on the computer that runs it.

## Features of the core that are off by default

| Key | What it does |
|---|---|
| `features.parties.enabled` | Collects the parties of a case (client, suppliers, consultants) for the dossier |
| `features.quote_search.enabled` | For a case of type `to` (e.g. a project), finds its quotation of type `from` and links it |
| `features.notices.enabled` | Feedback on requests on the notice board of the workstations; no window ships, the AI at the workstation reads it when asked |
| `features.alert.enabled` | Fault report by mail: start check failed, AI connector fault (for example program or login missing, no cost or quota level reported), AI switched off, quota calculator faulty, an add-on stuck or crashed, ransomware suspicion; AI halted (for example logged out or not reachable) only after `features.alert.halted_starting_at_h` hours, default 72 |
| `features.sidecar.enabled` | Per case, a list of the log and image files, without content |

On by default and worth knowing: `features.archives` (looks into ZIP, RAR, 7z and TAR archives
and mail attachments, up to `depth` levels) and `features.folder_directory` (a directory of the
folders down to the case, without excluded ones, written with every full pass, for searching).

The fault report needs an SMTP account (`features.alert.smtp.*`, recipients in
`features.alert.recipient`) and the password as `STOERMELDUNG_SMTP_PASS` in the secrets file.
`vbkb test-mail` sends a test to all recipients, even while the report is off.

## Admin interface

`vbkb admin` (on Linux also `vbkb_admin.sh`, on Windows a double-click on `vbkb_admin.cmd`) opens the
administration in the browser: an overview of what the scan machine is doing, every setting of the
core and the add-ons with its explanation, passwords, and backups of the settings.

- **Saving:** changes collect until you press "Review and save"; it shows old and new values and asks
  for a reason. They take effect with the next round. Rarely used settings appear with "Advanced".
- **Structure of the dossier:** the page "Dossier" is an editor for sections, snippets, fields and
  value lists, with ready-made templates. Before saving it says what the change means for finished
  dossiers, and what of it costs AI quota; `vbkb set <key> <value> --preview` says the same in the
  terminal and writes nothing. A template of your own is one more file in
  `vbkb/config/templates/<language>/`.
- **Passwords and keys** are saved one by one with "Set" and never shown.
- **Channels:** on the pages "Mail" and "Telegram" you switch the add-on on, edit who may ask, check
  the connection and create the read pointer; on "Telegram" you also look up and release new people.
- **Backups:** the page "Backups" keeps a copy of the settings, without passwords, and restores it.
  Before a restore the present state is backed up by itself; saving creates no backup. A restore
  brings back the settings, not the content of the dossiers: a field that reappears may stay empty
  in finished dossiers until you have that part filled anew.
- **Reach:** only on the scan machine itself. It is not a service: it ends with "Close the
  administration" or after `machine.admin_idle_min` minutes without use (default 30).
- **On a server without a browser,** forward a port: `ssh -L 8765:127.0.0.1:8765 <user>@<host>`, then
  `vbkb admin --no-browser --port 8765` there and open the shown address on your own computer.

How it works inside: [admin-interface.md](ai/admin-interface.md).

## Secrets

Passwords and keys never go into the config. They live in a secrets file whose path is
`machine.secrets_file` — outside the config folder, never in the memory, never in the
repository. Set them in the [admin interface](#admin-interface) or by hand, one line per secret,
UTF-8:

```
# vbkb secrets
IMAP_PASS=…
SMTP_PASS=…
TELEGRAM_TOKEN=…
```

`vbkb check` reports a missing secret by name, never with its value.

## Add-ons

Add-ons are switched on in `features.addons`; whatever is not listed is not even loaded. Their
settings sit in a section of their own (`mail`, `telegram` …) and take effect only when the add-on
is on.

| Add-on | What it does | Needs |
|---|---|---|
| `questions` | Answers questions from the road with the AI; common part of the channels | a channel |
| `mail` | Questions and answers by mail (IMAP in, SMTP out) | `questions` |
| `telegram` | Questions and answers by Telegram, also voice messages | `questions` |
| `mobile_upload` | Files sent by mail or Telegram go straight into the file store | `questions`, a channel, write access |

The service starts each channel itself, every `times.daemon_s` seconds (default 60); there is
nothing extra to start. The scan machine has to be awake to answer: while it sleeps, questions
wait until it wakes ([Energy saving mode and waking](#energy-saving-mode-and-waking)).

Step by step: [setup-mail.md](setup-mail.md) and [setup-telegram.md](setup-telegram.md). For the
people who ask: [user-guide-mail.de.md](user-guide-mail.de.md) and
[user-guide-telegram.de.md](user-guide-telegram.de.md).

### Questions by mail

```json
"features": { "addons": ["questions", "mail"] },
"mail": {
  "whitelist": [{ "identifier": "me@example.com", "name": "Me" }],
  "imap": { "host": "imap.example.com", "user": "kb@example.com" },
  "smtp": { "host": "smtp.example.com", "user": "kb@example.com" }
}
```

Secrets: `IMAP_PASS`, `SMTP_PASS` and `GEHEIMCODE` — a code word that must appear in the text of
every question; a mail from a whitelisted address without it is ignored. Use a mailbox of its
own: the add-on reads exactly one folder (`mail.imap.folder`, default `INBOX`).

Before the first start: `vbkb mail-check`, then `vbkb mail-read-pointer` sets where reading
begins, so old mail is not answered.

### Questions by Telegram

```sh
uv sync --frozen --extra telegram     # speech recognition for voice messages
```

```json
"features": { "addons": ["questions", "telegram"] },
"telegram": { "whitelist": [{ "identifier": "123456789", "name": "Me" }] }
```

Secret: `TELEGRAM_TOKEN` of a bot you created with BotFather. Find the identifier of a new person
with `vbkb telegram-look-up` and release it with `vbkb release`. Speech recognition runs locally
(faster-whisper); set its language in `telegram.language.language` and the longest voice message
in `telegram.language.max_duration_s`.

### Sending originals

With a channel on, the AI can send the original file instead of just quoting it ("send me the
delivery note of P-2026-014"). On by default with `questions`:

| Key | Default | |
|---|---|---|
| `questions.send.enabled` | `true` | off = text answers only |
| `questions.send.per_day` | 20 | files per sender, channel and day |
| `questions.send.selection_min` | 30 | minutes in which "2" picks file 2 from a list of hits |
| `mail.attachment_mb` / `telegram.attachment_mb` | 20 / 50 | larger files are not sent |

Sending only needs read access: whatever the scan machine reads in, a whitelisted person can
receive. Choose the whitelist with that in mind. Files from [excluded folders](#excluding-folders)
are not sent; the answer is the same as for a file that does not exist.

### Filing from the road

`mobile_upload` puts files that arrive by mail or Telegram into the file store ("file this as a
contract under P-2026-014"). It is the only part of vbkb that writes into the file store, so the
account of the scan machine needs **write access** there; without it, the answer says so and
nothing is stored. The core itself never writes into the file store. The AI picks the folder from
`_Folder_Directory.txt` in the memory, which is written only with
`features.folder_directory.enabled` on (default on). If the folder exists in several places, the
place named in the message decides, not the AI; if the message does not name exactly one, nothing
is stored and the answer lists the places. A full path below a drive of the file store works too.
No folder is ever created.

| Key | Default | |
|---|---|---|
| `mobile_upload.file_type` | pdf, docx, xlsx, jpg, … | accepted extensions; macros and executables never, ZIP is never unpacked |
| `mobile_upload.max_mb` | 50 | largest file |
| `mobile_upload.per_day` | 50 | uploads per sender, channel and day |
| `mobile_upload.blocked_folders` | `true` | files may also go into [excluded or blocked folders](#excluding-folders); off = the sender is told the folder does not exist. The program's own folders, such as the memory, are never a target |
| `mobile_upload.locked` | `[]` | identifiers that may no longer upload (lost phone) |

A phone gone missing: `vbkb storage-take-back <identifier> --since <time>` locks the identifier
and takes back what it stored since then.

## File types

Every case is read completely. What is read and how is under `read.*`. The ones you are most
likely to touch:

- `read.mail_extensions` — files read as mails, with their header lines (`msg`, `eml`)
- `read.ignore_file_names` — never read (`thumbs.db`)
- `read.ocr_language` — Tesseract language(s), e.g. `eng`, `deu`, `eng+deu`; install the matching
  language data
- `read.ocr_pages` — how many scanned pages per file are recognised (default 30, 0 = no limit);
  after raising it, only the files that were cut off are read again
- `read.deadline_page_s` — seconds the recognition of one page may take (default 60)
- `read.text_max_char` — characters of text read per document (default 10 million)
- `read.series_enabled` — off = every file is listed on its own in the dossier instead of being
  grouped with similar ones

**Pages missing from the text.** A PDF opens fine by hand, but its full-text sheet says that pages
were not read. A common cause is that a page took longer than `read.deadline_page_s`, for example
on a busy machine. Ask for the case to be read again: files with missing pages are then read anew.
If it keeps happening, raise the limit.

## Teach it your business

The settings that say what matters to you are easiest to edit on the page "Dossier" of the
[admin interface](#admin-interface); the templates there can bring keywords and a filter text
along.

- **Keywords** (`features.facts.keywords`): single words that define a case for you, such as
  "termination". In long documents the program looks for them and shows the AI those places. Four
  settings tune how much it sees: `features.facts.core_passages_char`,
  `core_passage_before_char` and `core_passage_after_char` for core documents, `passages_char` for
  all others. More text costs more quota.
- **Contradictions** (`dossier.findings_filter`): say in your own sentences what settles itself,
  from what amount on something counts and which topics matter. Empty = all are shown. After a
  change the AI sorts the open ones again without reading documents.

What a change makes the AI read or write again differs from setting to setting:
[configuration.md](configuration.md) says it for each.

## Excluding folders

See the setup guide, [Excluding folders](setup-vbkb.md#excluding-folders): `exclude` per source with `*` and `**`, and
`storage.blocklist` for single folders that stay locked even after renaming. Both also keep the
originals from being sent by mail or Telegram. A block does not reach into a folder below it that is
entered as a source of its own; enter the block for that source again. Block before the first read:
of a case that is blocked later, the dossier, notes and parties stay in the memory. The blocks are
for the scan machine; what the AI at a workstation may open is decided by the rights on the file
server.

**Check your folder structure** before the first reading in, or after a change to the filing:
`vbkb structure`. It looks only at the names of folders and files and tells what would be missing
or be read wrongly. It prints a short report and writes the full one into the folder `structure` in
the work folder (or to `--report <new file>`). The word lists `structure.office_words` and
`structure.template_words` only steer what it reports (`*` at the end of a word also matches the
beginning of a longer one). It cannot recognise confidential folders: what has to stay out, you
enter yourself.

**Check the permissions**, also before the first reading in: `vbkb permissions`. It compares who may
open the memory with who may open the originals, changes nothing and writes its report into the folder
`permissions` in the log folder. Run it as the scan user, because it answers for the account it runs
under. "Nothing found" is no proof. More in the setup guide:
[The permissions check](setup-vbkb.md#the-permissions-check).

**Both checks can repeat themselves:** `structure.check_enabled` and `permissions.check_enabled` switch
that on (off by default), `structure.check_every_days` (30) and `permissions.check_every_days` (1) set
the interval. Nobody gets a message; look into the reports.

**A memory of its own for a department** that the others do not see:
[Setting up a protected area](setup-vbkb.md#setting-up-a-protected-area). Settings that are the same in
all areas can stand once in a shared file, see
[Shared settings](setup-vbkb.md#shared-settings).

## The web pages on your own web server

The start page, case pages and document index in the memory (folder `dossier.web_folder`,
default `Web`) are plain HTML without a server. In the local network they open from the share,
and links to originals are `file:///` addresses.

If you put a web server in front of the web folder, the pages notice that they are served over
`http(s)` and point every link to an original to the same server, under `/daten/` followed by
the path below the root of the file store:

| Original on the scan machine | Link over the web server |
|---|---|
| `P:\projects\P-2026-014 …\offer.pdf` | `/daten/projects/P-2026-014 …/offer.pdf` |
| `\\fileserver\share\projects\…` | `/daten/projects/…` |
| `/mnt/projects/P-2026-014 …/offer.pdf` | `/daten/mnt/projects/P-2026-014 …/offer.pdf` |

So the web server needs two things: the memory folder as its root (the pages link to the
case folders next to the web folder with `../`, so the web folder is reached as `/Web/`), and
the file store under `/daten/`. A sketch for Apache:

```apache
DocumentRoot "/home/kb/vbkb/memory"
Alias "/daten/mnt/projects" "/mnt/projects"
<Location "/">
    AuthType Basic
    AuthName "Knowledge base"
    AuthUserFile "/etc/apache2/vbkb.htpasswd"
    Require valid-user
</Location>
```

Map only the file store, never `/` of the machine. Password protection only over HTTPS. Office
files open as downloads; editing them in place would need WebDAV. Making the server reachable
from outside (router, dynamic DNS) is up to you — think twice before you put your files on
the internet.

## Energy saving mode and waking

By default vbkb runs in **continuous operation**: new cases and changes in active ones are read at any
time, while the heavy work (the AI on the dossiers, the daily full pass, which also finds changes
deep inside resting cases and free folders) waits for the quiet window
(`times.quiet_window_start` to `times.quiet_window_end`, default 22 to 6, and all day on
`times.rest_days`, default Saturday and Sunday). With all seven weekdays in `times.rest_days` it
runs in **energy saving mode**: the window is open around the clock, the computer may sleep in
between, and vbkb has it woken at set times. How to switch:
[Continuous operation, energy saving mode](setup-vbkb.md#continuous-operation-energy-saving-mode).

The wake times come from three intervals in hours; 0 = never wake then:

| Key | Default | When |
|---|---|---|
| `times.wake_every_h` | 2 | Working days, from `times.wake_window_start` (8) until before `times.wake_window_end` (20) |
| `times.wake_free_day_every_h` | 2 | Free days (`times.legacy_rest_days`, default Saturday and Sunday), same hours |
| `times.wake_night_every_h` | 6 | Every night, in the quiet window, or in the hours of their own for archived cases if they are set ([below](#ai-budget)) |

`vbkb wake-times` shows the times for each weekday. The operating system does the waking, with the
times of the last setup: after a change of the mode, the intervals or the hours behind them, run
the setup again.

vbkb keeps the computer awake while it works and for `times.afterglow_min` minutes (default 15)
after answering a question, so that a follow-up finds it awake. Under Windows in continuous
operation it keeps it awake all the time. It never sends the computer to sleep; that is up to the
power settings of the system.

## AI budget

With opencode, the default AI agent, every AI run costs what your provider charges for the model.
The budget keeps that within a sum you choose and keeps the heavy work from eating the money that
people's questions need. (With Claude Code and a Claude subscription the brake does this job
instead: next section.)

> **New data costs money.** The first preparation of active cases is not held back: it runs in the quiet window until the daily or monthly budget is used up. With many active cases the first days can use the full budget.

**Two kinds of work**, the same as with the brake. What counts is whether a case is active or
resting, not what is done to it. A case is active if something in it changed within the last
`times.active_days` days (default 7).

- **Up to the full budget** run requests (staff questions, dossier requests, cases someone has just
  asked to have read), at any hour, and all work on active cases, the initial fill included, in the quiet window.
- **Held back** is the work on resting cases, the archived cases (`legacy` in the names of the
  settings). It comes after the active cases and stops earlier, at the two shares below.
  Resting cases that have never been prepared are taken only with `ai.legacy_prepare` on (the
  default); those already prepared are kept up to date either way. A new note or correction in a
  resting case is worked in like work on an active case.

**Cutoff date.** With `ai.legacy_prepare_from` (a day, `YYYY-MM-DD`; empty by default), resting
cases without a dossier whose newest file was last changed before that day get none on their own.
They are read like all others, finished dossiers stay up to date, and a file changed on or after
that day, or a request, still leads to a dossier.

To hold back more at the start, set `times.active_days` lower: more cases then count as resting.

**The numbers** (config keys `quota_budget.*`):

| Key | Default | Meaning |
|---|---|---|
| `quota_budget.day_usd` | 2 | Dollars per day for all AI work; -1 = no limit, 0 = spend nothing |
| `quota_budget.month_usd` | 20 | Dollars per calendar month for all AI work; -1 = no limit, 0 = spend nothing |
| `quota_budget.legacy_share_day` | 50 | Archived cases start only while less than this share (in percent) of the day's budget is used |
| `quota_budget.legacy_month_limit` | 80 | From this share (in percent) of the month's budget on, archived cases stop |

If one of the two budgets is 0, the AI stands still, staff questions included.

A day is 24 hours from the start of the time window for archived cases (by default 22:00), not from
midnight; a month is the calendar month.

**Example** with 2 dollars a day: at night the active cases come first, then the archived cases run
until 1 dollar is used. Questions and active cases go on until 2 dollars; then the AI waits until
the next day starts at 22:00. When the month reaches 16 dollars (80 %), the archived cases stop; at 20
dollars everything waits until the first of the next month.

A question by mail or Telegram does not wait that long: after `questions.deadline_ai_min` minutes
(default 5) the sender is told that it could not be answered, and it is not made up for later.
With a budget of 0 it is the same.

**Time window.** The heavy work runs in the quiet window, `times.quiet_window_start` to
`times.quiet_window_end` (full hours 0–23; default 22 to 6, may pass midnight), and all day on
`times.rest_days` and `times.holiday`. You can put it in the daytime. Outside it the work waits
for the next start of the window; requests ignore it. In
[energy saving mode](#energy-saving-mode-and-waking) it is always open.

**Hours of their own for archived cases.** With `times.legacy_window_start` and `times.legacy_window_end`
the archived cases get a window of their own, all day on `times.legacy_rest_days` (default Saturday and
Sunday) and on holidays; `times.rest_days` then does not count for them. Both are 0 by default: equal
values mean no hours of their own, and the quiet window applies. Active cases always keep to the
quiet window. Example, archived cases only from 1 to 5 at night:

```sh
vbkb set times.legacy_window_start 1 --reason "archived cases from 1 to 5"
vbkb set times.legacy_window_end 5 --reason "archived cases from 1 to 5"
```

**How it counts.** After each run opencode reports what the run cost, and the budget adds it to
the day and the month. So a single run can go past the limit; the next one then waits.

**No cost reported.** If the last successful run reported no cost or 0, the budget cannot hold
anything back. Archived cases then stop, and `vbkb check` reports a fault; staff questions and active
cases go on. Two cases:

- **The model costs nothing** (local or free): set both budgets to -1. The archived cases then run
  through their whole time window, limited only by the computer. One of the two is not enough.
- **A paid model whose price opencode does not know:** archived cases resume by themselves as soon as a run
  reports a cost again. If only archived cases are left, request a dossier to trigger a run. With both
  budgets at -1 they run too, but then only the limit at your provider protects your money.

**The limit at your provider.** With a paid API key, also set a prepaid credit or a monthly limit
with your provider. When it is used up, the provider refuses, and the AI stops and tries again
later. The first refusal does not count as a failed attempt; if the AI answers in between and the
same work is refused again, it does.

**Paid, and "compute at night as much as you like".** Set `quota_budget.day_usd` and
`quota_budget.month_usd` to -1. The time window still limits the archived cases, and only the limit at
your provider protects your money.

**Where to see the state.** The AI page in the memory (`AI-Quota.html`), the heartbeat and
`vbkb ai-run --quota-report` show today's and the month's dollars against the budget ("no limit"
for -1) and `Archived cases run` or `Archived cases wait: <reason>`. What else the page and the report
show is [below](#what-the-ai-page-and-the-report-show). `vbkb ai-quota --show` prints the values in
force and changes nothing. The sums are kept in `quota_budget.json` in the work folder
(`machine.work_dir`); if it cannot be read, vbkb warns and the counting starts afresh.

**Set it up.** `vbkb ai-quota` shows a warning, then asks for the budget per day and per month and
the hours of the quiet window, with the value in force as default (Enter keeps it). The two shares
and the hours of their own for archived cases are set with `vbkb set` or in the admin interface. Run it after `vbkb ai-agent`, before
the setup or any time later; the setup script only shows the values. Changes take effect from the
next AI round:

```sh
vbkb set quota_budget.day_usd 5 --reason "more for archived cases this week"
```

## AI quota (the brake)

With Claude Code and a Claude subscription, the AI runs on your subscription, and a subscription has limits: a short window of 5 hours and
a long one of a week. Each shows how much of it is used, in percent, and when it starts afresh.
The brake keeps the heavy work from eating the quota that people need.

> **New data costs quota.** The first preparation of active cases is not braked: it runs in the quiet window until a window of the subscription is full. With many active cases the first nights can use up the subscription.

**Two kinds of work**, divided as in the [previous section](#ai-budget): requests and all work on
active cases, the initial fill included, stop only at a full or rejected window. The brake holds
back only the work on resting cases, the archived cases, by the three numbers below and by
the time window.

**The three numbers** (config keys `quota_brake.*`, all in percent):

| Key | Default | Meaning |
|---|---|---|
| `quota_brake.legacy_share_5h` | 50 | Archived cases start only while the 5-hour window is below this level |
| `quota_brake.legacy_share_day` | 2 | How much of the week archived cases may use per 24 hours |
| `quota_brake.legacy_week_limit` | 80 | From this level of the week window on, archived cases stop completely |

The brake compares the level the AI reported
after its last session with the number.

- **`legacy_share_5h`** (50). Example: the 5-hour window stands at 62 % — archived cases wait until the
  window starts afresh; at 30 % they start. Lower it (say 20) if people also use the subscription
  by hand and should always find room; raise it if the machine has the subscription to itself.
- **`legacy_share_day`** (2, decimals allowed). A day is 24 hours from the start of the time
  window for archived cases, not from midnight. With the window 22:00 to 06:00 and a share of 2 %: at 23:30 they
  have used 1.5 % of the week, so at 01:00 only 0.5 % is left — it is still the same day. From
  22:00 the next evening they have 2 % again. Over a week that is at most 7 × 2 = 14 % of the
  week window. Raise it to prepare the archived cases faster, lower it to go slower.
- **`legacy_week_limit`** (80). Example: the week window stands at 80 % — archived cases stop until the
  week resets, whatever the other two numbers say. The remaining 20 % stay for requests, active
  cases and you. Raise it near the end of the week if quota would expire unused (see below).

**Time window.** The same as with the budget: the quiet window, 22 to 6 by default, and hours of
their own for archived cases if you set them ([previous section](#ai-budget)). You can put the window in
the daytime if that is when the subscription is free.

**Full or rejected window.** When a window reaches 100 %, or the provider refuses, **everything**
stops until that window resets, staff questions too. Otherwise the provider could
switch to paid extra credit instead of refusing. The AI page names the reason and the time. A
question by mail or Telegram does not wait that long: after `questions.deadline_ai_min` minutes
(default 5) the sender is told that it could not be answered, and it is not made up for later.

**First start without a known state.** Until the first session has reported, the brake does not
know the levels. Archived cases then start only if no other AI session is running; otherwise they wait.
The rest runs as always. After the first session the state is known. The state is kept in
`quota_brake.json` in the work folder (`machine.work_dir`); if the file is missing or unreadable
it counts as "unknown" and is written anew.

**No level reported.** If the last successful session reported no level, the brake cannot hold
anything back. Archived cases then stop, and `vbkb check` reports a fault; requests and active cases go
on. They resume by themselves as soon as a session reports a level again. If only archived cases are
left, request a dossier to trigger a session.

**Where to see the state.** The AI page in the memory (`AI-Quota.html`), the heartbeat and
`vbkb ai-run --quota-report` show both windows with their reset, the three numbers, the day's share
used and `Archived cases run` or `Archived cases paused: <reason>`. `vbkb ai-quota --show` prints the
warning and the values in force, and changes nothing.

**Set it up.** `vbkb ai-quota` shows a warning, then asks for the three numbers and the hours of
the quiet window, with the value in force as default (Enter keeps it). It writes only what you
changed, and tells you how to change it later. Run it after `vbkb ai-agent`, before the setup or
any time later; the setup script only shows the values.

**Change it while running.** Every change takes effect from the next AI round, no restart.
Example: your budget is reset tonight, so unused quota would be lost.

```sh
vbkb set quota_brake.legacy_week_limit 100 --reason "budget resets tonight"
# the next morning:
vbkb set quota_brake.legacy_week_limit 80 --reason "budget reset, back to normal"
```

**Which calculator.** The setting `ai.quota` chooses the quota calculator: the default `budget`
(previous section) or `brake`, described here. `vbkb ai-agent` sets the one that belongs to the AI
agent you choose — so switch the agent with `vbkb ai-agent`, not with `vbkb set ai.connector`,
which leaves the calculator as it was. If the chosen calculator cannot be loaded, the AI stays off and `vbkb check`
says why.

## What the AI page and the report show

Above the numbers of the budget or the brake, the AI page `AI-Quota.html` shows what the AI is
doing and what comes next: running sessions, open requests, whether the maintenance (the work on
active cases) waits, and the state of the archived cases.

- `Archived cases waiting: <reason>` or `Archived cases waiting until <time>: <reason>` appears
  while archived cases still need their initial fill and may not run. Cases without
  documents and given-up ones do not count. If none is due, the line is missing.
- `Archived cases` shows how many of them are filled and open, and in about how many days they
  will be done. With `ai.legacy_prepare` off it says instead that resting cases that have never been
  prepared stay as they are.

`vbkb ai-run --quota-report` prints the state in the terminal, with these lines among others:

| Line | Meaning |
|---|---|
| "Running, not yet prepared" | Active cases still waiting for their initial fill, with the amount of text. They come first and may use up the budget or the subscription |
| "To be refilled" | Dossiers in which parts are still missing or are to be written anew |
| "Archived cases" | Resting cases filled and open, with the forecast; with a cutoff date also how many have their full text only |
| "Abandoned dossiers" | Dossiers the AI has given up on |

## Test the model choice on your own cases

**With opencode** there is no default model: `ai_opencode.model` serves every task type, and
`ai_opencode.<task type>.model` gives one task type its own. Compare models by hand on the
method below — the tool `tools.model_choice` replays with Claude Code only.

**With Claude Code**, every AI task type has its own model and effort
(`ai_claude.<task type>.model` and `.effort`).
The defaults are our recommendation, measured on three test cases: for each task type the
cheapest setting that still gave a correct result. Your cases may be simpler or harder, and every
new model generation shifts the choice. Test it on your own cases — the way we measured it.

**Who does the work:** a session of your AI agent at the workstation on its strongest model (with
Claude Code: Opus, `high` or `medium`), working step by step with you, not a script in the background. It runs the commands below, reads every answer itself,
checks it against the documents and tells you what it found. You decide what goes into the
config.

**Cost:** every replay is a real AI session and counts against your budget or quota. One small case with
all three models on `low` costs about the price of three ordinary runs of that case; a large case
(1,500 documents) about 15 USD as API equivalent, mostly for reading the documents with Opus.

### The steps

The two main commands, both in the code folder: set up a test run (step 2) and replay a task type
(step 3).

```sh
python -m tools.model_choice setup <your config.json> <folder of the case> <new test folder>
python -m tools.model_choice replay <test folder> key_facts sonnet low
```

1. **Pick three cases**, at random or on purpose: one small, one typical, one of your hardest.
2. **Set up a test run per case** with `setup`. It works on a copy; your memory and your
   files are only read. Then run the case once with your current settings, as printed: `vbkb run --case <number>`
   and `vbkb ai-run --once` with `--config <test folder>/config.json`, until a round ends with
   0 items. Every AI call of this base run is recorded (`python -m tools.model_choice calls`).
3. **Replay per task type** with `replay`, every model starting on `low`. The three models are
   independent, so run them side by side (one terminal each).
4. **Judge every cell** (`python -m tools.model_choice answer <test folder> key_facts sonnet-low-1`).
   Correct means: every fact the documents hold is there and in the right place, nothing is
   invented, contradictions between documents are named rather than smoothed over (a misspelt
   name stays misspelt in the facts of that document), the own company is never listed as a
   party. Judge each task type only by what its job contains: the parties job sees addresses and
   mail headers, not the whole case. Write down each error with its kind (amount missing, role
   wrong, contradiction smoothed over, ...).
5. **Step up only where it is wrong:** a model that is correct stops; a wrong one goes one effort
   higher (`medium`, `high`, `xhigh`; Haiku also `max`). Stop a cell that takes many times longer
   than a correct one of another model — that is no setting for daily work.
6. **Choose by consumption, not by model size:** among the correct results, the one with the
   lowest cost (`python -m tools.model_choice table <test folder>`), with the duration weighed in.
   A large model on `low` can be cheaper than a small one on `xhigh`, and a lower effort is not
   always cheaper than a higher one — compare with the base run, your current setting.

Only the first effort of a model is measured cold; a higher effort of the same model reads the
job from the prompt cache and comes out cheaper than in daily work. Before you choose between two
close candidates, replay the cheaper one once more on its own (`--repetition 2`) after a pause of
more than an hour.

Put the result into the config, `vbkb check`, done. Our measurement: `documents` Haiku/low,
`parties` Sonnet/medium, `key_facts` Sonnet/medium, `initial_fill` Sonnet/low.
