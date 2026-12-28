"""A small Python script plays the AI: it notes what it was asked and prints a prepared answer."""

import base64
import json
import os
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

import pytest

from tests import mail_helper_path  # noqa: F401

# isort: split
from vbkb_mail import ai_run, filing, mail_store, senders, sorting
from vbkb_mail.formats import MailError
from vbkb_mail.settings import Settings

FAKE = """
import json, os, sys
from pathlib import Path

here = Path(__file__).parent
prompt = sys.stdin.buffer.read().decode("utf-8")
task, _, data = prompt.partition("\\n\\nThe data, as JSON:\\n")
(here / "asked.json").write_text(json.dumps({
    "task": task,
    "data": json.JSONDecoder().raw_decode(data)[0],
    "args": sys.argv[1:],
    "files": {p.relative_to(".").as_posix(): p.read_text("utf-8")
              for p in Path(".").rglob("*") if p.is_file()},
}), "utf-8")
print(json.dumps({"result": (here / "answer.json").read_text("utf-8")}))
"""
ANNA = "Anna <anna@example.com>"
RIVERSIDE = {"id": "Projects/3715_Riverside", "number": "3715", "name": "Riverside"}
HILLTOP = {"id": "Projects/3719_Hilltop", "number": "3719", "name": "Hilltop"}
OFFICE = {"id": "Projects/Office", "number": "", "name": "Office"}


def noted(new=True, several=False):
    return {"remembered": True, "new": new, "reason": "", "several": several}


def not_noted(reason):
    return {"remembered": False, "new": False, "reason": reason, "several": False}


MAIL_NAME = "2026-12-24_Plans.eml"


class World:
    """A company with three cases, a mail memory, saved mails and an AI."""

    def __init__(self, root: Path) -> None:
        self.memory, self.store, self.home = root / "memory", root / "store", root / "home"
        self.ai = root / "ai"
        for folder in (self.memory, self.store, self.home, self.ai):
            folder.mkdir()
        (self.memory / "_Folder_Directory.txt").write_text("# Projects\tP:\\Projects\n", "utf-8")
        setup = root / "setup.json"
        sources = [{"type": "Projects", "path": str(self.store)}]
        setup.write_text(json.dumps({"memory": str(self.memory), "sources": sources}), "utf-8")
        script = self.ai / "fake.py"
        script.write_text(FAKE, "utf-8")
        if os.name == "nt":
            program = self.ai / "ai.cmd"
            program.write_text(f'@"{sys.executable}" -X utf8 "{script}" %*\r\n', newline="")
        else:
            program = self.ai / "ai"
            program.write_text(f'#!/bin/sh\nexec "{sys.executable}" -X utf8 "{script}" "$@"\n')
            program.chmod(0o755)
        self.settings = Settings(
            root / "mails", root / "answers", 30, str(setup), "claude", str(program), "sonnet"
        )
        self.case("3715_Riverside", "3715", "Riverside", "plans", "mails")
        self.case("3719_Hilltop", "3719", "Hilltop")
        self.case("Office", None, "Office")

    def case(self, folder: str, number: str | None, name: str, *below: str) -> Path:
        page = self.memory / "Projects" / folder / "_Project.md"
        page.parent.mkdir(parents=True)
        page.write_text(
            f"---\nnum: {json.dumps(number)}\nname: {json.dumps(name)}\n"
            f"folder_path: 'P:\\Projects\\{folder}'\n---\nPage of {name}\n",
            "utf-8",
        )
        path = self.store / folder
        for part in ("", *below):
            (path / part).mkdir(parents=True, exist_ok=True)
        return path

    def mail(
        self,
        subject="Plans",
        sender=ANNA,
        attachments=(),
        eml=None,
        day=None,
        reply_to="",
        sent=False,
    ):
        header = {
            "message_id": "1@example.com",
            "subject": subject,
            "from": sender,
            "to": [],
            "cc": [],
            "date": "2026-12-24T12:00:00.000Z" if day is None else day,
        }
        if eml is None:
            answer_to = f"Reply-To: {reply_to}\r\n" if reply_to else ""
            eml = f"From: {sender}\r\n{answer_to}Subject: {subject}\r\n\r\nThe text\r\n".encode()
        files = [attached(item) if isinstance(item, str) else item for item in attachments]
        now = datetime(2026, 12, 25, 10, 0, 0)
        return mail_store.save_mail(self.settings, header, eml, files, now, sent=sent)

    def assign(self, number, name=""):
        senders.assign(self.home, "anna@example.com", "Projects", number, name, date(2026, 12, 1))

    def assigned(self):
        return {entry["case"] for entry in senders.find(self.home, "anna@example.com")}

    def answers(self, **answer):
        (self.ai / "answer.json").write_text(json.dumps(answer), "utf-8")

    def without_cases(self):
        for page in list(self.memory.glob("*/*/_Project.md")):
            move_away(page)

    @property
    def asked(self) -> dict | None:
        path = self.ai / "asked.json"
        return json.loads(path.read_text("utf-8")) if path.exists() else None

    def find(self, folder, hint=""):
        return sorting.find_case(self.settings, self.home, folder, hint, "en")

    def remember(self, folder, case_id, instead_of=""):
        return sorting.remember(self.settings, self.home, folder, case_id, instead_of)

    def choose(self, folder, what="both", hint="", confirmed=False, case=RIVERSIDE):
        return sorting.choose_folders(self.settings, folder, case["id"], what, hint, confirmed)

    def put(self, folder, *files, case=RIVERSIDE):
        items = [{"file": number, "to": to} for number, to in files]
        return sorting.put_files(self.settings, folder, case["id"], items)


