# Questions on the road by Telegram

What applies to all ways of asking on the road — single messages, always naming the case, what works on the road and what does not — is in the section "Questions on the road" of the [general guide](user-guide.en.md). This page covers what Telegram adds — above all: you can **speak** your question. A voice message is enough; the scan computer converts it to text by itself.

### Switching it on

The **"Telegram"** add-on is already installed with vbkb; you only need to switch it on. **Ask your AI to do it**, for example "switch on questions by Telegram": it guides you through, from creating the bot to releasing accounts, and sets up **speech recognition** for voice messages along the way. The same goes for **mobile upload**: "switch on mobile upload". All the details are in the guide [setup-telegram.md](setup-telegram.md) in the `docs` folder.

### Admin page

You manage released accounts, new releases and the bot's key on the **admin page** in the browser: start it with `vbkb_admin.sh` (Linux) or double-click `vbkb_admin.cmd` (Windows). It can only be reached on the scan computer and closes after 30 minutes without use (default). Everything for Telegram is there under "On the road" on the page **"Telegram"**; that is also where you switch the add-on on and off. You save changes with "Review and save", and the bot's key on its own with "Set". "Check connection" shows whether the bot answers.

---

## At a glance

By Telegram you reach the memory from anywhere, from your phone, through your bot — **by voice** as well, without typing. You can:

| You send … | … and get |
|---|---|
| a **voice message** with your question | "Understood: …" with the recognized text, then the answer |
| a **question** as text: "Who is the contact person for order P-2026-014?" | the answer in the same chat, from dossiers, project pages and notes |
| a request for a **file**: "Send me the delivery note for order P-2026-014." | the file in the chat; if several match, a list to choose from |
| a **document or photo** with the caption "File this as a contract under order P-2026-014." | the file in the right folder on the data server; the scan computer then reads it in like any other |

Filing only works if the **"Mobile upload"** add-on is switched on as well; you ask your AI for that too.
A folder is never created and nothing is ever overwritten.

Answers only go to those you have **released**, once and in the one-to-one chat with the bot. Everyone
else gets nothing, not even an error message. If a phone is lost, you block the access and take back what
was filed (last section).

## Getting released once

The bot only answers Telegram accounts you have **released**, your own included. This is how it works:

1. From your phone, open the **Telegram bot** and send it a **text message**, for example the "Start" that Telegram offers when you first open it. A picture or a voice message is not enough for this: only text messages from unknown senders are noticed.
2. Open the **admin page**, page "Telegram", and press "Look in Telegram". The account appears under "Unknown senders", with the **name on Telegram** (the @username if there is one, otherwise first and last name) and the **Telegram identifier** (a number).
3. Press "Release" in that row. You can change the name beforehand. A missing @username is no obstacle; you then recognize the entry by the name as it appears on Telegram.
4. Until then the **bot does not answer**, not even with an error message. That is intentional.

Do the same for every further person who is to use the bot. The release applies to the **one-to-one chat** with the bot. If a Telegram access changes (new account), it has to be released again.

---

## Asking by text

Write to the bot like in any chat, with a **complete question including the case**:

- "What is the phone number of the contact person at the client of order P-2026-014?"
- "Bring me up to date on order P-2026-014."

Every message stands on its own; the bot does not remember the previous one.

### When does the answer arrive?

**Not right away.** The system only checks for new messages at certain intervals (by default about every minute), and then the AI still needs time. Expect a few minutes. Do not send the question again: it will be answered as soon as it is its turn.

