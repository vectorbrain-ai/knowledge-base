"""The skills for contradictions and notes: what they write is what the scan machine reads.

The scripts for handing in are run as they are shipped, the list is the example of the skill.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests.test_findings_intake import FILTER, _id, _listed, world  # noqa: F401 - fixture
from vbkb.config import locations
from vbkb.rules import findings
from vbkb.storage import human_task
from vbkb.tasks import dossier_publish, web_output

SKILLS = Path(__file__).resolve().parents[1] / "skills"
# The one for Linux runs on any system.
SCRIPTS = ["hand_in.ps1", "hand_in.py"] if sys.platform == "win32" else ["hand_in.py"]


def _text(skill: str) -> str:
    data = (SKILLS / skill / "SKILL.md").read_bytes()
    assert b"\r" not in data
    return data.decode("utf-8")


def _fenced(skill: str, language: str) -> str:
    (block,) = re.findall(
        rf"^ *```{language}\n(.*?)^ *```$", _text(skill), re.DOTALL | re.MULTILINE
    )
    return block


def _example(dossier_id: str = "0123456789ab") -> str:
    return _fenced("vbkb-findings", "json").replace("<dossier_id>", dossier_id)


def _hand_in(folder: Path, inbox: Path, text: str, script: str = SCRIPTS[0], *, memory: str = ""):
    """Runs a script of the skill with the list in its fixed place; `memory` instead of `inbox`."""
    folder.mkdir(exist_ok=True)
    temp = folder / "temp ü"
    temp.mkdir()
    (temp / "vbkb_findings.json").write_bytes(text.encode("utf-8"))
    setup = folder / "setup.json"
    places = {"memory": memory, "inbox": "" if memory else str(inbox), "temp": str(temp)}
    setup.write_text(json.dumps(places, ensure_ascii=False), encoding="utf-8")
    file = SKILLS / "vbkb-findings" / "assets" / script
    if script.endswith(".ps1"):
        command = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
    else:
        command = [sys.executable, "-X", "utf8"]
    return subprocess.run(
        [*command, str(file), str(setup)], capture_output=True, timeout=60, check=False
    )


def _left(folder: Path) -> list[str]:
    return [entry.name for entry in (folder / "temp ü").iterdir()]


def _first(data: dict, **changed) -> dict:
    """With only the first entry, changed."""
    return {**data, "findings": [{**data["findings"][0], **changed}]}


# --- Hand in --------------------------------------------------------------------------------------


@pytest.mark.parametrize("script", SCRIPTS)
def test_what_the_skill_hands_in_is_entered(world, tmp_path, script):  # noqa: F811
    dossier = world.dossier()
    inbox = locations.compose(world.round).inbox
    inbox.mkdir(parents=True, exist_ok=True)
    checksum = web_output.dossier_structure(world.round)["findings"]["filter_checksum"]
    text = _example(_id(dossier)).replace("<filter_checksum>", checksum)
    result = _hand_in(tmp_path / "a", inbox, text, script)
    assert result.returncode == 0, result.stderr

    (name,) = world.waiting()
    assert re.fullmatch(rf"{_id(dossier)}_[0-9a-f]{{6}}\.json", name)
    assert [entry.name for entry in world.folder.iterdir()] == [name]  # nothing provisional
    assert _left(tmp_path / "a") == []  # the place is free for the next one
    assert world.run() == 1

    sent, listed = json.loads(text)["findings"], _listed(dossier)
    assert [item.kind for item in listed] == [findings.CONTRADICTION, findings.UNCLEAR]
    assert len({item.id for item in listed}) == len(sent)
    for entry, item in zip(sent, listed, strict=True):
        assert item.subject == entry["subject"] and item.what == entry["what"]
        assert [(p.rel_path, p.value) for p in item.places] == [
            (p["rel_path"], p["value"]) for p in entry["places"]
        ]
        assert item.found_by
        assert item.filter == findings.Judgement(**entry["filter"])
        assert item.id.encode() in result.stdout
    assert listed[0].filter.checksum == findings.filter_checksum(FILTER)


@pytest.mark.parametrize("script", SCRIPTS)
@pytest.mark.parametrize(
    "wrong",
    [
        lambda data: data["findings"],  # no case
        lambda data: {**data, "dossier_id": ""},
        lambda data: {**data, "dossier_id": "../0123456789ab"},
        lambda data: {**data, "findings": data["findings"][0]},  # no list
        lambda data: _first(data, id="1"),
        lambda data: _first(data, id="240815"),  # could be a case number
        lambda data: _first(data, id="A3F9C1"),
        lambda data: _first(data, kind="conflict"),
        lambda data: _first(data, places=data["findings"][0]["places"][:1]),
        lambda data: _first(data, places=[{"rel_path": "a", "value": 5}] * 2),
        lambda data: _first(data, places=[{"value": "5"}] * 2),
        lambda data: _first(data, places=[{"rel_path": "a", "value": " "}] * 2),
        lambda data: _first(data, kind="unclear", places=data["findings"][0]["places"][0]),
        lambda data: _first(data, kind="Contradiction"),
        lambda data: _first(data, subject=""),
        lambda data: {**data, "findings": [{"id": "NEW"}]},
        lambda data: None,
    ],
)
def test_what_the_scan_machine_would_drop_is_refused(world, tmp_path, wrong, script):  # noqa: F811
    inbox = locations.compose(world.round).inbox
    inbox.mkdir(parents=True, exist_ok=True)
    content = wrong(json.loads(_example()))
    text = json.dumps(content) if content is not None else _example()[:-5]
    result = _hand_in(tmp_path / "a", inbox, text, script)
    assert result.returncode != 0
    assert _left(tmp_path / "a") == ["vbkb_findings.json"]  # to be corrected
    assert not world.folder.exists() or not list(world.folder.iterdir())


@pytest.mark.parametrize("script", SCRIPTS)
def test_a_value_over_two_lines_stays_readable(world, tmp_path, script):  # noqa: F811
    """The AI copies a value from a table as it stands, with a real line break and tab."""
    dossier = world.dossier()
    inbox = locations.compose(world.round).inbox
    inbox.mkdir(parents=True, exist_ok=True)
    text = _example(_id(dossier)).replace("2026-03-14", "14.\tMärz\n„2026“ – 5 €")
    result = _hand_in(tmp_path / "a", inbox, text, script)
    assert result.returncode == 0, result.stderr
    world.run()
    assert _listed(dossier)[0].places[0].value == "14.\tMärz\n„2026“ – 5 €"


@pytest.mark.parametrize("script", SCRIPTS)
def test_every_id_rolled_has_a_letter(world, tmp_path, script):  # noqa: F811
    """Of 200 ids rolled only once about twelve would have none."""
    inbox = locations.compose(world.round).inbox
    inbox.mkdir(parents=True, exist_ok=True)
    data = json.loads(_example())
    text = json.dumps({**data, "findings": data["findings"][:1] * 200})
    result = _hand_in(tmp_path / "a", inbox, text, script)
    assert result.returncode == 0, result.stderr
    (name,) = world.waiting()
    entries = json.loads((world.folder / name).read_text(encoding="utf-8"))["findings"]
    assert len(entries) == 200
    assert all(re.fullmatch(r"(?=.*[a-f])[0-9a-f]{6}", entry["id"]) for entry in entries)


@pytest.mark.parametrize("script", SCRIPTS)
def test_without_inbox_nothing_is_created(world, tmp_path, script):  # noqa: F811
    gone = tmp_path / "gone"
    result = _hand_in(tmp_path / "a", gone, _example(), script)
    assert result.returncode != 0
    assert not gone.exists()
    assert _left(tmp_path / "a") == ["vbkb_findings.json"]


@pytest.mark.parametrize("script", SCRIPTS)
def test_without_its_own_place_the_inbox_lies_in_the_memory(tmp_path, script):
    inbox = tmp_path / "memory" / "_Requests"
    inbox.mkdir(parents=True)
    result = _hand_in(tmp_path / "a", inbox, _example(), script, memory=str(inbox.parent))
    assert result.returncode == 0, result.stderr
    assert len(list((inbox / "findings").iterdir())) == 1


def test_the_command_in_the_skill_is_the_same_every_time():
    """Claude Code keeps a yes only for exactly this command."""
    commands = re.findall(r"^ *(.*assets/hand_in\.\w+.*)$", _text("vbkb-findings"), re.MULTILINE)
    assert len(commands) == 2
    for command in commands:
        assert set(re.findall(r"<[^>]+>", command)) == {"<skill>", "<config folder>"}


def test_a_judgement_handed_in_later_reaches_the_finding(world, tmp_path):  # noqa: F811
    dossier = world.dossier()
    inbox = locations.compose(world.round).inbox
    inbox.mkdir(parents=True, exist_ok=True)
    text = _example(_id(dossier)).replace("<filter_checksum>", findings.filter_checksum(FILTER))
    judged = json.loads(text)["findings"]

    def hand_in(folder: str, items: list[dict]) -> None:
        data = {"dossier_id": _id(dossier), "findings": items}
        assert _hand_in(tmp_path / folder, inbox, json.dumps(data)).returncode == 0
        world.run()

    hand_in(
        "1", [{key: value for key, value in item.items() if key != "filter"} for item in judged]
    )
    before = _listed(dossier)
    assert all(item.filter is None for item in before)

    hand_in("2", [{**entry, "id": item.id} for entry, item in zip(judged, before, strict=True)])
    after = _listed(dossier)
    assert [(item.id, item.also) for item in after] == [(item.id, ()) for item in before]
    assert all(item.filter is not None for item in after)


# --- Text -----------------------------------------------------------------------------------------


def test_head_of_the_skill():
    text = _text("vbkb-findings")
    assert text.startswith("---\nname: vbkb-findings\n")
    description = re.search(r"^description: '(.*)'$", text, re.MULTILINE)[1]
    # YAML: a single quote inside is doubled. Agents cut off after 1024 characters.
    assert "'" not in description.replace("''", "")
    assert len(description) <= 1024


def test_the_skill_names_the_states_in_the_order_of_the_rule():
    table = _text("vbkb-findings").split("\n## The list and where each finding stands\n")[1]
    table = table.split("\n## ")[0]
    states = re.findall(r"^\d\. \*\*(\w+)", table, re.MULTILINE)
    assert states == ["Settled", "Resolved", "Filtered", "Open"]


def test_the_definition_stands_only_in_the_memory():
    assert "`definition`" in _text("vbkb-findings")
    assert "supplement" not in _text("vbkb-findings")


def test_each_way_to_settle_has_an_example_the_scan_machine_understands(tmp_path):
    lines = re.findall(r"^ *(- \d{4}-.*\[[0-9a-f]{6}.*)$", _text("vbkb-case-notes"), re.MULTILINE)
    blocks = dossier_publish.notes_blocks()
    (tmp_path / human_task.NOTES).write_text(
        "\n".join(["# Notes", "", f"## {blocks.open}", *lines, blocks.end, ""]), encoding="utf-8"
    )
    notes = human_task.note_read(tmp_path, blocks)
    marks = [findings.mark(note.text) for note in notes]
    assert all(note.time for note in notes)
    assert {kind for _, kind in marks} == set(findings.Kind)
    assert len(notes) == len(findings.Kind)
    assert all(findings.without_mark(note.text) for note in notes)
