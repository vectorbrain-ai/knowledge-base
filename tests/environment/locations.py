"""Fresh locations per test: memory, work directory, log folder, file store, config.

Everything lies under one test folder (usually `tmp_path`). The config is a file in that
folder; whoever needs it gets its location as an argument (`locations.config`), never through
an environment variable. The keys are those of the config (`machine.*`,
`storage.sources`).
"""

import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

# File and folder time of the example cases (fixed, so that every run sees the same).
EXAMPLE_TIME = datetime(2030, 3, 4, 10, 20, 30)

# One volume per case type; name of the folder on the file store.
VOLUMES = {"Projekt": "Projekte", "Angebot": "Angebote"}

NUMBER_PATTERN = r"^(?P<number>\d{4,5})_(?P<name>.+)$"

# (type, folder name, {path in the case: content})
EXAMPLE_CASES: tuple[tuple[str, str, dict[str, str | bytes]], ...] = (
    (
        "Projekt",
        "1370_Halle_Nord",
        {
            "Angebot.txt": "Angebot für die Halle Nord.\nSumme: 12.500 EUR\n",
            "Plaene/Grundriss EG.txt": "Grundriss Erdgeschoss, Maßstab 1:100\n",
            "Plaene/Schnitt A-A.txt": "Schnitt A-A\n",
            "Schriftverkehr/Brief Auftraggeber.txt": "Sehr geehrte Damen und Herren,\n",
        },
    ),
    (
        "Projekt",
        "1371_Kita_Sonnenweg",
        {
            "Leistungsverzeichnis.txt": "Pos. 1 Einrichtung\n",
            "Fotos/Einsatzort 01.bin": b"\x89PNG\r\n\x1a\n\x00\x00",
        },
    ),
    (
        "Projekt",
        "Vorlagen",
        {"Briefkopf.txt": "Ordner ohne Nummer\n"},
    ),
    (
        "Angebot",
        "25001_Anfrage_Brueckenlager",
        {"Anfrage.txt": "Anfrage Austausch Brückenlager\n"},
    ),
)


def as_bytes(content: str | bytes) -> bytes:
    return content.encode("utf-8") if isinstance(content, str) else content


def time_set(path: Path, time: datetime) -> None:
    """Sets access and modification time of a file or folder."""
    seconds = time.timestamp()
    os.utime(path, (seconds, seconds))


def _mix(base: dict[str, Any], change: dict[str, Any]) -> dict[str, Any]:
    """Objects field by field, everything else (lists too) replaced."""
    result = dict(base)
    for key, value in change.items():
        old = result.get(key)
        if isinstance(old, dict) and isinstance(value, dict):
            result[key] = _mix(old, value)
        else:
            result[key] = value
    return result


@dataclass
class Locations:
    root: Path
    memory: Path
    work_dir: Path
    log_folder: Path
    file_store: Path
    config: Path
    types: tuple[str, ...] = field(default=tuple(VOLUMES))

    def volume(self, kind: str) -> Path:
        return self.file_store / VOLUMES[kind]

    def config_read(self) -> dict[str, Any]:
        return json.loads(self.config.read_text(encoding="utf-8"))

    def config_write(self, values: dict[str, Any]) -> None:
        text = json.dumps(values, ensure_ascii=False, indent=2) + "\n"
        self.config.write_text(text, encoding="utf-8")

    def config_change(self, change: dict[str, Any]) -> None:
        self.config_write(_mix(self.config_read(), change))

    def config_raw(self, text: str | None) -> None:
        """Writes the file literally (broken, empty …); `None` removes it."""
        if text is None:
            self.config.unlink()
        else:
            self.config.write_text(text, encoding="utf-8")

    def case_create(
        self,
        kind: str,
        folder_name: str,
        files: dict[str, str | bytes],
        *,
        time: datetime = EXAMPLE_TIME,
    ) -> Path:
        """Creates a case on the volume of the type; all times = `time`."""
        case = self.volume(kind) / folder_name
        case.mkdir(parents=True)
        for rel_path, content in files.items():
            file = case / rel_path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(as_bytes(content))
        for path in sorted(case.rglob("*"), key=lambda p: len(p.parts), reverse=True):
            time_set(path, time)
        time_set(case, time)
        return case


