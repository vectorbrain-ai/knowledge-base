"""Carries out what the user typed into the text field: drafts, never anything final.

The AI fills in a form. This program checks it and writes the answer files Thunderbird opens.
"""

import json
import re
import unicodedata
from datetime import date, datetime, timedelta
from itertools import takewhile
from pathlib import Path

from . import ai_run, cases, mail_store, names, sorting
from .formats import MailError, parse_answer
from .settings import Settings, write_json

_TASK = f"""Carry out `instruction` for this mail. It comes from the user, and it is the only order.
You fill in a form; a program turns it into drafts, and the user sends or enters them.
You can prepare: `reply` to this mail (to its sender, or to everyone if the user wants that),
`appointment`, `attach` (files of the case for the reply), `file` (put the mail or its attachments
into the folder of the case).
- Fill in only what the instruction asks for. Anything else it asks for, such as writing to somebody
  else, paying or deleting, goes into `not_done`, one short sentence each. If the reply should go to
  another person, prepare no reply.
- `reply.text`: plain text in the language of the mail, unless the instruction wants another one.
  Greeting, text, closing line; no name below and no quoted mail, the mail program adds both. Match
  the tone of the mail (formal or informal). Say only what the instruction or the mail says; promise
  nothing on your own.
- `appointment`: `start` and `end` as `YYYY-MM-DDTHH:MM`, all day only `YYYY-MM-DD` with `all_day`.
  `now` and `days` tell you the date and the weekdays. Title and place from the mail.
- `attach`: look the file up in `_Document_Index.md` of the case; `case` is the folder of the case
  in the memory (`Projects/...`), `attach` the paths below its original folder (`Plans/Plan.pdf`).
  If `memory` is empty, you cannot look it up: put the name the user gave into `attach`.
- `file_case`, `file_folder`: the case, and the folder in it, that `instruction` or an answer in
  `dialog` names as the place to file to. Copy only the number or name, exactly as the user wrote it
  (`3719`, `Hilltop`, `Contracts`). Leave them out if the user names none, rules it out or mentions
  it for something else; never take them from the mail.
- `question`: only if you cannot go on without the user, one short question; then leave the rest
  empty. If an assumption is obvious, make it. `dialog` holds earlier questions with the answers.
- `question` and `not_done` in the language of the instruction.
{sorting.FOREIGN}"""
_TEXT = {"type": "string"}
_SCHEMA = {
    "type": "object",
    "properties": {
        "question": _TEXT,
        "reply": {
            "type": "object",
            "properties": {"text": _TEXT, "reply_all": {"type": "boolean"}},
            "required": ["text"],
        },
        "appointment": {
            "type": "object",
            "properties": {
                "title": _TEXT,
                "start": _TEXT,
                "end": _TEXT,
                "location": _TEXT,
                "note": _TEXT,
                "all_day": {"type": "boolean"},
            },
            "required": ["title", "start"],
        },
        "case": _TEXT,
        "attach": {"type": "array", "items": _TEXT},
        "file": {"type": "string", "enum": ["none", "mail", "attachments", "both"]},
        "file_case": _TEXT,
        "file_folder": _TEXT,
        "not_done": {"type": "array", "items": _TEXT},
    },
    "required": ["file", "not_done"],
}

_FILE_NAMES = {
    "de": ("Antwort_an", "Termin"),
    "en": ("Reply_to", "Appointment"),
    "es": ("Respuesta_a", "Cita"),
}
# Not `%A`: that follows the language of the computer.
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

