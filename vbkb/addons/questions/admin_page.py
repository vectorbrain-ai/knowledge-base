"""The administration page of the channels: HTML out, form values in — no input or output.

What the page shows comes in as `Channel` (built by `admin` from the module directory): the
settings of the channel add-on with their effective values and explanations, its secrets (only
whether they are set, never a value), which actions it offers and the remembered unknown
senders. Every field is generated from the settings of the add-on, so a new key there appears
here without a change.

No JavaScript; every action is a form with the start key. Field names in the form:
`v:<key>` a single value (with `s:<key>` as marker for a switch, whose box is not sent when
off), `o:<key>:<row>:<field>` a field of an object list, `o:<key>:<row>:-` its remove box and
`n:<key>` the number of rows.
"""

import dataclasses
import html
import urllib.parse
from collections.abc import Mapping, Sequence
from typing import Any

from vbkb import domain
from vbkb.addons.questions import wording

# The types of the registry as the page treats them (`registry.Type`, named as text there).
_SWITCH = "switch"
_FIGURE = "figure"
_DECIMAL = "decimal"
_SELECTION = "selection"
_OBJECT = "object"
_LINE_LISTS = frozenset({"list", "figure_list", "data_list", "date_patterns"})
_FIGURE_LIST = "figure_list"
NEW_ROWS = 3

Form = Mapping[str, Sequence[str]]


@dataclasses.dataclass(frozen=True)
class Secret:
    """A secret of a channel: name, purpose for people, whether it has a value."""

    name: str
    purpose: str
    is_set: bool


@dataclasses.dataclass(frozen=True)
class Channel:
    """What the page shows of a channel add-on."""

    name: str
    settings: tuple[domain.AddonSettings, ...]
    values: Mapping[str, Any]
    explanations: Mapping[str, str]
    secrets: tuple[Secret, ...]
    secrets_problem: str | None
    actions: frozenset[str]
    unknown: tuple[Any, ...]


# Actions a channel may offer, recognized by its command names.
CHECK = "check"
READ_POINTER = "read-pointer"
LOOK_UP = "look-up"
RELEASE = "release"


def first(form: Form, name: str) -> str:
    return (form.get(name) or [""])[0]


# --- Page -------------------------------------------------------------------------------------


def page(
    channels: Sequence[Channel],
    tab: str,
    key: str,
    stamp: str,
    message: tuple[bool, list[str]] | None,
    confirm: str | None,
    minutes: int,
) -> str:
    """The whole page for the tab `tab` (unknown or empty: the first channel)."""
    t = wording.text
    parts = [
        "<!doctype html><html><head><meta charset=utf-8>",
        f"<title>{_e(t('questions.admin.title'))}</title><style>{_STYLE}</style></head><body>",
        f"<h1>{_e(t('questions.admin.title'))}</h1>",
        f"<p class=hint>{_e(t('questions.admin.only_here', minutes=minutes))}</p>",
    ]
    if message is not None:
        good, lines = message
        parts.append(
            f"<div class='msg {'good' if good else 'bad'}'>"
            + "<br>".join(_e(line) for line in lines)
            + "</div>"
        )
    if not channels:
        parts.append(f"<p>{_e(t('questions.admin.no_channel'))}</p>")
    else:
        current = next((c for c in channels if c.name == tab), channels[0])
        parts.append("<nav>")
        for channel in channels:
            css = " class=on" if channel is current else ""
            link = f"/?k={_q(key)}&tab={_q(channel.name)}"
            parts.append(f"<a href='{_e(link)}'{css}>{_e(channel.name)}</a>")
        parts.append("</nav>")
        parts.append(_settings(current, key, stamp))
        parts.append(_secrets(current, key))
        parts.append(_actions(current, key, confirm == current.name))
    parts.append(
        f"<form method=post action=/stop class=stop>{_hidden(key)}"
        f"<button>{_e(t('questions.admin.stop'))}</button></form>"
    )
    parts.append("</body></html>")
    return "".join(parts)


def stopped() -> str:
    """The page after closing."""
    text = _e(wording.text("questions.admin.stopped"))
    return f"<!doctype html><meta charset=utf-8><style>{_STYLE}</style><p>{text}</p>"


def _settings(channel: Channel, key: str, stamp: str) -> str:
    t = wording.text
    rows = []
    for setting in channel.settings:
        value = channel.values.get(setting.key)
        explanation = channel.explanations.get(setting.key, "")
        rows.append(
            f"<div class=field><label><code>{_e(setting.key)}</code></label>"
            f"{_input(setting, value, channel.explanations)}"
            f"<small>{_e(explanation)}</small></div>"
        )
    return (
        f"<section><h2>{_e(t('questions.admin.settings'))}</h2>"
        f"<form method=post action=/save>{_hidden(key)}"
        f"<input type=hidden name=channel value='{_e(channel.name)}'>"
        f"<input type=hidden name=stamp value='{_e(stamp)}'>"
        + "".join(rows)
        + f"<button>{_e(t('questions.admin.save'))}</button></form></section>"
    )


