"""Locations of a round: the three locations from the start and the locations that follow from
the config.

The locations object carries only derived locations (inbox, volumes and dossier folders per
source), no copies of simple values: rules such as number pattern or prefix are read by every
place itself from the settings of the round. It is immutable, even if built from lists. The
files in these locations are known only to their owner in storage.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from vbkb import domain
from vbkb.config import settings

CONFIGURATION = "_Config"
INBOX = "_Requests"

_CODE_FOLDER = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Volume:
    """A volume on the file store: type per config, root, name (empty for the first)."""

    type: str
    path: Path
    name: str


@dataclass(frozen=True)
class Source:
    """Where the folders of a case type lie and where their dossiers go.

    `dossier_folder` is empty for the source of the folders without case (`only_text`): free
    folders have no dossier. Their `volumes` are their own and then those of the sources with
    `without_number: general`; their folders without number are free folders too.
    """

    type: str
    dossier_folder: Path | None
    volumes: tuple[Volume, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "volumes", tuple(self.volumes))

    @property
    def own_volumes(self) -> tuple[Volume, ...]:
        """The volumes of its own type, without those whose free folders it only takes along."""
        return tuple(volume for volume in self.volumes if volume.type == self.type)


@dataclass(frozen=True)
class Locations:
    """The locations of a round; `sources` in the order of the config."""

    config: Path
    memory: Path
    work_dir: Path
    log_folder: Path
    inbox: Path
    sources: tuple[Source, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "sources", tuple(self.sources))

    def source(self, kind: str) -> Source | None:
        """The source of a case type; none for an unknown type."""
        return next((source for source in self.sources if source.type == kind), None)

    def dossier_folder(self, kind: str) -> Path | None:
        """Folder of the dossiers of a type in the memory; none for free folders, unknown types."""
        source = self.source(kind)
        return source.dossier_folder if source else None

    def free_folder_source(self, volume: Volume) -> Source | None:
        """The source that reads the free folders of this volume, its own or that of `general`."""
        return next(
            (s for s in self.sources if s.dossier_folder is None and volume in s.volumes), None
        )

    def volume(self, path: Path) -> Volume | None:
        """The volume under which the path lies (with several the deepest); none if it lies under no
        volume of a source."""
        volumes = {vol.path: vol for source in self.sources for vol in source.volumes}
        fits = [vol for root, vol in volumes.items() if Path(path).is_relative_to(root)]
        return max(fits, key=lambda vol: len(vol.path.parts), default=None)


def config_default(code_folder: str | os.PathLike[str] | None = None) -> Path:
    """Usual location of the config: `<config folder>\\pipeline\\config.json` next to the code."""
    code = Path(code_folder) if code_folder is not None else _CODE_FOLDER
    return code.parent / CONFIGURATION / "pipeline" / "config.json"


def compose(round_: settings.Settings) -> Locations:
    """Derives the locations of the round; an empty or incomplete path makes the run impossible."""
    start = round_.start
    exchange = round_.value("machine.exchange")
    inbox = _full_path(start, "machine.exchange", exchange) if exchange else start.memory / INBOX
    volumes = [
        Volume(
            type=entry["type"],
            path=_full_path(start, f"machine.volumes[{number}].path", entry["path"]),
            name=entry["name"],
        )
        for number, entry in enumerate(round_.value("machine.volumes"))
    ]
    rules = round_.value("storage.sources")
    free_folder_from = [
        volume
        for rule in rules
        if rule["without_number"] == "general" and not rule["only_text"]
        for volume in volumes
        if volume.type == rule["type"]
    ]
    sources = []
    for rule in rules:
        own = [volume for volume in volumes if volume.type == rule["type"]]
        if rule["only_text"]:
            sources.append(
                Source(type=rule["type"], dossier_folder=None, volumes=own + free_folder_from)
            )
        else:
            folder = start.memory / (rule["dossier_folder"] or rule["type"])
            sources.append(Source(type=rule["type"], dossier_folder=folder, volumes=own))
    return Locations(
        config=start.config,
        memory=start.memory,
        work_dir=start.work_dir,
        log_folder=start.log_folder,
        inbox=inbox,
        sources=sources,
    )


def _full_path(start: settings.Start, name: str, text: str) -> Path:
    path = Path(text)
    if not text or not path.is_absolute():
        raise domain.RunImpossible(
            f"{name} in the config ({start.config}) is not a full path: "
            f"“{text}” — enter it with a drive or root and verify with `vbkb check`."
        )
    return path