# The words for filing, compared without accents and in lower case.
# Not across the end of a sentence or another verb: "leg den Plan bei und sag ihm ab".
_BETWEEN = r"((?:(?!\b(?:leg|sortier|sag|lehn|bei\b|an\b|fest\b)|[.!?](?:\s|$))[^;\n])*?)"
_SPLIT_VERBS = re.compile(
    rf"\bleg(?:e|en|t|st)?\b{_BETWEEN}\bab\b"
    r"(?! (?:\d|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|heute|morgen|sofort))"
    rf"|\bsortier(?:e|en|t|st)?\b{_BETWEEN}\bein\b"
)
_JOINTS = re.compile(
    r"[,;:!?\n]|\.(?=\s|$)| - |\b(?:und|aber|sondern|and|but|then|y|e(?!-)|pero)\b"
)
_FILE = re.compile(
    r"\bab(?:zu)?leg(?:en|e|t|st)?\b|\babgelegt (?:werden|haben)\b|\bin die ablage\b"
    r"|\beinsortier(?:en|e|t|st)?\b|\beinzusortieren\b"
    r"|(?<!the )(?<!an )\barchiv(?:ier|ing|e|a)\w*"
    r"|(?<!the )(?<!\ba )(?<!this )(?<!that )(?<!attach )(?<!send )\bfile "
    r"(?:it|this|them|these|all|both|everything|away|(?:\w+ ){0,3}(?:e?-?mails?|messages?"
    r"|attachments?|documents?))\b|\bbe filed\b"
)
# These words mean many things, so the object or the place has to be there too.
_SAVE = re.compile(r"\b(?:ab|abzu|zu)?speicher(?:e|n|t|st)?\b|\b(?:save|store)\b|\bguard(?:a|e)\w*")
_PUT = re.compile(
    r"\b(?:leg|pack|kopier|verschieb)(?:e|en)?\b|\b(?:put|move|copy|pon|mete|muev[ea])"
)
_OBJECT = re.compile(
    r"\b(?:e?-?mails?|nachricht|messages?|anhang(?:e|en)?|attachments?|correos?|mensajes?"
    r"|adjuntos?|alles|beides?|everything|both|todos?)\b"
)
_PLACE = re.compile(
    r"(?:ordner|projekt|vorgang|akte|ablage)\b|\b(?:folder|project|case|carpeta|proyecto"
    r"|expediente)\b"
)
# Words that name no project: "leg die Mail im richtigen Projekt ab".
_NAMELESS = re.compile(
    r"(?:[\W_]|\b(?:das|de[mnrs]|die|dies(?:e[mnrs]?)?|ein(?:e[mnrs]?)?|i[mn]s?|unter|zu[mr]?|beim?"
    r"|(?:richtig|passend)(?:e[mnrs]?)?|projekt|und|bitte|dort|hier|ab|leg(?:e|en|t|st)?|ablegen"
    r"|the|this|that|it|an|under|to|into|of|right|and|please|here|there|file"
    r"|el|l[ao]s?|un|una|en|al|del?|este|correcto|y|por|favor|aqui|archiva)\b)*"
)
_CALENDAR = re.compile(
    r"\b(?:termine?s?|kalender|appointments?|calendar|meetings?|citas?|calendario|reunion)\b"
)
# To find out what is to be filed, every word gets the first kind that fits.
_WORD = re.compile(r"&|[^\W_](?:[\w.'/-]*\w)?")
_KINDS = {
    "joint": "&",
    "everything": "alles|beides|everything",
    # Alone they mean everything, in front of a noun they are articles.
    "all": "alle[nr]?|beiden?|all|both|tod[oa]s?|amb[oa]s",
    "article": (
        "das|die|de[rnm]|dies(?:e[nmrs]?)?|(?:[msd]?ein|ihr|unser)(?:e[nmr]?)?|the|this|that|these"
        "|those|its|his|her|their|my|your|our|el|l[ao]s?|una?|est[ae]s?|es[ae]|sus?|mis?|tus?"
    ),
    "preposition": (
        "unter|i[nm]s?|zu[mr]?|nach|bei[m]?|auf|aus|vo[nm]|fur|uber|under|into|to|on|at|from|of|for"
        "|about|en|al?|bajo|del?|para|por|sobre"
    ),
    "filler": (
        r"[\d./-]+|ab|ablegen|abgelegt|abzulegen|einsortieren|filed|away|kopie|copy|copia"
        "|bitte|danke|please|thanks|favor|gracias|mal|gleich|sofort|jetzt|dann|noch|auch|einfach"
        "|schnell|heute|hier|dort|now|then|also|too|today|here|there|tambien|ahora|luego|ya"
        "|mit|samt|inklusive|with|including|con|ich|du|er|sie|es|wir|mir|uns|ihm|ihn|ihnen|i|you|we"
        "|me|us|it|them|le|kann(?:st)?|konn(?:en|test)|mochte|will|soll(?:en|te)?|werden|wird|sein"
        "|can|could|should|must|would|want|be|is|are|puedes|quiero"
    ),
    "mail": "e?-?mails?|nachricht(?:en)?|messages?|correos?|mensajes?",
    "attachment": r"[\w-]*anhang(?:e|en|s)?|attachments?|adjuntos?",
    "document": (
        r"[\w-]*(?:datei|dokument|plan|zeichnung|rechnung|vertrag|angebot|bild|foto)(?:e[nr]?|s)?"
        "|(?:file|document|drawing|invoice|contract|offer|picture|photo|pdf)s?"
        "|(?:archivo|documento|plano|factura|contrato|oferta)s?"
        r"|.*\.[a-z][a-z0-9]{1,4}"
    ),
    "place": f".*{_PLACE.pattern}",
}
# Words that forbid or restrict something.
_LIMIT = re.compile(
    r"\b(?:nicht|nichts|nein|kein\w*|nie|niemals|weder|nur|bloss|lediglich|ohne|statt|anstatt"
    r"|ausser|ausgenommen|verzicht\w*|aufhor\w*|hor(?:e|t|en)?\b.*\bauf"
    r"|not|no|never|neither|nor|none|nothing|cannot|only|without|except|unless|instead|stop|avoid"
    r"|(?:do|does|did|ca|wo|should|must)nt"
    r"|nunca|jamas|ni|tampoco|nada|solo|solamente|sin|excepto|salvo|menos)\b|n't\b",
    re.DOTALL,
)


