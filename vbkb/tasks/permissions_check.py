"""Permissions check: the three questions about the areas of this scan computer, only reading.

An area is a config with its memory; several of them are compared, each with each.

1. **Does the scan user get there?** Reading the volumes; writing into memory, work and log folder
   and the one for old logs.
2. **Is every folder read into the right memory?** A volume must not read a folder of another area
   (or a place of the program), and two areas must not share a place. What reading in leaves out
   is said by the exclusions and locks (`area_overlap.reach`), the own places of the area among
   them (`own_folders`); nothing else counts.
   Junctions in a volume are followed for this question, because reading in follows them.
3. **Is the memory open only to those who may open the original?** The memory against every volume
   and every folder below it; work and log folder, the one for old logs and the session folders of
   the AI must be open to nobody but the scan user. Below a volume every folder counts whose
   rights differ from those of the folder above; the others have the result of that one. As long
   as there is no memory, these folders are listed with those who may open them. An exchange
   folder with a place of its own must be open only to those who may open the memory.

What cannot be determined is "not checkable" with its reason, never "nothing found". An empty
volume counts as that too: under Linux a share that is not mounted looks like an empty local
folder. Nothing is created and nothing is remembered; no name goes to the log.
"""

import enum
import itertools
import os
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from vbkb import domain
from vbkb.base import access_rights, clock, files, log
from vbkb.config import load, locations, module_directory, settings
from vbkb.render import permissions_text, wording
from vbkb.rules import area_overlap, name_rule
from vbkb.storage import file_store, own_folders
from vbkb.tasks import overall_check

MEMORY = "memory"
WORK = "work_dir"
LOG = "log_folder"
OLD_LOGS = "log_archive"
EXCHANGE = "exchange"
# Open to nobody but the scan user; the program creates them.
_PRIVATE = (WORK, LOG, OLD_LOGS)
# The setting `<add-on>.blocked_folders` of an add-on that stores uploads on the volumes: whether
# they may also go into folders blocked for reading in.
UPLOAD_BLOCKED = "blocked_folders"

# Stands for "something in this folder"; no such file is needed.
_ANY = "vbkb-permissions-check"


class State(enum.Enum):
    """What the scan user sees of a volume."""

    CONTENT = "content"
    EMPTY = "empty"
    MISSING = "missing"
    REFUSED = "refused"
    ERROR = "error"


@dataclass(frozen=True)
class Area:
    """A config and what the check needs from it. `places`: role and folder of the places of the
    program. `session_folders`: of the AI; `None` with a reason in `sessions_unknown`.
    `upload_blocked`: whether uploads may go into blocked folders, `None` if that is unknown."""

    round_: settings.Settings
    location: locations.Locations
    places: tuple[tuple[str, Path], ...]
    session_folders: tuple[Path, ...] | None
    sessions_unknown: str
    upload_blocked: bool | None

    @property
    def sources(self) -> Sequence[name_rule.Source]:
        return self.round_.value("storage.sources")

    def blocklist(self, volume: locations.Volume) -> Sequence[name_rule.Source]:
        """The locks of a volume, those for the own folders included. One that the server would
        have to recognize is missing if it does not answer; then `ways` cannot tell either."""
        return own_folders.blocklist(self.round_, volume.type, volume.path, sure=False)

    @property
    def volumes(self) -> tuple[locations.Volume, ...]:
        """As the config lists them, also those whose type has no data source."""
        return tuple(
            locations.Volume(type=entry["type"], path=Path(entry["path"]), name=entry["name"])
            for entry in self.round_.value("machine.volumes")
        )

    def reads(self, volume: locations.Volume) -> bool:
        return name_rule.source_from(self.sources, volume.type) is not None


def area(config: Path, ai_load: module_directory.Load | None = None) -> Area:
    """The area of a config, with the keys of its add-ons and its AI connector. Impossible if the
    config is not readable or a place is missing in it."""
    upfront = load.load(config).values
    # The search path of the add-ons is one per process: set anew for every config.
    directory = module_directory.directory(
        upfront[module_directory.ENABLED],
        upfront["ai.connector"],
        upfront["ai.quota"],
        Path(upfront["machine.work_dir"]),
        ai_load=ai_load,
        addon_paths=upfront[module_directory.ADDON_PATHS],
    )
    round_ = overall_check.round_unchecked(config, load.load(config, addons=directory.settings))
    location = locations.compose(round_)
    for name in settings.LOCATIONS:
        value = round_.value(name)
        if not value.strip() or not Path(value).is_absolute():
            raise domain.RunImpossible(wording.text("check.path_incomplete", name=name, text=value))
    places = [(MEMORY, location.memory), (WORK, location.work_dir), (LOG, location.log_folder)]
    old_logs = Path(round_.value("machine.log_archive"))
    if old_logs.is_absolute():  # empty: in the log folder; incomplete: `_private` says so
        places.append((OLD_LOGS, old_logs))
    if round_.value("machine.exchange"):  # otherwise it lies in the memory
        places.append((EXCHANGE, location.inbox))
    folders, unknown = _session_folders(round_, directory.connector)
    upload = _upload_blocked(round_, directory, upfront[module_directory.ENABLED])
    return Area(round_, location, tuple(places), folders, unknown, upload)


