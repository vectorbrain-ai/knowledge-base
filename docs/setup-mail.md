# Setting up questions by mail

The **mail** add-on lets employees on the road send a question by mail to a mailbox of its own. The scan computer
fetches the mail, checks the sender and a secret code, asks the AI one question against the memory and
answers by mail, optionally with the original file attached. With the **mobile_upload** add-on (last section) the
same mails can also carry files that are filed into the file store.

This guide is for the person who sets up the scan computer. How employees use it is written in
[user-guide-mail.de.md](user-guide-mail.de.md) (German); it is not repeated here. *Employees* below means
whoever may ask: in a company its staff, at home perhaps just you.

Terms used here: the **config** is `_Config/pipeline/config.json`; the **secrets file** is the file named in
`machine.secrets_file`, outside the config folder (see the *Secrets* section of the
[tinkerer's guide](tinkerers-guide.md)); the **admin interface** is `vbkb admin`, the settings in the browser.

## Prerequisites

- **A mailbox of its own** for this purpose, reachable with a user name and password. The add-on reads exactly one
  folder (`mail.imap.folder`, default `INBOX`). Every mail that arrives there after the read pointer is looked at;
  mail from addresses that are not on the whitelist is never answered.
- **Directly encrypted connections only.** Incoming mail is IMAP over SSL (default port 993), outgoing mail is SMTP
  over SSL (default port 465). STARTTLS is not supported, and the certificate and host name are checked. Your mail
  provider must offer both; how to create the mailbox and, where a provider requires it, a separate password for
  programs, is done at the provider.
- **The mailbox is only read.** The folder is opened read-only and mails are fetched without marking them as read.
  The scan computer never moves, flags or deletes a mail, and it does not store its answers in the mailbox.
- **The `questions` add-on is needed together with `mail`.** `questions` is the common part (AI answer, latches,
  sending originals) and does nothing alone.
- **The service must be running.** The channel is a watcher that the service starts on its tick; without the
  service nothing is fetched (continuous operation: see [setup-vbkb.md](setup-vbkb.md)). The scan computer has to be awake to answer;
  in energy saving mode a mail that arrives while it sleeps is answered after it wakes (`vbkb wake-times` shows
  when).
- **A secret code** you choose: a word that must stand in the text of every question (below, the secret
  `GEHEIMCODE`). Without it set, nobody is authorized.
- **The list of employees**: for each person the sender address (compared without regard to case) and a name.

## Way 1: admin interface

It covers everything in this guide except the take-back after a lost phone. The labels are in the language of the
installation; the English ones are used below. More on it: [admin-interface.md](ai/admin-interface.md).

1. **Start it.** On Windows double-click `vbkb_admin.cmd`; anywhere run `vbkb admin`. It opens the browser. It
   is reachable only on the scan computer itself, is not a service, and ends with its button
   (*Close the administration*), with Ctrl+C in its window, or after `machine.admin_idle_min` minutes without use
   (default 30). On a server without a browser: `ssh -L 8765:127.0.0.1:8765 <user>@<host>`, then
   `vbkb admin --no-browser --port 8765` there and open the shown address on your own computer.
2. **Enter the file for the passwords** if there is none yet: page *Computer and folders*, section *Further
   locations*, field *File with passwords* (`machine.secrets_file`), a path outside the config folder. Without a
   saved entry no password can be set.
3. **Switch the add-on on:** open the page *Mail* (area *On the road*) and use the switch at its top. *Questions and
   answers* (`questions`) switches itself on with it.
4. **Fill in the sections:**
   - *Who may ask*: under *People allowed* one entry per person with *Mail address* and *Name*.
   - *Incoming mail*: *Server* and *Login name* are mandatory; *Port* (993) and *Folder* (`INBOX`) have defaults.
   - *Outgoing mail*: *Server* and *Login name* are mandatory; *Port* (465), *Sender* (empty = the login name).
   - *Attachments*: *Largest file in an answer* (20 MB).

   The time limits and the forwarding prefixes (below) appear with the switch *Advanced*.
5. **Save:** *Review and save* shows old and new values and asks for a reason; then *Save*. If the config has changed
   in the meantime, nothing is saved; *Reload and keep my changes* takes your entries along.
6. **Set the three passwords:** *Secret code in the text of the mail* (`GEHEIMCODE`), *Password for incoming mail*
   (`IMAP_PASS`), *Password for outgoing mail* (`SMTP_PASS`). Type the value and press **Set** beside it: that saves
   at once, without *Review and save*. A value is never shown, the page only says *set* or *not set*.
7. **Press *Check connection*** (section *Check and start*). It logs in at the incoming mail and opens the folder
   read-only, then logs in at the outgoing mail without sending anything, and shows the result lines. It uses the
   saved values, and all mandatory values and all three passwords must be set for it.
8. **Press *Create read pointer*** and confirm the question (*Everything received until now stays unanswered. Create
   the read pointer?*) with **Yes**. Why this is needed: the read pointer is the mark up to which the mailbox counts
   as handled. It is put on the newest mail, so mail that arrived before is never answered; without a read pointer the watcher fetches nothing and logs *No progress mark
   — create the read pointer first*. An existing pointer stays untouched. *Create read pointer anew* corresponds to
   `--new` on the command line: it moves the pointer to the newest mail again, and
   everything that arrived since the last run stays unanswered. Do not use it carelessly on a running channel.

   If the watcher is working at that moment, the action reports that the channel is busy; try again after a minute.
9. Run `vbkb check` once (it changes nothing): it reports missing mandatory values, missing secrets by name and a
   missing read pointer. It also warns if a `questions.job` of your own still asks for JSON or names `"files"`;
   the answer form is added by vbkb itself. Then test end to end (below).

## Way 2: config file and commands

The same without the admin interface.

1. **Config** (`_Config/pipeline/config.json`; only what differs from the default goes in):

   ```json
   "features": { "addons": ["questions", "mail"] },
   "mail": {
     "whitelist": [{ "identifier": "anna@example.com", "name": "Anna" }],
     "imap": { "host": "imap.example.com", "user": "kb@example.com" },
     "smtp": { "host": "smtp.example.com", "user": "kb@example.com" }
   }
   ```

   Further keys and defaults: `mail.imap.port` 993, `mail.imap.folder` `INBOX`, `mail.imap.deadline_s` 30,
   `mail.smtp.port` 465, `mail.smtp.sender` (empty = login name), `mail.smtp.deadline_s` 30,
   `mail.attachment_mb` 20, `mail.forwarding_prefix` (below). Every key with its explanation is in
   `vbkb/addons/mail/config_reference.json`. A single value can also be set with
   `vbkb set <key> <value> --reason "..."`.
2. **Secrets** into the secrets file, one line each (UTF-8), never into the config:

   ```
   # vbkb secrets
   IMAP_PASS=...
   SMTP_PASS=...
   GEHEIMCODE=...
   ```

3. `vbkb check` — names every missing value or secret (never the value). It also warns if a `questions.job` of your
   own still asks for JSON or names `"files"`.
4. `vbkb mail-check [--config FILE]` — logs in at the incoming mail (folder opened read-only) and at the outgoing
   mail (no mail is sent). Exit code 0 if both work, 1 otherwise.
5. `vbkb mail-read-pointer [--new] [--config FILE]` — puts the read pointer on the newest mail; everything received
   until then stays unanswered. Without `--new` an existing pointer stays as it is (the command says so);
   `--new` creates it again, and mail since the last run stays unanswered. It needs the complete setup and the
   mailbox must be reachable. While the watcher is working it ends with *busy* — try again in a minute.

## Sending originals

When an employee asks for a file, the AI names it and the scan computer sends the original as an attachment. This
needs only read access. Whatever the scan computer reads in, a whitelisted person can receive; choose the whitelist
with that in mind.

**Not sent** is what is excluded from reading in: files in folders under `exclude` of a source or on the blocklist
(`storage.blocklist`), and file names in `read.ignore_file_names`. The answer is the same as for a file that does
not exist; only the log says `PATH REFUSED … : blocked`. A new block applies from the next run of the watcher on.
**A block does not reach into a folder below it that is entered as a source of its own:** there the block has to be
entered again.

| Key | Default | Meaning |
|---|---|---|
| `questions.send.enabled` | `true` | off = text answers only |
| `questions.send.per_day` | 20 | files per sender and day (per channel and calendar day); above that only a hint |
| `questions.send.selection_min` | 30 | minutes in which the answer "2" picks file 2 from a list of several hits |
| `mail.attachment_mb` | 20 | largest file in MB (1 MB = 1,000,000 bytes); larger files are not sent and the answer says so |

In the admin interface the first three are on the page *Questions and answers*, the last one on the page *Mail*.

Files are sent only to the sender's own whitelisted address.

## Forwarding

`mail.forwarding_prefix` is a list of subject prefixes (case does not matter) by which a **forwarded mail** is
recognized. The default is `WG:`, `Fwd:`, `FW:`, `Wtr:`, `TR:` — one list, not one per language. Add the prefix your
employees' mail programs use if it is missing.

What it is for: it only matters together with filing from the road (`mobile_upload`). If a mail whose subject
begins with such a prefix arrives **without** an attached mail file (`.eml` or `.msg`), it was forwarded the normal
way: the mail itself is not filed, and its attachments only as far as they are accepted. The filing answer gets an
extra line saying that the mail itself is not stored (`questions.texts.forwarding_not_store`, empty = the text of the
configured language). A mail forwarded **as attachment** carries a `.eml` file and is filed as a file, together with
its own attachments (one level deep).
Without `mobile_upload`, the prefix has no effect.

## Test it end to end

1. Make sure the service is running and the read pointer exists.
2. From a whitelisted address send a **new mail** to the mailbox with the secret code in the text and a question the
   memory can answer.
3. The answer arrives as "Re: <subject>". The service starts the watcher at most once per `times.daemon_s`
   (default 60 seconds), so the answer is not instant.
4. Look into the daemon log `_channel_mail.log` in the log folder (`machine.log_folder`). The kinds of lines:
   - `[mail] seen=… answered=… skipped=… abandoned=… quiet=… mark=…` — summary of a run.
   - `QUIET mark=… reason=latch` — the mail was ignored silently: sender not on the whitelist or code missing/wrong.
     `reason=none_question` (nothing left after cutting) and `reason=none_answer` (nothing to send) also stay silent.
   - `NO TEXT` — a mail without a readable text part; `UNREADABLE` — a mail that could not be taken apart.
   - `AI FAILED mark=…` — the AI failed at this very message (for example a question that is too long); the
     sender gets "could not be answered" at once and the message is not tried again. The cause follows in the line.
   - `REMEMBERED PATH REFUSED` — a file of an answer to be sent again has been blocked since; the mail is answered anew.
   - `SENT`, `STORED`, `NOT STORED`, `LOCKED`, `SELECTION`, `UPPER LIMIT`, `PATH REFUSED` — originals and filing.
   - `ABANDONED`, `SKIPPED`, `REMEMBERED`, `Run ends at mark=…` (a message waits for the AI, the file store or the
     mail server), `Fetch failed`, `Channel not running — …` (setup incomplete), `No progress mark` (create the read
     pointer).

Answers come mainly from the dossiers and project pages. A case that has no dossier (not prepared by the AI yet, or
old and before the cutoff date `ai.legacy_prepare_from`) may get a thin answer or none.

**Silence is by design.** Whoever is not on the whitelist, or leaves out the secret code, or writes it differently
(the code must stand exactly so, also upper and lower case, even in the middle of a word), gets **no reply and no
error message, ever**. If a test mail stays unanswered, look for `QUIET … reason=latch` first. The code is looked for
in the whole text of the mail, the subject is not searched.

## Telling the employees

Hand over: the **question address** (the mailbox) and the **secret code**, and tell them to use the address they are
registered with. Point them to [user-guide-mail.de.md](user-guide-mail.de.md). Tell them that nothing private
belongs in these mails: they stay in the mailbox and go to the AI service. If a phone is lost or the code becomes
known, change `GEHEIMCODE` in the admin interface or in the secrets file (the secrets are read anew each cycle) and,
for filing, use the take-back below.

## Filing from the road (`mobile_upload`)

With this add-on a mail attachment goes into the file store. The AI picks an **existing** folder from the text of
the mail; a folder is never created, nothing is overwritten.

**Where a file goes**

- **The same folder exists more than once** (for example on two drives): the text of the mail decides, not the
  subject and not the AI. Name the drive, or a folder above that only one of the places has, or the full path. If
  the mail does not point to exactly one place, nothing is stored; the answer lists the places, and you send the
  file again with the place in the text.
- A **full path** under one of your drives may be named.
- **A drive is not reachable:** nothing is filed, also not on the other drives. The mail waits
  `questions.deadline_drive_min` minutes (default 5), then the sender is told that nothing was filed and has to send
  it again.

1. **Write permission.** It is the only part of vbkb that writes into the file store. The account under which the
   scan computer's service runs needs **write access** to the file server. Without it the answer says *no write
   permission* and nothing is stored.
2. **Switch it on:** in the admin interface at the top of the page *Upload from the road*, or in the config
   `"features": { "addons": ["questions", "mail", "mobile_upload"] }`. If it is off, the watcher
   silently ignores attachments and treats the mail as a question.
3. **Leave the folder directory on: `features.folder_directory.enabled` = `true`** (default on). The AI picks the
   target from `_Folder_Directory.txt` in the memory, and only this switch writes that file. Without it every
   file comes back as *not filed*.
4. **Settings** (in the admin interface on the page *Upload from the road*):

   | Key | Default | Meaning |
   |---|---|---|
   | `mobile_upload.file_type` | pdf, doc, docx, xls, xlsx, ppt, pptx, jpg, jpeg, png, gif, tif, tiff, bmp, webp, heic, dwg, dxf, zip, eml, msg | accepted extensions (without dot). Office files with macros and executables are never accepted, even if listed; a ZIP file is stored but never unpacked; there is no virus check |
   | `mobile_upload.max_mb` | 50 | largest file in MB |
   | `mobile_upload.per_day` | 50 | filings per sender, channel and calendar day (0 = nothing is filed) |
   | `mobile_upload.blocked_folders` | `true` | on = files may also go into folders that are blocked or excluded from reading in (the folder directory does not list them). Off = nothing is stored there; the sender is told that the folder does not exist, and only the log names the reason. The program's own folders, such as the memory, are never a target, whatever this says |
   | `mobile_upload.locked` | `[]` | identifiers whose attachments are never filed |

   The AI has `questions.answer_time_s` seconds (default 180) to find the target.
5. **Lost phone:**

   ```
   vbkb storage-take-back <identifier> --since <time>
   ```

   `<identifier>` is the sender address; `--since` is a date (`YYYY-MM-DD`, from midnight) or a point in time
   (`YYYY-MM-DDThh:mm[:ss]`). The command first **locks** the identifier (enters it in `mobile_upload.locked`; the
   sender then only gets a message that filing is locked). Then for every file this identifier filed since that
   time: a file that is **unchanged** is moved into the **quarantine** folder
   `<log folder>\mobile_upload\quarantine\<YYYY-MM-DD_hhmmss>\` (on a name clash into a subfolder named by the
   attempt number); a file that was **changed** since (edited at a workstation) stays where it is and is only
   listed, to be checked by hand; a file that is **missing** is only listed. It ends with a summary line.
   To unlock someone later, remove the
   identifier from `mobile_upload.locked`, in the admin interface under *Locked people* on the page *Upload from the
   road*. An entry made there by hand only locks; it takes nothing back.
