"""Small machine texts of the dossier: inventory and edit line (text blocks in `_Parts`)
and the list of logs and images.

Pure: file lines of the manifest, series, verdicts of the tally rule and the values of
the config come as
values. Equal inputs give the same text, also in another order.
"""

import datetime
import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from pathlib import PurePath

from vbkb import domain
from vbkb.base import clock, rel_path_text
from vbkb.render import document_index, wording
from vbkb.rules import document_rule, tally_rule

# --- Inventory ------------------------------------------------------------------------------

_ONCE_MORE_HELP = frozenset({tally_rule.FailType.ERROR, tally_rule.FailType.TIMEOUT})
_LAYERS = 2


def inventory(
    *,
    files: Iterable[domain.ManifestEntry],
    series_list: Iterable[document_index.Series],
    not_readable: Mapping[str, tally_rule.FailType],
    number: str,
    loose: Collection[str] = (),
) -> str:
    """The text of `_Parts\\inventory.md`.

    Per folder of the two topmost levels the single files and the series; anything deeper
    counts
    toward the folder above. Series members count in their series; archive contents count
    as in the
    document index at the folder in the archive (`document_rule.tally`, `loose` as there).
    `not_readable`: the given-up contents and those with a first error (path → type of
    failure); an environment problem or a first timeout never appears here.
    """
    folder: dict[str, list[int]] = {}  # folder → [files, series, series members, deeper]
    single = 0
    for file in document_rule.tally(files, loose):
        if file.series is not None:
            continue
        single += 1
        _tally(folder, file.rel_path.rpartition("/")[0], files=1)
    series_list = list(series_list)
    for series in series_list:
        _tally(folder, series.rel_path, series_list=1, members=series.count)
    members = sum(series.count for series in series_list)
    blocks = [
        wording.text("side_sheets.inventory.hint"),
        wording.text(
            "side_sheets.inventory.total",
            files=_files(single),
            series=_series_list(len(series_list), members),
        ),
    ]
    if folder:
        lines = []
        for rel_path in sorted(folder, key=_folder_key):
            count, figure_series_list, figure_members, depth = folder[rel_path]
            parts = [_files(count)] if count else []
            if figure_series_list:
                parts.append(_series_list(figure_series_list, figure_members))
            extra = " " + wording.text("side_sheets.inventory.subfolders") if depth else ""
            lines.append(
                f"- {rel_path or document_index.stem_folder()} — " + " · ".join(parts) + extra
            )
        blocks.append("\n".join(lines))
    if not_readable:
        blocks.append(wording.text("side_sheets.not_readable", count=len(not_readable)))
        rel_paths = sorted(not_readable, key=_key)
        blocks.append(
            "\n".join(
                f"- {rel_path} — {not_readable_text(not_readable[rel_path])}"
                for rel_path in rel_paths
            )
        )
        types = set(not_readable.values())
        if tally_rule.FailType.CRASHED in types:
            blocks.append(wording.text("side_sheets.new_save"))
        if types & _ONCE_MORE_HELP:
            blocks.append(wording.text("web.general.once_more", name=number) + ".")
    return "\n\n".join(blocks) + "\n"


_NOT_READABLE_KEY = {
    tally_rule.FailType.ERROR: "side_sheets.not_readable.error",
    tally_rule.FailType.TIMEOUT: "side_sheets.not_readable.timeout",
    tally_rule.FailType.CRASHED: "side_sheets.not_readable.crashed",
}


def not_readable_text(kind: tally_rule.FailType) -> str:
    """Why a content is not readable, in the set language (inventory, web page)."""
    return wording.text(_NOT_READABLE_KEY[kind])


def _tally(
    folder: dict[str, list[int]],
    rel_path: str,
    *,
    files: int = 0,
    series_list: int = 0,
    members: int = 0,
) -> None:
    members_of_rel_path = [member for member in rel_path.split("/") if member]
    top = "/".join(members_of_rel_path[:_LAYERS])
    figure = folder.setdefault(top, [0, 0, 0, 0])
    figure[0] += files
    figure[1] += series_list
    figure[2] += members
    figure[3] |= len(members_of_rel_path) > _LAYERS