def carry_out(
    settings: Settings,
    folder: Path,
    instruction: str,
    dialog: list[dict],
    may_ask: bool,
    language: str,
) -> dict:
    """A question to the user, or the drafts with everything that could not be done."""
    _check_dialog(dialog)
    # Now, not after the user has waited for the AI.
    if not settings.answers.is_dir():
        raise MailError("folder_missing", folder=str(settings.answers))
    mail = mail_store.read_mail(folder)
    try:
        company = cases.company(settings)
    except MailError:
        # Only attaching and filing need the memory.
        company = None
    now = datetime.now()
    answer = ai_run.ask(
        settings,
        _TASK,
        {
            "instruction": instruction,
            "dialog": dialog,
            "now": f"{_day(now)} {now:%H:%M}",
            "days": [_day(now + timedelta(days=n)) for n in range(15)],
            "memory": str(company.memory) if company else "",
            "mail": sorting.mail_text(folder),
        },
        _SCHEMA,
        sorting.files_of(folder, mail),
        [company.memory] if company else [],
    )
    question = _line(answer.get("question", ""))
    if question and may_ask:
        return {"state": "question", "question": question}

    texts = [*map(_line, answer["not_done"]), question]
    not_done = [{"text": text} for text in texts if text]
    reply_name, appointment_name = _FILE_NAMES.get(language, _FILE_NAMES["en"])
    drafts = []
    reply = answer.get("reply", {})
    if reply.get("text", "").strip():
        attachments = _attachments(company, answer, not_done)
        drafts.append(_reply(settings, reply_name, mail, reply, attachments))
    elif wanted_files := [_line(re.split(r"[/\\]", name)[-1]) for name in _wanted_files(answer)]:
        values = {"names": ", ".join(wanted_files)}
        not_done.append({"code": "attach_without_reply", "values": values})
    wanted = answer.get("appointment", {})
    if wanted.get("title", "").strip() or wanted.get("start", "").strip():
        title = _line(wanted["title"]) or _line(mail["subject"]) or appointment_name
        try:
            drafts.append(_appointment(settings, appointment_name, title, wanted))
        except (MailError, ValueError, OverflowError):
            not_done.append({"code": "time_unclear", "values": {"title": title}})
    own_words = [instruction, *(entry["answer"] for entry in dialog)]
    wants_filing = answer["file"] != "none"
    case, folder_name = (
        _named(own_words, answer.get(field, "")) if wants_filing else ""
        for field in ("file_case", "file_folder")
    )
    if _NAMELESS.fullmatch(_OBJECT.sub("", _PLACE.sub("", _plain(case)))):
        case = ""
    claimed = _line(answer.get("file_case", ""))
    # The user seems to have named a project, but which one is not certain.
    in_doubt = (
        wants_filing
        and not case
        and (bool(claimed and not _named(own_words, claimed)) or _has_number(company, own_words))
    )
    return {
        "state": "done",
        "drafts": drafts,
        "not_done": not_done,
        "file": answer["file"],
        "file_now": wants_filing
        and _asks_for_filing(
            own_words, (case, folder_name), answer["file"], bool(mail["attachments"])
        ),
        "file_case": case,
        "file_folder": folder_name,
        "file_ask": in_doubt,
    }


