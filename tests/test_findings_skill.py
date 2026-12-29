"""The skills for contradictions and notes: what they write is what the scan machine reads.

The blocks for handing in are run as they stand in the skill, only the places in `<>` are filled.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests.test_findings_intake import FILTER, World, _id, _listed, world  # noqa: F401 - fixture
from vbkb.config import locations
from vbkb.rules import findings
from vbkb.storage import human_task
from vbkb.tasks import dossier_publish, web_output

SKILLS = Path(__file__).resolve().parents[1] / "skills"
WINDOWS = sys.platform == "win32"


def _text(skill: str) -> str:
    data = (SKILLS / skill / "SKILL.md").read_bytes()
    assert b"\r" not in data
    return data.decode("utf-8")


def _fenced(skill: str, language: str) -> str:
    (block,) = re.findall(
        rf"^ *```{language}\n(.*?)^ *```$", _text(skill), re.DOTALL | re.MULTILINE
    )
    return block


def _example() -> str:
    return _fenced("vbkb-findings", "json")


def _hand_in(world: World, folder: Path, dossier_id: str, text: str, *, inbox: Path | None = None):  # noqa: F811
    """Runs the block of this system."""
    folder.mkdir(exist_ok=True)
    entries = folder / "findings ü.json"
    entries.write_bytes(text.encode("utf-8"))
    script = _fenced("vbkb-findings", "powershell" if WINDOWS else "sh")
    for name, value in {
        "<inbox>": inbox or locations.compose(world.round).inbox,
        "<dossier_id>": dossier_id,
        "<list>": entries,
    }.items():
        assert name in script
        script = script.replace(name, str(value))
    if WINDOWS:
        file = folder / "hand_in.ps1"
        file.write_text(script, encoding="utf-8-sig")
        command = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(file)]
    else:
        command = ["sh", "-c", script]
    return subprocess.run(command, capture_output=True, timeout=60, check=False)


def _hand_in_python(folder: Path, inbox: Path, dossier_id: str, text: str):
    """The program inside the block for Linux, on any system."""
    folder.mkdir(exist_ok=True)
    entries = folder / "findings.json"
    entries.write_bytes(text.encode("utf-8"))
    script = _fenced("vbkb-findings", "sh")
    program = re.fullmatch(r"python3 - <<'EOF'\n(.*)EOF\n", script, re.DOTALL)[1]
    for name, value in {"<inbox>": inbox, "<dossier_id>": dossier_id, "<list>": entries}.items():
        program = program.replace(name, Path(value).as_posix() if name != "<dossier_id>" else value)
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-c", program], capture_output=True, timeout=60, check=False
    )


# --- Hand in --------------------------------------------------------------------------------------


@pytest.mark.parametrize("linux_block", [False, True])
def test_what_the_skill_hands_in_is_entered(world, tmp_path, linux_block):  # noqa: F811
    dossier = world.dossier()
    inbox = locations.compose(world.round).inbox
    inbox.mkdir(parents=True, exist_ok=True)
    checksum = web_output.dossier_structure(world.round)["findings"]["filter_checksum"]
    text = _example().replace("<filter_checksum>", checksum)
    folder = tmp_path / "temp"
    if linux_block:
        result = _hand_in_python(folder, inbox, _id(dossier), text)
    else:
        result = _hand_in(world, folder, _id(dossier), text)
    assert result.returncode == 0, result.stderr

    (name,) = world.waiting()
    assert re.fullmatch(rf"{_id(dossier)}_[0-9a-f]{{6}}\.json", name)
    assert [entry.name for entry in world.folder.iterdir()] == [name]  # nothing provisional
    assert world.run() == 1

    sent, listed = json.loads(text), _listed(dossier)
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


@pytest.mark.parametrize("linux_block", [False, True])
@pytest.mark.parametrize(
    "wrong",
    [
        lambda items: items[0],  # no list
        lambda items: [{**items[0], "id": "1"}],
        lambda items: [{**items[0], "id": "240815"}],  # could be a case number
        lambda items: [{**items[0], "id": "A3F9C1"}],
        lambda items: [{**items[0], "kind": "conflict"}],
        lambda items: [{**items[0], "places": items[0]["places"][:1]}],
        lambda items: [{**items[0], "places": [{"rel_path": "a", "value": 5}] * 2}],
        lambda items: [{**items[0], "places": [{"value": "5"}] * 2}],
        lambda items: None,
    ],
)
def test_what_the_scan_machine_would_drop_is_refused(world, tmp_path, wrong, linux_block):  # noqa: F811
    inbox = locations.compose(world.round).inbox
    inbox.mkdir(parents=True, exist_ok=True)
    content = wrong(json.loads(_example()))
    text = json.dumps(content) if content is not None else _example()[:-5]
    if linux_block:
        result = _hand_in_python(tmp_path / "temp", inbox, "0123456789ab", text)
    else:
        result = _hand_in(world, tmp_path / "temp", "0123456789ab", text)
    assert result.returncode != 0
    assert not world.folder.exists() or not list(world.folder.iterdir())


@pytest.mark.parametrize("linux_block", [False, True])
def test_every_id_rolled_has_a_letter(world, tmp_path, linux_block):  # noqa: F811
    """Of 200 ids rolled only once about twelve would have none."""
    inbox = locations.compose(world.round).inbox
    inbox.mkdir(parents=True, exist_ok=True)
    text = json.dumps(json.loads(_example())[:1] * 200)
    if linux_block:
        result = _hand_in_python(tmp_path / "temp", inbox, "0123456789ab", text)
    else:
        result = _hand_in(world, tmp_path / "temp", "0123456789ab", text)
    assert result.returncode == 0, result.stderr
    (name,) = world.waiting()
    entries = json.loads((world.folder / name).read_text(encoding="utf-8"))["findings"]
    assert len(entries) == 200
    assert all(re.fullmatch(r"(?=.*[a-f])[0-9a-f]{6}", entry["id"]) for entry in entries)


@pytest.mark.parametrize("linux_block", [False, True])
def test_without_inbox_nothing_is_created(world, tmp_path, linux_block):  # noqa: F811
    gone = tmp_path / "gone"
    if linux_block:
        result = _hand_in_python(tmp_path / "temp", gone, "0123456789ab", _example())
    else:
        result = _hand_in(world, tmp_path / "temp", "0123456789ab", _example(), inbox=gone)
    assert result.returncode != 0
    assert not gone.exists()


def test_a_judgement_handed_in_later_reaches_the_finding(world, tmp_path):  # noqa: F811
    dossier = world.dossier()
    locations.compose(world.round).inbox.mkdir(parents=True, exist_ok=True)
    judged = json.loads(_example().replace("<filter_checksum>", findings.filter_checksum(FILTER)))
    first = [{key: value for key, value in item.items() if key != "filter"} for item in judged]
    assert _hand_in(world, tmp_path / "1", _id(dossier), json.dumps(first)).returncode == 0
    world.run()
    before = _listed(dossier)
    assert all(item.filter is None for item in before)

    second = [{**entry, "id": item.id} for entry, item in zip(judged, before, strict=True)]
    assert _hand_in(world, tmp_path / "2", _id(dossier), json.dumps(second)).returncode == 0
    world.run()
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
