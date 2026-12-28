"""Folder directory: all folders of the volumes, for the search at the workstation and for
filing on the road.

At the end of the sweep the directory is built entirely anew and written straight into memory
(atomically, only if the content changed); if the building block is off, it is removed. Per
volume all **folders** (no files) are there — down to the recognized case, not further below.
Free and unrecognized folders stand down to `features.folder_directory.depth` levels; below an
unrecognized folder one with a number in its name counts as recognized at any depth, below a
free folder none does. Collection folders are there with all years (`starting_at_year` does not
apply here). Locked and excluded folders are missing together with everything below. The paths
use `/`.

A folder to which access is denied is there without anything below it. If a volume is not
reachable, or a folder in it cannot be read for any other reason, the old directory stays.
"""

import dataclasses
import enum

from vbkb import domain
from vbkb.base import log
from vbkb.config import locations, settings
from vbkb.rules import name_rule
from vbkb.storage import file_store, web_folder

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


class Outcome(enum.StrEnum):
    """What happened to the directory."""

    WRITTEN = "written"
    UNCHANGED = "unchanged"
    REMOVE = "remove"  # building block off, there was a directory
    DISABLED = "disabled"  # building block off, there was none
    UNREACHABLE = "unreachable"  # a volume is missing: the old directory stays


def maintain(round_: settings.Settings) -> Outcome:
    """Writes the directory anew or removes it, depending on the building block."""
    memory = round_.start.memory
    if not round_.enabled("folder_directory"):
        return Outcome.REMOVE if web_folder.folder_directory_remove(memory) else Outcome.DISABLED
    location = locations.compose(round_)
    rules = round_.value("storage.sources")
    blocklist = round_.value("storage.blocklist")
    depth = round_.value("features.folder_directory.depth")
    volumes: list[tuple[str, str]] = []
    entries: list[tuple[str, str]] = []
    try:
        for source in location.sources:
            rule = name_rule.source_from(rules, source.type)
            if rule is None:
                continue
            for volume in source.volumes:
                # The source of the free folders also names the case volumes that hold some.
                if volume.type != source.type:
                    continue
                volumes.append((volume.type, str(volume.path)))
                walk = _Walk(
                    type=volume.type,
                    rule=rule,
                    depth=depth,
                    checker=name_rule.checker(volume.type, volume.path, rules, blocklist),
                )
                for folder in file_store.subfolder(volume.path):
                    walk.folder(folder, folder.name, 1, _between(folder.name, rule), True)
                entries += walk.entries
    except domain.Environment as error:
        _log.warning(
            "Folder directory not rewritten: %s — the old one stays.",
            log.error_text(error),
        )
        return Outcome.UNREACHABLE
    written = web_folder.folder_directory_write(memory, volumes, entries)
    return Outcome.WRITTEN if written else Outcome.UNCHANGED


def _between(name: str, rule: name_rule.Source) -> int:
    """How many levels a collection folder is still walked through until candidates appear;
    otherwise 0."""
    collect = name_rule.collection_folder(name, rule)
    return 0 if collect is None else collect.depth


@dataclasses.dataclass
class _Walk:
    """The walk through a volume; collects the entries (type, path)."""

    type: str
    rule: name_rule.Source
    depth: int
    checker: name_rule.Checker | None
    entries: list[tuple[str, str]] = dataclasses.field(default_factory=list)

    def folder(
        self,
        folder: file_store.Folder,
        rel_path: str,
        layer: int,
        between: int,
        structure: bool,
    ) -> None:
        """A folder. `between` > 0: level of a collection folder, the cases lie below it.
        `structure`: the folder lies in the structure of the source (volume, collection folder),
        not below a free or unrecognized folder."""
        if self.checker is not None and self.checker(folder):
            return
        self.entries.append((self.type, rel_path))
        if between > 0:
            self._under(folder, rel_path, layer, between - 1, structure)
            return
        if self._detect(folder.name, structure):
            return
        if layer < self.depth:
            self._under(folder, rel_path, layer, 0, False)

    def _under(
        self, folder: file_store.Folder, rel_path: str, layer: int, between: int, structure: bool
    ) -> None:
        try:
            below = file_store.subfolder(folder.path)
        except domain.Environment as error:
            cause = error.__cause__
            # Windows raises PermissionError for device errors too (e.g. 21, not ready); only
            # 5 is "access denied". Elsewhere there is no `winerror`.
            if not (
                isinstance(cause, PermissionError) and getattr(cause, "winerror", None) in (None, 5)
            ):
                raise
            _log.warning("Folder directory without what lies below: %s", log.error_text(error))
            return
        for under in below:
            self.folder(under, f"{rel_path}/{under.name}", layer + 1, between, structure)

    def _detect(self, name: str, structure: bool) -> bool:
        if structure:
            return name_rule.classify(name, self.rule) is name_rule.Verdict.CASE
        if self.rule["only_text"] or self.rule["without_number"] == "general":
            return False  # below a free folder nothing is a case
        return name_rule.split(name, [self.rule], self.type).number is not None
