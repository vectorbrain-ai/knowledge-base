"""Tests of `settings_change`, `refill_order` and `refill_text`: a change to the structure of the
dossier enters the refill orders it needs, equally from the admin interface and from `vbkb set`,
and says what it means for the finished dossiers."""

import copy
import json
from datetime import datetime, timedelta

import pytest

from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import cli
from vbkb.base import catalog, clock
from vbkb.cli import settings_change
from vbkb.cli.admin import logic
from vbkb.config import registry, write
from vbkb.render import refill_text, wording
from vbkb.rules import refill_order
from vbkb.rules.shape_change import Reason

NOW = datetime(2026, 10, 5, 10, 5, 0)
MARK = "2026-10-05T10:05:00"
PAGE, HEADER, LISTS = "dossier.page", "dossier.header_fields", "dossier.value_lists"
REFILL = "dossier.refill"
TERMS = [{"name": "size", "values": ["small", "large"]}]


def _f(name, kind="text", **further):
    return {"name": name, "type": kind, **further}


def _s(part, *fields, **further):
    return {"part": part, "instruction": "Write it down.", "fields": list(fields), **further}


def _a(title, *snippet, source="ai", **further):
    return {"title": title, "source": source, "snippet": list(snippet), **further}


def _page():
    return [
        _a("Short", _s("short", _f("text"), _f("size", "value", value_list="size")), links=True),
        _a("People", _s("people", _f("lead"))),
        _a("Numbers", _s("numbers", _f("sum")), source="facts"),
        _a("Dates", _s("dates", _f("start", "date")), source="facts"),
    ]


def _with(change):
    page = _page()
    change(page)
    return page


def _new_field(page, section=0, field="extra"):
    page[section]["snippet"][0]["fields"].append(_f(field))


def _new_instruction(page, section=0):
    page[section]["snippet"][0]["instruction"] = "Write less."


class World:
    def __init__(self, root):
        places = test_locations.fresh_locations(
            root, config={"ai": {"connector": ""}}, example=False
        )
        self.config = places.config
        self.read = places.config_read
        self.start({PAGE: _page(), HEADER: [_f("client")], LISTS: TERMS})

    def start(self, values):
        write.set_values(self.config, values, "Start")

    def admin(self, changes, remove=()):
        admin = logic.Admin(self.config)
        answer = admin.save(admin.stamp(), changes, remove, "Test")
        json.dumps(answer)
        return answer

    def set(self, key, value, *further):
        further = further or ("--reason", "Test")
        text = json.dumps(value)
        return cli.main(["set", key, text, *further, "--config", str(self.config)])

    def refill(self):
        return self.read()["dossier"].get("refill", [])

    def files(self):
        return {f.name: f.read_bytes() for f in self.config.parent.iterdir() if f.is_file()}


@pytest.fixture
def clock_(monkeypatch):
    fake = FakeClock(NOW)
    fake.insert(monkeypatch, clock)
    return fake


@pytest.fixture
def world(tmp_path, clock_):
    before = catalog.language()
    yield World(tmp_path / "one")
    catalog.use(before)


def _parts(orders):
    return [order["part"] for order in orders]


def _change(world, changes):
    return settings_change.set_values(world.config, changes, "Test", test=True)


def _reasons(change):
    return {entry.part: entry.reasons for entry in change.consequences.entries}


def _groups(change):
    return {group.kind: group.lines for group in refill_text.groups(change.consequences)}


# --- Same in both ways -----------------------------------------------------------------------

CHANGES = [
    (PAGE, _with(_new_field), ["short"]),
    (PAGE, _with(lambda p: _new_field(p, 2)), ["numbers"]),
    (PAGE, _with(_new_instruction), []),
    (PAGE, _with(lambda p: p.pop(1)), []),
    (PAGE, _with(lambda p: p.append(_a("New", _s("new", _f("x"))))), []),
    (HEADER, [_f("client"), _f("place")], ["header"]),
    (HEADER, [], []),
    (LISTS, [{"name": "size", "values": ["small"]}], []),
]


