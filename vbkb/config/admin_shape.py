"""Shape of the admin interface: the check of its page descriptions (`domain.AdminPage`) and the
simple page for an add-on that brings none.

A page only says which setting stands where; type, limits and defaults stay in the registry. The
core and every add-on use the same text keys:

- `admin.group.<group>` (core only)
- `admin.page.<page>.title` / `.intro`; with `into` they are the name and the sentence of the
  choice, and `problems` does not demand them
- `admin.section.<page>.<section>.title` / `.text`
- `admin.label.<key>`; for an object list also `admin.label.<key>.<field>`, for a list inside a
  list `admin.label.<key>.<field>.<field>`. A part that contains itself (`subfields`) reuses the
  names of its first occurrence.
- `admin.row.<page>.<section>.<row>` and `admin.column.<page>.<section>.<column>` for a table; its
  fields are named by row and column and need no label.
- `admin.secret.<name>` for a secret of a section, the name in lower case
- `admin.unit.<key>`, voluntary and therefore not checked

`<page>` is always the `name` of the page itself, also with `into`.

`problems` serves two calls, told apart by `entries`:

- **Core:** the entries of the registry (a mapping). Every one of them must be on a page, and the
  groups need their text.
- **One add-on alone:** its `domain.AddonSettings`. Only these must be on its page, except the
  hidden ones; the entries of the registry do not know `hidden`. What the core supplies is not
  demanded from the add-on.

Which secrets exist is not known here; an unknown one is not reported.

In both calls a condition may name any core setting, and `into` any page in `CORE_PAGES`. The
pages themselves are higher up (`cli`), so only their names are here.
"""

from collections.abc import Iterable, Mapping

from vbkb import domain
from vbkb.config import registry

GROUPS = ("operation", "reading", "dossiers", "on_the_road", "support", "system")

# Names of the core pages, the targets for `AdminPage.into`.
CORE_PAGES = (
    "times",
    "waking",
    "ai",
    "quota",
    "faults",
    "sources",
    "reading",
    "deep_scan",
    "dossier",
    "facts",
    "notices",
    "company",
    "machine",
    "modules",
    "backups",
)

# The simple page stands behind the described ones of its group.
_FALLBACK_GROUP = "system"
_FALLBACK_ORDER = 1000
_FALLBACK_SECTION = "settings"


def problems(
    pages: Iterable[domain.AdminPage],
    entries: Mapping[str, registry.Entry] | Iterable[domain.AddonSettings],
    texts: Mapping[str, str],
) -> tuple[str, ...]:
    """What is wrong with the pages, one message each; empty means in order.

    `entries` are the settings that the pages must show: the entries of the registry for the
    core, or the settings of one add-on (see the head of the module). `texts` are the texts of
    one language; those of a page (`AdminPage.texts`) fill what is missing there.
    """
    pages = tuple(pages)
    core = isinstance(entries, Mapping)
    if core:
        names = {key: _core_names(key, entry) for key, entry in entries.items()}
        optional = frozenset()
    else:
        settings = tuple(entries)
        names = {s.key: _addon_names(s) for s in settings}
        optional = frozenset(s.key for s in settings if s.hidden)
        entries = {s.key: s for s in settings}
    free = frozenset(
        key
        for key, entry in entries.items()
        if entry.type == registry.Type.TEXT and not entry.selection
    )

    found: list[str] = []
    places: dict[str, list[str]] = {}
    secrets: dict[str, list[str]] = {}
    for page in pages:
        found += _place(page)
        needed = _page_texts(page, with_group=core)
        for section in page.sections:
            place = f"{page.name}/{section.name}"
            found += _section(place, section, names, free)
            needed += _section_texts(page, section, names)
            for field in section.fields:
                places.setdefault(field.key, []).append(place)
            for secret in section.secrets:
                secrets.setdefault(secret, []).append(place)
        known = {**page.texts, **texts}
        found += [f"missing text {key}" for key in needed if not known.get(key, "").strip()]
    found += [
        f"{kind} {name} is on the pages more than once: {', '.join(where)}"
        for kind, named in (("setting", places), ("secret", secrets))
        for name, where in named.items()
        if len(where) > 1
    ]
    found += [
        f"setting {key} is on no page" for key in names if key not in places and key not in optional
    ]
    return tuple(dict.fromkeys(found))