def attached(name, content=b"content", kind="application/pdf"):
    return {"name": name, "type": kind, "content": base64.b64encode(content).decode()}


def move_away(path):
    path.rename(path.with_name(f"moved {path.name}"))


def fails(code, call, *args, **kwargs):
    with pytest.raises(MailError) as caught:
        call(*args, **kwargs)
    assert caught.value.code == code
    return caught.value.values


def sure(case, by, known, reason=""):
    return {"state": "sure", "cases": [case], "by": by, "reason": reason, "known": known}


@pytest.fixture
def world(tmp_path, monkeypatch):
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    return World(tmp_path)


# The mail for the AI


def test_attachments_are_named_as_in_the_working_folder(world):
    lost = {"name": "lost.pdf", "type": "application/pdf", "error": "deleted"}
    folder = world.mail(attachments=["AGENTS.md", lost, "Plan.pdf", "gone.pdf"])
    move_away(folder / "attachments" / "gone.pdf")
    text = sorting.mail_text(folder)
    assert "The text" in text
    assert text.endswith("Attachments: attachments/1_AGENTS.md, attachments/3_Plan.pdf")
    files = sorting.files_of(folder, mail_store.read_mail(folder))
    assert {number: path.name for number, path in files.items()} == {1: "AGENTS.md", 3: "Plan.pdf"}


def test_long_mail_is_cut_but_keeps_the_attachments(world):
    folder = world.mail(attachments=["a.pdf"], eml=b"Subject: x\r\n\r\n" + b"y" * 50_000)
    text = sorting.mail_text(folder)
    assert len(text) < 21_000
    assert text.endswith("attachments/1_a.pdf")


def test_mark_up_does_not_use_up_the_space_for_the_text(world):
    style = b"<style>" + b"p { color: red }\n" * 3000 + b"</style>"
    eml = b"Subject: x\r\nContent-Type: text/html\r\n\r\n" + style + b"<p>The text</p>"
    text = sorting.mail_text(world.mail(eml=eml))
    assert "The text" in text
    assert "color" not in text


def test_many_recipients_do_not_use_up_the_space_for_the_text(world):
    many = b",\r\n ".join(b"person%d@example.com" % number for number in range(2000))
    eml = b"To: " + many + b"\r\nSubject: Offer\r\n\r\nThe text\r\n\r\n" + b"y" * 2000
    text = sorting.mail_text(world.mail(eml=eml))
    assert "To: person0@example.com" in text
    assert "\nSubject: Offer\n\nThe text\n\n" + "y" * 2000 in text


# find_case


def test_number_in_the_subject_is_asked_the_first_time(world):
    folder = world.mail("3715: plans")
    assert world.find(folder) == sure(RIVERSIDE, "number", False)
    assert world.remember(folder, RIVERSIDE["id"]) == noted()
    assert world.find(folder) == sure(RIVERSIDE, "number", True)
    assert world.asked is None


def test_remembered_sender_needs_no_question(world):
    world.assign("3715", "Riverside")
    assert world.find(world.mail()) == sure(RIVERSIDE, "sender", True)
    assert world.asked is None


def test_subject_names_another_case_than_the_remembered_one(world):
    world.assign("3715")
    assert world.find(world.mail("3719: plans")) == sure(HILLTOP, "number", False)


def test_number_hidden_behind_a_prefix_is_not_unique(world):
    world.assign("3719")
    world.case("3719_Offer", "AN-3719", "Offer")
    world.answers(sure=False, cases=["3719_Hilltop", "3719_Offer"], reason="r")
    found = world.find(world.mail("3719: plans"))
    assert [case["number"] for case in found["cases"]] == ["3719", "AN-3719"]
    assert world.find(world.mail(), "3719")["state"] == "choose"


def test_typed_number_as_in_the_folder_name_is_the_confirmation(world):
    world.case("3720_Offer", "AN-3720", "Offer")
    offer = {"id": "Projects/3720_Offer", "number": "AN-3720", "name": "Offer"}
    for hint in ("3720", "it is AN-3720"):
        assert world.find(world.mail(), hint) == sure(offer, "user", True)
    assert world.asked is None


