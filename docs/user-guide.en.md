# How to work with vbkb

For everyone who works with the knowledge base at their workplace. How to set it up is described
in the setup guide (`setup-vbkb.md`).

This guide talks about your **company** and your **colleagues**. If you use vbkb on your own, for
example at home, everything applies just the same: the file store is then your own folder.

**The most important advice first: ask your AI.** Skim this guide and let your AI explain the rest,
for example with "How does that work again?" or "Why is case 1234 missing?". The description of
the whole system is in the memory (folder `Knowledge-Base-Docs`). Your AI can look things up in
it.

---

<!-- ZEICHNUNG gedaechtnisse.en -->

## At a glance

Your file store on the server stays as it is. The **scan computer** keeps reading along and writes
what it has read into the **memory**: a shared folder that everyone can read. The scan computer can
be a computer of its own or your server itself. Everything can also run on one computer, for
example your own: file store, scan computer and memory. You decide this during setup. For working
with it, it makes no difference.

You work with the AI at your workplace: you ask, the AI searches the memory and finds what you are
looking for. You do not have to read in or maintain anything.

There are also two memories at your workplace that are not part of vbkb: the **internal AI
memory**, in which your AI keeps its instructions, its memories and the installed skills, and your
**personal memory**, for example a notes folder of your own. Both exist only on your computer; the
scan computer cannot see them.

---

## Your folders

The scan computer knows two kinds of folders. Which folders are which kind is decided during
setup.

### Free folders

Most file stores are built this way: a folder **Invoices**, one **Contracts**, one **Insurance**,
one **Taxes** — sorted by topic, without a number. For every free folder the scan computer creates
in the memory:

- a **list of all documents**, by subfolder,
- a **page for the browser** with all files to click on,
- the **full text** of every document.

That way your AI can find a document even through a word that appears only in the text: "Which
invoice from the city utilities was the highest?" or "Where does my rental contract state the
notice period?"

During setup every data source gets a sentence saying what it is for, and your AI learns where
each one is on your computer. **What each subfolder holds, you tell your AI once yourself**, for
example: "The Invoices folder holds all incoming invoices, one subfolder per year." Have it
remember that. The program does not know this; your AI then searches specifically in the right
folder.

If there are several versions of something, your AI searches all free folders and names the one that
applies.

There is no dossier, overview, notes, keywords or list of contradictions for free folders.

### Cases

A **case** is anything you manage with a **number**: an order, a quote, a project, a customer. There
is one folder per case in the file store. Here the scan computer does more: it creates a
**dossier**. It says what the case is about, who is involved, which dates and amounts there are,
and it is kept up to date automatically. On top of that there are notes for everyone and the
possibility to correct entries. The next sections describe this.

Many have both: free folders for general matters and a few cases for customers or projects.

## What you say to your AI

| I want to … | I say, for example … | What happens |
|---|---|---|
| search in a free folder | "Which invoices from the city utilities did I get in 2026?" | The AI searches the Invoices folder, in the full text as well |
| find something in any document | "Where does my rental contract state the notice period?" | The AI searches across all folders |
| work on a case | "Open case 1234" · "The case on Garden Street" | The AI reads the dossier, tells you where things stand and names new documents that have not been read yet or are not in the dossier yet |
| find a document | "Where is the expert report for 1234?" | The AI names the folder and file name |
| ask across all cases | "Which cases did we have with company X?" | The AI searches across all dossiers. It does not find cases without a dossier this way |
| get a dossier for a case that has none yet | "Make a dossier for 1234" · later "Is it done?" | The case goes ahead of all others |
| have new documents in the dossier right away | "Bring 1234 up to date" · later "Is it done?" | What is new is read before all others and worked into the dossier |
| have a case read right away or once more | "Request a deep scan for 1234" · later "Is it done?" | The scan computer reads it before all others; the AI checks when you ask |
| find contradictions | "Find all contradictions in 1234" | The AI goes through the full text of the case and names what does not fit together |
| settle a contradiction | "March 14 is right" · "That is not a contradiction" | Your decision is in the notes, the contradiction counts as settled |
| record something for the team | "Note for 1234: …" | An entry with the date and your name, all colleagues see it |
| correct an entry in the dossier | "For 1234 it says client X, the right one is Y" | The overview picks it up on the next run |
| answer a mail in a conversation | "Take the mail" | With the mail assistant for Thunderbird, see below: the AI reads the mail, names the case and writes the answer with you |
| find out how something works | "How does that work again?" · "Why is case 1234 missing?" | The AI looks it up in the description of the system |