def fallback(name: str, settings: Iterable[domain.AddonSettings]) -> domain.AdminPage:
    """The simple page of an add-on without a description: one section with all its settings,
    the hidden ones only in the advanced view.

    It is named by the technical names. The introductions are empty: nobody has written any, but
    their keys exist, so that looking them up never fails.
    """
    settings = tuple(settings)
    section = f"admin.section.{name}.{_FALLBACK_SECTION}"
    texts = {
        f"admin.page.{name}.title": name,
        f"admin.page.{name}.intro": "",
        f"{section}.title": name,
        f"{section}.text": "",
    }
    for setting in settings:
        texts[f"admin.label.{setting.key}"] = setting.key
        texts |= {f"admin.label.{setting.key}.{f.key}": f.key for f in setting.fields}
    return domain.AdminPage(
        name=name,
        group=_FALLBACK_GROUP,
        order=_FALLBACK_ORDER,
        sections=(
            domain.AdminSection(
                name=_FALLBACK_SECTION,
                fields=tuple(domain.AdminField(key=s.key, advanced=s.hidden) for s in settings),
            ),
        ),
        texts=texts,
    )


def _place(page: domain.AdminPage) -> list[str]:
    """Whether the page has a known place: a core page it is appended to, or a group."""
    if page.into:
        if page.into in CORE_PAGES:
            return []
        return [f"{page.name}: unknown core page {page.into!r} (into)"]
    if page.group in GROUPS:
        return []
    return [f"{page.name}: unknown group {page.group!r}"]


def _section(
    place: str,
    section: domain.AdminSection,
    names: Mapping[str, tuple[str, ...]],
    free: frozenset[str],
) -> list[str]:
    """Unknown settings, suggestions for one that is not `free` text, a condition on an unknown
    one, a table that does not work out."""
    found = [f"{place}: unknown setting {f.key}" for f in section.fields if f.key not in names]
    found += [
        f"{place}: suggestions for {f.key}, which is not free text"
        for f in section.fields
        if f.suggestions and f.key in names and f.key not in free
    ]
    if section.condition is not None:
        key = section.condition[0]
        if key not in names and key not in registry.ENTRIES:
            found.append(f"{place}: condition on unknown setting {key}")
    rows, columns, fields = len(section.rows), len(section.columns), len(section.fields)
    if (rows or columns) and (not rows or not columns or fields != rows * columns):
        found.append(f"{place}: table with {fields} fields instead of {rows} x {columns}")
    return found


def _page_texts(page: domain.AdminPage, *, with_group: bool) -> list[str]:
    if page.into:
        return []
    needed = [f"admin.page.{page.name}.title", f"admin.page.{page.name}.intro"]
    if with_group and page.group in GROUPS:
        needed.append(f"admin.group.{page.group}")
    return needed


def _section_texts(
    page: domain.AdminPage, section: domain.AdminSection, names: Mapping[str, tuple[str, ...]]
) -> list[str]:
    """The text keys of a section and its known settings."""
    place = f"{page.name}.{section.name}"
    needed = [f"admin.section.{place}.title", f"admin.section.{place}.text"]
    needed += [f"admin.row.{place}.{row}" for row in section.rows]
    needed += [f"admin.column.{place}.{column}" for column in section.columns]
    table = bool(section.rows and section.columns)
    for field in section.fields:
        # The first name is that of the setting itself; in a table row and column replace it.
        labels = names.get(field.key, ())[1 if table else 0 :]
        needed += [f"admin.label.{label}" for label in labels]
    needed += [f"admin.secret.{secret.lower()}" for secret in section.secrets]
    return needed


def _addon_names(setting: domain.AddonSettings) -> tuple[str, ...]:
    """The setting and, for an object list, its fields (an add-on has no list inside a list)."""
    return (setting.key, *(f"{setting.key}.{f.key}" for f in setting.fields))


def _core_names(key: str, entry: registry.Entry, above: tuple[str, ...] = ()) -> tuple[str, ...]:
    """The setting and, for an object list, its fields down to the repetition of a part."""
    if entry.type != registry.Type.OBJECT or entry.part in above:
        return (key,)
    if entry.part is not None:
        above = (*above, entry.part)
    below = (_core_names(f"{key}.{n}", f, above) for n, f in registry.fields(entry).items())
    return (key, *(name for part in below for name in part))