def _upload_blocked(
    round_: settings.Settings, directory: module_directory.Directory, enabled: Sequence[str]
) -> bool | None:
    """Whether uploads may go into blocked folders. What an add-on that is switched on but does not
    run would do is unknown."""
    for addon in directory.addons:
        key = f"{addon.name}.{UPLOAD_BLOCKED}"
        if any(setting.key == key for setting in addon.settings) and round_.value(key):
            return True
    return None if set(enabled) - {addon.name for addon in directory.addons} else False


def _session_folders(
    round_: settings.Settings, connector: domain.AiConnector | None
) -> tuple[tuple[Path, ...] | None, str]:
    """The session folders of the AI, or the reason why they are not known."""
    name = round_.value("ai.connector")
    if not name:
        return (), ""
    if connector is None:
        return None, wording.text("permissions.reason.no_connector", name=name)
    if connector.session_folders is None:
        return None, wording.text("permissions.reason.sessions_not_named", name=name)
    return tuple(connector.session_folders(round_)), ""


# --- Folders as the scan user sees them ---------------------------------------------------------


def state(folder: Path) -> tuple[State, str]:
    """What the scan user sees at the top of a volume, and the reason of the system."""
    try:
        top = next(file_store.names(folder))
    except domain.Environment as error:
        cause = error.__cause__ or error
        if file_store.access_denied(cause):
            return State.REFUSED, ""
        if isinstance(cause, (FileNotFoundError, NotADirectoryError)):
            return State.MISSING, ""
        return State.ERROR, log.error_text(cause)
    return (State.CONTENT if top.folder or top.files else State.EMPTY), ""


def volume_out_of_reach(areas: Sequence[Area]) -> bool:
    """Whether a volume is not there, not readable for a reason other than permissions, or empty,
    which is how a missing mount looks."""
    away = (State.EMPTY, State.MISSING, State.ERROR)
    return any(state(volume.path)[0] in away for one in areas for volume in one.volumes)


def memory_out_of_reach(areas: Sequence[Area]) -> bool:
    """Whether a memory is not there or not reachable. An empty one is, it may be new."""
    return not all(one.location.memory.is_dir() for one in areas)


def _presence(folder: Path) -> bool | None:
    """Whether something is there; `None` if that cannot be told."""
    try:
        os.stat(files.long(folder))
        return True
    except (FileNotFoundError, NotADirectoryError):
        return False
    except (OSError, ValueError):
        return None


def ways(outer: Path, inner: Path) -> list[area_overlap.Way] | None:
    """The ways on which `inner` is reached from `outer`: none if it lies elsewhere, an empty way if
    both are the same folder; also under another name (drive letter, share, link, mount). `None` if
    that cannot be told. A symbolic link below `outer` is no way, reading in does not follow it."""
    try:
        found = _split(outer, file_store.folders_to((outer,), inner / _ANY / _ANY))
    except domain.Environment:
        by_name = _by_name(outer, inner)
        # Nothing that exists lies in a folder that does not.
        if by_name or (_presence(outer) is False and _presence(inner)):
            return by_name
        return None
    if not found:
        by_mount = access_rights.path_by_mount(outer, inner)
        if by_mount is not None:
            return ways(outer, outer / by_mount)
    if not found and _presence(Path(inner.anchor)) is not True:
        return None
    kept: list[area_overlap.Way] = []
    for number, way in enumerate(found):
        steps = [outer / step.rel_path for step in way]
        if any(step.is_symlink() for step in steps):
            continue
        # The last way is the resolved one. An earlier one counts only if it is another way and
        # not just another spelling of it, such as a short name.
        if number == len(found) - 1 or any(step.is_junction() for step in steps):
            kept.append(way)
    return kept