Instead of "case" you can use the word your company uses, for example "quote 1234" or "order
1234". Whole sentences work just as well.

---

## Skills

How does your AI know how the knowledge base is built? From **skills**: short instructions that
tell it where things are in the memory and what it may read or write there. You do not have to call
them up. You say what you want, as in the table above, and the AI picks the right skill by itself.
The skills are supplied for opencode and Claude Code.

| Skill | What for | Does it change anything? |
|---|---|---|
| `vbkb-navigation` | find cases, documents and folders, read the dossier, name new documents | No, it only reads. |
| `vbkb-case-notes` | notes for the team, corrections to the dossier, settled contradictions | It writes only into the `_Notes.md` of the case. |
| `vbkb-findings` | name, search for and filter contradictions between the documents of a case, and settle them with you | It adds to the case's list of contradictions. Your decisions go into the `_Notes.md`. |
| `vbkb-deep-scan` | request a dossier or a deep scan, have a dossier brought up to date; check on your question whether it is done | Only after your yes does it put a request into the inbox. If one is already there, it tells you it is still waiting. |
| `vbkb-docs` | answer questions about the knowledge base; say whether the scan computer is running or has a fault | No, it only reads. |
| `vbkb-mail` | work on mails from Thunderbird; only there if you have set up the mail assistant | It writes answers and appointments into a folder on your computer. At your word it files a mail or an attachment in the folder of the case. It cannot send anything. |
| `vbkb-setup` | set up a computer, check or change the setup | Yes: the vbkb settings on this computer and entries in the settings of your AI agent; on the scan computer also the skills in the memory. |

### Where the skills come from

The skills are in the memory in the folder `Skills`. You do not have to install or update anything:
when new versions are published there, every workplace gets them by itself.

- **opencode** reads the skills directly in the memory. Do not change them there: they are the same
  files for everyone.
- **Claude Code** gets a copy. Every time you start a new session, your computer compares it.
- **Your company's skills:** If your company puts its own skills into the `Skills` folder in the
  memory, every workplace gets them the same way.
- **Same name:** If you have a skill of your own with the name of a supplied one, opencode uses the
  supplied one. With Claude Code yours stays, and the supplied one is not installed.
- **Exception, the mail assistant:** Its skill `vbkb-mail` does not come by itself. It is installed
  and updated only when you tell your AI: "Set up the mail assistant".

The following applies to Claude Code only:

- **Your own version:** If you change a skill on your computer, or have your AI change it, your
  version stays as it is. The comparison does not overwrite it. If there is a newer supplied
  version, your AI tells you once.
- **Back to the standard:** Delete the skill's folder (to the recycle bin). At the next session
  the supplied version comes back. Your AI can tell you where the folder is.
- **Nothing gets lost:** Replaced skills and skills that are no longer supplied go into a backup;
  nothing is deleted.

---

## What is in the dossier

At the very top are the **key facts** of the case at a glance: what it is about, who is involved,
dates, amounts. The AI reads every document for this. Then a program checks whether every company,
every date and every amount really appears in a document. The AI cannot make up a date.

What is not certain is shown visibly in boxes of their own:

| Box | Means |
|---|---|
| **Open contradictions** (with their number) | Two documents say different things, or a passage can be read in two ways. The values are shown with their documents. "see also …" names a further document on this. |
| **Missing** | This entry appears in no document. |
| **Taken from the notes** | A colleague has corrected or added the entry. |
| **Not taken over** | Read, but not confirmed by the check. |

