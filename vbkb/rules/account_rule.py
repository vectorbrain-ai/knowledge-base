"""Account rule: every folder and every loose file down to the cases lies in exactly one pot, so
that files on the server = in cases + in free folders + left out on purpose + left over.

Asked from the top of a volume downwards. Below a folder that has a pot nothing more is asked:
everything in it lies in the same pot. Only a collection folder that is not read by itself is
`OUTSIDE` and still not the end: a case in it can have been read on request. There the caller counts
the cases one by one, with a manifest as a case, without one as left out, and not the folder itself.

Pure: what a folder is comes from the name rule; nothing is read, file names are unknown here.
"""

import dataclasses
import enum

from vbkb.rules import name_rule


class Pot(enum.StrEnum):
    """Where the files of a folder belong in the account."""

    CASE = "case"
    FREE_FOLDER = "free_folder"
    OUTSIDE = "outside"  # left out on purpose
    LEFT_OVER = "left_over"  # nobody reads it, nobody decided that


@dataclasses.dataclass(frozen=True, kw_only=True)
class Account:
    """The account of a file store. `unknown_folders` and `loose_files` are what is left over;
    `not_read_yet` are cases and free folders on the server without a manifest."""

    case_files: int
    cases: int
    free_files: int
    free_folders: int
    outside_folders: int
    loose_files: int
    unknown_folders: int
    not_read_yet: int


def folder(
    members: tuple[str, ...],
    source: name_rule.Source | None,
    *,
    locked: bool,
    free_folders_read: bool,
) -> Pot | None:
    """The pot of a folder; `None`: a level above the cases, it goes on below.

    `locked`: hit by the blocklist or exclusion list. `free_folders_read`: whether there is a
    source with `only_text`; without one nobody reads the folders of `general`.
    """
    if locked:
        return Pot.OUTSIDE
    if source is None:
        return Pot.LEFT_OVER
    verdict, from_itself = name_rule.place(members, source)
    if not from_itself:
        return Pot.OUTSIDE
    if verdict is None:
        return None
    if verdict is name_rule.Verdict.CASE:
        return Pot.CASE
    if verdict is name_rule.Verdict.FREE_FOLDER and (source["only_text"] or free_folders_read):
        return Pot.FREE_FOLDER
    return Pot.LEFT_OVER


def loose(members: tuple[str, ...], source: name_rule.Source | None) -> Pot:
    """The pot of the files directly in a folder above the cases; `()` is the volume itself."""
    if source is not None and source["only_text"]:
        return Pot.FREE_FOLDER
    _, from_itself = name_rule.place(members, source)
    return Pot.LEFT_OVER if from_itself else Pot.OUTSIDE