def _split(outer: Path, above: Iterator[file_store.Above]) -> list[area_overlap.Way]:
    """The single ways: each begins with the folder that only stands for "in this folder"."""
    found: list[list[area_overlap.Step]] = []
    for folder in above:
        if folder.path.name == _ANY:
            found.append([])
            continue
        rel_path = folder.path.relative_to(outer).as_posix()
        found[-1].append(area_overlap.Step(rel_path, folder.identifier, folder.denied))
    return list(found)


def _by_name(outer: Path, inner: Path) -> list[area_overlap.Way]:
    """Like `ways`, by the written and the resolved names alone."""
    # Related to `storage.own_folders._by_path`, which never asks the server: it resolves no link.
    for resolve in (os.path.abspath, _resolved):
        root, folder = (Path(os.path.normcase(resolve(path))) for path in (outer, inner))
        if folder == root:
            return [()]
        if folder.is_relative_to(root):
            return [(area_overlap.Step(folder.relative_to(root).as_posix()),)]
    return []


def _resolved(path: Path) -> str:
    """The path after resolving links; as it is written if the system cannot tell."""
    try:
        return os.path.realpath(path)
    except (OSError, ValueError):
        return str(path)


def _reach(one: Area, volume: locations.Volume, folder: Path) -> area_overlap.Reach:
    way = ways(volume.path, folder)
    return area_overlap.reach(volume.type, way, one.sources, one.blocklist(volume))


# --- The place of the report --------------------------------------------------------------------


def in_a_memory(areas: Sequence[Area], folder: Path) -> bool | None:
    """Whether a report in this folder would lie in a memory, or be read into one, also through a
    junction. `None` if that stays open: a single folder that the scan user cannot open must not
    keep every report from being written."""
    # Related to `flows.structure_check._forbidden`; why they are kept apart stands there.
    open_ = False
    for one in areas:
        inside = ways(one.location.memory, folder)
        if inside:
            return True
        open_ = open_ or inside is None
        for volume in one.volumes:
            if not one.reads(volume):
                continue
            found = [_reach(one, volume, folder)]
            found += [_through(one, volume, *link, folder) for link in _junctions(one, volume)]
            if area_overlap.Reach.READ in found:
                return True
            open_ = open_ or area_overlap.Reach.UNKNOWN in found
    return None if open_ else False


# --- The check ----------------------------------------------------------------------------------


def check(areas: Sequence[Area]) -> permissions_text.Report:
    """All three questions for these areas."""
    entries: list[permissions_text.Entry] = []
    timings: list[permissions_text.Timing] = []
    for number, one in enumerate(areas):
        entries += _access(number, one)
        entries += _placed(number, areas)
        entries += _private(number, one)
        entries += _exchange(number, one)
        entries += _open(number, one, timings)
    return permissions_text.Report(
        areas=tuple((one.location.config, one.location.memory) for one in areas),
        entries=tuple(entries),
        timings=tuple(timings),
    )


def _text(key: str, **values: object) -> str:
    return wording.text(f"permissions.{key}", **values)


def _volume_label(volume: locations.Volume) -> str:
    return _text("label.volume", type=volume.type)


def _state_reason(found: tuple[State, str]) -> str:
    kind, reason = found
    return _text(f"reason.{kind.value}", **({"reason": reason} if kind is State.ERROR else {}))


# 1. Does the scan user get there?


def _access(number: int, one: Area) -> Iterator[permissions_text.Entry]:
    if not one.volumes:
        yield permissions_text.Entry(
            area=number,
            question=permissions_text.Question.ACCESS,
            label=_text("label.volumes"),
            path=None,
            verdict=permissions_text.Verdict.NOT_CHECKABLE,
            reason=_text("reason.no_volumes"),
        )
    for volume in one.volumes:
        found = state(volume.path)
        verdict = {
            State.CONTENT: permissions_text.Verdict.NOTHING,
            State.REFUSED: permissions_text.Verdict.VIOLATION,
        }.get(found[0], permissions_text.Verdict.NOT_CHECKABLE)
        reason = "" if verdict is permissions_text.Verdict.NOTHING else _state_reason(found)
        yield permissions_text.Entry(
            number,
            permissions_text.Question.ACCESS,
            _volume_label(volume),
            volume.path,
            verdict,
            reason,
        )
    for role, folder in one.places:
        if role != EXCHANGE:
            verdict, reason = _writing(role, folder)
            yield permissions_text.Entry(
                number,
                permissions_text.Question.ACCESS,
                _text(f"label.{role}"),
                folder,
                verdict,
                reason,
            )