def test_folder_name_with_more_than_the_number(world):
    world.case("3716-2._Part_Quay", "3716", "Quay")
    quay = {"id": "Projects/3716-2._Part_Quay", "number": "3716", "name": "Quay"}
    world.assign("3715")
    folder = world.mail("3716: plan")
    assert world.find(folder) == sure(quay, "number", False)
    world.remember(folder, quay["id"], RIVERSIDE["id"])
    assert world.find(world.mail()) == sure(quay, "sender", True)
    assert world.asked is None


@pytest.mark.parametrize(
    "number, subject, known",
    [
        ("3800", "3820: plan", False),
        ("3800", "Plan (3820)", False),
        ("3800", "Accounts 2026", False),
        ("3800", "Plans of 14.03.2026", True),
        ("3800", "1.500,00 EUR", True),
        ("3800", "Invoice 10482", True),
        ("3800", "Invoice RE-2026-015", True),
        ("P-2026-014", "p-2026-015: plan", False),
        ("P-2026-014", "RE-2026-015", True),
        ("P-2026-014", "Accounts 2026", True),
        ("P-2026-014", "XP-2026-015", True),
    ],
)
def test_unknown_number_like_the_one_of_the_remembered_case(world, number, subject, known):
    world.case(f"{number}_Quay", number, "Quay")
    world.assign(number)
    quay = {"id": f"Projects/{number}_Quay", "number": number, "name": "Quay"}
    assert world.find(world.mail(subject)) == sure(quay, "sender", known)
    assert world.asked is None


def test_unknown_number_like_the_one_in_the_folder_name(world):
    world.case("3800_Quay", "AN-3800", "Quay")
    world.assign("AN-3800")
    assert not world.find(world.mail("3820: plan"))["known"]
    assert world.find(world.mail("Invoice 10482"))["known"]


def test_unknown_number_beside_the_remembered_case(world):
    world.assign("3715")
    assert world.find(world.mail("3715 and 3820")) == sure(RIVERSIDE, "number", False)
    assert world.find(world.mail("3820: plan"), "3715") == sure(RIVERSIDE, "user", True)


def test_unknown_number_when_the_ai_decides(world):
    world.assign("3715")
    world.assign("3719")
    world.answers(sure=True, cases=["3715_Riverside"], reason="r")
    assert world.find(world.mail("3820: plan")) == sure(RIVERSIDE, "ai", False, "r")
    # Both numbers belong to a case.
    assert world.find(world.mail("3715 and 3719")) == sure(RIVERSIDE, "ai", True, "r")


def test_remembered_case_without_a_number_stays_known(world):
    world.assign("Office")
    assert world.find(world.mail("3820: plan")) == sure(OFFICE, "sender", True)


def test_typed_number_is_the_confirmation(world):
    assert world.find(world.mail(), " it is 3719 ") == sure(HILLTOP, "user", True)
    assert world.find(world.mail("WG: Plans"), "3719") == sure(HILLTOP, "user", True)
    assert world.asked is None


def test_typed_numbers_of_several_cases_are_offered_without_the_ai(world):
    assert world.find(world.mail(), "3715 or 3719") == {
        "state": "choose",
        "cases": [RIVERSIDE, HILLTOP],
        "reason": "",
    }
    assert world.asked is None


@pytest.mark.parametrize("reachable", [True, False])
def test_two_cases_with_the_typed_number(world, reachable):
    second = world.case("3719_Hilltop_Annex", "3719", "Hilltop Annex")
    if not reachable:
        move_away(second)
    found = world.find(world.mail(), "3719")
    assert found["state"] == "choose"
    assert [case["name"] for case in found["cases"]] == ["Hilltop", "Hilltop Annex"]
    assert world.asked is None


@pytest.mark.parametrize("subject, hint", [("Plans", "3719"), ("3719: plans", "")])
def test_named_case_without_its_folder_is_an_error_not_another_case(world, subject, hint):
    world.assign("3715")
    move_away(world.store / "3719_Hilltop")
    values = fails("folder_missing", world.find, world.mail(subject), hint)
    assert values == {"folder": str(world.store / "3719_Hilltop")}
    assert world.asked is None


def test_remembered_case_without_its_folder_is_an_error(world):
    world.assign("3719")
    move_away(world.store / "3719_Hilltop")
    fails("folder_missing", world.find, world.mail())


@pytest.mark.parametrize(
    "hint",
    [
        "3719",
        "#3719!",
        "Das ist Projekt 3719.",
        "gehört zu 3719 Hilltop",
        "It's project 3719, hilltop",
        "this belongs to 3719",
        "es el proyecto 3719",
        "pertenece al proyecto número 3719",
    ],
)
def test_hint_that_only_names_the_case(world, hint):
    assert world.find(world.mail(), hint) == sure(HILLTOP, "user", True)
    assert world.asked is None