@pytest.mark.parametrize(("key", "value", "parts"), CHANGES)
def test_admin_and_set_enter_the_same_orders(world, tmp_path, key, value, parts):
    other = World(tmp_path / "two")
    assert world.admin({key: value})["ok"]
    assert other.set(key, value) in (0, 1)
    expected = [{"part": part, "mark": MARK} for part in parts]
    assert world.refill() == other.refill() == expected


def test_orders_are_written_in_the_same_write(world):
    answer = world.admin({PAGE: _with(_new_field)})
    assert answer["changed"] == [PAGE, REFILL]
    backup = json.loads(world.config.with_name("config.json.bak").read_text(encoding="utf-8"))
    assert REFILL.split(".")[1] not in backup["dossier"]
    assert backup["dossier"]["page"] == _page()
    keys = [change.key for change in write.changes(world.config, 2)]
    assert sorted(keys) == [PAGE, REFILL]


def test_refused_change_enters_nothing(world):
    before = world.files()
    broken = _with(_new_field)
    broken[0]["title"] = ""
    assert not world.admin({PAGE: broken})["ok"]
    assert world.set(PAGE, [{"title": 5}]) == 2
    assert world.set(PAGE, _with(_new_field), "--reason", " ") == 2
    assert world.files() == before


def test_other_setting_has_no_consequences(world, capsys):
    assert "dossiers" not in world.admin({"times.active_days": 5})
    assert _change(world, {"times.active_days": 6}).consequences is None
    capsys.readouterr()
    world.set("times.active_days", 7)
    assert "fertige" not in capsys.readouterr().out
    assert world.refill() == []


def test_reset_enters_orders_too(world):
    """Without an own entry the default applies; the header then loses its field."""
    answer = world.admin({}, remove=[HEADER])
    assert answer["ok"] and answer["dossiers"]["orders"] == []
    assert answer["dossiers"]["parts"][0]["reasons"] == ["field_removed"]


def test_reset_of_the_orders_keeps_the_needed_one(world):
    world.start({REFILL: [{"part": "people", "mark": "old"}]})
    assert world.admin({PAGE: _with(_new_field)}, remove=[REFILL])["ok"]
    assert world.refill() == [{"part": "short", "mark": MARK}]


# --- Earlier orders --------------------------------------------------------------------------


def test_new_order_takes_the_place_of_the_earlier_one(world):
    """Whatever its case; the others stay as written, also done ones and with their comments."""
    other = {"_why": "by hand", "part": "people", "mark": "old"}
    world.start({REFILL: [{"part": "SHORT", "mark": "a"}, other, {"part": "short", "mark": "b"}]})
    world.set(PAGE, _with(_new_field))
    assert world.refill() == [{"part": "short", "mark": MARK}, other]


def test_order_of_the_person_stays_as_it_is(world):
    """Ordered in the same change: no second order, and nothing says that the part stays."""
    order = {"part": "short", "mark": "mine"}

    def both(page):
        _new_field(page)
        _new_instruction(page, 1)

    answer = world.admin({PAGE: _with(both), REFILL: [order, {"part": "people", "mark": "mine"}]})
    assert world.refill() == [order, {"part": "people", "mark": "mine"}]
    assert answer["dossiers"]["orders"] == [] and answer["dossiers"]["staying"] == []
    reasons = {part["part"]: part["reasons"] for part in answer["dossiers"]["parts"]}
    assert reasons["people"] == ["ordered", "instruction"]


def test_order_alone_says_what_is_written(world):
    change = _change(world, {REFILL: [{"part": "numbers", "mark": "x"}]})
    assert _reasons(change) == {"numbers": (Reason.ORDERED,)}
    assert change.new == {REFILL: [{"part": "numbers", "mark": "x"}]}
    unknown = _change(world, {REFILL: [{"part": "gone", "mark": "x"}]})
    assert unknown.consequences.entries == ()


def _earlier(change):
    return [n for n in refill_text.notes(change.consequences) if "schon ein Auftrag" in n]