def _writing(role: str, folder: Path) -> tuple[permissions_text.Verdict, str]:
    if not folder.is_dir():
        return permissions_text.Verdict.NOT_CHECKABLE, _missing(role)
    allowed = access_rights.may_write(folder)
    if allowed is None:
        kind = access_rights.mount_kind(folder)
        key = "reason.write_unknown" if kind is None else "reason.write_mount"
        return permissions_text.Verdict.NOT_CHECKABLE, _text(
            key, **({} if kind is None else {"kind": kind})
        )
    if allowed:
        return permissions_text.Verdict.NOTHING, ""
    return permissions_text.Verdict.VIOLATION, _text("reason.not_writable")


def _missing(role: str) -> str:
    return _text("reason.missing_created" if role in _PRIVATE else "reason.missing")


# 2. Is every folder read into the right memory?


def _placed(number: int, areas: Sequence[Area]) -> Iterator[permissions_text.Entry]:
    one = areas[number]
    for volume in one.volumes:
        label = _volume_label(volume)
        if not one.reads(volume):
            reason = _text("reason.no_source", type=volume.type)
            yield permissions_text.Entry(
                number,
                permissions_text.Question.PLACE,
                label,
                volume.path,
                permissions_text.Verdict.NOT_CHECKABLE,
                reason,
            )
            continue
        results = list(_volume_placed(number, areas, volume))
        if not results:
            results = [(permissions_text.Verdict.NOTHING, "")]
        for verdict, reason in dict.fromkeys(results):
            yield permissions_text.Entry(
                number, permissions_text.Question.PLACE, label, volume.path, verdict, reason
            )
    if len(areas) > 1:
        for role, folder in one.places:
            results = list(_shared(number, areas, folder)) or [
                (permissions_text.Verdict.NOTHING, "")
            ]
            for verdict, reason in dict.fromkeys(results):
                yield permissions_text.Entry(
                    number,
                    permissions_text.Question.PLACE,
                    _text(f"label.{role}"),
                    folder,
                    verdict,
                    reason,
                )


def _targets(
    number: int, areas: Sequence[Area]
) -> Iterator[tuple[str, Path, Area, locations.Volume | None]]:
    """What a volume of this area must not read: label, folder, whose it is, and the volume."""
    for other_number, other in enumerate(areas):
        if other_number != number:
            for volume in other.volumes:
                yield _volume_label(volume), volume.path, other, volume
        for role, folder in other.places:
            yield _text(f"label.{role}"), folder, other, None


def _volume_placed(
    number: int, areas: Sequence[Area], volume: locations.Volume
) -> Iterator[tuple[permissions_text.Verdict, str]]:
    one = areas[number]
    content = state(volume.path)[0] is State.CONTENT
    links = _junctions(one, volume) if content else []
    links_open: dict[Path, None] = {}  # one line for each, however many folders it is asked for
    if not content:
        yield permissions_text.Verdict.NOT_CHECKABLE, _text("reason.only_by_name")
    for label, folder, other, foreign in _targets(number, areas):
        values = {"label": label, "path": folder, "config": other.location.config}
        reached = _reach(one, volume, folder)
        # What is out of reach has only its written name; under another one it may be the same.
        unseen = foreign is not None and state(folder)[0] is not State.CONTENT
        if reached is area_overlap.Reach.READ:
            yield permissions_text.Verdict.VIOLATION, _text("reason.reads", **values)
        elif content and (
            reached is area_overlap.Reach.UNKNOWN
            or (reached is area_overlap.Reach.OUTSIDE and unseen)
        ):
            yield permissions_text.Verdict.NOT_CHECKABLE, _text("reason.reads_unknown", **values)
        if foreign is None:
            inside = ways(folder, volume.path)
            if inside and any(inside):
                yield permissions_text.Verdict.VIOLATION, _text("reason.lies_in", **values)
        for rel_path, link in links:
            through = _through(one, volume, rel_path, link, folder)
            back = _into(link, folder, other, foreign)
            if area_overlap.Reach.READ in (through, back):
                yield (
                    permissions_text.Verdict.VIOLATION,
                    _text("reason.reads_by_link", link=link, **values),
                )
            elif area_overlap.Reach.UNKNOWN in (through, back):
                links_open[link] = None
        if other is not one and folder in _upload_targets(other):
            yield from _uploads(one, volume, folder, values)
    for link in links_open:
        reason, seen = _text("reason.link_unknown", link=link), state(link)
        if seen[0] not in (State.CONTENT, State.EMPTY):
            reason += f" {_state_reason(seen)}"
        yield permissions_text.Verdict.NOT_CHECKABLE, reason