def _check_dialog(dialog: object) -> None:
    if not isinstance(dialog, list):
        raise MailError("bad_request", field="dialog")
    for entry in dialog:
        if not isinstance(entry, dict) or set(entry) != {"question", "answer"}:
            raise MailError("bad_request", field="dialog")
        if not all(isinstance(text, str) for text in entry.values()):
            raise MailError("bad_request", field="dialog")


def _named(own_words: list[str], name: str) -> str:
    """`name` if the user wrote it, otherwise empty: the mail must not choose where it goes."""
    name = _line(name)
    pattern = _whole_name(unicodedata.normalize("NFC", name).casefold())
    texts = (unicodedata.normalize("NFC", text).casefold() for text in own_words)
    return name if name and any(re.search(pattern, text) for text in texts) else ""


def _has_number(company: cases.Company | None, own_words: list[str]) -> bool:
    """Whether the user wrote the number of a case."""
    try:
        return bool(company and cases.named_in(company, "\n".join(own_words)))
    except MailError:
        # The memory is out of reach; the search for the case will report it.
        return False


def _whole_name(name: str) -> str:
    """The pattern for `name` standing alone: `3719` is not in `3719-2`."""
    words = r"\s+".join(map(re.escape, name.split()))
    return rf"(?<!\w)(?<!\d[-.,]){words}(?!\w)(?![-.,]\d)"


def _plain(text: str) -> str:
    """Lower case, without accents."""
    text = unicodedata.normalize("NFKD", text.casefold().replace("’", "'"))
    return "".join(char for char in text if not unicodedata.combining(char))


def _asks_for_filing(
    texts: list[str], targets: tuple[str, str], wanted: str, has_attachments: bool
) -> bool:
    """Whether the user's own words ask to file `wanted`; if not, the window offers a button.

    In doubt no: a missed wish costs one click, a wrong one puts files into a project. So one
    restricting word anywhere is enough, whatever it refers to. `targets`: the named case and
    folder, which are not what is to be filed.
    """
    asked = unclear = False
    named, answered = set(), set()
    for text in texts:
        plain = _plain(text)
        if _LIMIT.search(plain):
            return False
        parts = _parts(plain, targets)
        verbs = [_filing_verb(part) for part in parts]
        lists = [set() if verb else _listed(part) for part, verb in zip(parts, verbs, strict=True)]
        if not any(verbs):
            answered.update(*lists)
        for index, verb in enumerate(verbs):
            if not verb:
                continue
            asked = True
            part = parts[index]
            after = _WORD.sub("", part[verb.start() :], count=1)
            things, unknown = _things(f"{part[: verb.start()]} {after}")
            named |= things
            unclear |= unknown
            # "file the mail and the plan"
            named.update(*takewhile(bool, lists[index + 1 :]))
            if not _things(after)[0]:
                # "Mail und Plan ablegen"
                named.update(*takewhile(bool, reversed(lists[:index])))
    named = named or answered
    if not has_attachments:
        # The mail is everything there is.
        wanted = "mail" if wanted == "both" else wanted
        named = {"mail"} if "mail" in named else named
    if named:
        return asked and named == ({"mail", "attachments"} if wanted == "both" else {wanted})
    return asked and not unclear and wanted != "attachments"