def test_change_taken_back_names_the_earlier_order(world, capsys):
    """The order may still be waiting: "without AI" alone would be wrong. Both ways say it."""
    catalog.use("de")
    world.set(PAGE, _with(_new_field))
    (note,) = _earlier(_change(world, {PAGE: _page()}))
    assert "„Short“ (short)" in note
    planned = logic.Admin(world.config).plan({PAGE: _page()})
    assert note in planned["dossiers"]["notes"]
    capsys.readouterr()
    world.set(PAGE, _page())
    assert note in capsys.readouterr().out.splitlines()
    assert world.refill() == [{"part": "short", "mark": MARK}]


def test_earlier_order_is_named_only_where_it_matters(world):
    catalog.use("de")
    orders = [{"part": part, "mark": "old"} for part in ("short", "PEOPLE", "numbers", "header")]
    world.start({REFILL: [*orders, {"part": "", "mark": "old"}]})
    # Replaced by a new one, ordered again, not affected.
    assert not _earlier(_change(world, {PAGE: _with(_new_field)}))
    again = [{"part": "short", "mark": "new"}]
    assert not _earlier(_change(world, {PAGE: _with(_new_instruction), REFILL: again}))
    assert not _earlier(_change(world, {LISTS: [*TERMS, {"name": "color", "values": ["red"]}]}))
    # Never carried out: written in another case, for a removed part, for the page itself, for a
    # header without fields.
    assert not _earlier(_change(world, {PAGE: _with(lambda p: _new_instruction(p, 1))}))
    assert not _earlier(_change(world, {PAGE: _with(lambda p: p.pop(2))}))
    assert not _earlier(_change(world, {PAGE: _with(lambda p: p.reverse())}))
    assert not _earlier(_change(world, {HEADER: []}))
    # Taken out in the same change.
    assert not _earlier(_change(world, {PAGE: _with(_new_instruction), REFILL: []}))
    header = [_f("client", caption="Customer")]
    (note,) = _earlier(_change(world, {PAGE: _with(_new_instruction), HEADER: header}))
    assert "„Short“ (short), Kopf der Akte" in note


# --- Orders of removed parts -----------------------------------------------------------------

# Done, waiting, with a comment, and one entered wrongly by hand, which `vbkb check` goes on naming.
ORDERS = [
    {"part": "short", "mark": "a"},
    {"part": "people", "mark": "b", "_why": "by hand"},
    {"part": "header", "mark": "c"},
    {"part": "nowhere", "mark": "d"},
]


def _kept(*gone):
    return [order for order in ORDERS if order["part"] not in gone]


def _renamed(part):
    return _with(lambda p: p[1]["snippet"][0].update(part=part))


def _to_fixed(page):
    page[1].update(source="fixed", text="Hello")


REMOVALS = [
    ({PAGE: _with(lambda p: p.pop(1))}, _kept("people")),
    ({PAGE: _with(_to_fixed)}, _kept("people")),
    ({PAGE: _renamed("persons")}, _kept("people")),
    ({PAGE: _renamed("People")}, ORDERS),
    ({PAGE: _with(lambda p: p.pop(2))}, ORDERS),
    ({PAGE: _with(_new_instruction)}, ORDERS),
    ({HEADER: []}, _kept("header")),
    # Invalid: another title is missing, or the header has a field twice.
    ({PAGE: _with(lambda p: (p.pop(1), p[0].update(title="")))}, ORDERS),
]


@pytest.mark.parametrize(("changes", "expected"), REMOVALS)
def test_order_goes_with_its_part_in_both_ways(world, tmp_path, capsys, changes, expected):
    other = World(tmp_path / "two")
    for one in (world, other):
        one.start({REFILL: ORDERS})
    ((key, value),) = changes.items()
    invalid = bool(_change(world, changes).consequences.error)
    before = other.files()
    assert other.set(key, value, "--preview") == 0
    assert other.files() == before
    other.set(key, value)
    assert other.refill() == expected
    # The admin interface refuses an invalid shape.
    assert world.admin(changes)["ok"] is not invalid
    assert world.refill() == expected