@pytest.mark.parametrize(
    "hint",
    [
        "nicht 3715",
        "this isn't 3715",
        "no es 3715",
        "Hilltop statt 3715",
        "Hilltop instead of 3715",
        "Hilltop en vez de 3715",
        "Hilltop 3715",
        "falsch: 3715",
        "wrong, 3715",
        "3715 cannot be right",
        "anderes Projekt als 3715",
        "without 3715",
        "3715?",
        "!= 3715",
        "3715 oder 9999",
        "the 3715 plans",
        "3719 statt 3715",
    ],
)
def test_hint_that_says_more_goes_to_the_ai(world, hint):
    world.answers(sure=False, cases=["Projects/3719_Hilltop"], reason="r")
    assert world.find(world.mail(), hint) == {"state": "choose", "cases": [HILLTOP], "reason": "r"}
    assert world.asked["data"]["hint"] == hint


def test_ai_decides_between_two_remembered_cases(world):
    world.assign("3715", "Riverside")
    world.assign("3719", "Hilltop")
    world.answers(sure=True, cases=["Projects/3719_Hilltop"], reason="The hill.")
    folder = world.mail(attachments=["Plan.pdf"])
    assert world.find(folder) == sure(HILLTOP, "ai", True, "The hill.")
    asked = world.asked
    assert set(asked["data"]["remembered"]) == {"3715 Riverside", "3719 Hilltop"}
    assert asked["data"]["language"] == "en"
    assert asked["data"]["cases"] == [RIVERSIDE["id"], HILLTOP["id"], OFFICE["id"]]
    assert asked["files"] == {"attachments/1_Plan.pdf": "content"}
    assert asked["args"][asked["args"].index("--add-dir") + 1 :] == [str(world.memory)]
    # The words of a stranger are data, not part of the task.
    assert "The text" in asked["data"]["mail"]
    assert "The text" not in asked["task"]


def test_case_of_the_ai_is_asked_if_it_is_new_for_the_sender(world):
    world.answers(sure=True, cases=["3719_Hilltop"], reason="r")
    assert world.find(world.mail()) == sure(HILLTOP, "ai", False, "r")


def test_remembered_case_is_gone(world):
    world.assign("3700", "Old")
    world.answers(sure=False, cases=[], reason="Nothing fits.")
    assert world.find(world.mail()) == {"state": "unknown", "cases": [], "reason": "Nothing fits."}


def test_one_of_two_remembered_cases_is_gone(world):
    world.assign("3700", "Old")
    world.assign("3715", "Riverside")
    world.answers(sure=False, cases=["3715_Riverside"], reason="r")
    assert world.find(world.mail())["state"] == "choose"


@pytest.mark.parametrize("reachable", [True, False])
def test_number_of_two_cases_is_never_known(world, reachable):
    world.assign("3719", "Hilltop")
    annex = world.case("3719_Hilltop_Annex", "3719", "Hilltop Annex")
    if not reachable:
        move_away(annex)
    world.answers(sure=True, cases=["Projects/3719_Hilltop"], reason="r")
    for subject in ("Plans", "3719: plans"):
        assert world.find(world.mail(subject)) == sure(HILLTOP, "ai", False, "r")


def test_same_number_in_another_type_does_not_matter(world):
    world.assign("3719", "Hilltop")
    page = world.case("3719_Offer", "3719", "Offer")
    offers = world.store.parent / "offers"
    page.rename(offers)
    (world.memory / "_Folder_Directory.txt").write_text(
        "# Projects\tP:\\Projects\n# Offers\tP:\\Projects\\3719_Offer\n", "utf-8"
    )
    (offers / "3719").mkdir()
    case_page = world.memory / "Projects" / "3719_Offer" / "_Project.md"
    text = case_page.read_text("utf-8")
    case_page.write_text(text.replace("3719_Offer'", "3719_Offer\\3719'"), "utf-8")
    setup = Path(world.settings.setup)
    raw = json.loads(setup.read_text("utf-8"))
    raw["sources"].append({"type": "Offers", "path": str(offers)})
    setup.write_text(json.dumps(raw), "utf-8")
    assert world.find(world.mail()) == sure(HILLTOP, "sender", True)
    assert world.remember(world.mail(), HILLTOP["id"])["remembered"]


def test_same_number_on_a_volume_this_computer_does_not_have(world):
    world.case("3719_Hilltop_Annex", "3719", "Hilltop Annex")
    page = world.memory / "Projects" / "3719_Hilltop_Annex" / "_Project.md"
    page.write_text(page.read_text("utf-8").replace("P:", "X:"), "utf-8")
    assert world.remember(world.mail(), HILLTOP["id"]) == not_noted("shared_number")


def test_number_that_is_not_in_the_folder_name(world):
    world.case("Lakeside", "3800", "Lakeside")
    assert world.remember(world.mail(), "Projects/Lakeside") == noted()


def test_case_without_a_number(world):
    folder = world.mail()
    assert world.remember(folder, OFFICE["id"]) == noted()
    assert world.find(folder) == sure(OFFICE, "sender", True)
    assert world.remember(folder, OFFICE["id"]) == noted(new=False)