def _through(
    one: Area, volume: locations.Volume, rel_path: str, link: Path, folder: Path
) -> area_overlap.Reach:
    """What reading in does with a folder that lies behind a junction of the volume."""
    behind = ways(link, folder)
    if behind is not None:
        behind = [
            [
                area_overlap.Step(f"{rel_path}/{step.rel_path}", step.identifier, step.denied)
                for step in way
            ]
            for way in behind
        ]
    return area_overlap.reach(volume.type, behind, one.sources, one.blocklist(volume))


def _into(
    link: Path, folder: Path, other: Area, foreign: locations.Volume | None
) -> area_overlap.Reach:
    """Whether a junction leads into the folder; in a volume of another area only what that area
    reads counts as its own."""
    if foreign is not None:
        return _reach(other, foreign, link)
    inside = ways(folder, link)
    if inside is None:
        return area_overlap.Reach.UNKNOWN
    return area_overlap.Reach.READ if inside else area_overlap.Reach.OUTSIDE


def _junctions(one: Area, volume: locations.Volume) -> list[tuple[str, Path]]:
    """The junctions in the volume that reading in follows: path from the volume, and full."""
    checker = name_rule.checker(volume.type, volume.path, one.sources, one.blocklist(volume))
    try:
        return [
            (entry.rel_path, volume.path / entry.rel_path)
            for entry in file_store.names(volume.path, excluded=checker)
            if entry.reason == file_store.JUNCTION
        ]
    except domain.Environment:  # gone since the look at its top; question 3 names it
        return []


def _upload_targets(other: Area) -> set[Path]:
    return {other.location.memory, *(volume.path for volume in other.volumes)}


def _uploads(
    one: Area, volume: locations.Volume, folder: Path, values: dict[str, object]
) -> Iterator[tuple[permissions_text.Verdict, str]]:
    """Uploads from the road into a folder of another area, also into a blocked one."""
    if one.upload_blocked is False:
        return
    found = ways(volume.path, folder)
    if found is None:
        yield permissions_text.Verdict.NOT_CHECKABLE, _text("reason.upload_unknown", **values)
    elif found:
        known = one.upload_blocked is True
        verdict = (
            permissions_text.Verdict.VIOLATION if known else permissions_text.Verdict.NOT_CHECKABLE
        )
        yield verdict, _text("reason.upload" if known else "reason.upload_unknown", **values)


def _shared(
    number: int, areas: Sequence[Area], folder: Path
) -> Iterator[tuple[permissions_text.Verdict, str]]:
    """The places of other areas that are this one, lie in it or around it."""
    for other_number, other in enumerate(areas):
        if other_number == number:
            continue
        for role, place in other.places:
            values = {
                "label": _text(f"label.{role}"),
                "path": place,
                "config": other.location.config,
            }
            both = (ways(folder, place), ways(place, folder))
            if any(both):
                yield permissions_text.Verdict.VIOLATION, _text("reason.shares", **values)
            elif None in both:
                yield (
                    permissions_text.Verdict.NOT_CHECKABLE,
                    _text("reason.shares_unknown", **values),
                )


# 3. Is the memory open only to those who may open the original?


def _names(readers: Sequence[access_rights.Reader]) -> str:
    everyone_else = _text("label.other")
    return ", ".join(
        dict.fromkeys(
            everyone_else if one.identity == access_rights.OTHER else one.name for one in readers
        )
    )


def _rights_reason(folder: Path) -> str:
    kind, detail = access_rights.obstacle(folder)
    values = {"detail": detail} if detail else {}
    return _text(f"reason.rights.{kind.value}", **values)


def _private(number: int, one: Area) -> Iterator[permissions_text.Entry]:
    """The folders that only the scan user may open."""
    for role, folder in one.places:
        if role in _PRIVATE:
            verdict, reason = _only_own(folder, _missing(role))
            yield permissions_text.Entry(
                number,
                permissions_text.Question.OPEN,
                _text(f"label.{role}"),
                folder,
                verdict,
                reason,
            )
    old_logs = one.round_.value("machine.log_archive")
    if old_logs and OLD_LOGS not in dict(one.places):
        # The rest of the program runs with such a path, so it is no reason to stop the check.
        yield permissions_text.Entry(
            number,
            permissions_text.Question.OPEN,
            _text(f"label.{OLD_LOGS}"),
            None,
            permissions_text.Verdict.NOT_CHECKABLE,
            wording.text("check.path_incomplete", name="machine.log_archive", text=old_logs),
        )
    label = _text("label.sessions")
    if one.session_folders is None:
        yield permissions_text.Entry(
            number,
            permissions_text.Question.OPEN,
            label,
            None,
            permissions_text.Verdict.NOT_CHECKABLE,
            one.sessions_unknown,
        )
        return
    for folder in one.session_folders:
        verdict, reason = _only_own(folder, _missing(""))
        yield permissions_text.Entry(
            number, permissions_text.Question.OPEN, label, folder, verdict, reason
        )