def test_order_goes_in_the_same_write_and_check_is_quiet(world, capsys):
    world.set(PAGE, _with(_new_field))
    assert _parts(world.refill()) == ["short"]
    renamed = _with(lambda p: (_new_field(p), p[0]["snippet"][0].update(part="brief")))
    capsys.readouterr()
    world.set(PAGE, renamed)
    assert "has no part" not in capsys.readouterr().out
    assert world.refill() == []
    backup = json.loads(world.config.with_name("config.json.bak").read_text(encoding="utf-8"))
    assert _parts(backup["dossier"]["refill"]) == ["short"]
    assert not _earlier(_change(world, {PAGE: _page()}))


def test_removed_part_and_new_order_in_one_change(world):
    """Whether the program enters the new order or the person, as the editor sends it: with the
    whole list, in which the order of the removed part still stands."""
    world.start({REFILL: ORDERS})

    def both(page):
        _new_field(page)
        page.pop(1)

    rest = _kept("short", "people")
    change = _change(world, {PAGE: _with(both)})
    assert change.new[REFILL] == change.refill == [{"part": "short", "mark": MARK}, *rest]
    mine = {"part": "numbers", "mark": "mine"}
    answer = world.admin({PAGE: _with(both), REFILL: [*ORDERS, mine]})
    assert answer["changed"] == [PAGE, REFILL]
    assert world.refill() == [{"part": "short", "mark": MARK}, *rest, mine]


def test_value_named_by_set_does_not_bring_the_removed_part_back(world, capsys):
    world.start({REFILL: ORDERS})

    def both(page):
        _new_instruction(page)
        page.pop(1)

    capsys.readouterr()
    world.set(PAGE, _with(both))
    (line,) = [x for x in capsys.readouterr().out.splitlines() if "vbkb set" in x]
    assert _parts(json.loads(line[line.index("[") :])) == ["short", "header", "nowhere"]


def test_order_stays_through_an_invalid_state_in_between(world):
    """The part is missing for one command only; then it is back, and so is its order."""
    world.start({REFILL: ORDERS})
    world.set(PAGE, _with(lambda p: (p.pop(1), p[0].update(title=""))))
    assert world.refill() == ORDERS
    world.set(PAGE, _page())
    assert world.refill() == ORDERS


# --- Two commands ----------------------------------------------------------------------------


@pytest.mark.parametrize("page_first", [True, False])
@pytest.mark.parametrize("in_header", [True, False])
@pytest.mark.parametrize("to_snippet", [True, False])
def test_field_between_header_and_snippet_in_two_commands(
    world, clock_, page_first, in_header, to_snippet
):
    """Both orders of the commands, also through a shape that is invalid in between (the field
    twice in the header), enter exactly what the change needs as a whole."""
    moved = _with(lambda p: p[1]["snippet"][0]["fields"].append(_f("client", header=in_header)))
    snippet, header = {PAGE: moved, HEADER: []}, {PAGE: _page(), HEADER: [_f("client")]}
    start, end = (header, snippet) if to_snippet else (snippet, header)
    world.start(start)
    whole = _change(world, end)
    assert whole.consequences.orders == (("people",) if to_snippet else ("header",))
    for key in (PAGE, HEADER) if page_first else (HEADER, PAGE):
        world.set(key, end[key])
        clock_.before_places(timedelta(minutes=1))
    assert _parts(world.refill()) == list(whole.consequences.orders)


def test_page_before_its_value_list_in_two_commands(world):
    def change(page):
        page[1]["snippet"][0]["fields"].append(_f("color", "value", value_list="color"))

    world.set(PAGE, _with(change))
    world.set(LISTS, [*TERMS, {"name": "color", "values": ["red"]}])
    assert _parts(world.refill()) == ["people"]