def _input(setting: domain.AddonSettings, value: Any, explanations: Mapping[str, str]) -> str:
    name = _e(f"v:{setting.key}")
    if setting.type == _SWITCH:
        checked = " checked" if value else ""
        return (
            f"<input type=hidden name='{_e('s:' + setting.key)}' value=1>"
            f"<input type=checkbox name='{name}' value=1{checked}>"
        )
    if setting.type == _SELECTION:
        options = "".join(
            f"<option{' selected' if word == value else ''}>{_e(word)}</option>"
            for word in setting.selection
        )
        return f"<select name='{name}'>{options}</select>"
    if setting.type in _LINE_LISTS:
        text = "\n".join(str(item) for item in (value or []))
        return f"<textarea name='{name}' rows=4>{_e(text)}</textarea>"
    if setting.type == _OBJECT:
        return _object_table(setting, value or [], explanations)
    kind = "number" if setting.type in (_FIGURE, _DECIMAL) else "text"
    shown = "" if value is None else str(value)
    return f"<input type={kind} name='{name}' value='{_e(shown)}' step=any>"


def _object_table(
    setting: domain.AddonSettings,
    items: Sequence[Mapping[str, Any]],
    explanations: Mapping[str, str],
) -> str:
    t = wording.text
    head = "".join(
        f"<th title='{_e(explanations.get(f'{setting.key}.{f.key}', ''))}'>{_e(f.key)}</th>"
        for f in setting.fields
    )
    head += f"<th>{_e(t('questions.admin.remove'))}</th>"
    rows = []
    for row, item in enumerate([*items, *({} for _ in range(NEW_ROWS))]):
        cells = "".join(
            f"<td><input name='{_e(f'o:{setting.key}:{row}:{f.key}')}' "
            f"value='{_e(str(item.get(f.key, '')))}'></td>"
            for f in setting.fields
        )
        box = (
            f"<input type=checkbox name='{_e(f'o:{setting.key}:{row}:-')}' value=1>"
            if row < len(items)
            else ""
        )
        rows.append(f"<tr>{cells}<td>{box}</td></tr>")
    count = len(items) + NEW_ROWS
    return (
        f"<input type=hidden name='{_e('n:' + setting.key)}' value={count}>"
        f"<table><tr>{head}</tr>{''.join(rows)}</table>"
    )


def _secrets(channel: Channel, key: str) -> str:
    t = wording.text
    if not channel.secrets and channel.secrets_problem is None:
        return ""
    parts = [
        f"<section><h2>{_e(t('questions.admin.secrets'))}</h2>",
        f"<p class=hint>{_e(t('questions.admin.secret_note'))}</p>",
    ]
    if channel.secrets_problem is not None:
        parts.append(f"<div class='msg bad'>{_e(channel.secrets_problem)}</div>")
    for secret in channel.secrets:
        state = t(
            "questions.admin.secret_set" if secret.is_set else "questions.admin.secret_missing"
        )
        parts.append(
            f"<form method=post action=/secret class=line>{_hidden(key)}"
            f"<input type=hidden name=channel value='{_e(channel.name)}'>"
            f"<input type=hidden name=name value='{_e(secret.name)}'>"
            f"<code>{_e(secret.name)}</code> <span>{_e(secret.purpose)}</span> "
            f"<em class={'good' if secret.is_set else 'bad'}>{_e(state)}</em> "
            f"<input type=password name=value autocomplete=new-password>"
            f"<button>{_e(t('questions.admin.secret_button'))}</button></form>"
        )
    parts.append("</section>")
    return "".join(parts)


def _actions(channel: Channel, key: str, confirm: bool) -> str:
    t = wording.text
    parts = [f"<section><h2>{_e(t('questions.admin.actions'))}</h2>"]
    if CHECK in channel.actions:
        parts.append(_button("/check", channel, key, t("questions.admin.check")))
    if READ_POINTER in channel.actions:
        if confirm:
            parts.append(
                f"<form method=post action=/read-pointer class=confirm>{_hidden(key)}"
                f"<input type=hidden name=channel value='{_e(channel.name)}'>"
                f"<p>{_e(t('questions.admin.read_pointer_confirm'))}</p>"
                f"<label><input type=checkbox name=new value=1> "
                f"{_e(t('questions.admin.read_pointer_new'))}</label> "
                f"<button name=confirmed value=1>{_e(t('questions.admin.yes'))}</button> "
                f"<button name=cancel value=1>{_e(t('questions.admin.cancel'))}</button></form>"
            )
        else:
            parts.append(_button("/read-pointer", channel, key, t("questions.admin.read_pointer")))
    if LOOK_UP in channel.actions:
        parts.append(_button("/look-up", channel, key, t("questions.admin.look_up")))
        parts.append(_unknown(channel, key))
    parts.append("</section>")
    return "".join(parts)