def _only_own(folder: Path, missing: str) -> tuple[permissions_text.Verdict, str]:
    if not folder.is_dir():
        return permissions_text.Verdict.NOT_CHECKABLE, missing
    rights = _all_rights(folder)
    if rights is None:
        return permissions_text.Verdict.NOT_CHECKABLE, _rights_reason(folder)
    if not rights.readers:
        return permissions_text.Verdict.NOTHING, ""
    who = _names(rights.readers)
    if access_rights.own_user_hidden(rights):
        return permissions_text.Verdict.NOT_CHECKABLE, _text("reason.own_user_hidden", who=who)
    above = access_rights.closed_above(folder)
    if above is not None:
        return permissions_text.Verdict.NOT_CHECKABLE, _text(
            "reason.private_closed_above", who=who, above=above
        )
    return permissions_text.Verdict.VIOLATION, _text("reason.private", who=who)


@dataclass(frozen=True)
class _Memory:
    """What the volumes are measured by. `rights`: who gets into the memory, `None` as long as there
    is none. `closed_above`: a folder above it that does not let everyone pass."""

    rights: access_rights.Rights | None
    closed_above: Path | None = None


Result = tuple[permissions_text.Verdict, str]


def _exchange(number: int, one: Area) -> Iterator[permissions_text.Entry]:
    """The exchange folder, if it has a place of its own: it holds values from the dossiers."""
    folder = dict(one.places).get(EXCHANGE)
    if folder is None:
        return
    verdict, reason = _against_memory(folder, one.location.memory)
    yield permissions_text.Entry(
        number,
        permissions_text.Question.OPEN,
        _text(f"label.{EXCHANGE}"),
        folder,
        verdict,
        reason,
    )


def _against_memory(folder: Path, memory: Path) -> Result:
    """Whether only those get into the exchange folder who may open the memory."""
    not_checkable = permissions_text.Verdict.NOT_CHECKABLE
    if _presence(memory) is False:
        return not_checkable, _text("reason.no_memory_yet")
    at_memory = _read(memory)
    if at_memory is None:
        return not_checkable, _text("reason.memory_rights", reason=_rights_reason(memory))
    if not folder.is_dir():
        return not_checkable, _missing(EXCHANGE)
    at_folder = _read(folder)
    if at_folder is None:
        return not_checkable, _rights_reason(folder)
    rights = _joined(at_folder)
    original = _joined(at_memory, folder_alone=True)
    found = area_overlap.compared(rights, original)
    # By the entries alone, a refusal can hit a reader of the same folder. So with the same entered
    # at both it counts only for those who get in here past a refusal, or whose refusal here does
    # not reach below.
    below = _joined(at_memory)
    gets_in = any(access_rights.covered(one, rights) for one in found.uncovered) or any(
        access_rights.refused(one, rights) or access_rights.refused(one, below)
        for one in found.not_refused
    )
    same = area_overlap.same_entered(_joined(at_folder, folder_alone=True), original)
    if found.violated and (gets_in or not same):
        reason = " ".join(filter(None, (_leak(found, "exchange."), _doubts(found, "exchange."))))
        above = access_rights.closed_above(folder)
        if above is not None:
            reason = _text("reason.exchange.closed_above", reason=reason, above=above)
            return not_checkable, reason
        return permissions_text.Verdict.VIOLATION, reason
    if found.doubts:
        return not_checkable, _doubts(found, "exchange.")
    above = access_rights.closed_above(memory) if rights.readers else None
    # A folder above both stops the same people at both.
    if above is not None and not Path(_resolved(folder)).is_relative_to(above):
        reason = _opened_by(rights)
        return not_checkable, _text("reason.memory_closed_above", reason=reason, above=above)
    return permissions_text.Verdict.NOTHING, ""