@pytest.mark.parametrize("section", [0, 2])
def test_mistyped_source_corrected_in_the_second_command(world, section):
    """The first command already enters the order of the new field, the second no further one."""
    end = _with(lambda p: _new_field(p, section))
    typo = copy.deepcopy(end)
    typo[section]["source"] = "ia"
    (part,) = _change(world, {PAGE: end}).consequences.orders
    world.set(PAGE, typo)
    assert world.refill() == [{"part": part, "mark": MARK}]
    assert Reason.NEW_PART not in _reasons(_change(world, {PAGE: end})).get(part, ())
    world.set(PAGE, end)
    assert world.refill() == [{"part": part, "mark": MARK}]


def test_copied_snippet_renamed_in_the_second_command(world):
    """The copy with one more field still has the name of the original: that one stays as it is."""

    def copied(page):
        page.append(_a("Brief", copy.deepcopy(page[0]["snippet"][0])))
        _new_field(page, -1)

    page = _with(copied)
    world.set(PAGE, page)
    assert world.refill() == []
    page[-1]["snippet"][0]["part"] = "brief"
    change = _change(world, {PAGE: page})
    assert _reasons(change) == {"brief": (Reason.NEW_PART,)}
    world.set(PAGE, page)
    assert world.refill() == []


def test_left_over_snippet_does_not_hide_the_one_of_the_same_name(world):
    """Snippets in a section with a fixed text do not count, also while the shape is invalid."""

    def change(page):
        left = copy.deepcopy(page[0]["snippet"][0])
        page.insert(0, _a("Text", left, source="fixed", text="Hello"))
        _new_field(page, 1)
        page[2]["title"] = ""

    change = _change(world, {PAGE: _with(change)})
    assert change.consequences.error and change.consequences.orders == ("short",)


def test_order_needed_from_an_invalid_shape(world):
    """The second command corrects the shape and brings the new field along."""
    world.start({PAGE: _with(lambda p: p[1].update(title=""))})
    world.set(PAGE, _with(_new_field))
    assert _parts(world.refill()) == ["short"]


def test_snippet_without_a_usable_name_gets_no_order(world):
    broken = _with(lambda p: p[1]["snippet"][0].update(part=""))
    world.start({PAGE: broken})
    _new_field(broken, 1)
    change = _change(world, {PAGE: broken})
    assert change.consequences.orders == () and change.consequences.error


# --- What it says ----------------------------------------------------------------------------


def _wordless(change):
    return {kind: len(lines) for kind, lines in _groups(change).items()}


def test_only_the_decisive_reason_is_explained(world):
    def change(page):
        _new_field(page)
        _new_instruction(page)
        page[0]["title"] = "Brief"

    assert _wordless(_change(world, {PAGE: _with(change)})) == {"quota": 1}


def test_type_that_does_not_fit_only_where_the_field_is_filled(world):
    catalog.use("de")

    def change(page):
        page[1]["snippet"][0]["fields"][0]["type"] = "texts"
        _new_instruction(page, 1)

    groups = _groups(_change(world, {PAGE: _with(change)}))
    assert "in denen das Feld gefüllt ist" in groups["quota"][0]
    assert "Anweisung" in groups["keep"][0]


def test_removed_term_costs_quota_and_the_rest_can_be_ordered(world):
    catalog.use("de")
    change = _change(world, {LISTS: [{"name": "size", "values": ["small"]}]})
    ((kind, (line,)),) = _groups(change).items()
    assert kind == "quota" and "Akten, in denen er steht" in line
    assert refill_text.staying(change.consequences) == ("short",)


@pytest.mark.parametrize("edit", [_new_instruction, lambda p, n: p[n].update(title="Days")])
def test_facts_are_written_along(world, edit):
    """Also a part of which only the display changes: it must not stand under "without AI"."""

    def change(page):
        _new_field(page, 2)
        edit(page, 3)

    change = _change(world, {PAGE: _with(change)})
    assert _reasons(change)["dates"][0] is Reason.WITH_FACTS
    assert _wordless(change) == {"quota": 2}
    assert change.consequences.orders == ("numbers",)
    assert refill_text.staying(change.consequences) == ()