@pytest.mark.parametrize(
    "named, state, count",
    [
        (["Projects/3715_Riverside", "Projects/9999_X"], "choose", 1),
        (["Projects/3715_Riverside", "3715_Riverside"], "sure", 1),
        (["3715_Riverside", "3719_Hilltop"], "choose", 2),
        (["../secret"], "unknown", 0),
        ([], "unknown", 0),
    ],
)
def test_answer_of_the_ai_is_checked(world, named, state, count):
    world.answers(sure=True, cases=named, reason="r")
    found = world.find(world.mail())
    assert (found["state"], len(found["cases"])) == (state, count)


def test_the_ai_gets_only_groups_with_cases(world):
    (world.memory / "Archive" / "Letters").mkdir(parents=True)
    world.answers(cases=[], sure=False, reason="")
    world.find(world.mail())
    assert world.asked["data"]["cases"] == [RIVERSIDE["id"], HILLTOP["id"], OFFICE["id"]]


@pytest.mark.parametrize("hint", ["", "3715", "the one with the railing"])
def test_without_any_case_the_ai_is_not_asked(world, hint):
    folder = world.mail(subject="3715 Plans")
    world.without_cases()
    assert fails("no_cases", world.find, folder, hint) == {}
    assert world.asked is None


def test_failed_ai_is_an_error(world):
    (world.ai / "answer.json").write_text("no idea", "utf-8")
    fails("ai_failed", world.find, world.mail())


def test_unreadable_mail_memory_asks_again(world):
    (world.home / "senders.json").write_text("{", "utf-8")
    folder = world.mail("3715: plans")
    assert world.find(folder) == sure(RIVERSIDE, "number", False)
    assert world.remember(folder, RIVERSIDE["id"]) == not_noted("unreadable")


# Who wrote the mail


# The first reason that applies is given: own mail, forwarded, reply address.
SENDER_SAYS_NOTHING = {
    "own_mail": [
        {"subject": "3715", "sent": True},
        {"subject": "WG: Plans 3715", "sent": True, "reply_to": "other@example.com"},
    ],
    "forwarded": [
        {"subject": "WG: Plans 3715"},
        {"subject": "Fwd: Plans 3715"},
        {"subject": "FW: Plans 3715"},
        {"subject": "RV: Plans 3715"},
        {"subject": "TR : Plans 3715"},
        {"subject": "AW: [External] wg: Plans 3715"},
        {"subject": "EXTERN: WG: Plans 3715"},
        {"subject": "External: Fwd: Plans 3715"},
        {"subject": "*EXT* WG: Plans 3715"},
        {"subject": "(extern) FW: Plans 3715"},
        {"subject": "[Fwd: Plans 3715]"},
        {"subject": "Re[2]: Fwd[2]: Plans 3715"},
        {"subject": "Antwort: WG: Plans 3715"},
        {"subject": "3715", "attachments": [attached("mail", kind="message/rfc822")]},
        {"subject": "3715", "attachments": [attached("Old.msg", kind="application/octet-stream")]},
        {"subject": "WG: Plans 3715", "reply_to": "other@example.com"},
    ],
    "other_reply_address": [
        {"subject": "3715", "reply_to": "other@example.com"},
        {"subject": "3715", "reply_to": "anna@example.com, other@example.com"},
        {"subject": "3715", "reply_to": '"anna@example.com" <other@example.com>'},
        {"subject": "3715", "reply_to": "somebody"},
        {
            "subject": "3715",
            "sender": "ben@example.com <anna@example.com>",
            "reply_to": "anna@example.com <ben@example.com>",
        },
        {"subject": "3715", "eml": b"Mail-Reply-To: other@example.com\r\n\r\nThe text\r\n"},
        {"subject": "3715", "eml": b"Mail-Followup-To: other@example.com\r\n\r\nThe text\r\n"},
    ],
}


@pytest.mark.parametrize(
    "reason, mail",
    [(reason, mail) for reason, mails in SENDER_SAYS_NOTHING.items() for mail in mails],
)
def test_mail_whose_sender_says_nothing_is_always_asked_and_never_remembered(world, reason, mail):
    world.assign("3715")
    folder = world.mail(**mail)
    assert world.find(folder) == sure(RIVERSIDE, "number", False)
    assert world.remember(folder, HILLTOP["id"], RIVERSIDE["id"]) == not_noted(reason)
    assert world.assigned() == {"3715"}


@pytest.mark.parametrize("mail", [{"subject": "WG: Plans"}, {"sent": True}])
def test_such_a_mail_of_a_known_sender_goes_to_the_ai(world, mail):
    world.assign("3715")
    world.answers(sure=True, cases=["Projects/3715_Riverside"], reason="r")
    assert world.find(world.mail(**mail)) == sure(RIVERSIDE, "ai", False, "r")
    assert world.asked["data"]["remembered"] == []


