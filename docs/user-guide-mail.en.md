# Questions by mail

The general rules are in the [general guide](user-guide.en.md), section “Questions on the road”: you send
**single messages**, you give the **whole context** every time, above all the case, and you need to know what
works on the road and what does not. This page explains how it works by mail in detail.

### Switching it on

The **“Mail”** add-on is already installed with vbkb; you only need to switch it on.
**Ask your AI to do it**, for example “switch on questions by mail”: it guides you through and sets up with
you the **question address**, the **secret code** and the senders who may ask. The same goes for
**mobile upload**: “switch on mobile upload”. All the details are in the guide
[setup-mail.md](setup-mail.md) in the `docs` folder.

### Admin page

You manage senders, secret code and passwords on the **admin page** in the browser: start it with
`vbkb_admin.sh` (Linux) or double-click `vbkb_admin.cmd` (Windows). It can only be reached on the scan
computer and closes after 30 minutes without use (default). Everything for mail is there under “On the road”
on the **“Mail”** page; that is also where you switch the add-on on and off. Enter who may ask under “People
allowed”, then press “Review and save”. The secret code and the passwords are saved one by one with “Set”.
“Check connection” shows whether the login to the mailbox works.

---

## At a glance

By mail you reach the memory from anywhere, with any mail program, from your phone as well. You can:

| You send … | … and get |
|---|---|
| a **question**: “Who is the contact person for order P-2026-014?” | the answer by mail, from dossiers, project pages and notes |
| a request for a **file**: “Send me the delivery note for order P-2026-014.” | the file as an attachment; if several match, a list to choose from |
| a file as an **attachment** with “File this as a contract under order P-2026-014.” | the file in the right folder on the data server; the scan computer then reads it in like any other |
| a **forwarded** mail | its attachments filed — with “Forward as Attachment” the mail itself as well |

Filing and forwarding only work if the **“Mobile upload”** add-on is switched on as well; you ask your AI for
that too. A folder is never created and nothing is ever overwritten.

Answers only go to senders who are on the list of senders and write the **secret code** into the mail.
Everyone else gets nothing, not even an error message. If a phone is lost, you block the access and take
back what was filed (last section).

## Asking a question

1. Write a **new mail** to the question address, not a “Reply” to an older mail.
2. Send it from a **registered address**. Upper and lower case in the address do not matter.
3. Put the **secret code in the body** of the mail, not in the subject. It must be written **exactly** as it
   is, including upper and lower case. Phones like to capitalize the first letter, and then it does not count.
4. Ask the **question in full**, with the case number: “Who is the contact person for order P-2026-014?”

An example of the text:

> YOUR-SECRET-CODE
> Who is the contact person for order P-2026-014?

The mail needs a **body**. A mail that consists only of an attachment or a picture has no text and stays
unanswered.

## What comes back, and when

The answer comes **by mail** to the sender address, with the subject “Re: …” followed by your subject. It
does **not come right away**: the scan computer looks into the mailbox about every minute (default), and the
AI needs time to look things up. So do not ask again just because nothing has arrived after a minute.

