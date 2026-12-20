"""Tests of the key rule: which folder belongs to which dossier and what the dossier is called.

The keys are the real
`dossier_key.Key`; the rule always recomputes the number from type and folder name.
What the acceptance cases show in the memory (dossier renamed, notes carried along) is checked
by the work step `dossier_assignment`; here is the decision it builds on.
"""

from pathlib import Path, PureWindowsPath

from vbkb.config import registry
from vbkb.rules import key_rule
from vbkb.storage import dossier_key

R = key_rule.Rule


def source(kind: str, pattern: str, **fields):
    values = {name: entry.default for name, entry in registry.PARTS["source"].items()}
    values.update(type=kind, number_pattern=pattern, **fields)
    return values


SOURCES = [
    source("Projekt", r"^(?P<number>\d{4})\s+(?P<name>.*)$"),
    source("Angebot", r"^(?P<number>\d{4})\s+(?P<name>.*)$", without_number="as_case"),
]


def key(dossier_id, kind="Projekt", folder_name=None, identifier=None):
    return dossier_key.Key(
        dossier_id=dossier_id,
        number=None,
        type=kind,
        path=None,
        folder_name=folder_name,
        folder_identifier=identifier,
    )


def folder(folder_name, identifier=None, kind="Projekt", known=None):
    return key_rule.Folder(type=kind, folder_name=folder_name, identifier=identifier, known=known)


def assign(o, *items):
    return key_rule.assign(o, items, SOURCES)


A = "aaaaaaaaaaaa"
B = "bbbbbbbbbbbb"
C = "cccccccccccc"


# --- Assign: known, path, identifier with number check, new --------------------------------------


def test_known_from_the_manifest_without_key():
    z = assign(folder("6405 Musterdorf", known=A))
    assert z == key_rule.Assignment(rule=R.KNOWN, dossier_id=A)


def test_rel_path_matches():
    z = assign(
        folder("6405 Musterdorf", "7"), key(A, folder_name="6405 Musterdorf", identifier="9")
    )
    assert z == key_rule.Assignment(rule=R.REL_PATH, dossier_id=A)


def test_rel_path_is_case_exact_and_type_is_part_of_it():
    s = key(A, folder_name="6405 Musterdorf")
    assert assign(folder("6405 musterdorf"), s).rule is R.NEW
    assert assign(folder("6405 Musterdorf", kind="Angebot"), s).rule is R.NEW


def test_a13_key_without_identifier_finds_its_path():
    z = assign(folder("3918 Halmstedt", "55"), key(A, folder_name="3918 Halmstedt"))
    assert (z.rule, z.dossier_id) == (R.REL_PATH, A)


def test_two_keys_on_the_same_path_new_dossier():
    z = assign(
        folder("6405 Musterdorf", "7"),
        key(A, folder_name="6405 Musterdorf", identifier="7"),
        key(B, folder_name="6405 Musterdorf"),
    )
    assert z == key_rule.Assignment(rule=R.NEW)


def test_a1_a11_renamed_same_number_same_dossier():
    s = key(A, folder_name="6405 Musterdorf", identifier="7")
    assert assign(folder("6405 Musterdorf Nord", "7"), s) == key_rule.Assignment(
        rule=R.IDENTIFIER, dossier_id=A
    )
    s = key(B, folder_name="3918 Halmdtedt", identifier="8")
    assert assign(folder("3918 Halmstedt", "8"), s).dossier_id == B


def test_moved_into_a_collection_folder_archive_same_dossier():
    s = key(A, folder_name="6378 Rotheck", identifier="7")
    z = assign(folder("Archiv 2025\\6378 Rotheck", "7"), s)
    assert (z.rule, z.dossier_id) == (R.IDENTIFIER, A)


def test_moved_to_another_type_same_number_same_dossier():
    s = key(A, kind="Angebot", folder_name="3918 Halmstedt", identifier="7")
    assert assign(folder("3918 Halmstedt", "7", kind="Projekt"), s).dossier_id == A


def test_a2_different_number_new_dossier():
    s = key(A, folder_name="6290 Haldburg Lindenhof", identifier="7")
    assert assign(folder("6291 Haldburg Lindenhof", "7"), s).rule is R.NEW


def test_a5_reused_identifier_different_number_new_dossier():
    s = key(A, folder_name="6437 Torfeld X", identifier="7")
    assert assign(folder("3999 Ganz Anderes", "7"), s).rule is R.NEW


