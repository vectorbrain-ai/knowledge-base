"""Layer 10 — add-ons: above the core, may use it; the core never imports from here.

**Further add-on folders in a fresh process:** `VBKB_ADDON_PATHS` (absolute folders, separated by
`os.pathsep`) extends the search path of this package when it is imported, so a daemon started
as `python -m vbkb.addons.<name>` finds its module before it reads any config. The tick sets the
variable from the valid folders of `features.addon_paths` (`flows.tick`); every reading of the
config sets the search path again (`config.module_directory`), to the same folders for the same
config. Entries that are relative, name no folder or are already on the path are left out
silently; `vbkb check` reports them.
"""

import os
from collections.abc import Sequence
from pathlib import Path


def search_path(path: Sequence[str], value: str | None) -> list[str]:
    """`path` followed by the absolute, existing folders of `value` (separated by `os.pathsep`),
    resolved, each once and none already in `path`."""
    seen = {Path(entry).resolve() for entry in path}
    result = list(path)
    for entry in (value or "").split(os.pathsep):
        folder = Path(entry)
        if not entry or not folder.is_absolute() or not folder.is_dir():
            continue
        folder = folder.resolve()
        if folder not in seen:
            seen.add(folder)
            result.append(str(folder))
    return result


# The name is `config.module_directory.PATHS_VARIABLE`; the core never imports from here.
__path__ = search_path(__path__, os.environ.get("VBKB_ADDON_PATHS"))