def test_display_of_facts_alone_works_without_ai(world):
    change = _change(world, {PAGE: _with(lambda p: p[3].update(title="Days"))})
    assert _wordless(change) == {"free": 1}


def test_other_display_stays_without_ai_beside_facts(world):
    def change(page):
        _new_field(page, 2)
        page[1]["title"] = "Persons"

    assert _wordless(_change(world, {PAGE: _with(change)})) == {"quota": 1, "free": 1}


@pytest.mark.parametrize("way", ["new", "source"])
def test_first_snippet_from_the_facts_reads_all_documents(world, way):
    catalog.use("de")
    before = _page()[:2]
    world.start({PAGE: before})
    after = copy.deepcopy(before)
    if way == "new":
        after.append(_a("Numbers", _s("numbers", _f("sum")), source="facts"))
    else:
        after[1]["source"] = "facts"
    change = _change(world, {PAGE: after})
    assert change.consequences.reads_documents
    assert "aus allen Dokumenten aller Akten" in refill_text.notes(change.consequences)[0]
    world.start({PAGE: after})
    after = [*after, _a("Dates", _s("dates", _f("start")), source="facts")]
    assert not _change(world, {PAGE: after}).consequences.reads_documents


def test_nothing_for_finished_dossiers(world):
    catalog.use("de")
    change = _change(world, {LISTS: [*TERMS, {"name": "color", "values": ["red"]}]})
    assert refill_text.notes(change.consequences) == ("Für fertige Akten ändert sich nichts.",)


def _note_keys(change):
    """The notes by their keys, so that each sentence is checked, also its absence."""
    keys = ("reads_documents", "facts_together", "emptied", "nothing", "invalid")
    names = {wording.text(f"refill.note.{key}"): key for key in keys}
    return [names[note] for note in refill_text.notes(change.consequences)]


def test_notes_stand_only_where_they_apply(world):
    """`emptied` with an order, `facts_together` if the AI writes one of several snippets from the
    facts, `invalid` while the shape is."""

    def one_from_the_facts(page):
        page.pop(3)
        _new_instruction(page, 2)

    for change, keys in (
        (_new_field, ["emptied"]),
        (_new_instruction, []),
        (lambda p: _new_field(p, 2), ["facts_together", "emptied"]),
        (lambda p: _new_instruction(p, 2), ["facts_together"]),
        (lambda p: p[2].update(title="Sums"), []),
        (one_from_the_facts, []),
        (lambda p: p[1].update(title=""), ["invalid"]),
    ):
        assert _note_keys(_change(world, {PAGE: _with(change)})) == keys


def test_misc_switched_on_in_the_same_change_needs_no_order(world):
    """Every snippet gets that field by itself; it does not count as a new one."""
    world.start({"dossier.misc": ""})
    page = _with(lambda p: p[1].update(title="Persons"))
    change = _change(world, {"dossier.misc": "other_things", PAGE: page})
    assert change.consequences.orders == ()
    assert _reasons(change) == {"people": (Reason.TITLE,)}


@pytest.mark.parametrize("language", catalog.languages())
def test_every_reason_has_its_sentence(language):
    before = catalog.language()
    catalog.use(language)
    try:
        for reason in (*(r.value for r in Reason), "page"):
            assert wording.text(f"refill.reason.{reason}")
    finally:
        catalog.use(before)


# --- Preview ---------------------------------------------------------------------------------


@pytest.mark.parametrize(("key", "value", "parts"), CHANGES)
def test_preview_says_the_same_and_writes_nothing(world, capsys, key, value, parts):
    before = world.files()
    capsys.readouterr()
    assert world.set(key, value, "--preview") == 0
    preview = capsys.readouterr().out.splitlines()
    assert world.files() == before
    world.set(key, value)
    done = [*capsys.readouterr().out.splitlines(), wording.text("cli.set.refill_later")]
    start = next(n for n, line in enumerate(preview) if "nichts geschrieben" in line)
    assert len(preview) > start + 1
    assert [line for line in preview[start + 1 :] if line not in done] == []