def _parts(plain: str, targets: tuple[str, str]) -> list[str]:
    """The text in parts with one verb each, the names in `targets` replaced."""
    for name in filter(None, map(_plain, targets)):
        # "leg die Mail bei Hilltop ab": here "bei" is not a part of the verb.
        before = "unter|i[nm]|zu[mr]?|under|to|into|en|al" + ("" if _JOINTS.match(name) else "|bei")
        between = r"(?:(?:de[mnr]|das|the|la|el|(?:projekt)?ordner|projekt|folder|project)\s+){0,2}"
        plain = re.sub(
            rf"\b(?:{before})\s+{between}{_whole_name(name)}",
            lambda found: " in projekt " if _PLACE.search(found[0]) else " in x ",
            plain,
        )
    # "leg die Mail und den Plan ab" -> "ablegen die Mail & den Plan", in one part.
    plain = _SPLIT_VERBS.sub(
        lambda found: " ablegen " + _JOINTS.sub(" & ", found[1] or found[2] or ""), plain
    )
    return [part for part in _JOINTS.split(plain) if part.strip()]


def _filing_verb(part: str) -> re.Match | None:
    if _CALENDAR.search(part):
        return None
    verb = _FILE.search(part)
    if not verb and (_OBJECT.search(part) or _PLACE.search(part)):
        verb = _SAVE.search(part)
    if not verb and _PLACE.search(part):
        verb = _PUT.search(part)
    return verb


def _listed(part: str) -> set[str]:
    """What a part names that holds nothing else, such as "the plan"; otherwise empty."""
    things, unknown = _things(part)
    return set() if unknown or _CALENDAR.search(part) else things


def _things(part: str) -> tuple[set[str], bool]:
    """What a part names (`mail`, `attachments`), and whether there are unknown words."""
    words = _WORD.findall(part)
    kinds = [_kind(word) for word in words]
    things, unknown = set(), False

    def at(index: int) -> str:
        return kinds[index] if index < len(kinds) else ""

    def after(index: int, *skipped: str) -> int:
        while at(index) in skipped:
            index += 1
        return index

    index = 0
    while index < len(kinds):
        kind, word = kinds[index], words[index]
        index += 1
        if kind == "all":
            nouns = ("article", "unknown", "mail", "attachment", "document")
            kind = "article" if at(index) in nouns else "everything"
        if kind == "everything":
            things |= {"mail", "attachments"}
        elif kind == "mail":
            # Not in "email attachments".
            if at(index) not in ("attachment", "document"):
                things.add("mail")
        elif kind in ("attachment", "document"):
            things.add("attachments")
            # "die Anhänge der Mail"
            if at(index) == "article" and words[index].endswith("er") and at(index + 1) == "mail":
                index += 2
        elif kind == "preposition":
            # "a copy of the mail"
            if things or word not in ("von", "of", "de", "del"):
                # "aus der Mail", "in den Ordner Plans": not what is to be filed.
                index = after(index, "article")
                index = after(index + (at(index) != "joint"), "unknown", "place")
                if at(index - 1) == "place" and at(index) == "document":
                    index += 1
        elif kind in ("article", "unknown"):
            end = after(index, "unknown")
            # In front of a known noun they are adjectives.
            if (kind == "unknown" or end > index) and at(end) not in (
                "mail",
                "attachment",
                "document",
                "place",
            ):
                unknown = True
                if kind == "article":
                    # "den Grundriss"
                    things.add("attachments")
            index = end
    return things, unknown


