"""Add-ons from extra folders (`features.addon_paths`), as far as the core tests need to know
them: their names and their rules for the import check.

The rules come from the Python file named in the environment variable `VBKB_EXTRA_ADDON_RULES`
(absolute path). Without the variable everything here is empty, and the core tests check only the
add-ons of this code folder. A named file that does not exist stops the run instead of checking
nothing.

`addon_folders()` names the folders the add-ons come from (own folder, then those of
`VBKB_ADDON_PATHS`), so the scans of the core tests reach add-ons from extra folders too.
"""

import importlib.util
import os
from pathlib import Path

import vbkb.addons

VARIABLE = "VBKB_EXTRA_ADDON_RULES"
# The name is `config.module_directory.PATHS_VARIABLE`.
PATHS_VARIABLE = "VBKB_ADDON_PATHS"


def _load(named: str):
    path = Path(named)
    if not path.is_file():
        raise FileNotFoundError(f"{VARIABLE} names a rules file that does not exist: {path}")
    spec = importlib.util.spec_from_file_location("vbkb_extra_addon_rules", path)
    rules = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rules)
    return rules


_named = os.environ.get(VARIABLE)
_rules = _load(_named) if _named else None

ADDONS: frozenset[str] = _rules.ADDONS if _rules else frozenset()
NOT_ENGLISH: frozenset[str] = _rules.NOT_ENGLISH if _rules else frozenset()
ADDON_RELEASE: dict[str, frozenset[str]] = _rules.ADDON_RELEASE if _rules else {}
ONLY_FROM: dict[str, frozenset[str]] = _rules.ONLY_FROM if _rules else {}
LEDGER_WRITER: frozenset[str] = _rules.LEDGER_WRITER if _rules else frozenset()


def addon_folders() -> tuple[Path, ...]:
    """The folders the add-ons come from, as `vbkb.addons` builds its search path on import: the
    own folder first, then the valid extra folders of `VBKB_ADDON_PATHS`, each once. Read from the
    variable, not from `vbkb.addons.__path__`: reading a config without `features.addon_paths`
    sets that back to the own folder."""
    own = Path(vbkb.addons.__file__).resolve().parent
    value = os.environ.get(PATHS_VARIABLE)
    return tuple(Path(entry).resolve() for entry in vbkb.addons.search_path([str(own)], value))