def _unknown(channel: Channel, key: str) -> str:
    t = wording.text
    if not channel.unknown:
        return f"<p class=hint>{_e(t('questions.admin.unknown_none'))}</p>"
    rows = []
    for entry in channel.unknown:
        release = ""
        if RELEASE in channel.actions:
            release = (
                f"<form method=post action=/release class=line>{_hidden(key)}"
                f"<input type=hidden name=channel value='{_e(channel.name)}'>"
                f"<input type=hidden name=identifier value='{_e(entry.identifier)}'>"
                f"<input name=name value='{_e(entry.name)}' "
                f"placeholder='{_e(t('questions.admin.name'))}'>"
                f"<button>{_e(t('questions.admin.release'))}</button></form>"
            )
        rows.append(
            f"<tr><td><code>{_e(entry.identifier)}</code></td><td>{_e(entry.name)}</td>"
            f"<td>{_e(entry.last)}</td><td>{entry.count}</td><td>{release}</td></tr>"
        )
    head = (
        f"<tr><th>{_e(t('questions.admin.identifier'))}</th><th>{_e(t('questions.admin.name'))}"
        f"</th><th>{_e(t('questions.admin.last'))}</th><th>{_e(t('questions.admin.count'))}</th>"
        "<th></th></tr>"
    )
    return f"<h3>{_e(t('questions.admin.unknown'))}</h3><table>{head}{''.join(rows)}</table>"


def _button(action: str, channel: Channel, key: str, text: str) -> str:
    return (
        f"<form method=post action={action} class=line>{_hidden(key)}"
        f"<input type=hidden name=channel value='{_e(channel.name)}'>"
        f"<button>{_e(text)}</button></form>"
    )


def _hidden(key: str) -> str:
    return f"<input type=hidden name=k value='{_e(key)}'>"


def _e(text: str) -> str:
    return html.escape(text, quote=True)


def _q(text: str) -> str:
    return urllib.parse.quote(text, safe="")


# --- Form -------------------------------------------------------------------------------------


def values_from_form(
    settings: Sequence[domain.AddonSettings], form: Form
) -> tuple[dict[str, Any], list[str]]:
    """The values of the settings form (dotted key → value as in the JSON) and the errors of
    what could not be read as its type; a key missing from the form is left out."""
    values: dict[str, Any] = {}
    errors: list[str] = []
    for setting in settings:
        if setting.type == _OBJECT:
            if f"n:{setting.key}" in form:
                values[setting.key] = _object_rows(setting, form)
            continue
        if setting.type == _SWITCH:
            if f"s:{setting.key}" in form:
                values[setting.key] = first(form, f"v:{setting.key}") == "1"
            continue
        name = f"v:{setting.key}"
        if name not in form:
            continue
        text = first(form, name)
        try:
            values[setting.key] = _typed(setting.type, text)
        except ValueError:
            errors.append(
                wording.text("questions.admin.not_a_number", setting=setting.key, value=text)
            )
    return values, errors


def _typed(kind: str, text: str) -> Any:
    if kind == _FIGURE:
        return int(text.strip())
    if kind == _DECIMAL:
        return float(text.strip().replace(",", "."))
    if kind in _LINE_LISTS:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        return [int(line) for line in lines] if kind == _FIGURE_LIST else lines
    return text.strip()


def _object_rows(setting: domain.AddonSettings, form: Form) -> list[dict[str, str]]:
    """The rows of an object list; removed rows and rows with every field empty drop out."""
    try:
        count = int(first(form, f"n:{setting.key}"))
    except ValueError:
        count = 0
    rows = []
    for row in range(max(count, 0)):
        if first(form, f"o:{setting.key}:{row}:-") == "1":
            continue
        item = {
            f.key: first(form, f"o:{setting.key}:{row}:{f.key}").strip() for f in setting.fields
        }
        if any(item.values()):
            rows.append(item)
    return rows


_STYLE = (
    "body{font-family:system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;"
    "color:#222}h1{font-size:1.4rem}h2{font-size:1.1rem;margin-top:2rem;border-bottom:1px solid "
    "#ccc}nav a{display:inline-block;padding:.3rem .8rem;margin-right:.3rem;border:1px solid #bbb;"
    "border-radius:4px 4px 0 0;text-decoration:none;color:#222}nav a.on{background:#e8eefc;"
    "font-weight:600}.field{margin:.7rem 0}.field label{display:block}.field small{display:block;"
    "color:#666}input,textarea,select{font:inherit;padding:.2rem}input[type=text],input:not([type]),"
    "input[type=number],textarea{width:100%;box-sizing:border-box}table input{width:100%}"
    "table{border-collapse:collapse;width:100%}td,th{border:1px solid #ddd;padding:.2rem;"
    "text-align:left}.msg{padding:.6rem;border-radius:4px;margin:1rem 0}.msg.good{background:"
    "#e6f4ea}.msg.bad{background:#fce8e6}em.good{color:#1e7e34}em.bad{color:#b00020}.hint{color:"
    "#666}form.line{margin:.5rem 0}form.line input[type=password]{width:14rem}.confirm{background:"
    "#fff8e1;padding:.6rem}button{font:inherit;padding:.3rem .8rem;margin-top:.4rem}"
    ".stop{margin-top:2rem}"
)