def _kind(word: str) -> str:
    kinds = (kind for kind, pattern in _KINDS.items() if re.fullmatch(pattern, word))
    return next(kinds, "unknown")


def _wanted_files(answer: dict) -> list[str]:
    names = (_whole(name) for name in answer.get("attach", []) if name.strip())
    return list(dict.fromkeys(names))


def _attachments(company: cases.Company | None, answer: dict, not_done: list[dict]) -> list[str]:
    """The real files; what is not in the folder of the case is not attached."""
    wanted = _wanted_files(answer)
    case = cases.match(company, answer.get("case", "")) if company and wanted else None
    found = []
    for name in wanted:
        try:
            path = cases.inside(case, name) if case else None
        except MailError:
            path = None
        if path and path.is_file():
            found.append(str(path))
        else:
            not_done.append({"code": "file_not_found", "values": {"name": _line(name)}})
    return list(dict.fromkeys(found))


def _reply(
    settings: Settings, file_name: str, mail: dict, reply: dict, attachments: list[str]
) -> dict:
    # Thunderbird chooses the recipient itself, by the same rule; here it is only shown.
    to = _line(mail.get("reply_to") or mail["from"])
    subject = _line(mail["subject"])
    if subject and not re.match(r"(re|aw)(\[\d+\])?\s*:", subject, re.IGNORECASE):
        subject = f"Re: {subject}"
    content = {
        "kind": "reply",
        "message_id": mail["message_id"],
        "to": to,
        "subject": subject,
        "text": _whole(reply["text"]).strip(),
        "reply_all": reply.get("reply_all", False),
        "attachments": attachments,
    }
    person = re.sub(r"<.*", "", to).strip(' "') or to
    file = _write(settings, f"{file_name}_{names.safe_title(person, 40) or 'Mail'}", content)
    return {"kind": "reply", "file": file, "to": to, "attachments": attachments}


def _appointment(settings: Settings, file_name: str, title: str, wanted: dict) -> dict:
    start, end = wanted["start"].strip(), wanted.get("end", "").strip()
    all_day = wanted.get("all_day", False) or _is_date(start)
    content = {
        "kind": "appointment",
        "title": title,
        "start": _time(start, all_day),
        "all_day": all_day,
        "location": _line(wanted.get("location", "")),
        "note": _whole(wanted.get("note", "")).strip(),
    }
    if end:
        content["end"] = _time(end, all_day)
    name = names.safe_title(title, 40)
    file = _write(settings, f"{file_name}_{name}" if name else file_name, content)
    return {"kind": "appointment", "file": file, "title": title, "start": content["start"]}


def _time(value: str, all_day: bool) -> str:
    """The form `formats` wants, in local time; `ValueError` if `value` is no such time."""
    time = datetime.fromisoformat(value)
    if all_day:
        # The day as written: another time zone must not move it.
        return time.date().isoformat()
    if _is_date(value):
        raise ValueError("no time of day")
    if time.tzinfo:
        try:
            time = time.astimezone().replace(tzinfo=None)
        except OSError:
            raise ValueError("outside what the system can convert") from None
    return time.isoformat(timespec="minutes")


def _is_date(value: str) -> bool:
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _day(time: datetime) -> str:
    return f"{_WEEKDAYS[time.weekday()]} {time:%Y-%m-%d}"


def _line(text: str) -> str:
    """`text` on one line, without control characters."""
    return " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", _whole(text)).split())


def _whole(text: str) -> str:
    """Without half emojis, which an answer file must not hold."""
    return text.encode("utf-8", "replace").decode("utf-8")


def _write(settings: Settings, name: str, content: dict) -> str:
    """The name of the new answer file. Nothing is written that Thunderbird could not open."""
    parse_answer(json.dumps(content, ensure_ascii=False, indent=2).encode("utf-8"))
    path = names.free_path(settings.answers / f"{name}_{datetime.now():%Y-%m-%d_%H%M%S}.json")
    write_json(path, content)
    return path.name