def _open(
    number: int, one: Area, timings: list[permissions_text.Timing]
) -> Iterator[permissions_text.Entry]:
    folder = one.location.memory
    no_memory = _presence(folder) is False
    rights = None if no_memory else _all_rights(folder)
    memory = _Memory(rights, None if rights is None else access_rights.closed_above(folder))
    for volume in one.volumes:
        found = state(volume.path)
        begin = clock.monotonic()
        below: list[permissions_text.Entry] = []
        verdict = permissions_text.Verdict.NOT_CHECKABLE
        if not one.reads(volume):
            reason = _text("reason.no_source", type=volume.type)
        elif found[0] is not State.CONTENT:
            reason = _state_reason(found)
        elif rights is None and not no_memory:
            why = _rights_reason(folder)
            reason = f"{_text('reason.memory_rights', reason=why)} {_text('reason.not_single')}"
        else:
            top = access_rights.rights(volume.path)
            verdict, reason = _judged(memory, volume.path, top)
            if top is None and reason:
                reason += f" {_text('reason.not_single')}"
            else:
                if reason:
                    reason += f" {_text('reason.same_below')}"
                elif rights is not None and rights.readers:
                    above = access_rights.closed_above(volume.path)
                    if above is not None:
                        verdict = permissions_text.Verdict.NOT_CHECKABLE
                        reason = _text("reason.original_closed_above", above=above)
                below, folders = _tree(number, one, volume, memory, top)
                seconds = clock.monotonic() - begin
                timings.append(permissions_text.Timing(volume.path, folders, seconds))
            if no_memory:
                verdict = permissions_text.Verdict.NOT_CHECKABLE
                reason = f"{_text('reason.no_memory_yet')} {reason}"
        yield permissions_text.Entry(
            number,
            permissions_text.Question.OPEN,
            _volume_label(volume),
            volume.path,
            verdict,
            reason,
        )
        yield from below


def _all_rights(folder: Path) -> access_rights.Rights | None:
    """Who may open the folder or, by the rights passed on, the folders in it."""
    read = _read(folder)
    return None if read is None else _joined(read)


_Read = tuple[access_rights.Rights, access_rights.Rights]
"""The rights of a folder and those it passes on to the folders in it."""


def _read(folder: Path) -> _Read | None:
    own, inside = access_rights.rights(folder), access_rights.rights(folder, inside=True)
    return None if own is None or inside is None else (own, inside)


def _joined(read: _Read, *, folder_alone: bool = False) -> access_rights.Rights:
    """Who may open the folder or the folders in it. Refused is only who is refused in it too, if
    anyone gets further at all; with `folder_alone` also who is refused at the folder alone."""
    own, inside = read
    known = {reader.identity for reader in own.readers}
    more = tuple(reader for reader in inside.readers if reader.identity not in known)
    # A local file system under Linux passes nothing on: nobody gets past the folder itself.
    everyone_refused = folder_alone or not inside.readers
    denied = tuple(r for r in own.denied if everyone_refused or access_rights.refused(r, inside))
    late = []
    for reader in denied:
        by = [one for one in read if access_rights.refused(reader, one)]
        before = [access_rights.let_in_before(reader, one) for one in by]
        # With `folder_alone` this is what others are measured by: let in is who is so at both.
        late += [
            (first, reader)
            for first in dict.fromkeys(itertools.chain(*before))
            if not folder_alone or all(first in some for some in before)
        ]
    return access_rights.Rights(
        own.readers + more,
        denied,
        tuple(late),
        tuple(dict.fromkeys(own.names_only + inside.names_only)),
        tuple(dict.fromkeys(own.partly + inside.partly)),
        own.entries,
    )


def _judged(memory: _Memory, folder: Path, original: access_rights.Rights | None) -> Result:
    """The result for a folder with these rights; without a memory, who may open it."""
    if original is None:
        if memory.rights is not None and not memory.rights.readers:
            return permissions_text.Verdict.NOTHING, ""  # Nobody else gets in, whoever may here.
        return permissions_text.Verdict.NOT_CHECKABLE, _rights_reason(folder)
    if memory.rights is None:
        return permissions_text.Verdict.CHANGED, _opened_by(original)
    found = area_overlap.compared(memory.rights, original)
    reason = " ".join(filter(None, (_leak(found), _doubts(found))))
    if not found.violated:
        doubtful = permissions_text.Verdict.NOT_CHECKABLE
        return doubtful if found.doubts else permissions_text.Verdict.NOTHING, reason
    if memory.closed_above is not None:
        reason = _text("reason.memory_closed_above", above=memory.closed_above, reason=reason)
        return permissions_text.Verdict.NOT_CHECKABLE, reason
    return permissions_text.Verdict.VIOLATION, reason