def test_a12_without_number_the_identifier_is_not_enough():
    s = key(A, kind="Angebot", folder_name="Hofweg Alt", identifier="7")
    assert assign(folder("Hofweg Neu", "7", kind="Angebot"), s).rule is R.NEW


def test_number_is_recomputed_not_taken_from_the_stored_field():
    s = dossier_key.Key(
        dossier_id=A,
        number="6405",
        type="Projekt",
        path=None,
        folder_name="Musterdorf",
        folder_identifier="7",
    )
    assert assign(folder("6405 Musterdorf", "7"), s).rule is R.NEW


def test_prefix_is_part_of_the_number_check():
    sources = [
        source("Anfrage", r"^(?P<number>\d{3})\s+", key_prefix="AN-"),
        source("Ausschreibung", r"^(?P<number>\d{3})\s+", key_prefix="AU-"),
    ]
    s = key(A, kind="Anfrage", folder_name="100 Dach", identifier="7")
    z = key_rule.assign(folder("100 Dach neu", "7", kind="Ausschreibung"), [s], sources)
    assert z.rule is R.NEW


def test_a2_duplicate_identifier_assigns_to_none():
    z = assign(
        folder("3918 Neu", "7"),
        key(A, folder_name="3918 Alt", identifier="7"),
        key(B, folder_name="3918 Auch Alt", identifier="7"),
    )
    assert z.rule is R.NEW


def test_a3_server_without_identifier_only_the_path_counts():
    s = key(A, folder_name="3918 Alt", identifier="7")
    assert assign(folder("3918 Alt"), s).dossier_id == A
    assert assign(folder("3918 Neu"), s).rule is R.NEW
    assert assign(folder("3918 Neu", ""), s).rule is R.NEW


def test_key_without_type_and_folder_name_is_never_a_source():
    without_rel_path = key(A, kind=None, folder_name=None, identifier="7")
    assert assign(folder("3918 Alt", "7"), without_rel_path).rule is R.NEW
    only_type = key(A, folder_name=None, identifier="7")
    assert assign(folder("3918 Alt", "7"), only_type).rule is R.NEW


def test_a3_without_key_new_dossier():
    assert assign(folder("1370 A", "1")) == key_rule.Assignment(rule=R.NEW)


# --- Distribute: a dossier belongs to exactly one folder ----------------------------------------


def distribute(items, *key_list):
    return key_rule.distribute(items, key_list, SOURCES)


def test_a3_same_number_three_folders_three_dossiers():
    items = [folder("1370 A", "1"), folder("1370 B", "2"), folder("1370 C", "3")]
    assert [z.rule for z in distribute(items)] == [R.NEW, R.NEW, R.NEW]
    second_run = distribute(
        items,
        key(A, folder_name="1370 A", identifier="1"),
        key(B, folder_name="1370 B", identifier="2"),
        key(C, folder_name="1370 C", identifier="3"),
    )
    assert [z.dossier_id for z in second_run] == [A, B, C]


def test_a6_copy_with_same_identifier_does_not_get_the_dossier():
    s = key(A, folder_name="6437 Torfeld X", identifier="7")
    items = [folder("6437 Torfeld X", "7"), folder("6437 Torfeld Y", "7")]
    assert distribute(items, s) == (
        key_rule.Assignment(rule=R.REL_PATH, dossier_id=A),
        key_rule.Assignment(rule=R.OVERLOOKED, dossier_id=A, owner="6437 Torfeld X"),
    )


def test_two_claims_the_known_folder_keeps_the_dossier():
    s = key(A, folder_name="6437 Torfeld X", identifier="7")
    items = [folder("6437 Torfeld W", "7"), folder("6437 Torfeld X", "7", known=A)]
    result = distribute(items, s)
    assert result[1] == key_rule.Assignment(rule=R.KNOWN, dossier_id=A)
    assert result[0].rule is R.OVERLOOKED and result[0].owner == "6437 Torfeld X"


def test_two_claims_without_manifest_the_first_listed_keeps_it():
    s = key(A, folder_name="6437 Torfeld X", identifier="7")
    items = [folder("6437 Torfeld W", "7"), folder("6437 Torfeld V", "7")]
    result = distribute(items, s)
    assert result[0] == key_rule.Assignment(rule=R.IDENTIFIER, dossier_id=A)
    assert result[1].rule is R.OVERLOOKED and result[1].owner == "6437 Torfeld W"


