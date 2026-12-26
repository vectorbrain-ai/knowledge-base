import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from tests import mail_helper_path  # noqa: F401

# isort: split
from vbkb_mail import ai_run, answers, instruction, mail_store
from vbkb_mail.formats import MailError
from vbkb_mail.settings import Settings

NOTHING = {"file": "none", "not_done": []}
# Plays Claude Code: notes what it was given and answers with `answer.json`.
FAKE_AI = """
import json, os, sys
from pathlib import Path
here = Path(sys.argv[1])
seen = {"arguments": sys.argv[2:], "prompt": sys.stdin.buffer.read().decode("utf-8"),
        "files": sorted(os.listdir("attachments"))}
(here / "seen.json").write_text(json.dumps(seen), encoding="utf-8")
answer = json.loads((here / "answer.json").read_text("utf-8"))
print(json.dumps({"result": json.dumps(answer)}))
"""


class Desk:
    """A workstation with one saved mail, one case and an AI that is a script."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.memory, self.store = root / "memory", root / "store"
        case = self.memory / "Projects" / "3715_Riverside"
        case.mkdir(parents=True)
        (case / "_Project.md").write_text(
            '---\nnum: "3715"\nname: "Riverside"\n'
            "folder_path: 'P:\\Projects\\3715_Riverside'\n---\n",
            encoding="utf-8",
        )
        (self.memory / "_Folder_Directory.txt").write_text(
            "# Projects\tP:\\Projects\n", encoding="utf-8"
        )
        plans = self.store / "3715_Riverside" / "Plans"
        plans.mkdir(parents=True)
        self.plan = plans / "Plan  A.pdf"
        self.plan.write_bytes(b"plan")
        (self.store / "secret.pdf").write_bytes(b"secret")
        self.setup = root / "setup.json"
        self.write_setup(self.memory)

        script = root / "fake_ai.py"
        script.write_text(FAKE_AI, encoding="utf-8")
        if os.name == "nt":
            program = root / "ai.cmd"
            program.write_text(f'@"{sys.executable}" "{script}" "{root}" %*\n', encoding="utf-8")
        else:
            program = root / "ai"
            program.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "{root}" "$@"\n')
            program.chmod(0o755)
        for name in ("mails", "answers"):
            (root / name).mkdir()
        self.settings = Settings(
            root / "mails", root / "answers", 30, str(self.setup), "claude", str(program), "sonnet"
        )
        self.save_mail()

    def write_setup(self, memory: Path) -> None:
        sources = [{"type": "Projects", "path": str(self.store)}]
        self.setup.write_text(json.dumps({"memory": str(memory), "sources": sources}))

    def save_mail(
        self,
        sender="Anna Smith <anna@example.com>",
        subject="Riverside",
        reply_to="",
        attachments=("Note.txt",),
    ) -> None:
        eml = f"From: anna@example.com\r\nSubject: x\r\n{reply_to}\r\nHello Ben\r\n"
        header = {
            "message_id": "1@example.com",
            "subject": subject,
            "from": sender,
            "to": ["ben@example.com"],
            "cc": [],
            "date": "2027-01-04T09:00:00Z",
        }
        files = [{"name": name, "type": "text/plain", "content": "eA=="} for name in attachments]
        self.folder = mail_store.save_mail(
            self.settings, header, eml.encode(), files, datetime(2027, 1, 4)
        )

    def run(self, answer: dict, text="Do it", dialog=(), may_ask=True, language="en") -> dict:
        (self.root / "answer.json").write_text(json.dumps(NOTHING | answer), encoding="utf-8")
        return instruction.carry_out(
            self.settings, self.folder, text, list(dialog), may_ask, language
        )

    @property
    def seen(self) -> dict:
        return json.loads((self.root / "seen.json").read_text("utf-8"))

    @property
    def data(self) -> dict:
        prompt = self.seen["prompt"]
        start = prompt.index("{", prompt.index("The data, as JSON:"))
        return json.JSONDecoder().raw_decode(prompt[start:])[0]

    def written(self, draft: dict) -> dict:
        return answers.read_answer(self.settings, draft["file"])


@pytest.fixture
def desk(tmp_path) -> Desk:
    return Desk(tmp_path)


def appointment(desk, **fields) -> dict:
    return desk.run({"appointment": {"title": "Site visit", "start": "2027-01-05T10:00"} | fields})


# --- what the AI gets -----------------------------------------------------------------------


def test_data_for_the_ai(desk):
    talk = [{"question": "Which day?", "answer": "Tuesday"}]
    desk.run({}, "Enter the appointment", talk)
    data = desk.data
    assert data["instruction"] == "Enter the appointment"
    assert data["dialog"] == talk
    assert data["memory"] == str(desk.memory)
    assert "Hello Ben" in data["mail"]
    assert "attachments/1_Note.txt" in data["mail"]
    assert desk.seen["files"] == ["1_Note.txt"]
    assert str(desk.memory) in desk.seen["arguments"]


def test_weekdays_are_english(desk, monkeypatch):
    class Now(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2027, 1, 4, 9, 5)

        def __format__(self, form):
            assert "%A" not in form
            return super().__format__(form)

    monkeypatch.setattr(instruction, "datetime", Now)
    desk.run({})
    assert desk.data["now"] == "Monday 2027-01-04 09:05"
    assert desk.data["days"][:2] == ["Monday 2027-01-04", "Tuesday 2027-01-05"]
    assert len(desk.data["days"]) == 15


# --- question, not done, bad requests -------------------------------------------------------


def test_question(desk):
    result = desk.run({"question": " Which\nday? ", "reply": {"text": "Hello"}})
    assert result == {"state": "question", "question": "Which day?"}
    assert not list(desk.settings.answers.iterdir())


def test_question_that_may_not_be_asked(desk):
    result = desk.run({"question": "Which day?", "not_done": ["Paid nothing.", " "]}, may_ask=False)
    assert result == {
        "state": "done",
        "drafts": [],
        "not_done": [{"text": "Paid nothing."}, {"text": "Which day?"}],
        "file": "none",
        "file_now": False,
        "file_case": "",
        "file_folder": "",
        "file_ask": False,
    }


@pytest.mark.parametrize(
    "dialog",
    [None, {}, ["x"], [{"question": "x"}], [{"question": "x", "answer": 1}]],
)
def test_bad_dialog(desk, dialog):
    with pytest.raises(MailError) as error:
        instruction.carry_out(desk.settings, desk.folder, "x", dialog, True, "en")
    assert (error.value.code, error.value.values) == ("bad_request", {"field": "dialog"})


def test_answers_folder_is_checked_before_the_ai_runs(desk):
    desk.settings.answers.rmdir()
    with pytest.raises(MailError) as error:
        desk.run({})
    assert error.value.code == "folder_missing"
    assert not (desk.root / "seen.json").exists()


def test_failure_of_the_ai_goes_through(desk, monkeypatch):
    def ask(*_):
        raise MailError("ai_timeout")

    monkeypatch.setattr(ai_run, "ask", ask)
    with pytest.raises(MailError) as error:
        desk.run({})
    assert error.value.code == "ai_timeout"


# --- reply ----------------------------------------------------------------------------------


def test_reply(desk):
    result = desk.run({"reply": {"text": "Hello Anna,\n\nfine.\n", "reply_all": True}})
    [draft] = result["drafts"]
    assert draft["file"].startswith("Reply_to_Anna_Smith_")
    assert draft == {
        "kind": "reply",
        "file": draft["file"],
        "to": "Anna Smith <anna@example.com>",
        "attachments": [],
    }
    assert desk.written(draft) == {
        "kind": "reply",
        "message_id": "1@example.com",
        "to": "Anna Smith <anna@example.com>",
        "subject": "Re: Riverside",
        "text": "Hello Anna,\n\nfine.",
        "reply_all": True,
        "attachments": [],
    }


def test_empty_fields_are_not_wanted(desk):
    empty = {"title": " ", "start": "", "location": "Riverside"}
    result = desk.run({"reply": {"text": " \n"}, "appointment": empty})
    assert result["drafts"] == result["not_done"] == []


def test_reply_goes_to_the_reply_address(desk):
    desk.save_mail(reply_to="Reply-To: office@example.com\r\n")
    [draft] = desk.run({"reply": {"text": "Hello"}})["drafts"]
    assert draft["to"] == "office@example.com"


@pytest.mark.parametrize("name", ["Mail-Reply-To", "Mail-Followup-To"])
def test_reply_names_the_other_reply_headers(desk, name):
    desk.save_mail(reply_to=f"{name}: office@example.com\r\n")
    [draft] = desk.run({"reply": {"text": "Hello"}})["drafts"]
    assert draft["to"] == desk.written(draft)["to"] == "office@example.com"


@pytest.mark.parametrize(
    ("subject", "expected"),
    [
        ("", ""),
        ("AW: Plan", "AW: Plan"),
        ("RE: Plan", "RE: Plan"),
        ("Re[2]: Plan", "Re[2]: Plan"),
        ("Regarding: Plan", "Re: Regarding: Plan"),
        ("Plan\r\nBcc: eve@example.com", "Re: Plan Bcc: eve@example.com"),
        ("Half \ud83d emoji", "Re: Half ? emoji"),
    ],
)
def test_subject(desk, subject, expected):
    desk.save_mail(subject=subject)
    [draft] = desk.run({"reply": {"text": "Hello"}})["drafts"]
    assert desk.written(draft)["subject"] == expected


@pytest.mark.parametrize(
    ("sender", "to", "name"),
    [
        ("<anna@example.com>", "<anna@example.com>", "Reply_to_anna_example.com_"),
        ("Anna\r\n Smith <a@example.com>", "Anna Smith <a@example.com>", "Reply_to_Anna_Smith_"),
        ('"../../x:y" <a@example.com>', '"../../x:y" <a@example.com>', "Reply_to_x_y_"),
        ("", "", "Reply_to_Mail_"),
    ],
)
def test_recipient(desk, sender, to, name):
    desk.save_mail(sender=sender)
    [draft] = desk.run({"reply": {"text": "Hello"}})["drafts"]
    assert draft["to"] == to
    assert draft["file"].startswith(name)


def test_half_an_emoji_does_not_spoil_the_reply(desk):
    [draft] = desk.run({"reply": {"text": "Hello \ud83d"}})["drafts"]
    assert desk.written(draft)["text"] == "Hello ?"


@pytest.mark.parametrize(
    ("language", "reply", "visit"),
    [
        ("de", "Antwort_an_", "Termin_"),
        ("en", "Reply_to_", "Appointment_"),
        ("es", "Respuesta_a_", "Cita_"),
        ("fr", "Reply_to_", "Appointment_"),
    ],
)
def test_file_names_by_language(desk, language, reply, visit):
    both = {
        "reply": {"text": "Hello"},
        "appointment": {"title": "Visit", "start": "2027-01-05T10:00"},
    }
    first, second = desk.run(both, language=language)["drafts"]
    assert first["file"].startswith(f"{reply}Anna_Smith_")
    assert second["file"].startswith(f"{visit}Visit_")


def test_two_drafts_in_the_same_second(desk):
    files = {desk.run({"reply": {"text": "Hello"}})["drafts"][0]["file"] for _ in range(2)}
    assert len(files) == 2


# --- attachments of a reply -----------------------------------------------------------------


def attach(desk, *wanted: str, case="Projects/3715_Riverside") -> dict:
    return desk.run({"reply": {"text": "Hello"}, "case": case, "attach": list(wanted)})


def test_attachment(desk):
    result = attach(desk, "Plans/Plan  A.pdf", "Plans/Plan  A.pdf", " ")
    assert result["not_done"] == []
    [draft] = result["drafts"]
    assert draft["attachments"] == [os.path.realpath(desk.plan)]
    assert desk.written(draft)["attachments"] == ["Plan  A.pdf"]


@pytest.mark.parametrize("name", ["../secret.pdf", "Plans", "Plans/Missing.pdf", "NUL"])
def test_attachment_that_is_no_file_of_the_case(desk, name):
    result = attach(desk, name)
    assert result["drafts"][0]["attachments"] == []
    assert result["not_done"] == [{"code": "file_not_found", "values": {"name": name}}]


def test_attachment_with_a_full_path(desk):
    name = str(desk.store / "secret.pdf")
    assert attach(desk, name)["not_done"] == [{"code": "file_not_found", "values": {"name": name}}]


def test_attachment_behind_a_link(desk):
    outside = desk.root / "outside"
    outside.mkdir()
    (outside / "x.pdf").write_bytes(b"x")
    link = desk.plan.parent / "link"
    if os.name == "nt":
        command = ["cmd", "/c", "mklink", "/J", str(link), str(outside)]
        subprocess.run(command, check=True, capture_output=True)
    else:
        link.symlink_to(outside, target_is_directory=True)
    assert attach(desk, "Plans/link/x.pdf")["drafts"][0]["attachments"] == []


def test_attachment_of_an_unknown_case(desk):
    result = attach(desk, "Plans/Plan  A.pdf", case="Projects/9999_Nowhere")
    assert result["not_done"] == [
        {"code": "file_not_found", "values": {"name": "Plans/Plan A.pdf"}}
    ]


def test_attachments_without_a_reply_are_reported(desk):
    wanted = ["Plans/Plan  A.pdf", "Plans\\Missing.pdf", "Plans/Plan  A.pdf", " "]
    result = desk.run(
        {
            "case": "Projects/3715_Riverside",
            "attach": wanted,
            "appointment": {"title": "Visit", "start": "2027-01-05T10:00"},
        }
    )
    assert [draft["kind"] for draft in result["drafts"]] == ["appointment"]
    assert result["not_done"] == [
        {"code": "attach_without_reply", "values": {"names": "Plan A.pdf, Missing.pdf"}}
    ]
    assert desk.run({"attach": [" "]})["not_done"] == []


# --- without the memory ---------------------------------------------------------------------


@pytest.mark.parametrize("state", ["no_setup", "setup_unreadable", "folder_missing"])
def test_reply_and_appointment_without_memory(desk, state):
    if state == "no_setup":
        desk.settings = Settings(
            desk.settings.mails,
            desk.settings.answers,
            30,
            "",
            "claude",
            desk.settings.ai_program,
            "sonnet",
        )
    elif state == "setup_unreadable":
        desk.setup.write_text("{")
    else:
        desk.write_setup(desk.root / "gone")
    result = desk.run(
        {
            "reply": {"text": "Hello"},
            "appointment": {"title": "Visit", "start": "2027-01-05"},
            "attach": ["Plan.pdf"],
        }
    )
    assert [draft["kind"] for draft in result["drafts"]] == ["reply", "appointment"]
    assert result["not_done"] == [{"code": "file_not_found", "values": {"name": "Plan.pdf"}}]
    assert desk.data["memory"] == ""
    assert "--add-dir" not in desk.seen["arguments"]


# --- appointment ----------------------------------------------------------------------------


def test_appointment(desk):
    result = appointment(desk, end="2027-01-05T11:30", location="Main\nStreet", note="a\nb")
    [draft] = result["drafts"]
    assert draft["file"].startswith("Appointment_Site_visit_")
    assert draft == {
        "kind": "appointment",
        "file": draft["file"],
        "title": "Site visit",
        "start": "2027-01-05T10:00",
    }
    assert desk.written(draft) == {
        "kind": "appointment",
        "title": "Site visit",
        "start": "2027-01-05T10:00",
        "end": "2027-01-05T11:30",
        "all_day": False,
        "location": "Main Street",
        "note": "a\nb",
    }


def local(text: str) -> str:
    return datetime.fromisoformat(text).astimezone().strftime("%Y-%m-%dT%H:%M")


@pytest.mark.parametrize(
    ("fields", "start", "end", "all_day"),
    [
        ({"start": "2027-01-05T10:00:30"}, "2027-01-05T10:00", "2027-01-05T11:00", False),
        (
            {"start": "2027-01-05T10:00:00Z", "end": "2027-01-05T10:00-05:00"},
            local("2027-01-05T10:00+00:00"),
            local("2027-01-05T10:00-05:00"),
            False,
        ),
        ({"start": " 2027-01-05 "}, "2027-01-05", "2027-01-05", True),
        (
            {"start": "2027-01-05", "end": "2027-01-07", "all_day": True},
            "2027-01-05",
            "2027-01-07",
            True,
        ),
        # Another time zone must not move the day.
        ({"start": "2027-01-05T00:00+14:00", "all_day": True}, "2027-01-05", "2027-01-05", True),
        ({"start": "2027-01-05T23:00-12:00", "all_day": True}, "2027-01-05", "2027-01-05", True),
    ],
)
def test_times(desk, fields, start, end, all_day):
    [draft] = appointment(desk, **fields)["drafts"]
    content = desk.written(draft)
    assert (content["start"], content["end"], content["all_day"]) == (start, end, all_day)
    assert draft["start"] == start


@pytest.mark.parametrize(
    "fields",
    [
        {"start": ""},
        {"start": "next Tuesday"},
        {"start": "2027-02-30T10:00"},
        {"end": "later"},
        {"end": "2027-01-05T09:00"},
        {"end": "2027-01-06"},
        {"start": "2027-01-05", "end": "2027-01-04"},
        {"start": "9999-12-31T23:30"},
        {"start": "0001-01-01T00:00+14:00"},
    ],
)
def test_unclear_time(desk, fields):
    result = appointment(desk, **fields)
    assert result["drafts"] == []
    assert result["not_done"] == [{"code": "time_unclear", "values": {"title": "Site visit"}}]
    assert not list(desk.settings.answers.iterdir())


def test_unclear_time_keeps_the_reply(desk):
    result = desk.run({"reply": {"text": "Hello"}, "appointment": {"title": "Visit", "start": "x"}})
    assert [draft["kind"] for draft in result["drafts"]] == ["reply"]
    assert result["not_done"] == [{"code": "time_unclear", "values": {"title": "Visit"}}]


def test_appointment_without_title(desk):
    assert appointment(desk, title="")["drafts"][0]["title"] == "Riverside"
    desk.save_mail(subject="")
    assert appointment(desk, title="")["drafts"][0]["title"] == "Appointment"


# --- filing ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Ablegen",
        "Bitte die Mail ablegen.",
        "Leg die Mail ab",
        "Lege die Mail und die Anhänge bitte im Projekt ab, danke",
        "Leg Plan.pdf ab und trag den Termin ein",
        "Trag den Termin ein und leg die Mail ab",
        "Sag ihm, dass ich komme, und leg die Anhänge ab",
        "Sortiere die Anhänge ein",
        "Die Pläne sollen abgelegt werden",
        "Speichere die Anhänge im Projekt",
        "speicher alles ab",
        "Leg die Anhänge in den Projektordner",
        "Mail archivieren",
        "File it",
        "Please file the mail and its attachments",
        "save the attachments to the project",
        "Put the plan into the project folder",
        "Reply that I will come, but file the e-mail",
        "File the important documents, the client wants them",
        "Archiva el correo",
        "Archívalo, por favor",
        "Responde que voy y guarda los adjuntos",
        "Guárdalo en el proyecto",
    ],
)
def test_filing_is_asked_for(desk, text):
    # What is to be filed is the next test.
    assert True in at_once(desk, text).values()


def at_once(desk, text: str, **answer) -> dict[str, bool]:
    """Whether it is filed without a click, by what the AI wants to file."""
    kinds = ("mail", "attachments", "both")
    return {kind: desk.run(answer | {"file": kind}, text)["file_now"] for kind in kinds}


@pytest.mark.parametrize(
    ("text", "fitting"),
    [
        *[
            (text, "mail")
            for text in (
                "Leg die Mail ab",
                "Bitte die wichtige Mail ablegen",
                "Leg die Mail von Anna unter 3719 ab",
                "Leg eine Kopie der Mail ab",
                "Antworte auf den Anhang und leg die Mail ab",
                "Leg die Mail ab und prüf die Rechnung",
                "File the e-mail under Plans",
                "Move the message to the folder Plans",
                "Archiva todo el correo",
            )
        ],
        *[
            (text, "attachments")
            for text in (
                "Leg die Anhänge ab",
                "Leg alle Anhänge der Mail ab",
                "Leg die Mailanhänge ab",
                "Leg den Plan ab",
                "Leg den Plan aus der Mail ab",
                "Leg unter 3719 den Grundriss ab",
                "Leg Skizze.pdf ab",
                "Rechnung ablegen",
                "Antworte auf die Mail und leg die Anhänge ab",
                "Beantworte die Mail, den Plan bitte ablegen",
                "File both attachments of the mail",
                "File the email attachments",
                "Put the plan into the project folder",
                "Guarda todos los adjuntos del correo",
                "Archiva el plano",
            )
        ],
        *[
            (text, "both")
            for text in (
                "Leg alles ab",
                "Beides ablegen",
                "Leg die Mail und die Anhänge ab",
                "Leg die Mail mit dem Plan ab",
                "Mail und Anhänge ablegen",
                "Leg die Mail ab. Den Plan bitte auch",
                "Leg die Mail ab und leg die Anhänge in den Ordner Plans",
                "File it all",
                "File the mail, the plan and the invoice",
                "Archiva todo",
                "Archiva el correo y los adjuntos",
            )
        ],
        *[
            (text, "mail both")
            for text in (
                "Bitte ablegen",
                "Leg das bitte gleich unter 3719 ab",
                "Leg das im Ordner Pläne ab",
                "Kannst du das ablegen",
                "File it",
                "Please file this under Hilltop",
                "Archívalo, por favor",
            )
        ],
        # A word nobody knows may be a file.
        ("Grundriss ablegen", ""),
    ],
)
def test_only_what_the_user_named_is_filed_at_once(desk, text, fitting):
    assert " ".join(kind for kind, now in at_once(desk, text).items() if now) == fitting


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("Leg die Mail unter Haus der Pläne ab", {"file_case": "Haus der Pläne"}),
        ("Leg die Mail bei Haus der Pläne ab", {"file_case": "Haus der Pläne"}),
        ("Leg die Mail im Ordner Pläne und Verträge ab", {"file_folder": "Pläne und Verträge"}),
    ],
)
def test_the_name_of_the_target_is_not_what_is_filed(desk, text, answer):
    assert at_once(desk, text, **answer) == {"mail": True, "attachments": False, "both": False}


def test_what_to_file_from_the_dialog(desk):
    def file_now(kind: str, text: str, answer: str) -> bool:
        talk = [{"question": "Which one?", "answer": answer}]
        return desk.run({"file": kind}, text, talk)["file_now"]

    assert file_now("attachments", "Bitte ablegen", "Die Anhänge")
    assert not file_now("both", "Bitte ablegen", "Die Anhänge")
    # An answer to something else.
    assert file_now("mail", "File the mail", "The plan")
    assert not file_now("both", "File the mail", "The plan")


def test_everything_of_a_mail_without_attachments_is_the_mail(desk):
    desk.save_mail(attachments=())
    assert at_once(desk, "Leg alles ab") == {"mail": True, "attachments": False, "both": True}
    assert at_once(desk, "Leg die Anhänge ab")["mail"] is False


@pytest.mark.parametrize(
    "text",
    [
        "Sag zu",
        "Speichere den Termin",
        "Speichere den Termin aus der Mail",
        "Speicher den Termin im Kalender ab",
        "Nicht ablegen",
        "Leg die Mail nicht ab",
        "Leg nicht die Mail und den Plan ab",
        "Leg die Mail ab. Nein, doch nicht ablegen",
        "Antworte ihm, ohne die Mail abzulegen",
        "Auf keinen Fall ablegen",
        "Leg den Plan bei und sag die Besichtigung ab",
        "Leg den Plan bei. Ab Montag bin ich da",
        "Leg einen Termin an",
        "Häng den Plan aus der Ablage an",
        "Update his profile",
        "Compile a list",
        "Attach the file from the mail",
        "Save the appointment",
        "Save the date",
        "Don't file it",
        "Don’t save the attachments",
        "Reply without filing it",
        "Do not file the mail",
        "No archives el correo",
        "No guardes los adjuntos",
        "Guarda la cita",
        "Adjunta el archivo del proyecto",
        # One restricting word anywhere is enough: the button decides.
        "Sag ihm, dass ich nicht kann, und leg die Anhänge ab",
        "Leg die Mail ohne Anhänge ab",
        "Bitte vergiss nicht, die Mail abzulegen",
        "Reply that I can't come, but file the e-mail",
        "File the mail without the attachments",
        "Responde que no puedo y guarda los adjuntos",
        "Leg die Mail ab, aber die Anhänge nicht",
        "Leg nur die Mail ab, nicht die Anhänge",
        "Leg alles ab außer dem Plan",
        "Leg die Mail ab statt sie zu beantworten",
        "Hör auf, alles abzulegen",
        "Hör bitte damit auf, die Mail abzulegen",
        "Verzichte darauf, die Mail abzulegen",
        "Mail ablegen, nicht antworten",
        "Nein, die Mail ablegen",
        "File the mail but not the attachments",
        "dont file it",
        "Only file the mail",
        "File everything except the plan",
        "Stop filing, archive it",
        "Archiva el correo, pero no los adjuntos",
        "Archiva solo el correo",
        "Archiva todo excepto el plano",
    ],
)
def test_filing_is_not_asked_for(desk, text):
    assert True not in at_once(desk, text).values()


def test_filing_in_the_dialog(desk):
    def file_now(question: str, answer: str, text="Take care of it") -> bool:
        talk = [{"question": question, "answer": answer}]
        return desk.run({"file": "mail"}, text, talk)["file_now"]

    assert file_now("What should I do?", "File the mail")
    # The question comes from the AI and proves nothing.
    assert not file_now("Should I file the mail?", "As you like")
    assert not file_now("Really?", "No, do not file it", "File the mail")
    assert not file_now("Wirklich?", "Nein", "Leg die Mail ab")


def test_nothing_to_file(desk):
    named = {"file": "none", "file_case": "3719", "file_folder": "Plans"}
    result = desk.run(named, "File the mail under 3719, Plans")
    assert (result["file_now"], result["file_case"], result["file_folder"]) == (False, "", "")


def named(desk, text: str, case="", folder="", dialog=()) -> tuple[str, str, bool]:
    answer = {"file": "mail", "file_case": case, "file_folder": folder}
    result = desk.run(answer, text, dialog)
    return result["file_case"], result["file_folder"], result["file_now"]


@pytest.mark.parametrize(
    ("text", "case", "folder"),
    [
        ("Leg die Mail unter 3719 ab", "3719", ""),
        ("File the mail under 3719.", "3719", ""),
        ("Archiva el correo en 3719", "3719", ""),
        ("Leg die Mail unter Verträge ab", "", "Verträge"),
        ("Leg die Mail unter 3719 im Ordner Plans/Old ab", "3719", "Plans/Old"),
        ("leg die mail unter  main   street ab", "Main Street", ""),
        ("Leg die Mail bei Hilltop ab", "Hilltop", ""),
        ("File the mail under Legoland", "Legoland", ""),
        ("Leg die Mail unter Projekt A ab", "Projekt A", ""),
        ("Leg die Mail bitte bei HILLTOP ab, danke", "Hilltop", ""),
    ],
)
def test_named_target(desk, text, case, folder):
    assert named(desk, text, f" {case} ", folder) == (case, folder, True)


@pytest.mark.parametrize(
    ("text", "claimed"),
    [
        ("Leg die Mail ab", "3719"),
        # A part of a word or number is something else.
        ("Leg die Mail unter 3719 ab", "371"),
        ("Leg die Mail unter 3719-2 ab", "3719"),
        ("Leg die Mail unter 2026.3719 ab", "3719"),
        ("Leg die Mail unter Hilltops ab", "Hilltop"),
        ("Leg die Mail unter 3719 ab", " . "),
    ],
)
def test_target_the_user_did_not_name(desk, text, claimed):
    assert named(desk, text, claimed, claimed) == ("", "", True)


@pytest.mark.parametrize(
    ("text", "claimed"),
    [
        ("Leg die Mail ab", "die Mail"),
        ("Leg die Mail ab", "leg"),
        ("Leg die Mail im Projekt ab", "im Projekt"),
        ("Leg die Mail im richtigen Projekt ab", "richtigen Projekt"),
        ("Leg die Mail im Projektordner ab", "Projektordner"),
        ("File the mail in the project folder", "the project folder"),
        ("Archiva el correo en el proyecto", "el proyecto"),
    ],
)
def test_words_that_name_no_project(desk, text, claimed):
    # As a named project they would turn a guess of the AI into a confirmation.
    assert named(desk, text, claimed) == ("", "", True)


@pytest.mark.parametrize(
    ("text", "claimed", "ask"),
    [
        ("Leg die Mail ab", "", False),
        ("Leg die Mail ab", " ", False),
        ("Leg die Mail unter 3715 ab", "3715", False),
        # The AI saw a project, but not in these words.
        ("Leg die Mail zum Hügel ab", "Hilltop", True),
        ("Leg die Mail im Projekt ab", "Projekt", False),
        # The AI missed it, but the number is there.
        ("Leg die Mail unter 3715 ab", "", True),
        ("Leg die Mail unter 3715 ab", "Projekt", True),
        ("Leg die Mail unter 3715-2 ab", "", False),
        ("Leg die Mail unter 9999 ab", "", False),
    ],
)
def test_in_doubt_about_the_project_the_window_asks(desk, text, claimed, ask):
    result = desk.run({"file": "mail", "file_case": claimed}, text)
    assert result["file_ask"] is ask
    assert desk.run({"file": "none", "file_case": claimed}, text)["file_ask"] is False


def test_number_in_the_dialog(desk):
    talk = [{"question": "Which project?", "answer": "3715"}]
    assert desk.run({"file": "mail"}, "File the mail", talk)["file_ask"] is True
    talk = [{"question": "Under 3715?", "answer": "As you like"}]
    assert desk.run({"file": "mail"}, "File the mail", talk)["file_ask"] is False


def test_doubt_about_the_project_without_memory(desk):
    desk.write_setup(desk.root / "gone")
    text = "File the mail under 3715"
    assert desk.run({"file": "mail"}, text)["file_ask"] is False
    assert desk.run({"file": "mail", "file_case": "Hilltop"}, text)["file_ask"] is True


def test_target_from_the_dialog(desk):
    def case(question: str, answer: str) -> str:
        talk = [{"question": question, "answer": answer}]
        return named(desk, "File the mail", "3719", "", talk)[0]

    assert case("Which project?", "3719") == "3719"
    # The question comes from the AI and may repeat the mail.
    assert case("Under 3719?", "As you like") == ""


@pytest.mark.parametrize(
    ("text", "case"),
    [
        ("Leg den Plan bei Hilltop bei und sag ihm ab", "Hilltop"),
        ("Leg den Plan bei und hol ihn morgens ab", "und hol ihn"),
        ("Leg die Mail nicht bei Hilltop ab", "Hilltop"),
    ],
)
def test_a_named_project_does_not_make_it_a_wish_to_file(desk, text, case):
    assert named(desk, text, case) == (case, "", False)