def _opened_by(rights: access_rights.Rights) -> str:
    """By name, so that folders with the same readers come together."""
    readers, denied = (
        _names(sorted(some, key=lambda one: one.name)) for some in (rights.readers, rights.denied)
    )
    texts = [_text("reason.opened_by", who=readers) if readers else _text("reason.opened_by_none")]
    if denied:
        texts.append(_text("reason.refused_here", who=denied))
    return " ".join(texts)


def _leak(found: area_overlap.Comparison, of: str = "") -> str:
    """`of`: "exchange." for the sentences about the exchange folder against the memory."""
    texts = []
    if found.uncovered:
        texts.append(_text(f"reason.{of}uncovered", who=_names(found.uncovered)))
        # Not at the exchange folder: the entry would belong to the memory, not to the original.
        if not of and any(map(access_rights.nameless_account, found.uncovered)):
            texts.append(_text("reason.unknown_account"))
    if found.not_refused:
        texts.append(_text(f"reason.{of}not_refused", who=_names(found.not_refused)))
    return " ".join(texts)


def _doubts(found: area_overlap.Comparison, of: str = "") -> str:
    texts = []
    for kind in dict.fromkeys(kind for kind, _ in found.doubts):
        # The sentence about the owner names neither of the two folders.
        about = "" if kind is area_overlap.Doubt.OWNER else of
        who = _names([reader for doubt, reader in found.doubts if doubt is kind])
        texts.append(_text(f"reason.{about}doubt.{kind.value}", who=who))
    return " ".join(texts)


def _tree(
    number: int,
    one: Area,
    volume: locations.Volume,
    memory: _Memory,
    top: access_rights.Rights | None,
) -> tuple[list[permissions_text.Entry], int]:
    """The folders below a volume that are not "nothing found", and how many were looked at.
    Judged is every folder whose rights differ from those of the nearest folder above whose rights
    are known, at the top `top`; the search goes on below it. A folder the scan user cannot open is
    no violation, for it is not read in."""
    checker = name_rule.checker(volume.type, volume.path, one.sources, one.blocklist(volume))
    results: dict[Path, Result] = {}
    targets: dict[Path, str] = {}
    known = {str(volume.path): top}
    looked_at = 1  # the volume itself

    def only_by_list(rights: access_rights.Rights, above: access_rights.Rights) -> bool:
        """Whether the folder above is fine only by having the access list of the memory, and this
        one has another: then the same readers do not mean the same result."""
        listed = () if memory.rights is None else memory.rights.entries
        return bool(listed) and above.entries == listed != rights.entries

    def leave_out(folder: name_rule.FolderImage) -> bool:
        nonlocal looked_at
        if checker is not None and checker(folder):
            return True
        looked_at += 1
        path = Path(folder.path)
        above, rights = known[str(path.parent)], access_rights.rights(path)
        if (
            rights is not None
            and above is not None
            and not only_by_list(rights, above)
            and not area_overlap.differs(rights, above)
        ):
            known[str(path)] = above  # Most folders inherit: one object for all of them.
            return False
        known[str(path)] = above if rights is None else rights
        verdict, reason = _judged(memory, path, rights)
        if verdict is permissions_text.Verdict.NOTHING:
            return False
        if state(path)[0] is State.REFUSED:
            results[path] = (permissions_text.Verdict.NOT_READ, _text("reason.closed_folder"))
            return True
        results[path] = (verdict, reason)
        return False

    def not_entered(path: Path, reason: str) -> None:
        """Besides what was found at the folder itself, not instead of it."""
        verdict, before = results.get(path, (permissions_text.Verdict.NOT_CHECKABLE, ""))
        if verdict is permissions_text.Verdict.NOT_CHECKABLE:
            before = ""
        results[path] = (verdict, f"{before} {reason}".strip())

    try:
        for entry in file_store.names(volume.path, excluded=leave_out):
            if not entry.reason:
                continue
            path = volume.path / entry.rel_path
            if entry.reason == file_store.JUNCTION:
                targets[path] = _resolved(path)
                not_entered(path, _text("reason.junction"))
            elif state(path)[0] is State.REFUSED:
                results[path] = (permissions_text.Verdict.NOT_READ, _text("reason.closed_folder"))
            else:
                not_entered(path, _text("reason.error", reason=entry.reason))
    except domain.Environment as error:
        not_entered(
            volume.path, _text("reason.error", reason=log.error_text(error.__cause__ or error))
        )
    label = _text("label.folder")
    entries = [
        permissions_text.Entry(
            number,
            permissions_text.Question.OPEN,
            label,
            path,
            verdict,
            reason,
            below=True,
            target=targets.get(path, ""),
        )
        for path, (verdict, reason) in results.items()
    ]
    return entries, looked_at