def _files(count: int) -> str:
    return wording.text("side_sheets.file" if count == 1 else "side_sheets.files", count=count)


def _series_list(count: int, members: int) -> str:
    key = "side_sheets.series" if count == 1 else "side_sheets.series_list"
    return wording.text(key, count=count, files=_files(members))


# --- Edit line ------------------------------------------------------------------------------

# At the line start the code recognizes the line in the stored `edit.md` again
# (`ai_round`, `feedback`) — in the set language, via `not_possible()`.
_AI_REASON = {
    tally_rule.FailType.TIMEOUT: "side_sheets.edit.timeout",
    tally_rule.FailType.ERROR: "side_sheets.edit.error",
    tally_rule.FailType.CRASHED: "side_sheets.edit.crashed",
}


def not_possible() -> str:
    """The prefix of the line "Not possible:" in the set language — the only place."""
    return wording.text("side_sheets.edit.not_possible")


def edit(
    *,
    at: datetime.date,
    reason: tally_rule.FailType,
    papers_from: datetime.date | None,
) -> str:
    """The text of `_Parts\\edit.md` when a dossier is given up: `papers_from`
    is the date of the papers not yet incorporated (update), `None` for the
    initial fill. The workplace recognizes "Not possible:" at the line start."""
    if papers_from is not None:
        what = wording.text("side_sheets.edit.papers", papers_from=papers_from, at=at)
    else:
        what = wording.text("side_sheets.edit.dossier", at=at)
    return f"{not_possible()} {what} — {ai_reason(reason)}\n"


def ai_reason(reason: tally_rule.FailType) -> str:
    """Why the AI did not get it done, as a sentence for the staff."""
    return wording.text(_AI_REASON[reason])


def errors(*, count: int, at: datetime.date, reason: tally_rule.FailType) -> str:
    """The text of `_Parts\\errors.md`: this many documents were given up on day `at`. It never
    begins like the line of `edit.md` (`not_possible`): here a new request helps."""
    key = "side_sheets.errors.one" if count == 1 else "side_sheets.errors.many"
    return wording.text(key, count=count, at=at, reason=ai_reason(reason).rstrip(".")) + "\n"


# --- List of logs and images ----------------------------------------------------------------

SIDECAR_TAG = "stock"
_FRONT = r"(?<![^\W_])(?<![.\-])"  # no letter, no digit, no dot, no hyphen before it
_DATE_FORMS = (
    re.compile(_FRONT + r"(\d{4})\.(\d{2})\.(\d{2})(?!\d|\.\d)"),
    re.compile(_FRONT + r"(\d{4})(\d{2})(\d{2})_"),
    re.compile(_FRONT + r"(\d{4})-(\d{2})-(\d{2})(?!\d|-\d)"),
)
_EIGHT_DIGITS = re.compile(r"(\d{4})(\d{2})(\d{2})")
_YEARS = range(1900, 2100)