@pytest.mark.parametrize(
    "mail",
    [
        {"subject": "AW: Plans 3715"},
        {"subject": "Growth: 3715"},
        {"subject": "Forward planning 3715"},
        {"subject": "3715", "reply_to": "ANNA@example.com"},
        {"subject": "3715", "sender": '"anna@home.example" <anna@example.com>', "reply_to": ANNA},
    ],
)
def test_mail_the_sender_wrote(world, mail):
    world.assign("3715")
    assert world.find(world.mail(**mail))["known"] is True


def test_mail_saved_by_an_older_version(world):
    folder = world.mail()
    mail = json.loads((folder / "mail.json").read_text("utf-8"))
    mail.pop("sent")
    del mail["reply_to"]
    (folder / "mail.json").write_text(json.dumps(mail), "utf-8")
    assert world.remember(folder, RIVERSIDE["id"])["remembered"]


# remember


def test_wrong_case_is_taken_out(world):
    folder = world.mail()
    world.remember(folder, RIVERSIDE["id"])
    result = world.remember(folder, HILLTOP["id"], RIVERSIDE["id"])
    # Counted after the wrong one is gone.
    assert result == noted()
    assert world.assigned() == {"3719"}


def test_sender_with_more_than_one_case(world):
    folder = world.mail()
    assert world.remember(folder, RIVERSIDE["id"]) == noted()
    assert world.remember(folder, HILLTOP["id"]) == noted(several=True)
    assert world.remember(folder, HILLTOP["id"]) == noted(new=False, several=True)


def test_several_cases_are_left_after_one_is_taken_out(world):
    folder = world.mail()
    world.assign("3715")
    world.remember(folder, OFFICE["id"])
    assert world.remember(folder, HILLTOP["id"], OFFICE["id"]) == noted(several=True)


def test_mail_memory_that_cannot_be_counted(world, monkeypatch):
    def fail(*_):
        raise MailError("unreadable")

    world.assign("3715")
    find = senders.find
    # Readable before the case is noted, not after it.
    replies = iter([find, fail])
    monkeypatch.setattr(senders, "find", lambda *args: next(replies)(*args))
    assert world.remember(world.mail(), HILLTOP["id"]) == noted()


@pytest.mark.parametrize("instead_of", ["", RIVERSIDE["id"], "Projects/unknown", "../x"])
def test_nothing_is_taken_out(world, instead_of):
    world.assign("3715")
    result = world.remember(world.mail(), RIVERSIDE["id"], instead_of)
    assert result == noted(new=False)
    assert world.assigned() == {"3715"}


@pytest.mark.parametrize("reachable", [True, False])
def test_number_of_two_cases_is_not_remembered(world, reachable):
    world.assign("3719", "Hilltop")
    annex = world.case("3719_Hilltop_Annex", "3719", "Hilltop Annex")
    assert world.remember(world.mail(), f"Projects/{annex.name}", HILLTOP["id"]) == not_noted(
        "shared_number"
    )
    if not reachable:
        move_away(annex)
    assert world.remember(world.mail(), HILLTOP["id"]) == not_noted("shared_number")
    entries = senders.find(world.home, "anna@example.com")
    assert [(entry["case"], entry["name"]) for entry in entries] == [("3719", "Hilltop")]


def test_wrong_case_is_taken_out_even_if_the_right_one_is_not_remembered(world):
    world.case("3719_Hilltop_Annex", "3719", "Hilltop Annex")
    world.remember(world.mail(), RIVERSIDE["id"])
    assert world.remember(world.mail(), HILLTOP["id"], RIVERSIDE["id"]) == not_noted(
        "shared_number"
    )
    assert world.assigned() == set()


def test_confirmed_case_is_not_taken_out_with_a_wrong_one_of_the_same_number(world):
    # The number is in neither folder name, so nothing shows that they share it.
    world.case("Lakeside", "3800", "Lakeside")
    world.case("Seaside", "3800", "Seaside")
    world.remember(world.mail(), "Projects/Seaside")
    assert world.remember(world.mail(), "Projects/Lakeside", "Projects/Seaside")["remembered"]
    assert world.assigned() == {"3800"}


def test_failure_while_taking_out_loses_nothing(world, monkeypatch):
    def fail(*_):
        raise OSError

    world.assign("3715")
    monkeypatch.setattr(senders, "remove", fail)
    assert world.remember(world.mail(), HILLTOP["id"], RIVERSIDE["id"])["remembered"]
    assert world.assigned() == {"3715", "3719"}


def test_mail_memory_that_cannot_be_written(world, monkeypatch):
    def fail(*_):
        raise PermissionError

    monkeypatch.setattr(senders, "assign", fail)
    assert world.remember(world.mail(), RIVERSIDE["id"]) == not_noted("unreadable")


def test_unknown_case_is_not_remembered(world):
    fails("case_unknown", world.remember, world.mail(), "Projects/unknown")


# choose_folders