**If the scan computer is asleep** (energy saving mode), it only fetches your message after it is next woken; the answer takes that long too. Telegram keeps messages for a bot for 24 hours at most; if the computer sleeps longer than that, or is switched off for that long, older ones are lost. After fetching, it stays awake for a while (15 minutes by default) so that you can ask a follow-up question right away. You set when it is woken during [setup](setup-vbkb.md#wake-times).

- **Long answers** arrive in **several messages**, one after the other (Telegram allows at most 4096 characters per message).
- **Editing does not count.** If you made a typo and changed the sent message afterwards, the bot does not notice. Send the question again.
- **One-to-one chat only**, not in a group. Messages in groups are ignored. Stickers or a shared location are not questions either.
- **Forwarded Telegram message:** the bot treats it like any other message, with no special rule. A forwarded file counts like a sent file (see "Filing files").

---

## Voice messages

You can also send the bot **a voice message**. The scan computer converts it to text by itself.

- The answer begins with **"Understood: …"** and the recognized text. That way you can see what arrived.
- **Misheard?** Then the answer will not fit either. Especially for **numbers** (order, case), when in doubt **type** instead of speaking.
- **Too long:** there is an adjustable maximum duration (40 seconds by default). If your voice message is longer, it is not processed, and the bot asks you to keep it shorter — one question per message.
- **Nothing understood:** if nothing was recognized in the recording, the bot asks you to record it again, ideally without background noise.
- **Not retrievable:** if the message cannot be fetched from Telegram, the bot asks you to send it again.
- Speech is recognized in **one fixed language**, which you set; there is no automatic language detection.

---

## What you can get as an answer

Besides the actual answer, there are fixed notices:

| Notice | When |
|---|---|
| Your voice message was **too long** and was not processed | Longer than the set maximum duration |
| **Nothing could be understood** in your voice message | Silence, noise, nothing recognized |
| Your message **could not be retrieved** | Telegram does not release the file; send it again |
| Your question **took too long**; please narrow it down, for example to a single case | The AI exceeded the allowed computing time (three minutes by default). There is no automatic second attempt: narrow the question down and send it again |
| Your question **could not be answered**, after a few minutes | The AI was unreachable for that long (five minutes by default), or its budget or quota is used up. The question is not picked up again later: ask again another time. If the message itself could not be fetched or recognized, the notice only comes after an hour |
| Your question **could not be answered**, right away | The AI failed on this question itself. There is no second attempt: ask a shorter question or put it differently |
| The **drive is not available** at the moment, please ask again later | The data server could not be reached for the file |
| “**Nothing filed:** a drive of the data server is not available at the moment. Please send your message with the files again later.” | When filing: the drive was missing for a few minutes (five by default) |
| “**Nothing filed:** the AI could not process your message. Please send it with the files again later.” | When filing: the AI could not be reached for a few minutes, or it failed on your message itself |

The exact sentences can be changed.

---

## Having originals sent

Ask for the file itself: "Send me the delivery note for order P-2026-014." It arrives as an attachment in the same chat, after the answer text.

- **One clear hit:** the file is attached, together with the note "Attached: name from date" with the folder.
- **Several hits:** you get a **numbered list**, nothing is attached. Reply with just the **number**, for example "2", and that file is sent. The list stays valid for a limited time (**30 minutes** by default, adjustable). After that, ask again.
- **No hit:** the answer says where it searched. It also says "does not exist" for files from folders you have excluded from being read in: they are not sent.
- **Only some of them:** if not all requested files arrive, "Cannot be sent:" stands below the attachment or the list, with path and reason for each file.
- **Sending switched off:** then only text comes back. If you ask for a file, the answer says below: "Files are not sent this way."
- **Limits:** files above the allowed size are not sent (50 MB by default, Telegram does not accept more from bots anyway), and only as many files per day go to one identifier as are set (20 by default). Once the limit is reached, the answer says so and attaches nothing.

Files are only ever sent to **your released chat**, never to anyone else.

---

## Filing files

Only if the **"Mobile upload"** add-on is switched on. If it is off, an attachment is ignored, and the message counts as an ordinary question.

Send the file **as a document or as a photo**, and write **in the caption** where it belongs: "File this as a contract under order P-2026-014." The caption is the text; without it the AI does not know where to put it.

- **Photos** arrive in the largest version and are named `photo_…jpg`. Sent as a **document**, files keep their name.
- The file goes into an **existing folder** on the data server; a new folder is never created. If the target is unclear, nothing is filed.
- **If the folder exists more than once**, for example on two drives, add the place in the caption: the name of the drive, a folder above it that only one of the places has, or the full path. If the place is missing or not clear, **nothing is filed**, not even on a guess. The answer names the places; then send the file again, with the place in the caption.
- The answer gives the **full path** for each file: **"Filed: …"** — or **"Not filed: name — reason"**.
- **Nothing is overwritten.** If a file with that name is already there, it is not filed.

**Reasons for "Not filed"**, in plain words:

| Reason in the answer | Means |
|---|---|
| Office document with macros | Never accepted |
| executable file | Programs are never accepted |
| file type is not allowed / file has no extension | This file type is not permitted |
| not a readable Office document | The file only looks like one, but is damaged or something else |
| larger than … MB | Too large; the limit is adjustable (50 MB by default) |
| limit of … files per day reached | Nothing more goes through today (50 per day by default); try again tomorrow |
| the AI did not name a target / found no target | The target was unclear or the question too broad; write the caption more precisely |
| target is not valid / the folder does not exist | The named folder does not exist; none is created |
| the folder exists more than once | The answer lists the places; send the file again and write one of them in the caption |
| a file with this name already exists at the target | Never overwritten; rename the file and send it again |
| no write permission on the data server | Error in the setup; check the scan computer's permissions on the data server |

**ZIP files** are filed, but **never unpacked**.

If your identifier is blocked from filing, the answer says so, and nothing is filed.

---

## Lost your phone?

Act **immediately**. How to do it is in [setup-telegram.md](setup-telegram.md); your AI agent guides you through. Block the identifier from mobile upload and take back what was filed since a certain point in time: unchanged files go into a quarantine folder, files that have been edited since stay where they are and are only reported to you, so you can check them by hand. If the identifier is not to use the bot at all any more, remove it from the release list.