Below the open contradictions there may be a line saying how many **more findings** are on record:
settled ones, ones resolved by a later document, and ones your company has chosen not to show. Your AI
shows them if you ask. How to settle a contradiction is described under
[Settling contradictions](#settling-contradictions).

Below come the list of all documents, the parties and the team's notes. If the AI has evaluated a
document, **keywords** appear in its row of the list. That way your AI can also find a document
whose name says nothing about its content.

Your company decides which sections and entries the project page has. It does so in the administration
on the scan computer, on the page "Dossier".

Two lines on the project page say that something is still missing:

- **"Not prepared yet …":** The AI has not filled this dossier yet. For active cases that happens by
  itself, for old ones often only much later or only on request, see
  [How up to date the dossier is](#how-up-to-date-the-dossier-is).
- **"Not evaluated: …":** The AI has failed twice on the documents or notes of this dossier and is
  not trying any further. Keywords and facts from them are missing. Request a deep scan once.
  If the line comes back afterwards, take a look at the scan computer; the AI agent there helps you
  with it.

And on working with the dossier:

- **Several matches:** If a number or a name fits several cases, the AI is supposed to show the
  list and ask instead of choosing by itself.
- **The original is what counts.** The dossier is there for finding and sorting things. Amounts
  appear there for orientation, with a reference to the document.

---

## How up to date the dossier is

When something new arrives, the knowledge base catches up in two steps: first the scan computer
**reads** the documents, then the **AI** writes the dossier from them.

| Step | What is known then | When it is there |
|---|---|---|
| **Reading** | every document with name, folder and date, and its full text | usually shortly after it is filed, later if there are many or scanned documents; in cases and folders where nothing has changed for more than a week, sometimes only the next morning |
| **Dossier** | the key facts, see above, and keywords for the documents | usually the next morning; if an important document arrives, such as a contract or an order, it is added to the dossier overnight in the same way |

The AI writes the dossiers at night and on weekends. If there is a lot to do or if the AI is fully
used, it takes longer; the most recently changed cases come first.

**In the first period after setup** the gap is large: it takes several days until everything has been
read, longer if you have a very large number of files. The dossiers of the old cases only come bit by
bit, over months if there are many. This is how you notice it:

- **Working on a particular case** is possible even without a dossier. Your AI then searches the full
  text.
- **Asking across all cases**, for example "Which cases did we have with company X?", finds only cases
  that already have a dossier.
- **You need a dossier sooner?** Say "Make a dossier for 1234", and the case goes ahead of all others.

Your company can set a cutoff date. Older cases then do not get a dossier by themselves, only their full
text is there. If a file is changed there after the cutoff date, or if you request the dossier, one is
created there too. What counts is the date the file was changed, not the day it was filed.

The scan computer can also be set up so that it **sleeps** in between and wakes at fixed times
(energy saving mode). Then it works through everything as soon as it is awake, during the day as
well. While it is asleep, nothing happens: new documents and requests wait until it next wakes.

### New documents when you open a case

A colleague put documents into the folder of the case this morning, and you open it at noon? When you open
a case, your AI compares the folder with the memory and tells you what is missing:

| The AI says, for example | means |
|---|---|
| "3 new files are not in the memory yet: …" | The scan computer has not read them yet. The AI names changed files in the same way. |
| "Documents of December 29 are not in the dossier yet." | They have been read, but the overview does not know them yet. The AI says this only for the important documents the dossier is built from, such as a contract or an order. |
| none of this | It found nothing new. |

**You can work with them right away.** If the new documents belong to your question, the AI reads them itself
and tells you that the overview does not contain them yet.

At the end it asks: **"Shall I have the case brought up to date now?"** Say yes if the dossier cannot wait
until the next morning. If you say no, the new documents still get into it by themselves.

- **If a file has been there for more than two days** and is still missing, your company may have excluded it
  from being read in. The AI then tells you so.
- **With very large folders** or a slow network, the comparison stops after about 20 seconds. The AI tells
  you that it could not look at everything.
- **Claude Code** may ask whether it is allowed to run a script for this. That is fine: it only reads the
  names and times of the files and changes nothing.

### Requesting a dossier

If you open a case that has no dossier yet, your AI tells you so and answers your question from the full
text. Then it asks: **"Shall I have a dossier created for the project?"** Say yes if you need the
overview or if the case should turn up in searches across all cases. You can also ask for it yourself:
"Make a dossier for 1234".

The scan computer then reads what is still missing, and the AI writes the dossier, both before all other
cases and during the day as well. Every dossier uses AI capacity; request only what you need.

### Requesting a deep scan

**Deep scan** means: read this case now, before all others. You rarely need it, because the scan
computer reads every new or changed case in full by itself. It helps if

- a case or a free folder has not been read yet and you do not want to wait,
- a file was not read, or not completely: it is then tried once more,
- your company has excluded old years from being read in and you need a case from them.

This does not create a dossier, and it does not add to an existing one. If there is none, request the dossier; the case is then read as well.

### Asking whether it is done

**Ask your AI**, for example "Is the dossier for 1234 done?" or "Is the deep scan done?". You are not
notified; the AI checks as soon as you ask. It answers, for example:

- **Still waiting:** It is not the case's turn yet, or it is being worked on right now. The scan computer
  starts reading as soon as it has finished the case it is reading at the moment. If it is asleep, it only
  starts after it next wakes. A dossier may also have to wait until AI capacity is free again.
- **Done:** With a deep scan, every document the scan computer can read has been read; with a dossier,
  the overview is there too.
- **Did not work:** The AI tells you why, as far as the scan computer says so, for example because
  the number does not exist. Check the number and request again. If that does not help, take a look
  at the scan computer; the AI agent there helps you with it.

---

## Notes for everyone — and corrections

For every case there is a file `_Notes.md` in the dossier for the team. What is in it, all
colleagues see. The scan computer only reads it and never writes into it.

### Notes

Phone calls, agreements, loose dates: everything you do not want to forget and that colleagues
should know. For example: "Note for 1234: The contact person at the customer is now Ms. Y." The AI
writes it into the notes under today's date.

**The question behind it: Do colleagues need this for this case?** If not, it does not belong in
the notes.

### Correcting an entry

If something in the overview is wrong or missing, just say so: "For 1234 it says client X, the
right one is Y." The correction goes into the notes, in a section of its own with date, time and
your name. After the AI's next run, usually the next morning, it appears in the overview, in the box
"Taken from the notes", with your name as the source. No later run overwrites it. If you
withdraw a correction, the old entry does not come back either.

### Settling contradictions

The contract says March 14, the confirmation says March 21: the knowledge base collects contradictions
like this for every case in **one list for everyone**. The open ones are on the project page.

- **While you work:** After the answer, your AI names the open contradictions that belong to the topic,
  with both values and both documents. It does not mention what does not belong to the topic; that stays
  in the list.
- **Finding all of them:** Say "Find all contradictions in 1234". The AI goes through the whole case and
  names everything that is open. If it is too much, say "Filter that by our rule".
- **Settling:** Say what applies ("March 21 is right") or that it is none ("That is the same company, just
  spelled differently"). The AI writes it into the notes with the date and your name. From then on the
  contradiction counts as settled for everyone. You see that on the project page after the next run.
- **Reopening:** "Reopen the contradiction about the delivery date."

The AI enters new contradictions into the list by itself. **Claude Code** asks for your permission when it
does, usually twice: whether it may write a file and whether it may run a script. Both are fine. If you
choose "always allow" for the script, it usually does not ask again in this folder. For the file it asks
once in every new conversation. In **auto mode**, which we recommend for normal office work, it usually
enters notes and contradictions without asking: you switch it on in the desktop app with the mode selector
under the message box, in the terminal with Shift+Tab.

A **newer document** resolves a contradiction by itself, but only if it makes clear what applies.
Otherwise the contradiction stays open, and the document is listed with it as "see also …".

**What is shown** is decided by two filters. Nothing gets lost, the list stays complete:

- **Your company's filter** applies to the project page and so to everyone. It is set in the
  administration on the scan computer under "Which contradictions are shown". Your AI helps you write the
  text for it and uses a case to show you what it does.
- **Your own filter** applies only to you. Tell your AI "I never want to see contradictions about delivery
  notes". It remembers this in your personal memory. The project page does not change because of it.

### By hand, without an AI

You can also open `_Notes.md` yourself in any text editor. This is what the file looks like:

```markdown
## 2026-12-17
Customer called, the delivery is to be moved to March.

## Changes to the dossier
- 2026-12-17 09:40 mmeier: Contact person at the customer is now A. Schmidt
<!-- End of changes -->
```

- **Note:** a heading with the date (`## YYYY-MM-DD`), the text below it.
- **Correction:** in the section `## Changes to the dossier` a line
  `- YYYY-MM-DD HH:MM <name>: <text>`.
- The headings must be written exactly like this. Otherwise the correction is not recognized.
The words depend on the language that is set. In German the section is called
`## Änderungen an der Akte`.

---

## Without an AI: looking in the browser

The knowledge base also has pages that open in the browser. They are in the memory in the
folder `Web`. The start page is `index.html`.

From there you can get through all folders of the memory:

- **Case lists:** all cases as a list with a search field, filterable and sortable by any
  column.
- **Free folders:** The page "General" lists the free folders that have been read, with the number of
  documents and the time the folder was last read ("As of"). Below that it says which files could not be
  read and why.
- **Opening:** Every case and every free folder has a page of its own, for cases with the keywords
  per document. From there one click leads to the original on the server.
- **Start page:** It also shows whether the scan computer is running and whether there is a
  fault. If it is asleep as planned, that does not count as an outage.

---

## Good to know

- **The dossier follows the folder.** If someone renames or moves a folder, the dossier goes along.
- **A quote becomes an order.** If the search for this is switched on, the scan computer recognizes from
  identical files which quote belongs to an order, and links the two dossiers to each other. If several
  quotes fit, there is only a hint in the order. The search runs once a day and only if all drives were
  reachable and all cases could be read, otherwise the next day.
- **Not everything is text.** Plans and images appear by name in the directory. What can be seen
  in them is not read.
- **Bulk data**, that is, many files of the same kind such as daily reports, time sheets or
  forms, appear as one line with the number and the period.
- **Files inside ZIP and other archives** are captured too. Nobody has to unpack them.
- **What should not go into the knowledge base**, your company can exclude. The scan computer does not
  read such folders. Your AI at the workplace can still open them on the server if you have access there
  yourself: what counts for that are the permissions on the server.
- **Old years** can be excluded from being read in by your company. On request it works anyway.
- **The file store stays untouched.** The scan computer only reads and changes nothing on the
  server.

---

## If something does not work

First ask your AI what is going on: "Why is case 1234 missing?" or "What does this entry mean?".
It looks in the description of the system and can check for itself what is running right now.
Most of the time the answer is simple:

- The case has not been read in yet.
- A folder is deliberately excluded.
- The case has been read but has no dossier yet.
- A request is still waiting.
- The scan computer is asleep right now.

If that does not help, take a look at the scan computer; the AI agent there helps you with it.

### Pages are missing from the text that was read

You can open a PDF by hand, but your AI says that pages of it have not been read. The reason is in the
text that was read from the document:

- **"Pages not read because time ran out":** This is the most common case. Recognizing a scanned page took
  longer than allowed (one minute by default), for example because the scan computer was busy. Request a
  deep scan for the case, and exactly these files are read once more. If it happens often, raise the
  "Time limit per scanned page" on the scan computer and then request again.
- **"Pages not read because of errors":** Request a deep scan here too. If nothing changes, open the file
  by hand and save it again.
- **"Only the first … of … scanned pages read":** Only a certain number of scanned pages is read per file
  (30 by default). A deep scan does not change that. Raise "Pages per scan" on the scan computer; after
  that, only the files that were cut off are read again.

Until then, look up the missing pages in the original, or ask your AI to do it.

---

## Mails from Thunderbird

If you work with Thunderbird, the mail assistant helps you right at the mail:

- **Filing:** One click, and the mail or its attachments are in the right folder of the case.
- **Saying briefly what to do:** "Reply that the date is fine, and enter it." The answer and the
  appointment open ready.
- **In a conversation:** For anything bigger, you give the mail to your AI, and it writes the answer
  with you.

You read every answer and send it yourself.

The **mail assistant** is optional. Tell your AI "Set up the mail assistant", and it takes you
through the installation. Everything else is in its guide:
[user-guide-mail-assistant.en.md](user-guide-mail-assistant.en.md)

---

## Questions on the road

On the road you can ask the memory questions by **email** or by **Telegram**, have **originals**
sent to you and **file documents**. This works only if the add-on for the channel is switched on,
and for filing also "Mobile upload". How to switch on both and how it works in detail is described
in the guide for the channel:

- **By email:** [user-guide-mail.en.md](user-guide-mail.en.md)
- **By Telegram:** [user-guide-telegram.en.md](user-guide-telegram.en.md)

For both it holds: on the road you send **single messages**. There is no conversation like at your
workplace: every message stands on its own. **So state the whole context every time**, above all
the case:

- "What is the phone number of the contact person at the client of order P-2026-014?"
- "Bring me up to date on order P-2026-014."
- "Who is the contact person on order P-2026-014?" — not just "And who is the contact person there?"

- **Read only and short requests.** On the road the AI only reads: writing notes, creating
  documents or working on something for longer does not work on the road.
- **Ask narrowly.** If a question is too broad ("all cases with …"), you get a hint to ask it more
  narrowly.
- **Cases without a dossier:** The answer about them may be thin. Have a dossier created at your
  workplace if you want to ask about the case on the road.
- **If the scan computer is asleep,** the answer only comes after it next wakes.
- **Nothing private.** Your message stays in your company's mailbox or chat and goes to the AI
  service.

<!-- ZEICHNUNG unterwegs.en -->

---

## Terms

| Term | Meaning |
|---|---|
| **File store** | Your folders on the server, as you know them. The knowledge base only reads them and changes nothing in them. |
| **Dossier** | The folder for a case in the memory: overview, list of all documents, parties, notes. It is created automatically; for cases from before the cutoff date only when a file there is changed later or someone requests it. It follows the folder on the server. |
| **Request** | An order to the scan computer, for example a dossier or a deep scan. |
| **Correction** | An entry in the dossier that you correct or add. After the next run it appears in the overview, with your name as the source. |
| **Parties** | Companies and persons who appear in the documents of a case, for example clients, consultants, suppliers. |
| **Free folder** | A folder without a number, sorted by topic, for example Invoices or Contracts. It gets a document list, a page for the browser and the full text, but no dossier. |
| **Memory** | The shared folder with all dossiers, notes and pages. It belongs to everyone. |
| **Key facts** | What is at the top of the dossier: what it is about, parties, dates, amounts. |
| **Internal AI memory** | What your AI itself keeps at your workplace: instructions, memories, installed skills. Every AI has its own place for it on your computer; your AI can tell you where. Not part of vbkb. |
| **AI capacity** | The AI that reads the documents is not available without limit. If it is fully used, a request waits and then continues by itself. |
| **Bulk data** | Many files of the same kind such as daily reports, time sheets or forms. They appear in the dossier as one line with the number and the period. |
| **Note** | An entry for a case in `_Notes.md` that all colleagues see. |
| **Scan computer** | The computer that keeps reading along with your file store and creates and maintains the dossiers — a computer of its own or your server itself. You never work on it directly. |
| **Skill** | A short instruction for your AI on how to deal with the knowledge base. Comes from the memory and stays up to date by itself. |
| **Keywords** | A few words per document that say what it is about. The AI writes them after the document has been read. Only for cases, not for free folders. |
| **Cutoff date** | A date your company can set. Dormant cases whose newest file is older do not get a dossier by themselves. Their full text is there all the same. |
| **Deep scan** | Reading a case or a free folder now, before all others. Runs only on request. |
| **Overview** | The key facts of a case on the project page. Also: the pages in the browser. |
| **Directory** | The list of all documents with name, folder and date. |
| **Full text** | The text read from every document, word for word. |
| **Case** | Anything you manage with a number: an order, a quote, a project, a customer. There is one folder per case in the file store and one dossier. |
| **Contradiction** | Two documents of a case give different values for the same thing, or a passage can be read in two ways. It stays open until someone says what applies or a later document makes it clear. |
