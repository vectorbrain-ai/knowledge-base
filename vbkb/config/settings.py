"""Settings of a process: the three locations at start, everything else once per round.

`start` reads the config once and fixes memory, work folder and log folder; they hold until
the process restarts. `round` reads the config anew at the start of each round and returns a
state that holds for the whole round, even if the file changes meanwhile. If the config is
missing or broken, the start or the round is impossible.
"""

import copy
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import catalog, log
from vbkb.config import load

LOCATIONS = ("machine.memory", "machine.work_dir", "machine.log_folder")

_log = log.logger(__name__)


@dataclass(frozen=True)
class Start:
    """What is fixed at start: the location of the config and the three locations."""

    config: Path
    memory: Path
    work_dir: Path
    log_folder: Path


@dataclass(frozen=True)
class Settings:
    """State of the config for a round; the three locations are those from the start.

    Values exist only as a copy via `value`, so nobody changes the state of the round.
    """

    start: Start
    _values: Mapping[str, Any] = field(repr=False)
    warnings: tuple[str, ...] = ()

    def value(self, key: str) -> Any:
        """Value of a key from the registry plus the passed add-on keys; an unknown one is a
        programming error."""
        if key not in self._values:
            raise KeyError(f"not in the config register: {key}")
        return copy.deepcopy(self._values[key])

    def enabled(self, features: str) -> bool:
        """Whether the feature is switched on; an unknown feature is a programming error."""
        return self.value(f"features.{features}.enabled")

    def with_tag(self, key: str) -> str:
        """Text value in which `{tag}` is replaced by `company.tag` (skill names)."""
        return self.value(key).replace("{tag}", self.value("company.tag"))

    def value_lists(self) -> dict[str, list[str]]:
        """The value lists of the dossier as name → allowed terms."""
        return {items["name"]: items["values"] for items in self.value("dossier.value_lists")}

    def sources(self) -> list[dict[str, Any]]:
        """The sources by rank (`order`), with equal rank as in the file."""
        return sorted(self.value("storage.sources"), key=lambda source: source["order"])

    def source(self, kind: str) -> dict[str, Any] | None:
        """The source of a case type; none if the type does not exist."""
        return next((q for q in self.value("storage.sources") if q["type"] == kind), None)

    def worker(self) -> int:
        """Concurrent readers when ingesting; 0 or less means all cores (at least 1)."""
        count = self.value("machine.worker")
        return count if count > 0 else max(1, os.cpu_count() or 1)

    def worker_depth(self) -> int:
        """Concurrent readers in the deep scan; 0 or less means as when ingesting."""
        count = self.value("machine.worker_depth")
        return count if count > 0 else self.worker()


def start(config: str | os.PathLike[str]) -> Start:
    """Reads the config and fixes the three locations; if one is missing, the run is impossible.

    On the side it sets the language of the config (`language`) for the whole process
    (`catalog.use`) — the only state of the display texts."""
    file = Path(config)
    values = load.load(file).values
    catalog.use(values["language"])
    locations = {}
    for name in LOCATIONS:
        text = values[name]
        hint = " Run data never sits next to the code." if name == "machine.work_dir" else ""
        if not text:
            raise domain.RunImpossible(
                f"{name} in the config ({file}) is not set — enter it and verify with "
                f"`vbkb check`.{hint}"
            )
        path = Path(text)
        if not path.is_absolute():
            raise domain.RunImpossible(
                f"{name} in the config ({file}) is not a full path: {text} — "
                f"enter it with a drive or root and verify with `vbkb check`.{hint}"
            )
        locations[name.removeprefix("machine.")] = path
    return Start(config=file, **locations)


def for_round(start: Start, *, addons: Iterable[domain.AddonSettings] = ()) -> Settings:
    """Reads the config for a round; warnings go to the log of the process.

    `addons`: the keys that switched-on add-ons and the chosen AI connector bring; only they
    hold in this round and are checked like those of the core.
    """
    loaded = load.load(start.config, addons=addons)
    for warning in loaded.warnings:
        _log.warning("Config %s: %s", start.config, warning)
    values = dict(loaded.values)
    for name in LOCATIONS:
        values[name] = str(getattr(start, name.removeprefix("machine.")))
    return Settings(start=start, _values=values, warnings=loaded.warnings)