# A German page shape as in the config of a German company; tests that expect German titles
# set it explicitly (the default in the registry is English).
GERMAN_PAGE = [
    {"title": "Bearbeitung durch den Scan-Rechner", "source": "script", "script": "edit"},
    {
        "title": "A. Eckdaten",
        "source": "ai",
        "snippet": [
            {
                "part": "key_figures",
                "instruction": "Bezeichnung, Ort und wichtige Termine des Vorgangs.",
                "fields": [
                    {"name": "label", "type": "text", "caption": "Bezeichnung"},
                    {"name": "location", "type": "text", "caption": "Ort"},
                    {"name": "appointments", "type": "texts", "caption": "Termine"},
                ],
            }
        ],
    },
    {
        "title": "B. Worum es geht",
        "source": "ai",
        "snippet": [
            {
                "part": "about_what",
                "instruction": "Worum es in diesem Vorgang geht, in wenigen Sätzen.",
                "fields": [{"name": "description", "type": "text"}],
            }
        ],
    },
    {
        "title": "C. Beteiligte",
        "source": "ai",
        "snippet": [
            {
                "part": "parties",
                "instruction": "Wer am Vorgang beteiligt ist, mit Rolle und Firma.",
                "fields": [
                    {
                        "name": "parties",
                        "type": "entries",
                        "subfields": [
                            {"name": "role", "type": "value", "value_list": "roles"},
                            {"name": "company", "type": "text"},
                        ],
                    }
                ],
                "update": False,
            }
        ],
    },
    {"title": "D. Datei- & Ordner-Inventar", "source": "script", "script": "inventory"},
    {
        "title": "E. Status / Offene Punkte",
        "source": "ai",
        "snippet": [
            {
                "part": "status",
                "instruction": "Wo der Vorgang steht und was offen ist.",
                "fields": [
                    {"name": "status", "type": "text", "caption": "Status"},
                    {"name": "open_ones_points", "type": "texts", "caption": "Offene Punkte"},
                ],
            }
        ],
    },
    {
        "title": "F. Verknüpfungen",
        "source": "ai",
        "snippet": [
            {
                "part": "links",
                "instruction": "Andere Vorgänge, die mit diesem zusammenhängen, und warum.",
                "fields": [
                    {
                        "name": "links",
                        "type": "entries",
                        "subfields": [
                            {"name": "case", "type": "case"},
                            {"name": "identifier", "type": "text"},
                            {"name": "reason", "type": "text"},
                        ],
                    }
                ],
            }
        ],
        "links": True,
    },
    {"title": "Weiteres", "source": "script", "script": "further"},
]

# German fields of the parties (`features.parties.fields`), to be set explicitly as above.
GERMAN_PARTY_FIELDS = [
    {
        "name": "role",
        "type": "values",
        "value_list": "roles",
        "instruction": "Rolle(n) am Vorgang.",
        "caption": "Rolle",
    },
    {
        "name": "company",
        "type": "text",
        "instruction": "Name der Firma oder Person.",
        "caption": "Firma",
    },
]


def reason_config(locations: Locations) -> dict[str, Any]:
    return {
        "language": "de",
        "machine": {
            "memory": str(locations.memory),
            "work_dir": str(locations.work_dir),
            "log_folder": str(locations.log_folder),
            "volumes": [
                {"type": kind, "path": str(locations.volume(kind))} for kind in locations.types
            ],
        },
        "storage": {
            "sources": [
                {"type": kind, "number_pattern": NUMBER_PATTERN, "name_underscores": True}
                for kind in locations.types
            ],
        },
    }


def fresh_locations(
    root: Path,
    *,
    config: dict[str, Any] | None = None,
    example: bool = True,
) -> Locations:
    """Creates all locations anew under `root` and writes the config with them.

    `config` is merged field by field over the base config.
    """
    root.mkdir(parents=True, exist_ok=True)
    locations = Locations(
        root=root,
        memory=root / "memory",
        work_dir=root / "work_dir",
        log_folder=root / "log",
        file_store=root / "file_store",
        config=root / "konfiguration" / "config.json",
    )
    for folder in (locations.memory, locations.work_dir, locations.log_folder):
        folder.mkdir()
    for kind in locations.types:
        locations.volume(kind).mkdir(parents=True)
    locations.config.parent.mkdir()
    locations.config_write(_mix(reason_config(locations), config or {}))
    if example:
        for kind, folder_name, files in EXAMPLE_CASES:
            locations.case_create(kind, folder_name, files)
    for kind in locations.types:
        # A volume without any folder counts as not mounted (start check): one placeholder.
        if not any(locations.volume(kind).iterdir()):
            (locations.volume(kind) / "_volume_marker").mkdir()
    return locations