**If the scan computer is asleep** (energy saving mode), it only fetches your mail after it is next woken; the
answer takes that long too. After that it stays awake for a while (default 15 minutes), so that you can ask a
follow-up question right away. You set when it is woken during [setup](setup-vbkb.md#wake-times).

If you give the AI a question that takes too much time, you get a notice instead of the answer (see below).

## Fixed answers

Sometimes the system replies with a fixed sentence. The sentences can be changed; by default they read like
this:

- **Question too complex.** The AI took longer than the allowed time (default 3 minutes):
  “Your question could not be answered — it took longer than 3 minutes. Please narrow it down, for example
  to a single case.” There is no second attempt; narrow the question down.
- **Not answerable.** “Your question could not be answered.” There are two reasons for this:
  - **After a few minutes:** the AI could not be reached for that long (default 5 minutes), or its budget or
    quota is used up. The question is not caught up on later; ask it again then.
  - **Right away:** the AI failed on this question itself, for example because the text is too long. There is
    no second attempt. Shorten the mail, above all any text you sent along. In a test with Claude, a mail with
    about 2 MB of text still went through, one with 3 MB did not.
- **Data server not reachable.** “The drive is not available at the moment, please ask again later.”
- **When filing,** the sentences are different. Send your mail with the files again later.
  - “Nothing filed: a drive of the data server is not available at the moment. Please send your message with the files
    again later.” The drive was missing for a few minutes (5 by default).
  - “Nothing filed: the AI could not process your message. Please send it with the files again later.” The AI could not
    be reached for a few minutes, or it failed at your mail itself.

If, on the other hand, **sending** the answer gets stuck (the mail system cannot be reached), the system keeps
trying at first and gives up after an hour (default) **without a message**.

## No answer

Anyone who is **not on the list**, or who leaves out the **secret code** or writes it wrongly, gets **no
answer and no error message, ever**. That is intentional: a sender address can be forged, the code cannot.
The mail is simply ignored. Go through this:

1. Is the code in the **body** (not the subject) and written **exactly** as it is?
2. Did the mail come from a **registered address**? Every further address has to be on the list as well.
3. Does the mail have a **body**, not only an attachment?
4. Look in the **spam folder**.
5. If that does not help, check the setup ([setup-mail.md](setup-mail.md)) or ask your AI agent.

There is also no answer if nothing is left of the question after the cutting off (see the next section).

## Old mails and quotes

The system reads only the **upper part** of the mail. From the **first line** that looks like the header of a
quoted older mail, everything after it counts as a quote and is cut off. These are recognized as a quote
header (default, German and English):

- a line like “Am … schrieb …:” or “On … wrote:”,
- a line that starts with “-- Ursprüngliche …” or “-----Original Message”,
- any line that starts with “>”.

What does that mean for you?

- **Write the question at the very top**, above any quote. What is below the quote header is not read.
- **The secret code** is searched for in the **whole text**, including the quoted part. But it is removed from
  the question itself only at the top. So it is safest to put it **at the top** too, next to the question.
- **Replies to an older mail** therefore work if the question and the code are above the quote. A new mail
  is still the safe way.

## Having originals sent

If you ask for the file itself, it comes back as an **attachment**: “Send me the delivery note for order P-2026-014.”

- **One sure hit:** the file is attached. The text gives its name, date and folder, for example “Attached:
  Delivery-note.pdf from 2026-11-03 — …”. That way you notice right away if a number was misunderstood.
- **Several hits:** nothing is attached. You get a **numbered list** (“Several files match, so none is
  attached. …”, with number, name, date and folder on each line). Reply with **just the number**, for
  example “2”. Then that file comes, without the AI being asked again. The list is valid for **a limited
  time** (default 30 minutes; the answer names the minutes). The secret code must also be in the reply with
  the number. The number must be **at the very start** of your text, before any signature or quote. If
  another question starts with a small number during that time, it may be taken for a number from the list;
  ask such questions as a full sentence.
- **No hit:** “No matching file found, nothing attached.” After that it says where it searched and why a path
  does not count (for example “does not exist”). It also says “does not exist” for files from folders you have
  excluded from being read in: they are not sent.
- **Only some of them:** if not all requested files arrive, “Cannot be sent:” stands below the attachment or the
  list, with path and reason for each file.
- **Limits you set:** files above the size limit (default 20 MB) are not sent; the answer gives the size and
  the limit. Only a certain number of files per day and sender go out (default 20): “… files have already
  been sent to you today; no more than … are sent per day. Nothing attached.”
- Sending originals can also be switched off completely; then only text comes back. If someone asks for a file,
  the answer says below: “Files are not sent this way.”

Files are sent **only to the registered address** that asked.

## Filing files

Only if the **“Mobile upload”** add-on is switched on. If it is off, attachments are ignored and the mail is
treated like a question.

**How it works:** send the file as an **attachment** of a new mail, with the secret code in the body, and say
where it belongs: “File this as a contract under order P-2026-014.”

- The file goes into an **existing folder** on the data server. A new folder is **never created**. The AI
  picks the folder from your text; if the target is not certain, nothing is filed.
- **If the folder exists more than once**, for example on two drives, add the place, and put it in the body of the
  mail, not in the subject: the name of the drive, a folder above it that only one of the places has, or the full
  path. If the place is missing or not clear, **nothing is filed**, not even on a guess. The answer names the
  places; then send the file again, with the place in the body.
- The answer has **one line per file**: “Filed: <full path>” or “Not filed: <name> — <reason>”.
- **Nothing is overwritten.** If a file with this name is already there, it is not filed.

**Possible reasons for “Not filed”** (the sentences appear in the answer exactly like this):

- “Office document with macros, never accepted” and “executable file, never accepted”: this always applies,
  even if the file type would otherwise be allowed.
- “file type "…" is not allowed”: this file type is not permitted. Allowed by default are, among others, PDF,
  Word, Excel, PowerPoint, pictures, plans (dwg, dxf), ZIP and mails (eml, msg).
- “file has no extension, file type unknown” and “not a readable Office document”: the file cannot be
  classified or is damaged.
- “larger than … MB”: the file is too large (default 50 MB).
- “limit of … files per day reached”: that is it for today (default 50 filings a day); try again tomorrow.
- “the AI did not name a target”, “the AI found no target within … s”, “target "…" is not valid: …”, “folder
  "…" does not exist on any drive of the data server …; folders are never created”: the target was unclear or
  does not exist. Name the case and the kind of file more precisely in the mail.
- “folder "…" exists more than once (…); please send the file again and name the place in the message”: the
  places are in the brackets. Name one of them in the body of the mail.
- “a file with this name already exists at the target (…); files are never overwritten”: rename the file.
- “no write permission on the data server (…)” and “target not allowed (…)”: this is an error in the setup;
  check the scan computer's permissions on the data server.
- “This sender is blocked from filing; nothing filed.”: this address is blocked from filing (see “Lost
  phone”).

**Note:** **ZIP files** are filed but never unpacked. There is no virus check.

## Forwarding

If you forward a mail so that its attachments or the mail itself are filed, there are two ways. They differ
in **what** is filed.

### Forwarding normally

The system recognizes a forwarded mail by its **subject**: it starts with “WG:”, “Fwd:”, “FW:”, “Wtr:” or
“TR:” (the list can be changed; upper and lower case do not matter). If no mail is attached as a file, this
applies:

- At most the **attachments** of the forwarded mail are filed (each like a file of its own, with the rules
  above).
- The **mail itself is not filed**. The answer tells you in one line below, also if no attachment was filed: “The
  forwarded mail itself is not stored. To put it in the dossier, forward it again with “Forward as attachment”.”

### Forwarding as an attachment

If the **mail itself** should go into the folder, forward it with **“Forward as Attachment”**:

- The mail arrives as a **file with the extension .eml**. If the attachment has no name, the file is named
  like the mail's **subject**. If the attachment has another name without “.eml”, “.eml” is added.
- In addition, **its own attachments** are filed next to it as separate files, **one level deep**:
  attachments of attachments of that mail are not pulled out separately.
- “.eml” and “.msg” are among the default file types; if they have been removed, the mail is rejected
  (“file type … is not allowed”).

### Where do the instruction and the secret code go?

Write the **instruction and the secret code in your own text at the top**, **above** the forwarded part.
What is below a quote line (“-----Original Message-----”, “On … wrote:”, lines with “>”) is not read.
Example of the text at the top:

> YOUR-SECRET-CODE
> File this as a contract under order P-2026-014.

### How do I forward “as an attachment”?

Most mail programs offer it in the **“Forward” menu** (for example as a separate item next to normal
forwarding). On a **phone** this item is often missing. If you cannot find it there, forward from a
computer, or file only the attachments and leave the mail out.

### Forwarded mail without an attachment

If the forwarded mail has **no attachment**, there is nothing to file. The system treats it like a
**question**: your text at the top is read, and the answer is that of a normal question.

## Lost phone, code made known

Act **at once**. How to do it is in [setup-mail.md](setup-mail.md); your AI agent guides you through:

- **change the secret code**, so that the old one no longer counts,
- **block the address for filing** and take back what was filed since a certain time: files that are still
  **unchanged** go into a **quarantine**; what has been edited in the meantime stays where it is and is only
  reported to you, so you can check it by hand.