def sidecar(
    *,
    files: Iterable[domain.ManifestEntry],
    gives_it: bool,
    number: str | None,
    name: str,
    case_path: PurePath,
    state: datetime.datetime,
    log_words: Sequence[str],
    image_names: Sequence[str],
    title: str,
    name_logs: str,
    name_images: str,
    group_folder: str,
    identifier_pattern: str,
    name_identifier: str,
    tag: str,
) -> str | None:
    """The text of the list of logs and images; `None` if there is nothing to list and
    there never was (`gives_it`: the list is already in the dossier).

    Logs: files under a folder with one of the word parts (also further up); images:
    under a folder that is exactly one of the names. Per direct folder a block with
    its full path (`case_path` and path). As in the recording, for logs
    every file name carries its date (as a day of the set language), for images the folder.
    In the
    group folder (word part) the files stand by the identifier in the name
    (`identifier_pattern`,
    group 1 or the hit).
    """
    logs: dict[str, list[str]] = {}
    images: dict[str, list[str]] = {}
    for file in files:
        if file.archive is not None:
            continue
        folder = file.rel_path.rpartition("/")[0]
        if document_rule.is_log(file.rel_path, log_words):
            logs.setdefault(folder, []).append(file.name)
        elif document_rule.is_image(file.rel_path, image_names):
            images.setdefault(folder, []).append(file.name)
    if not logs and not images and not gives_it:
        return None
    tags = [*([tag] if tag else []), SIDECAR_TAG, document_index.AUTOMATIC_TAG]
    heading = " — ".join(part for part in (title, number, name) if part)
    header = [
        "---",
        "tags: [" + ", ".join(tags) + "]",
        "---",
        f"# {heading}",
        "[[_Project]]",
        "",
        wording.text("side_sheets.sidecar.hint"),
        wording.text("side_sheets.sidecar.state", time=clock.time_fact(state)),
    ]
    blocks = ["\n".join(header)]
    if not logs and not images:
        blocks.append(wording.text("side_sheets.sidecar.empty", logs=name_logs, images=name_images))
    pattern = (
        re.compile(identifier_pattern) if group_folder.strip() and identifier_pattern else None
    )
    for section, find, are_images in (
        (name_logs, logs, False),
        (name_images, images, True),
    ):
        if not find:
            continue
        blocks.append(f"## {section}")
        for folder in sorted(find):  # character sequence as in the recording
            names = sorted(find[folder])
            full = case_path.joinpath(*(member for member in folder.split("/") if member))
            line = f"**{full}** — {_files(len(names))}"
            if are_images:
                date = _folder_date(folder.rpartition("/")[2])
                line += " " + wording.text("side_sheets.sidecar.date", date=date) if date else ""
                items = ", ".join(names)
            elif pattern is not None and _is_group_folder(folder, group_folder):
                items = _grouped(names, pattern, name_identifier)
            else:
                items = ", ".join(_with_date(n) for n in names)
            blocks.append(f"{line}\n{items}")
    return "\n\n".join(blocks) + "\n"


def date_in_names(name: str) -> str | None:
    """A date in the name as a day of the set language (de `DD.MM.YYYY`, en `YYYY-MM-DD`):
    `YYYY.MM.DD`, `YYYYMMDD_` or `YYYY-MM-DD`, as a
    piece of its own (no digit, no letter, no dot before it; no further number after it)
    and as a real calendar day; otherwise `None`. The first one in the name applies."""
    hit = [t for shape in _DATE_FORMS for t in shape.finditer(name)]
    for find in sorted(hit, key=lambda t: t.start()):
        year, month, day = (int(part) for part in find.groups())
        if year not in _YEARS:
            continue
        try:
            date = datetime.date(year, month, day)
        except ValueError:
            continue
        return wording.date_text(date)
    return None


def _folder_date(name: str) -> str | None:
    """Date of an image folder: as in the name, plus a name of exactly eight digits
    (`YYYYMMDD`, golden master)."""
    find = _EIGHT_DIGITS.fullmatch(name)
    if find is None:
        return date_in_names(name)
    return date_in_names(f"{find[1]}-{find[2]}-{find[3]}")


def _with_date(name: str) -> str:
    date = date_in_names(name)
    return f"{name} ({date})" if date else name


def _is_group_folder(folder: str, group_folder: str) -> bool:
    word = rel_path_text.comparable(group_folder.strip())
    return any(word in rel_path_text.comparable(member) for member in folder.split("/"))


def _grouped(names: Sequence[str], pattern: re.Pattern[str], name_identifier: str) -> str:
    groups: dict[str, list[str]] = {}
    remainder: list[str] = []
    for name in names:
        hit = pattern.search(name)
        if hit is None:
            remainder.append(name)
            continue
        identifier = hit.group(1) if pattern.groups else hit.group(0)
        groups.setdefault(identifier, []).append(name)
    parts = [
        f"{identifier}: " + ", ".join(_with_date(n) for n in groups[identifier])
        for identifier in sorted(groups, key=_key)
    ]
    if remainder:
        without = wording.text("side_sheets.sidecar.without", name=name_identifier)
        parts.append(f"{without}: " + ", ".join(_with_date(n) for n in remainder))
    return "; ".join(parts)


def _key(text: str) -> tuple[str, str]:
    return text.casefold(), text


def _folder_key(rel_path: str) -> tuple[bool, str, str]:
    return (rel_path != "", *_key(rel_path))
