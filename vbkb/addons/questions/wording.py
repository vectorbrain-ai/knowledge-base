"""Texts of the add-on `questions` — default of the job for the AI and the lines
of its log.

They are in the add-on, not in `render.wording`: otherwise the core would name the add-on. The
job is only a default; the company sets it itself under `questions.job`. Placeholders are
filled by whoever uses the text: in the job `{question}`, `{company}`, `{memory}`, `{language}`.
The form of the answer is not in the job: `answer.job` appends it behind the question
(`ANSWER_RULES`), so that it also counts for a job that the company wrote itself.

The display texts (answers to the sender, reasons of a refused path, message of the check)
are in `texts/de.py` and `texts/en.py` per language (keys `questions.…`); `CATALOG` is their
catalog, `text` reads in the configured language. The fixed answer texts are there too:
their settings (`questions.texts.*`) are empty by default, then the text of
the configured language under the same key counts (`questions.setting_text`). The citation
pattern is seen by no employee: its default is not a catalog text but stands
in `DEFAULTS` of the language files (`questions.citation_pattern`).
"""

from vbkb.base import catalog

CATALOG = catalog.Catalog.of_package("vbkb.addons.questions.texts")
text = CATALOG.text


def language_sentence() -> str:
    """The sentence of the job that names the language of the answer (placeholder `{language}`)."""
    return f"Answer in {catalog.language_name()}."


def template(key: str) -> str:
    """The wording for the key in the configured language, placeholders unfilled."""
    return CATALOG.per_language[catalog.language()][key]


# --- Job for the AI ---------------------------------------------------------------------------

JOB = (
    "An employee of the company {company} asks ONE question while on the road. Answer it "
    "BRIEFLY and only from the company memory at {memory} (dossiers, project pages, project "
    "notes of the colleagues). Resolve any case mentioned on your own. No follow-up questions.\n"
    "\n"
    "If the employee explicitly asks for a document, name its file as it follows from the "
    "dossier. If several files qualify (for example a draft and the signed version), name all of "
    "them; do not guess. Otherwise name no file.\n"
    "\n"
    "{language}\n"
    "\n"
    "The question:\n"
    "{question}"
)

# If `{question}` is not in the configured job, the question is appended like this.
QUESTION_ATTACHED = "\n\nQuestion: {question}"

# The form of the answer, always the last part of the job (`answer_lines.text_section`).
ANSWER_HINT = "your answer to the employee"
FILE_HINT = "path"
ANSWER_RULES = (
    "This form applies even if the text above asks for another one, such as JSON. "
    "Write one line `file:` for every requested document, with its path as the memory shows it: "
    "the folder of the case relative to the root of the memory, then the path of the original file "
    "in the case, as in the document index, separated by /. Never use the path of the data server "
    "(`folder_path`). If no document is requested, leave out the block `=== files`. The program "
    "checks these files only after your answer and tells the employee itself whether one is "
    "attached; you do not know the outcome. "
    'So never write that a file is attached, will be sent, comes along or "here is" it, and do '
    "not mention the check; about a requested document, say what it is and, if there are several, "
    "how they differ. Still write the `file:` lines; if a requested document does not exist, "
    "say so."
)

# --- Answering AI: reasons for the watcher and its log ----------------------------------------

NOT_REACHABLE = "AI not reachable: {reason}"
TOO_COMPLEX = "AI answer aborted after {seconds} s response time: {reason}"
FAILED = "AI answer failed: {reason}"
WITHOUT_REASON = "no reason"

# --- Channel interface (latch d) --------------------------------------------------------------

TARGET_NOT_ALLOWED = "Answer refused — identifier not on the list: {identifier}"
TARGET_EMPTY = "(empty)"
WITHOUT_ATTACHMENTS = "Channel {channel} does not send files"

# --- Sending originals (tier B) ---------------------------------------------------------------

# Lines in the log of the service.
SEND = "[{channel}] SENT mark={mark} identifier={identifier} path={path} checksum={checksum}"
PATH_REFUSE = "[{channel}] PATH REFUSED identifier={identifier} path={rel_path}: {reason}"
SELECTION_REMEMBER = "[{channel}] SELECTION identifier={identifier} hits={count}"
UPPER_LIMIT_REACHABLE = (
    "[{channel}] UPPER LIMIT identifier={identifier} today={count} limit={limit}"
)

# --- Watcher: lines in the log of the service -------------------------------------------------

SUMMARY = (
    "[{channel}] seen={seen} answered={answered} skipped={skipped} "
    "abandoned={abandon} quiet={quiet} mark={mark}"
)
QUIET = "[{channel}] QUIET mark={mark} reason={reason}"
ABANDON = "[{channel}] ABANDONED mark={mark} reason={reason}"
ABANDON_WITH = "[{channel}] ABANDONED mark={mark} reason={reason}: {text}"
AI_FAILED = "[{channel}] AI FAILED mark={mark}: {text}"
SKIPPED = "[{channel}] SKIPPED mark={mark}: {text}"
REMEMBER = "[{channel}] REMEMBERED mark={mark}"
REMEMBER_BLOCKED = (
    "[{channel}] REMEMBERED PATH REFUSED mark={mark} identifier={identifier} path={path}: blocked"
)
WITHOUT_TEXT = "[{channel}] NO TEXT mark={mark}"
UNREADABLE = "[{channel}] UNREADABLE mark={mark}"
NOT_REMEMBER = "[{channel}] unknown sender not remembered ({reason})"
NONE_MARK = (
    "[{channel}] No progress mark — create the read pointer first: vbkb "
    "{channel}-read-pointer. "
    "Everything received until then stays unanswered. Nothing fetched."
)
RUNNING_NOT = "[{channel}] Channel not running — {gaps}. Nothing fetched."
FETCH_FAILED = "[{channel}] Fetch failed ({reason}) — the next run tries again, without deadline."
WAIT = (
    "[{channel}] Run ends at mark={mark} ({reason}) — it and everything after it wait; "
    "it is abandoned {minutes} min after its first failure."
)
INCOMPLETE = "Channel {channel} is not completely set up — {gaps}"
NOT_ENABLED = "Package {addon} is not in {key} — no watcher cycle"
NONE_CYCLE = "No watcher cycle: {reason}"