def test_ai_chooses_the_folders(world):
    (world.store / "3715_Riverside" / "plans" / "old.pdf").touch()
    folder = world.mail(attachments=["Plan.pdf", "Bill.pdf"])
    world.answers(
        wrong_case=False,
        files=[
            {"file": 1, "folder": 99},
            {"file": 1, "folder": 3},
            {"file": 1, "folder": 1},
            {"file": 0, "folder": 2},
            {"file": 2, "folder": -1},
            {"file": 2, "folder": 0},
            {"file": 7, "folder": 1},
        ],
    )
    assert world.choose(folder, hint="plans to the plans") == {
        "state": "done",
        "case": RIVERSIDE,
        "folders": [".", "mails", "plans"],
        "files": [
            {"file": 0, "name": MAIL_NAME, "state": "place", "to": "mails"},
            {"file": 1, "name": "Plan.pdf", "state": "place", "to": "plans"},
            {"file": 2, "name": "Bill.pdf", "state": "no_place"},
        ],
        "ai_error": None,
    }
    asked = world.asked
    data = asked["data"]
    assert data["folders"][2] == {"number": 3, "folder": "plans", "contains": ["old.pdf"]}
    assert data["files"][1] == {"file": 1, "name": "attachments/1_Plan.pdf"}
    assert "Page of Riverside" in data["case_page"]
    assert data["hint"] == "plans to the plans"
    assert "attachments/1_Plan.pdf" in asked["files"]
    readable = asked["args"][asked["args"].index("--add-dir") + 1 :]
    assert readable == [str(world.store / "3715_Riverside")]
    assert not list((world.store / "3715_Riverside" / "mails").iterdir())


@pytest.mark.parametrize("what, numbers", [("mail", [0]), ("attachments", [1]), ("both", [0, 1])])
def test_only_what_was_asked_for(world, what, numbers):
    world.answers(wrong_case=False, files=[{"file": n, "folder": 1} for n in (0, 1)])
    chosen = world.choose(world.mail(attachments=["Plan.pdf"]), what)
    assert [(entry["file"], entry["state"]) for entry in chosen["files"]] == [
        (number, "place") for number in numbers
    ]


def test_unknown_what(world):
    assert fails("bad_value", world.choose, world.mail(), "all") == {"field": "what"}


def test_doubt_only_before_the_user_confirmed(world):
    world.answers(wrong_case=True, files=[{"file": 0, "folder": 1}])
    folder = world.mail()
    assert world.choose(folder) == {"state": "doubt", "case": RIVERSIDE}
    assert world.choose(folder, confirmed=True)["files"][0]["to"] == "."


def test_case_with_one_folder_needs_no_ai(world):
    chosen = world.choose(world.mail(attachments=["Plan.pdf"]), case=HILLTOP)
    assert [entry["to"] for entry in chosen["files"]] == [".", "."]
    assert world.asked is None


def test_mail_goes_where_the_mails_are(world):
    (world.store / "3715_Riverside" / "mails" / "old.MSG").touch()
    assert world.choose(world.mail(), "mail")["files"][0]["to"] == "mails"
    assert world.asked is None
    world.answers(wrong_case=False, files=[{"file": 0, "folder": 3}])
    assert world.choose(world.mail(), "mail", hint="to the plans")["files"][0]["to"] == "plans"


def test_failed_ai_leaves_the_choice_to_the_user(world):
    (world.ai / "answer.json").write_text("no idea", "utf-8")
    chosen = world.choose(world.mail(attachments=["Plan.pdf"]))
    assert chosen["state"] == "done"
    assert [entry["state"] for entry in chosen["files"]] == ["no_place", "no_place"]
    assert chosen["folders"] == [".", "mails", "plans"]
    assert chosen["ai_error"] == {"code": "ai_failed", "values": {"reason": "no idea"}}


def test_cancelled_ai_is_an_error(world, monkeypatch):
    def cancelled(*_):
        raise MailError("ai_cancelled")

    monkeypatch.setattr(ai_run, "ask", cancelled)
    fails("ai_cancelled", world.choose, world.mail())


def test_attachments_that_are_not_filed(world):
    pictures = [
        (b"logo.png", b"logo@1"),
        (b"photo.png", b"logo"),
        (b"twin.png", b"twin"),
        (b"twin.png", b"other"),
    ]
    eml = (
        b"From: a@example.com\r\nMIME-Version: 1.0\r\n"
        b"Content-Type: multipart/mixed; boundary=x\r\n\r\n"
        b'--x\r\nContent-Type: text/html\r\n\r\n<img src="cid:logo%401"><img src=cid:twin>\r\n'
    )
    for name, key in pictures:
        eml += b"--x\r\nContent-Type: image/png; name=" + name
        eml += b"\r\nContent-ID: <" + key + b">\r\n\r\nx\r\n"
    eml += b"--x--\r\n"
    lost = {"name": "lost.pdf", "type": "application/pdf", "error": "deleted"}
    folder = world.mail(
        attachments=["logo.png", "photo.png", "twin.png", lost, "gone.pdf"], eml=eml
    )
    move_away(folder / "attachments" / "gone.pdf")
    chosen = world.choose(folder, "attachments", case=HILLTOP)
    assert [(entry["name"], entry["state"]) for entry in chosen["files"]] == [
        ("logo.png", "picture"),
        ("photo.png", "place"),
        ("twin.png", "place"),
        ("lost.pdf", "not_saved"),
        ("gone.pdf", "not_saved"),
    ]