def test_preview_of_another_setting_and_of_a_wrong_value(world, capsys):
    before = world.files()
    assert world.set("times.active_days", 5, "--preview") == 0
    assert world.set("times.active_days", "x", "--preview") == 2
    assert world.set("times.nothing", 5, "--preview") == 2
    assert world.files() == before


def test_preview_names_what_is_invalid(world, capsys):
    broken = _with(lambda p: p[0].update(title=""))
    capsys.readouterr()
    assert world.set(PAGE, broken, "--preview") == 0
    assert "- dossier.page entry 0: title missing" in capsys.readouterr().out


def test_set_names_the_value_that_orders_the_refill(world, capsys):
    """The value can be used as it is printed and keeps the earlier orders."""
    world.start({REFILL: [{"part": "short", "mark": "old"}]})
    page = _with(lambda p: _new_instruction(p, 1))
    capsys.readouterr()
    world.set(PAGE, page, "--preview")
    assert MARK not in capsys.readouterr().out
    world.set(PAGE, page)
    (line,) = [x for x in capsys.readouterr().out.splitlines() if "vbkb set" in x]
    value = json.loads(line[line.index("[") :])
    assert value == [{"part": "short", "mark": "old"}, {"part": "people", "mark": MARK}]
    world.set(REFILL, value)
    assert world.refill() == value


# --- Admin interface -------------------------------------------------------------------------


def test_plan_says_what_save_says_and_writes_nothing(world):
    before = world.files()
    changes = {PAGE: _with(_new_field)}
    planned = logic.Admin(world.config).plan(changes)
    json.dumps(planned)
    assert "week" in planned and world.files() == before
    assert planned["dossiers"] == world.admin(changes)["dossiers"]
    assert set(planned["dossiers"]) == {"groups", "notes", "parts", "orders", "staying", "error"}


def test_plan_says_for_each_part_what_it_says_for_all(world):
    """The editor shows it at the part itself, with the sentences of the comparison."""

    def both(page):
        _new_field(page)
        _new_instruction(page, 1)
        _new_field(page, 3)

    dossiers = logic.Admin(world.config).plan({PAGE: _with(both)})["dossiers"]
    parts = {part["part"]: part for part in dossiers["parts"]}
    of_all = {group["title"]: group["lines"] for group in dossiers["groups"]}
    for part in parts.values():
        for group in part["groups"]:
            for line in group["lines"]:
                name, _, text = line.partition(": ")
                assert name == part["name"]
                assert any(name in one and one.endswith(text) for one in of_all[group["title"]])
        assert set(part["notes"]) <= {*dossiers["notes"]}
    assert [group["kind"] for group in parts["short"]["groups"]] == ["quota"]
    assert [group["kind"] for group in parts["people"]["groups"]] == ["keep"]
    assert parts["people"]["notes"] == []
    together = wording.text("refill.note.facts_together")
    assert together in parts["dates"]["notes"] and together not in parts["short"]["notes"]


def test_first_facts_are_named_only_at_their_part(world):
    world.start({PAGE: _page()[:2]})
    page = _page()[:3]
    _new_field(page)
    dossiers = logic.Admin(world.config).plan({PAGE: page})["dossiers"]
    notes = {part["part"]: part["notes"] for part in dossiers["parts"]}
    reading = wording.text("refill.note.reads_documents")
    assert reading in notes["numbers"] and reading not in notes["short"]


def test_plan_without_structure_has_no_consequences(world):
    assert "dossiers" not in logic.Admin(world.config).plan({"times.wake_every_h": 3})


def test_plan_with_a_wrong_structure_is_a_problem(world):
    assert set(logic.Admin(world.config).plan({PAGE: [{"title": 5}]})) == {"problem"}


def test_keys_are_settings():
    assert refill_order.KEYS <= registry.ENTRIES.keys()
    assert refill_order.entered([], [], MARK) == []