def test_a32_swap_dossier_follows_the_identifier_new_folder_gets_a_new_one():
    s = key(A, folder_name="6405 Musterdorf", identifier="7")
    for known in (None, A):
        items = [
            folder("6405 Musterdorf", "8", known=known),
            folder("6405 Musterdorf Nord", "7"),
        ]
        assert distribute(items, s) == (
            key_rule.Assignment(rule=R.NEW, owner="6405 Musterdorf Nord"),
            key_rule.Assignment(rule=R.IDENTIFIER, dossier_id=A),
        )


def test_restore_from_backup_all_identifiers_new_every_folder_via_path():
    items = [folder("6405 Musterdorf", "107"), folder("6406 Ostau", "108")]
    result = distribute(
        items,
        key(A, folder_name="6405 Musterdorf", identifier="7"),
        key(B, folder_name="6406 Ostau", identifier="8"),
    )
    assert [(z.rule, z.dossier_id) for z in result] == [(R.REL_PATH, A), (R.REL_PATH, B)]


def test_deleted_and_recreated_under_old_name_same_dossier():
    s = key(A, folder_name="6405 Musterdorf", identifier="7")
    assert distribute([folder("6405 Musterdorf", "9")], s)[0].dossier_id == A


# --- Dossier name by the bracket rule -----------------------------------------------------------


GUARANTEE = PureWindowsPath("P:/Projekte/Archiv 2022/4711 Garantiearbeiten")


def test_a5_free_dossier_name():
    assert key_rule.dossier_name(GUARANTEE, A, {}) == "4711 Garantiearbeiten"
    occupied = {"4711 Garantiearbeiten": B}
    assert key_rule.dossier_name(GUARANTEE, A, occupied) == "4711 Garantiearbeiten (Archiv 2022)"
    occupied["4711 Garantiearbeiten (Archiv 2022)"] = C
    assert key_rule.dossier_name(GUARANTEE, A, occupied) == f"4711 Garantiearbeiten ({A})"
    assert key_rule.dossier_name(GUARANTEE, A, {"4711 Garantiearbeiten": A}) == (
        "4711 Garantiearbeiten"
    )


def test_occupied_ignores_case_and_unreadable_key_is_occupied():
    occupied = {"4711 GARANTIEARBEITEN": None}
    assert key_rule.dossier_name(GUARANTEE, A, occupied) == "4711 Garantiearbeiten (Archiv 2022)"


def test_a5_target_occupied_bracket_with_the_volume_of_the_type():
    path = PureWindowsPath("P:/Server/Projekte/3918 Halmstedt")
    assert key_rule.dossier_name(path, A, {"3918 Halmstedt": B}) == ("3918 Halmstedt (Projekte)")


def test_a6_folder_under_the_volume_root_drive_letter_in_the_bracket(tmp_path):
    name = key_rule.dossier_name(PureWindowsPath("D:/4711 Halle"), A, {"4711 Halle": B})
    assert name == "4711 Halle (D)"
    (tmp_path / name).mkdir()
    assert (tmp_path / name).is_dir()
    unc = PureWindowsPath("//server/freigabe/4711 Halle")
    assert key_rule.dossier_name(unc, A, {"4711 Halle": B}) == "4711 Halle (freigabe)"


def test_a6_parent_name_only_invalid_then_the_dossier_id():
    path = PureWindowsPath("P:/Projekte/<>|. /4711 Halle")
    assert key_rule.dossier_name(path, A, {"4711 Halle": B}) == f"4711 Halle ({A})"
    mixed = PureWindowsPath('P:/Projekte/Ar"ch*iv./4711 Halle')
    assert key_rule.dossier_name(mixed, A, {"4711 Halle": B}) == "4711 Halle (Archiv)"


def test_marker_fits_each_of_the_three_names_ignoring_case():
    for name in (
        "4711 Garantiearbeiten",
        "4711 garantiearbeiten",
        "4711 Garantiearbeiten (Archiv 2022)",
        f"4711 Garantiearbeiten ({A})",
    ):
        assert key_rule.fits(name, GUARANTEE, A), name
    assert not key_rule.fits(f"4711 Garantiearbeiten ({B})", GUARANTEE, A)
    assert not key_rule.fits("4711 Garantie", GUARANTEE, A)


def test_rule_is_pure_and_takes_paths_as_paths():
    assert key_rule.dossier_name(Path("P:/Projekte/4711 Halle"), A, {}) == "4711 Halle"