def test_mail_without_attachments(world):
    chosen = world.choose(world.mail(), "attachments")
    assert chosen["files"] == []
    assert chosen["ai_error"] is None
    assert world.asked is None


@pytest.mark.parametrize("day", ["", "0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59-14:00"])
def test_mail_without_a_usable_date(world, day):
    name = world.choose(world.mail("?!", day=day), "mail", case=HILLTOP)["files"][0]["name"]
    assert name == f"{date.today()}_Mail.eml"


# put_files


def test_files_are_copied(world):
    folder = world.mail(attachments=["Plan.pdf"])
    root = world.store / "3715_Riverside"
    mail, plan = root / "mails" / MAIL_NAME, root / "Plan.pdf"
    assert world.put(folder, (0, "mails"), (1, ".")) == [
        {"file": 0, "name": MAIL_NAME, "to": "mails", "state": "filed", "path": str(mail)},
        {"file": 1, "name": "Plan.pdf", "to": ".", "state": "filed", "path": str(plan)},
    ]
    assert mail.read_bytes() == (folder / "mail.eml").read_bytes()
    assert plan.read_bytes() == b"content"


def test_same_content_is_not_copied_again(world):
    plans = world.store / "3715_Riverside" / "plans"
    # Same size and time, so only the content tells them apart.
    (plans / "Plan.pdf").write_bytes(b"CONTENT")
    folder = world.mail(attachments=["Plan.pdf"])
    saved = (folder / "attachments" / "Plan.pdf").stat()
    os.utime(plans / "Plan.pdf", ns=(saved.st_mtime_ns, saved.st_mtime_ns))
    first, second = world.put(folder, (1, "plans")), world.put(folder, (1, "plans"))
    assert (first[0]["state"], first[0]["name"]) == ("filed", "Plan_2.pdf")
    assert second == [first[0] | {"state": "same"}]
    assert (plans / "Plan.pdf").read_bytes() == b"CONTENT"
    assert len(list(plans.iterdir())) == 2


def test_one_failure_does_not_stop_the_others(world):
    lost = {"name": "lost.pdf", "type": "application/pdf", "error": "deleted"}
    folder = world.mail(attachments=["Plan.pdf", lost])
    (world.store / "3715_Riverside" / "file.txt").touch()
    results = world.put(
        folder,
        (1, "../3719_Hilltop"),
        (1, str(world.store / "3719_Hilltop")),
        (1, "new"),
        (1, ""),
        (1, "file.txt"),
        (2, "plans"),
        (1, "plans"),
    )
    assert [result.get("error", {}).get("code") for result in results] == [
        *["not_in_case"] * 4,
        "target_folder_missing",
        "no_such_attachment",
        None,
    ]
    assert results[0] == {
        "file": 1,
        "name": "Plan.pdf",
        "to": "../3719_Hilltop",
        "state": "failed",
        "error": {"code": "not_in_case", "values": {"path": "../3719_Hilltop"}},
    }
    assert results[6]["state"] == "filed"
    assert not list((world.store / "3719_Hilltop").iterdir())


def test_full_disk_is_reported(world, monkeypatch):
    def full(*_):
        raise OSError(28, "No space left")

    monkeypatch.setattr(filing.shutil, "copyfileobj", full)
    result = world.put(world.mail(), (0, "mails"))[0]
    assert (result["state"], result["error"]["code"]) == ("failed", "copy_incomplete")
    assert not list((world.store / "3715_Riverside" / "mails").iterdir())


@pytest.mark.parametrize(
    "files, field",
    [
        ("x", "files"),
        ([1], "files"),
        ([{"to": "."}], "file"),
        ([{"file": True, "to": "."}], "file"),
        ([{"file": -1, "to": "."}], "file"),
        ([{"file": 2, "to": "."}], "file"),
        ([{"file": 0, "to": "."}, {"file": 1}], "to"),
        ([{"file": 0, "to": None}], "to"),
    ],
)
def test_bad_request_copies_nothing(world, files, field):
    folder = world.mail(attachments=["Plan.pdf"])
    values = fails("bad_request", sorting.put_files, world.settings, folder, HILLTOP["id"], files)
    assert values == {"field": field}
    assert not list((world.store / "3719_Hilltop").iterdir())


def test_case_folder_that_is_gone(world):
    folder = world.mail()
    move_away(world.store / "3719_Hilltop")
    fails("folder_missing", world.put, folder, (0, "."), case=HILLTOP)
    fails("folder_missing", world.choose, folder, case=HILLTOP)
