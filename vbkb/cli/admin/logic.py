"""The logic of the admin interface: read, plan, check and save settings. Knows no web server; every
result holds only values JSON knows, and the interface builds all its pages from `Admin.state`.

**Read** are the settings of all add-ons, connectors and calculators that can be loaded, switched on
or not (`module_directory.offers`), so that one can be set up before it is switched on. One that
is switched off and does not fit, because the config holds a wrong value for it or because its key
is taken, is left out and has the reason; the others still appear. One that is switched on but does
not run, because it lacks another one, has the reason too, but keeps its page. A config that cannot
be read, or in which a location is missing, is a `problem`, never an exception; with it come only
the fixed texts of the interface, in the language that can still be read (`readable`).

**Pages:** those of the core (`pages`), then those of the add-ons, by group and order. The sections
of a page with `into` stand behind the core section that carries the choice, otherwise at the end. A
page that cannot be shown although `admin_shape.problems` lets it through becomes the simple one,
with its `read_only` fields.
Secrets of an add-on that are on no page stand in its last section.

**Default:** what applies without an own entry in the config: the value of its base, otherwise the
default of the registry in the set language.

**Paths** are shown and saved as they are written, with their `%NAME%`. In an object list the
entries that did not change stay exactly as they stand in the file, with comments and without the
defaults of missing fields; a changed one keeps the keys the interface does not know (`_merged`).

**Written** is only through `config.write` and `config.secret_store`, all or nothing, and only if
the config is still the one the interface has read (`Admin.stamp`). Immediately before writing, the
whole new config is read as the next round would read it (`_afterwards`): nothing is saved with
which the program would not run any more. The answers name what is wrong as messages
`{"code", "key", "label", "detail"}`: the sentence belongs to the interface, the detail is the
English reason. The codes:

- `invalid_value`: wrong type, outside the limits, not allowed; `label` names the place too.
- `read_only`, `unknown_setting`, `set_and_removed`: the key cannot be changed like this.
- `shape_invalid`: the project page was valid and would not be afterwards, the pages would not be
  rebuilt any more.
- `parties_invalid`: the same for the fields of the parties list.
- `module_unusable`: this add-on would run afterwards, but the config has a wrong value for it.
- `config_unusable`: the config cannot be read or written, or would be invalid afterwards.
- `aborted`: writing failed on the way; whether the change was saved is not certain.
- `unknown_secret`, `no_secrets_file` (the config names none), `secret_refused`: only from
  `Admin.secret`; never with the value.
- `unknown_backup`, `backup_unusable` (damaged), `backup_failed` (reading or writing the backups),
  `restore_failed` (replacing the settings files; they are as before): only from the functions for
  the backups.
- `unknown_action`, `not_running`, `bad_arguments`, `no_output`, `action_running` (another action
  is not finished yet): only from `Admin.action`.

**Finished dossiers:** a change to the structure of the dossier (`refill_order.KEYS`) enters
the refill orders it needs in the same write and takes out those of removed parts.
`Admin.plan` says beforehand and `Admin.save` afterwards what that means, under `dossiers` as
`settings_change.as_data` describes it.

**Backups** are copies of the settings files (`config.backup`). One is restored as a whole
(`write.restore`), after the same check as a save, with the base it brings along, and after a backup
of the settings that apply now. `Admin.compare` shows what `Admin.restore` does, with two limits: a
setting of an add-on that only today can be loaded is missing there, and a base that is only that of
the backup is not in the stamp, so a change to it after the comparison is not noticed.

**Actions** are the commands of an add-on that `ACTIONS` names, run in this process with the config
of the interface; what they report in their own log is the answer, without the lines that only help
at the command line (`log.COMMAND_LINE`). The question before a read
pointer is the text `admin.confirm.<page>.read_pointer` of the add-on, otherwise the short help of
the command. Every page names its actions (`actions`) and, if the add-on remembers them, the
unknown senders (`senders`), their names exactly as they came: the interface shows them as text.
One action runs at a time. It holds the lock of the requests like a save, but only until it opens a
connection (`_Turn`): waiting for a server must not stop anybody. So an action that writes the
config must not go to the network first; what the others write has locks of its own.
"""

import contextlib
import dataclasses
import functools
import hashlib
import json
import logging
import re
import sys
import threading
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, TypeVar

from vbkb import domain
from vbkb.base import catalog, clock, files, log, processes
from vbkb.cli import settings_change
from vbkb.cli.admin import dossier_editor, pages
from vbkb.config import (
    admin_shape,
    backup,
    config_reference,
    load,
    module_directory,
    registry,
    secret_store,
    self_check,
    settings,
    write,
)
from vbkb.render import wording
from vbkb.rules import refill_order, time_rule

CONNECTOR = "ai.connector"
CALCULATOR = "ai.quota"
ARCHIVE = "ai.legacy_prepare"
# The settings `Admin.plan` reads for the week; besides them only `refill_order.KEYS` matter.
PLAN_KEYS = time_rule.WAKE_KEYS | {"times.holiday", ARCHIVE}
# The settings that say what stands in a dossier; `Admin.save` checks them together.
PARTIES = "features.parties.enabled"
PARTY_FIELDS = "features.parties.fields"
SHAPE_KEYS = frozenset(
    {"dossier.page", "dossier.header_fields", "dossier.value_lists", PARTIES, PARTY_FIELDS}
)
# The commands of the add-ons that `Admin.action` may run: `<add-on>-<action>`, only the release is
# called the same everywhere and gets the name of the add-on as its first argument.
CHECK = "check"
READ_POINTER = "read-pointer"
LOOK_UP = "look-up"
RELEASE = "release"
ACTIONS = (CHECK, READ_POINTER, LOOK_UP, RELEASE)
# What Python reports (`sys.audit`) when a connection is opened, whatever library does it.
NETWORK = frozenset({"socket.getaddrinfo", "socket.connect"})
# The switch that creates an existing read pointer anew.
NEW = "--new"
# The fixed texts of the interface, handed over under their keys.
UI_TEXTS = "admin.ui."
# The core sections with the choice, behind which the sections of the chosen part belong.
CHOICE_WIDGETS = ("connector", "quota")
# Between the parts of a readable name: setting, number of the entry, field.
PART = " › "

_PREFIX = {
    "addon": "",
    "connector": module_directory.CONNECTOR_PREFIX,
    "calculator": module_directory.QUOTA_PREFIX,
}
# The section a message of `config.page_shape` names, counted from 0.
_SHAPE_PLACE = re.compile(r"dossier\.page entry (\d+)(?:\.\d+)?(?: \(„.*?“\))?: ")
_PLACE = re.compile(r"\[(\d+)\]|\.(\w+)")

_T = TypeVar("_T")
_log = log.logger(__name__)


@dataclasses.dataclass(frozen=True)
class _Words:
    """The texts of the core or of one add-on: from its catalog, otherwise from `texts` (its page
    and the explanations it brings itself). A text that is missing or cannot be used is empty."""

    catalog: catalog.Catalog | None
    texts: Mapping[str, str] = dataclasses.field(default_factory=dict)

    def get(self, key: str, **values: str) -> str:
        if self.catalog is not None and self.catalog.has(key):
            text, _ = _foreign(lambda: self.catalog.text(key, **values))
            if isinstance(text, str):
                return text
        text = self.texts.get(key)
        return text if isinstance(text, str) else ""


_CORE = _Words(wording.CORE)


@dataclasses.dataclass(frozen=True)
class _Read:
    """The config as read for one answer: `state` as the interface gets it, the round, the
    settings of all add-ons in it, and the values as they stand in the file or its base
    (`written`)."""

    state: dict[str, Any]
    round: settings.Settings
    addons: tuple[domain.AddonSettings, ...]
    written: Mapping[str, Any]


@dataclasses.dataclass(frozen=True)
class _Restored:
    """What restoring a backup would do: the files it brings and what lies in their place now (none
    without such a file), the names of those that differ, per setting its value now and afterwards,
    and why something that is switched on then would not run."""

    backup: backup.Backup
    content: dict[str, bytes]
    there: dict[str, bytes | None]
    files: list[str]
    changes: dict[str, tuple[Any, Any]]
    not_running: list[str]
    setup_again: bool
    restart: bool


class Admin:
    """What the admin interface can do with the config at this place."""

    def __init__(self, config: Path) -> None:
        self.config = Path(config)
        self._acting = threading.Lock()  # one action at a time

    def stamp(self) -> str:
        """Fingerprint of the config file and its base: nothing is saved if one of them changed in
        between. `RunImpossible` names the one that cannot be read."""
        parts = [_bytes(self.config)]
        base = load.base_file(self.config)
        if base is not None:
            parts.append(_bytes(base))
        return hashlib.sha256(b"".join(hashlib.sha256(p).digest() for p in parts)).hexdigest()

    def state(self) -> dict[str, Any]:
        """Everything the interface shows except the overview: `stamp`, `language`, `groups`,
        `pages`, `settings`, `values`, `modules`, `secrets`, `secrets_file` (whether the config
        names one), `dossier_editor` (`dossier_editor.data`), `texts`; or only `problem`, why
        the config cannot be read, with `language` and `texts`. Term lists come without their
        supplement, secrets never with a value."""
        read, problem = _attempt(self._read)
        if read is not None:
            return read.state
        catalog.use(readable(self.config, "language"))
        return {"problem": problem, "language": catalog.language(), "texts": _ui_texts()}

    def plan(self, changes: Mapping[str, Any]) -> dict[str, Any]:
        """The week with the changed values, calculated by `time_rule`, and what the changes mean
        for the finished dossiers; or only `problem`.

        `energy_saving`; `week`: per weekday the hours at which the computer is woken, also in
        continuous operation, where it has no effect; `next`: the next waking, none in continuous
        operation; `set_up`: whether anything wakes this computer at all, the hours stay as a
        preview. `quiet` and `archive` (when the AI may prepare archives) each hold `week`, per
        weekday the open hours without holidays, and `hours`, those of a day that is not open as a
        whole; `archive` also `enabled`.

        `dossiers`: the consequences for the finished dossiers, only if `changes` concern them. A
        setting that is reset comes with the value that applies afterwards."""
        values, problem = _attempt(lambda: load.load(self.config).values)
        if values is None:
            return {"problem": problem}
        catalog.use(values["language"])
        chosen = {key: value for key, value in changes.items() if key in PLAN_KEYS}
        structure = {key: value for key, value in changes.items() if key in refill_order.KEYS}
        checked = {**chosen, **structure}
        shapes = {key: _shape(key, registry.ENTRIES[key], _CORE) for key in checked}
        messages = _value_messages(checked, registry.ENTRIES, shapes)
        if messages:
            return {"problem": "; ".join(f"{m['label']}: {m['detail']}" for m in messages)}
        change = None
        if structure:
            change, problem = _attempt(
                lambda: settings_change.set_values(self.config, structure, "preview", test=True)
            )
            if change is None:
                return {"problem": problem}
        value = {**values, **chosen}.__getitem__
        now = clock.now()
        quiet = time_rule.quiet_rest(value)
        archive = time_rule.legacy_rest(
            quiet,
            start=value("times.legacy_window_start"),
            end=value("times.legacy_window_end"),
            rest_days=frozenset(value("times.legacy_rest_days")),
        )
        wake = time_rule.wake_from(value)
        saving = time_rule.energy_saving(quiet)
        following = time_rule.next_wake(now, wake) if saving else None
        return {
            "energy_saving": saving,
            "week": [list(hours) for hours in time_rule.wake_times(wake)],
            "next": None if following is None else clock.time_fact(following),
            "set_up": processes.wake_set_up(),
            "quiet": _window(quiet, now),
            "archive": {"enabled": value(ARCHIVE), **_window(archive, now)},
            **_dossiers(change),
        }

    def save(
        self, stamp: str, changes: Mapping[str, Any], remove: Sequence[str], reason: str
    ) -> dict[str, Any]:
        """Sets `changes` and takes `remove` out of the config, all or nothing.

        `{"ok": True, "changed": keys, "setup_again": bool}`; `setup_again`: the wake plan changed
        and energy saving mode applies before or afterwards, so the setup has to run once more.
        `changed` also names `dossier.refill` if orders were entered or taken out; `dossiers` as in
        `plan`.
        Otherwise `{"ok": False, "reason", "messages"}` with `changed_meanwhile` (`stamp` is not
        that of the config any more), `no_reason`, `invalid`, or `aborted`: writing failed, but
        the config is not the one before any more, for instance because only the change log could
        not be written."""
        current, problem = _attempt(self.stamp)
        if problem is not None:
            return _refused("invalid", [_message("config_unusable", detail=problem)])
        if current != stamp:
            return _refused("changed_meanwhile")
        if not reason.strip():
            return _refused("no_reason")
        read, problem = _attempt(self._read)
        if read is None:
            return _refused("invalid", [_message("config_unusable", detail=problem)])
        messages = _change_messages(read, changes, remove)
        if messages:
            return _refused("invalid", messages)
        if not changes and not remove:
            return {"ok": True, "changed": [], "setup_again": False}
        if read.state["stamp"] != stamp:
            return _refused("changed_meanwhile")
        entries = registry.entries(read.addons)
        values = {
            key: _merged(entries[key], value, read.written.get(key))
            for key, value in changes.items()
        }
        refused = []
        released = False  # before that nothing is written for certain

        def before_writing(raw: Mapping[str, Any]) -> bool:
            nonlocal released
            messages = _afterwards(read, self.config, raw)
            if not messages and SHAPE_KEYS & {*changes, *remove}:
                messages = _shape_messages(read, load.evaluate(self.config, raw).values)
            if self.stamp() != stamp:
                refused.append(_refused("changed_meanwhile"))
            elif messages:
                refused.append(_refused("invalid", messages))
            released = not refused
            return released

        change, problem = _attempt(
            lambda: settings_change.set_values(
                self.config,
                values,
                reason,
                addons=read.addons,
                remove=remove,
                before_writing=before_writing,
            )
        )
        if change is None:
            if released and _attempt(self.stamp)[0] != stamp:
                return _refused("aborted", [_message("aborted", detail=problem)])
            return _refused("invalid", [_message("config_unusable", detail=problem)])
        if refused:
            _attempt(self._read)  # language and search path back to those of the config
            return refused[0]
        before = read.state["values"]
        return {
            "ok": True,
            "changed": list(change.new),
            "setup_again": _setup_again(before, {**before, **change.new}),
            **_dossiers(change),
        }

    def secret(self, name: str, value: str) -> dict[str, Any]:
        """Sets a password or key that one of the pages names: `{"ok": True}`, or `{"ok": False,
        "messages"}`. The value goes only into the secrets file, never into the answer."""
        read, problem = _attempt(self._read)
        if read is None:
            return {"ok": False, "messages": [_message("config_unusable", detail=problem)]}
        label = next((s["purpose"] for s in read.state["secrets"] if s["name"] == name), None)
        if label is None:
            return {"ok": False, "messages": [_message("unknown_secret", name, name)]}
        try:
            _, problem = _attempt(
                lambda: secret_store.set_value(secret_store.location(read.round), name, value)
            )
        except ValueError as error:
            problem = str(error)
        if problem is not None:
            code = "secret_refused" if read.state["secrets_file"] else "no_secrets_file"
            return {"ok": False, "messages": [_message(code, name, label, problem)]}
        return {"ok": True}

    def backups(self) -> dict[str, Any]:
        """`{"ok": True, "folder", "base", "backups"}`: where they lie, the base that is in none of
        them because it lies elsewhere (otherwise empty), and all of them, newest first, each with
        `name`, `time` and `comment`."""
        found, problem = _attempt(lambda: backup.backups(self.config))
        if found is None:
            return {"ok": False, "messages": [_message("backup_failed", detail=problem)]}
        return {
            "ok": True,
            "folder": str(backup.location(self.config)),
            "base": str(backup.outside_base(self.config) or ""),
            "backups": [
                {"name": b.name, "time": clock.time_fact(b.time), "comment": b.comment}
                for b in found
            ],
        }

    def backup(self, comment: str) -> dict[str, Any]:
        """Backs up the settings as they are saved: `{"ok": True}` or `{"ok": False, "messages"}`.
        Not with a config that cannot be read: it alone says which file is its base."""
        read, problem = _attempt(self._read)
        if read is None:
            return {"ok": False, "messages": [_message("config_unusable", detail=problem)]}
        present, problem = _attempt(lambda: backup.present(self.config))
        if present is not None and _attempt(self.stamp)[0] != read.state["stamp"]:
            return {"ok": False, "messages": [_message("changed_meanwhile")]}
        if present is not None:
            _, problem = _attempt(lambda: backup.create(self.config, present, comment))
        if problem is not None:
            return {"ok": False, "messages": [_message("backup_failed", detail=problem)]}
        return {"ok": True}

    def backup_comment(self, name: str, comment: str) -> dict[str, Any]:
        """Sets the comment of a backup: `{"ok": True, "comment"}` as it stands there now, or
        `{"ok": False, "messages"}`."""
        try:
            written, problem = _attempt(lambda: backup.comment_write(self.config, name, comment))
        except LookupError:
            return {"ok": False, "messages": [_message("unknown_backup")]}
        if written is None:
            return {"ok": False, "messages": [_message("backup_failed", detail=problem)]}
        return {"ok": True, "comment": written}

    def compare(self, name: str) -> dict[str, Any]:
        """What restoring the backup would do; writes nothing.

        `{"ok": True, "stamp", "changes", "files", "not_running", "setup_again", "restart"}`:
        `changes` per setting `key`, `before`, `after`; `files` the names of those that differ, none
        if there is nothing to restore; `not_running`: the reasons if an add-on, the connector or
        the calculator of the backup would not run then, which does not prevent it; `restart`: one
        of the locations changes that only hold from the start of the program. Or `{"ok": False,
        "messages"}`: it cannot be restored."""
        read, problem = _attempt(self._read)
        if read is None:
            return {"ok": False, "messages": [_message("config_unusable", detail=problem)]}
        found, messages = self._restored(read, name)
        if found is None:
            return {"ok": False, "messages": messages}
        return {
            "ok": True,
            "stamp": read.state["stamp"],
            "changes": [
                {"key": key, "before": before, "after": after}
                for key, (before, after) in found.changes.items()
            ],
            "files": found.files,
            "not_running": found.not_running,
            "setup_again": found.setup_again,
            "restart": found.restart,
        }

    def restore(self, stamp: str, name: str) -> dict[str, Any]:
        """Puts the backup back, all or nothing, after a backup of the present state.

        `{"ok": True, "changed": keys, "setup_again", "restart"}`; nothing is written if nothing
        differs. Otherwise `{"ok": False, "reason", "messages"}` as from `save`; `aborted`: it
        failed on the way, and what was there before could not be put back as a whole."""
        current, problem = _attempt(self.stamp)
        if problem is not None:
            return _refused("invalid", [_message("config_unusable", detail=problem)])
        if current != stamp:
            return _refused("changed_meanwhile")
        read, problem = _attempt(self._read)
        if read is None:
            return _refused("invalid", [_message("config_unusable", detail=problem)])
        found, messages = self._restored(read, name)
        if found is None:
            return _refused("invalid", messages)
        done = {
            "ok": True,
            "changed": list(found.changes),
            "setup_again": found.setup_again,
            "restart": found.restart,
        }
        if not found.files:
            return done
        if _attempt(self.stamp)[0] != stamp:
            return _refused("changed_meanwhile")
        time = found.backup.time
        note = wording.text("cli.admin.backup.before", time=time)
        _, problem = _attempt(lambda: backup.create(self.config, backup.present(self.config), note))
        if problem is not None:
            return _refused("invalid", [_message("backup_failed", detail=problem)])
        reason = wording.text("cli.admin.backup.restored", time=time)
        if found.backup.comment:
            reason = f"{reason}: {found.backup.comment}"
        written, problem = _attempt(
            lambda: write.restore(
                self.config,
                found.content,
                {key: after for key, (_, after) in found.changes.items()},
                reason,
                before_writing=lambda: self.stamp() == stamp,
            )
        )
        if written:
            return done
        if problem is None:
            return _refused("changed_meanwhile")
        now, _ = _attempt(lambda: self._in_place_of(found.content))
        if now is None or any(
            now[key] != data for key, data in found.there.items() if data is not None
        ):
            return _refused("aborted", [_message("aborted", detail=problem)])
        return _refused("invalid", [_message("restore_failed", detail=problem)])

    def _in_place_of(self, names: Iterable[str]) -> dict[str, bytes | None]:
        """What lies beside the config under these names; none without such a file."""
        return {name: files.read_bytes(self.config.with_name(name)) for name in names}

    def _restored(self, read: _Read, name: str) -> tuple[_Restored | None, list[dict[str, str]]]:
        """What restoring the backup would do, or none and what speaks against it. Afterwards
        language and search path are those of the config again."""
        try:
            content, problem = _attempt(lambda: backup.read(self.config, name))
        except LookupError:
            return None, [_message("unknown_backup")]
        if content is None:
            return None, [_message("backup_unusable", detail=problem)]
        there, problem = _attempt(lambda: self._in_place_of(content.files))
        if there is None:
            return None, [_message("backup_failed", detail=problem)]
        try:
            messages = _afterwards(read, content.config, content.raw)
            if messages:
                return None, messages
            found, problem = _attempt(lambda: _differences(read, content))
        finally:
            _attempt(self._read)
        if found is None:
            return None, [_message("config_unusable", detail=problem)]
        changes, not_running = found
        after = {**read.state["values"], **{key: new for key, (_, new) in changes.items()}}
        return _Restored(
            backup=content.backup,
            content=content.files,
            there=there,
            files=[key for key, data in content.files.items() if there[key] != data],
            changes=changes,
            not_running=not_running,
            setup_again=_setup_again(read.state["values"], after),
            restart=any(key in changes for key in settings.LOCATIONS),
        ), []

    def action(
        self,
        addon: str,
        action: str,
        arguments: Sequence[str],
        confirmed: bool,
        lock: threading.Lock | None = None,
    ) -> dict[str, Any]:
        """Runs the command `action` of a running add-on: `{"ok", "lines"}`, `lines` being what it
        reports in the language of the config.

        A read pointer without `confirmed` only answers `{"confirm": question}`. `arguments`: for
        the read pointer `--new` or none, for the release identifier and name, otherwise none.
        Not run at all, or failed without a line: `{"ok": False, "messages"}`; at once while
        another action runs. `lock` is that of the requests, taken here (see above)."""
        if not self._acting.acquire(blocking=False):
            detail = "another action is still running"
            return {"ok": False, "messages": [_message("action_running", action, detail=detail)]}
        try:
            with contextlib.nullcontext() if lock is None else _Turn(lock):
                return self._act(addon, action, arguments, confirmed)
        finally:
            self._acting.release()

    def _act(
        self, addon: str, action: str, arguments: Sequence[str], confirmed: bool
    ) -> dict[str, Any]:
        """The action itself, see `action`."""

        def refused(code: str, detail: str | None) -> dict[str, Any]:
            return {"ok": False, "messages": [_message(code, action, detail=detail)]}

        kind = _action_kind(addon, action)
        if kind is None:
            allowed = ", ".join(_action_name(addon, kind) for kind in ACTIONS)
            return refused("unknown_action", f"unknown action {action!r} (allowed: {allowed})")
        found, problem = _attempt(lambda: module_directory.read(settings.start(self.config)))
        if found is None:
            return refused("config_unusable", problem)
        running = next((entry for entry in found[1].addons if entry.name == addon), None)
        if running is None:
            return refused("not_running", f"add-on {addon!r} is not running")
        command = next((entry for entry in running.commands if entry.name == action), None)
        if command is None:
            return refused("unknown_action", f"add-on {addon!r} has no command {action!r}")
        if not _arguments_fit(kind, arguments):
            return refused("bad_arguments", f"wrong arguments for {action!r}")
        if kind == READ_POINTER and not confirmed:
            return {"confirm": _question(running, command)}
        code, lines = _run(command.function, self.config, _command_line(kind, addon, arguments))
        if code != 0 and not lines:
            return refused("no_output", f"return value {code}")
        return {"ok": code == 0, "lines": lines}

    def _read(self) -> _Read:
        """Reads everything anew; the stamp first, so a change meanwhile is noticed when saving."""
        stamp = self.stamp()
        start = settings.start(self.config)
        round_, directory = module_directory.read(start)
        raw = files.read_json(self.config) or {}
        offers, addons = _usable(
            self.config, raw, directory, round_.value, module_directory.offers(start.work_dir)
        )
        values = load.evaluate(
            self.config, raw, addons=addons, supplement=False, expand=False
        ).values
        entries = registry.entries(addons)
        shown, words, modules = _pages(offers, values, _stopped(offers, values, directory))
        _add_senders(shown, offers, start.log_folder)
        labels = _table_labels(shown)
        own = _written(raw, entries)
        base = load.base_file(self.config)
        below = {} if base is None else _written(files.read_json(base) or {}, entries)
        defaults = _defaults(self.config, raw, addons, entries, values["language"])
        state = {
            "stamp": stamp,
            "language": values["language"],
            "groups": [
                {"name": group, "title": _CORE.get(f"admin.group.{group}")}
                for group in admin_shape.GROUPS
                if any(page["group"] == group for page in shown)
            ],
            "pages": shown,
            "settings": {
                key: {
                    **_shape(key, entry, words.get(key, _CORE), labels.get(key, "")),
                    "default": defaults[key],
                    "own": key in own,
                }
                for key, entry in entries.items()
            },
            "values": values,
            "modules": modules,
            "secrets": _secrets(shown, offers, round_),
            "secrets_file": _attempt(lambda: secret_store.location(round_)) != (None, None),
            "dossier_editor": dossier_editor.data(values["language"]),
            "texts": _ui_texts(),
        }
        return _Read(state=state, round=round_, addons=addons, written={**below, **own})


def readable(config: Path, key: str) -> Any:
    """The value of a core setting even if the config is invalid elsewhere: from the file, then
    from its base, otherwise the default. For what the interface needs to show the reason."""
    entry = registry.ENTRIES[key]
    for file in (config, load.base_file(config)):
        raw, _ = _attempt(lambda file=file: None if file is None else files.read_json(file))
        written = _written(raw, registry.ENTRIES) if isinstance(raw, dict) else {}
        if key in written:
            check = load.value_check(key, entry, written[key])
            if not check.error:
                return check.value
    return entry.default


def _ui_texts() -> dict[str, str]:
    """The fixed texts of the interface in the set language."""
    keys = sorted(_CORE.catalog.keys(catalog.language()))
    return {key: _CORE.get(key) for key in keys if key.startswith(UI_TEXTS)}


# --- Catching ---------------------------------------------------------------------------------


def _attempt(work: Callable[[], _T]) -> tuple[_T | None, str | None]:
    """The result, or none and why the config or the secrets file cannot be used."""
    try:
        return work(), None
    except (domain.RunImpossible, OSError) as error:
        return None, log.error_text(error)


def _foreign(work: Callable[[], _T]) -> tuple[_T | None, BaseException | None]:
    """The result of what depends on an add-on, or none and the error; it never stops the others."""
    try:
        return work(), None
    except (domain.RunImpossible, Exception) as error:
        return None, error


# --- Config and add-ons -----------------------------------------------------------------------


def _bytes(file: Path) -> bytes:
    try:
        return files.read_bytes(file) or b""
    except OSError as error:
        raise domain.RunImpossible(
            f"The config is not readable: {file} ({log.error_text(error)})"
        ) from error


def _usable(
    config: Path,
    raw: Mapping[str, Any],
    directory: module_directory.Directory,
    value: Callable[[str], Any],
    offers: Iterable[module_directory.Offer],
) -> tuple[tuple[module_directory.Offer, ...], tuple[domain.AddonSettings, ...]]:
    """The offers, those that do not fit with the reason, and the settings of all the others. What
    runs in this round comes first and always fits; `value` gives the settings of the round."""
    running = _running(directory, value)
    addons = directory.settings
    checked = []
    for offer in offers:
        if not offer.reason and (offer.kind, offer.name) not in running:
            more = (*addons, *offer.settings)
            _, error = _foreign(lambda more=more: load.evaluate(config, raw, addons=more))
            if error is None:
                addons = more
            else:
                offer = dataclasses.replace(offer, reason=log.error_text(error))
        checked.append(offer)
    return tuple(checked), addons


def _running(
    directory: module_directory.Directory, value: Callable[[str], Any]
) -> set[tuple[str, str]]:
    """Kind and name of what runs in this round."""
    running = {("addon", addon.name) for addon in directory.addons}
    if directory.connector is not None:
        running |= {("connector", value(CONNECTOR)), ("calculator", value(CALCULATOR))}
    return running


def _stopped(
    offers: Iterable[module_directory.Offer],
    values: Mapping[str, Any],
    directory: module_directory.Directory,
) -> dict[tuple[str, str], str]:
    """What is switched on and could be loaded, but does not run, with the reason of the module
    directory. A calculator without a chosen connector is not missing: the AI is off."""
    chosen = _chosen(values)
    if not chosen["connector"]:
        chosen["calculator"] = ()
    running = _running(directory, values.__getitem__)
    stopped = {}
    for offer in offers:
        place = (offer.kind, offer.name)
        if offer.reason or offer.name not in chosen[offer.kind] or place in running:
            continue
        start = f"Add-on {offer.name} "
        texts = [f.text for f in directory.findings if f.text.startswith(start)]
        if offer.kind != "addon" or not texts:
            texts = ["switched on, but not running (`vbkb check` says why)"]
        stopped[place] = "; ".join(texts)
    return stopped


def _written(raw: dict[str, Any], entries: Iterable[str]) -> dict[str, Any]:
    """The settings that stand in this file, in every spelling `load` reads, with the value as it
    is written; if one stands there twice, the last one applies."""
    places = {name: write.spellings(raw, name) for name in entries}
    return {name: found[-1][0][found[-1][1]] for name, found in places.items() if found}


def _defaults(
    config: Path,
    raw: Mapping[str, Any],
    addons: tuple[domain.AddonSettings, ...],
    entries: Mapping[str, registry.Entry],
    language: str,
) -> dict[str, Any]:
    """What applies to each setting without an own entry. A base that is only valid together with
    the file leaves the defaults of the registry."""
    base = {load.BASE: raw[load.BASE]} if load.BASE in raw else {}
    bare, _ = _attempt(lambda: load.evaluate(config, base).values)
    alone = {**base, "language": language}
    values, _ = _attempt(
        lambda: load.evaluate(config, alone, addons=addons, supplement=False, expand=False).values
    )
    if bare is None or values is None:
        return {
            key: _plain(registry.default_value(key, entry, language))
            for key, entry in entries.items()
        }
    return {**values, "language": bare["language"]}


# --- Pages ------------------------------------------------------------------------------------


def _pages(
    offers: Iterable[module_directory.Offer],
    values: Mapping[str, Any],
    stopped: Mapping[tuple[str, str], str],
) -> tuple[list[dict[str, Any]], dict[str, _Words], list[dict[str, Any]]]:
    """All pages in their order, the texts for each setting of an add-on, and the add-ons."""
    placed = [(page.order, _page(page, _CORE, None)) for page in pages.PAGES]
    core = {page["name"]: page for _, page in placed}
    insert: list[tuple[Any, str, dict[str, Any], str]] = []
    words: dict[str, _Words] = {}
    modules = []
    for offer in offers:
        page = None
        if not offer.reason:
            order, into, page, own_words = _addon_page(offer, {page["name"] for _, page in placed})
            words |= {setting.key: own_words for setting in offer.settings}
            if page is not None and into:
                insert.append((order, page["name"], page, into))
            elif page is not None:
                placed.append((order, page))
        row = _module(offer, page, into if page is not None else "", values)
        row["reason"] = row["reason"] or stopped.get((offer.kind, offer.name), "")
        modules.append(row)
    for _, _, page, into in sorted(insert, key=lambda entry: entry[:2]):
        _insert(core[into]["sections"], page["sections"])
    modules += _not_there(modules, values)
    placed.sort(
        key=lambda entry: (
            admin_shape.GROUPS.index(entry[1]["group"]),
            entry[0],
            entry[1]["name"],
        )
    )
    return [page for _, page in placed], words, modules


def _addon_page(
    offer: module_directory.Offer, taken: set[str]
) -> tuple[float, str, dict[str, Any] | None, _Words]:
    """Order, target (`into`), page and texts of an add-on; without settings and secrets it has no
    page. Its own page, or the simple one if that is missing or cannot be shown."""
    package = _PREFIX[offer.kind] + offer.name
    explained = {
        f"config.{key}": text
        for setting in offer.settings
        for key, text in (
            (setting.key, setting.explanation),
            *((f"{setting.key}.{field.key}", field.explanation) for field in setting.fields),
        )
    }
    simple = _simple_page(package, offer)
    for page in (offer.admin_page, simple):
        if page is None or not (offer.settings or offer.secrets or offer.admin_page):
            continue
        words = _Words(offer.wording, {**simple.texts, **explained, **page.texts})
        found, error = _foreign(
            lambda page=page, words=words: _checked_page(page, words, offer, taken)
        )
        if found is not None:
            return page.order, page.into, found, words
        _log.warning(
            "Page of vbkb.addons.%s cannot be shown, a simple one is shown instead (%s)",
            package,
            log.error_text(error),
        )
    return 0, "", None, _Words(offer.wording, {**simple.texts, **explained})


def _simple_page(package: str, offer: module_directory.Offer) -> domain.AdminPage:
    """The simple page; what the add-on's own page only shows cannot be changed here either."""
    simple = admin_shape.fallback(package, offer.settings)
    if offer.admin_page is None:
        return simple
    fixed = {
        f.key for s in offer.admin_page.sections for f in s.fields if getattr(f, "read_only", False)
    }
    (section,) = simple.sections
    fields = tuple(dataclasses.replace(f, read_only=f.key in fixed) for f in section.fields)
    return dataclasses.replace(simple, sections=(dataclasses.replace(section, fields=fields),))


def _checked_page(
    page: domain.AdminPage, words: _Words, offer: module_directory.Offer, taken: set[str]
) -> dict[str, Any]:
    """The page of an add-on with all its secrets; raises what would stop the interface."""
    if isinstance(page.order, bool) or not isinstance(page.order, int | float):
        raise TypeError(f"order is not a number: {page.order!r}")
    if not page.into and page.name in taken:
        raise ValueError(f"the page name {page.name!r} is taken")
    named = {secret for section in page.sections for secret in section.secrets}
    missing = tuple(name for name, _ in offer.secrets if name not in named)
    if missing:
        *others, last = page.sections
        last = dataclasses.replace(last, secrets=(*last.secrets, *missing))
        page = dataclasses.replace(page, sections=(*others, last))
    found = _page(page, words, {"kind": offer.kind, "name": offer.name})
    commands = {command.name for command in offer.commands}
    names = {kind: _action_name(offer.name, kind) for kind in ACTIONS}
    found["actions"] = {kind: name for kind, name in names.items() if name in commands}
    json.dumps(found)
    return found


def _page(page: domain.AdminPage, words: _Words, addon: dict[str, str] | None) -> dict[str, Any]:
    return {
        "name": page.name,
        "group": page.group,
        "title": words.get(f"admin.page.{page.name}.title"),
        "intro": words.get(f"admin.page.{page.name}.intro"),
        "addon": addon,
        "actions": {},
        "senders": None,
        "sections": [_section(page.name, section, words, addon) for section in page.sections],
    }


def _section(
    page: str, section: domain.AdminSection, words: _Words, addon: dict[str, str] | None
) -> dict[str, Any]:
    place = f"{page}.{section.name}"
    condition = None
    if section.condition is not None:
        key, value = section.condition
        condition = {"key": key, "value": value}
    return {
        "name": section.name,
        "title": words.get(f"admin.section.{place}.title"),
        "text": words.get(f"admin.section.{place}.text"),
        "addon": addon,
        "widget": section.widget,
        "advanced": section.advanced,
        "condition": condition,
        "rows": [
            {"name": row, "title": words.get(f"admin.row.{place}.{row}")} for row in section.rows
        ],
        "columns": [
            {"name": column, "title": words.get(f"admin.column.{place}.{column}")}
            for column in section.columns
        ],
        "fields": [dataclasses.asdict(field) for field in section.fields],
        "secrets": list(section.secrets),
    }


def _add_senders(
    shown: Iterable[dict[str, Any]], offers: Iterable[module_directory.Offer], log_folder: Path
) -> None:
    """Adds the remembered unknown senders to the pages whose add-on has them; an add-on that fails
    has none, with a line in the log."""
    by_place = {(offer.kind, offer.name): offer for offer in offers}
    for page in shown:
        addon = page["addon"]
        offer = None if addon is None else by_place[addon["kind"], addon["name"]]
        ask = None if offer is None or offer.admin_page is None else offer.admin_page.senders
        if ask is None:
            continue
        found, error = _foreign(
            lambda ask=ask: [
                {"identifier": str(s.identifier), "name": str(s.name), "last": str(s.last)}
                for s in ask(log_folder)
            ]
        )
        if error is not None:
            _log.warning("Unknown senders of %s not readable: %s", page["name"], type(error))
        page["senders"] = found or []


def _insert(sections: list[dict[str, Any]], new: list[dict[str, Any]]) -> None:
    """Puts the sections of an add-on behind the choice and what already stands behind it from
    other add-ons; without a choice at the end."""
    place = next(
        (n + 1 for n, section in enumerate(sections) if section["widget"] in CHOICE_WIDGETS),
        len(sections),
    )
    while place < len(sections) and sections[place]["addon"] is not None:
        place += 1
    sections[place:place] = new


def _table_labels(shown: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """The readable names of the settings in tables, from row and column."""
    labels = {}
    for page in shown:
        for section in page["sections"]:
            cells = [(row, column) for row in section["rows"] for column in section["columns"]]
            for field, (row, column) in zip(section["fields"], cells, strict=False):
                labels[field["key"]] = f"{row['title']}{PART}{column['title']}"
    return labels


def _module(
    offer: module_directory.Offer, page: Mapping[str, Any] | None, into: str, values: Any
) -> dict[str, Any]:
    """The row of an add-on: `title` and `intro` from its page, also if the sections of that stand
    on a page of the core (`page` names where); `quota` is what a connector recommends."""
    title, intro = ("", "") if page is None else (page["title"], page["intro"])
    return {
        "kind": offer.kind,
        "name": offer.name,
        "title": title or offer.name,
        "intro": intro,
        "enabled": offer.name in _chosen(values)[offer.kind],
        "reason": offer.reason,
        "need": list(offer.need),
        "quota": offer.quota,
        "commands": [command.name for command in offer.commands],
        "page": None if page is None else into or page["name"],
    }


def _not_there(modules: Iterable[Mapping[str, Any]], values: Any) -> list[dict[str, Any]]:
    """The add-ons the config names but no folder has, so that they can be switched off."""
    there = {(module["kind"], module["name"]) for module in modules}
    return [
        _module(
            module_directory.Offer(
                name=name,
                kind=kind,
                settings=(),
                secrets=(),
                wording=None,
                need=(),
                commands=(),
                admin_page=None,
                reason=f"vbkb.addons.{_PREFIX[kind]}{name} is in none of the add-on folders",
            ),
            None,
            "",
            values,
        )
        for kind, names in _chosen(values).items()
        for name in names
        if (kind, name) not in there
    ]


def _chosen(values: Mapping[str, Any]) -> dict[str, tuple[str, ...]]:
    """What the config switches on, per kind of offer."""
    return {
        "addon": tuple(dict.fromkeys(values[module_directory.ENABLED])),
        "connector": tuple(filter(None, (values[CONNECTOR],))),
        "calculator": tuple(filter(None, (values[CALCULATOR],))),
    }


def _secrets(
    shown: Iterable[Mapping[str, Any]],
    offers: Iterable[module_directory.Offer],
    round_: settings.Settings,
) -> list[dict[str, Any]]:
    """Every secret on the pages once: name, purpose and whether it is set (none: the secrets file
    cannot be read)."""
    by_place = {(offer.kind, offer.name): offer for offer in offers}
    purposes: dict[str, str] = {}
    for page in shown:
        for section in page["sections"]:
            addon = section["addon"]
            offer = None if addon is None else by_place[addon["kind"], addon["name"]]
            for name in section["secrets"]:
                if name not in purposes:
                    purposes[name] = _purpose(name, offer)
    file, problem = _attempt(lambda: secret_store.location(round_))
    found = []
    for name, purpose in purposes.items():
        is_set = None
        if problem is None:
            is_set, _ = _attempt(lambda name=name: secret_store.is_set(file, name))
        found.append({"name": name, "purpose": purpose, "is_set": is_set})
    return found


def _purpose(name: str, offer: module_directory.Offer | None) -> str:
    """The readable name of the secret, otherwise the purpose the add-on gives in `SECRETS`."""
    key = f"admin.secret.{name.lower()}"
    if offer is None:
        return _CORE.get(key) or name
    texts = {} if offer.admin_page is None else offer.admin_page.texts
    words = _Words(offer.wording, texts)
    return words.get(key) or words.get(dict(offer.secrets).get(name, "")) or name


# --- Actions ----------------------------------------------------------------------------------


def _action_name(addon: str, kind: str) -> str:
    return kind if kind == RELEASE else f"{addon}-{kind}"


def _action_kind(addon: str, action: str) -> str | None:
    """Which of `ACTIONS` this command of the add-on is, or none."""
    return next((kind for kind in ACTIONS if _action_name(addon, kind) == action), None)


def _arguments_fit(kind: str, arguments: Sequence[str]) -> bool:
    if kind == RELEASE:
        return len(arguments) == 2
    return not arguments or (kind == READ_POINTER and list(arguments) == [NEW])


def _command_line(kind: str, addon: str, arguments: Sequence[str]) -> list[str]:
    """The arguments as the command expects them. Behind `--` an identifier or a name is never
    taken for a switch, whatever it begins with."""
    return ["--", addon, *arguments] if kind == RELEASE else list(arguments)


def _question(addon: module_directory.Addon, command: module_directory.AddonCommand) -> str:
    """What the interface asks before the read pointer is created."""
    page = addon.admin_page
    words = _Words(addon.wording, page.texts if isinstance(page, domain.AdminPage) else {})
    name = page.name if isinstance(page, domain.AdminPage) else addon.name
    return words.get(f"admin.confirm.{name}.read_pointer") or words.get(command.help)


class _Turn:
    """The lock of the requests for this thread: held until the end of the block, or until the
    thread opens a connection. By then a command has read its config, which sets language and
    search path of the process."""

    _here = threading.local()

    def __init__(self, lock: threading.Lock) -> None:
        self._lock = lock

    def __enter__(self) -> None:
        _listen()
        self._lock.acquire()
        self._here.turn = self

    def __exit__(self, *_: object) -> None:
        self.give_up()

    @classmethod
    def give_up(cls) -> None:
        turn = getattr(cls._here, "turn", None)
        if turn is not None:
            cls._here.turn = None
            turn._lock.release()


@functools.cache
def _listen() -> None:
    """Lets `_Turn` hear of connections; only once, Python never lets go of an audit hook."""

    def heard(event: str, _: object) -> None:
        if event in NETWORK:
            _Turn.give_up()

    sys.addaudithook(heard)


def _run(
    function: Callable[[Sequence[str]], int], config: Path, arguments: Sequence[str]
) -> tuple[int, list[str]]:
    """Runs a command in this process; its return value and what its add-on reports meanwhile, not
    the core below it."""
    with _Collect(function.__module__.rpartition(".")[0]) as lines:
        code = function(["--config", str(config), *arguments])
    return code, lines


class _Collect(logging.Handler):
    """Collects what the modules of `package` log in this thread. Beside it the overview may be
    asking the same add-on, and saving goes on: the loggers of the others stay untouched."""

    def __init__(self, package: str) -> None:
        super().__init__(logging.INFO)
        self.lines: list[str] = []
        self.thread_id = threading.get_ident()
        self.package = logging.getLogger(package)
        self.before = self.package.level

    def emit(self, record: logging.LogRecord) -> None:
        if record.thread == self.thread_id and not getattr(record, log.COMMAND_LINE, False):
            self.lines.append(record.getMessage())

    def __enter__(self) -> list[str]:
        # The lines of the command come at INFO, even where the log is not set up (yet).
        if not self.package.isEnabledFor(logging.INFO):
            self.package.setLevel(logging.INFO)
        self.package.addHandler(self)
        return self.lines

    def __exit__(self, *_: object) -> None:
        self.package.removeHandler(self)
        self.package.setLevel(self.before)


# --- Settings ---------------------------------------------------------------------------------


def _shape(
    key: str,
    entry: registry.Entry,
    words: _Words,
    label: str = "",
    explanation: str = "",
    above: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Type, limits and texts of a setting or of a field in an object list (`key` with the names of
    the fields). A part that contains itself has no `fields` at its repetition, but `repeats`: the
    key whose fields it has. The explanation comes without the `config_reference.HINTS`: the page
    says them itself."""
    explanation = explanation or f"config.{key}"
    above = above or {}
    shape: dict[str, Any] = {
        "type": entry.type.value,
        "default": _plain(entry.default),
        "selection": list(entry.selection),
        "smallest": entry.smallest,
        "largest": entry.largest,
        "also_allowed": list(entry.also_allowed),
        "fields": {},
        "label": label or words.get(f"admin.label.{key}") or key,
        "unit": words.get(f"admin.unit.{key}"),
        "explanation": words.get(explanation, **dict.fromkeys(config_reference.HINTS, "")),
    }
    if entry.type is not registry.Type.OBJECT:
        return shape
    if entry.part in above:
        return {**shape, "repeats": above[entry.part]}
    if entry.part is not None:
        above = {**above, entry.part: key}
        explanation = f"config.part.{entry.part}"
    shape["fields"] = {
        name: _shape(
            f"{key}.{name}", field, words, explanation=f"{explanation}.{name}", above=above
        )
        for name, field in registry.fields(entry).items()
    }
    return shape


def _plain(value: Any) -> Any:
    """Only what JSON knows: the read-only values of the registry as lists and objects."""
    if isinstance(value, Mapping):
        return {key: _plain(entry) for key, entry in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(entry) for entry in value]
    return value


# --- Checking changes -------------------------------------------------------------------------


def _message(code: str, key: str = "", label: str = "", detail: str | None = "") -> dict[str, str]:
    return {"code": code, "key": key, "label": label, "detail": detail or ""}


def _refused(reason: str, messages: Sequence[Mapping[str, str]] = ()) -> dict[str, Any]:
    return {"ok": False, "reason": reason, "messages": list(messages)}


def _change_messages(
    read: _Read, changes: Mapping[str, Any], remove: Sequence[str]
) -> list[dict[str, str]]:
    """Everything that speaks against the changes themselves; whether the config stays valid with
    them, `_afterwards` says."""
    entries = registry.entries(read.addons)
    shapes = read.state["settings"]
    read_only = {
        field["key"]
        for page in read.state["pages"]
        for section in page["sections"]
        for field in section["fields"]
        if field["read_only"]
    }
    messages = []
    for key in dict.fromkeys((*changes, *remove)):
        if key not in entries:
            messages.append(_message("unknown_setting", key, key))
        elif key in read_only:
            messages.append(_message("read_only", key, shapes[key]["label"]))
        elif key in changes and key in remove:
            messages.append(_message("set_and_removed", key, shapes[key]["label"]))
    known = {key: value for key, value in changes.items() if key in entries}
    return messages + _value_messages(known, entries, shapes)


def _value_messages(
    changes: Mapping[str, Any],
    entries: Mapping[str, registry.Entry],
    shapes: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, str]]:
    """One message per wrong value, named by its label instead of its key."""
    messages = []
    for key, value in changes.items():
        for error in load.value_check(key, entries[key], value).error:
            place, _, detail = error.removeprefix(key).partition(": ")
            messages.append(
                _message("invalid_value", key, _place_label(shapes, key, place), detail)
            )
    return messages


def _place_label(shapes: Mapping[str, Mapping[str, Any]], key: str, place: str) -> str:
    """The readable name of a place in a value: `[1].path` of the volumes is "Volumes › 2 ›
    Path"."""
    shape = shapes[key]
    parts = [shape["label"]]
    for number, field in _PLACE.findall(place):
        if number:
            parts.append(str(int(number) + 1))
            continue
        shape = _fields(shapes, shape)[field]
        parts.append(shape["label"])
    return PART.join(parts)


def _fields(shapes: Mapping[str, Mapping[str, Any]], shape: Mapping[str, Any]) -> Mapping[str, Any]:
    """The fields of an object list, also at the repetition of a part."""
    if "repeats" not in shape:
        return shape["fields"]
    key = next(k for k in shapes if shape["repeats"] == k or shape["repeats"].startswith(k + "."))
    found = shapes[key]
    for field in filter(None, shape["repeats"].removeprefix(key).split(".")):
        found = found["fields"][field]
    return found["fields"]


def _afterwards(read: _Read, config: Path, raw: Mapping[str, Any]) -> list[dict[str, str]]:
    """What speaks against `raw` as the new content of the config, read like the next round would
    (`module_directory.read`): with the add-ons that run then. Empty: it is valid.

    What it finds stays set for the process, the search path of the add-ons and the language;
    every reading sets both anew, `Admin.save` at once if it refuses."""

    def check(addons: Iterable[domain.AddonSettings]) -> str | None:
        return _attempt(lambda: load.evaluate(config, raw, addons=addons))[1]

    found, problem = _attempt(lambda: _upfront(read, config, raw))
    if found is None:
        return [_message("config_unusable", detail=problem)]
    values, directory = found
    problem = check(directory.settings)
    if problem is None:
        return []
    parts = [
        (CONNECTOR, values[CONNECTOR], directory.connector),
        (CALCULATOR, values[CALCULATOR], directory.calculator),
        *((module_directory.ENABLED, addon.name, addon) for addon in directory.addons),
    ]
    settings_ = read.state["settings"]
    messages = [
        _message("module_unusable", key, f"{settings_[key]['label']}{PART}{name}", reason)
        for key, name, part in parts
        if part is not None and (reason := check(part.settings)) is not None
    ]
    return messages or [_message("config_unusable", detail=problem)]


def _shape_messages(read: _Read, after: Mapping[str, Any]) -> list[dict[str, str]]:
    """Why the project page or the parties list would no longer be valid. Each is judged on its
    own, and only if it was valid before: whoever has mistakes in it can correct them one by one."""
    before = read.state["values"]
    messages = []
    if not self_check.page(before):
        messages += [
            _shape_message(read, "shape_invalid", "dossier.page", error)
            for error in self_check.page(after)
        ]
    if not _party_errors(before):
        messages += [
            _shape_message(read, "parties_invalid", PARTY_FIELDS, error)
            for error in _party_errors(after)
        ]
    return messages


def _party_errors(values: Mapping[str, Any]) -> tuple[str, ...]:
    return self_check.party_fields(values) if values[PARTIES] else ()


def _shape_message(read: _Read, code: str, key: str, error: str) -> dict[str, str]:
    """The message about an error of `config.page_shape` in the setting `key`."""
    shapes = read.state["settings"]
    place = _SHAPE_PLACE.match(error)
    if place is not None:
        label = f"{shapes[key]['label']}{PART}{int(place[1]) + 1}"
        return _message(code, key, label, error[place.end() :])
    # Without a section the message begins with its setting, if it is about one.
    name, _, detail = error.partition(": ")
    if name in SHAPE_KEYS:
        return _message(code, name, shapes[name]["label"], detail)
    return _message(code, key, shapes[key]["label"], error)


def _upfront(
    read: _Read, config: Path, raw: Mapping[str, Any]
) -> tuple[dict[str, Any], module_directory.Directory]:
    """The core settings of `raw` and what runs with them; sets language and search path."""
    values = load.evaluate(config, raw).values
    catalog.use(values["language"])
    return values, module_directory.directory(
        values[module_directory.ENABLED],
        values[CONNECTOR],
        values[CALCULATOR],
        read.round.start.work_dir,
        addon_paths=values[module_directory.ADDON_PATHS],
    )


def _dossiers(change: settings_change.Change | None) -> dict[str, Any]:
    """The part `dossiers` of an answer; empty if the change does not concern them."""
    if change is None or change.consequences is None:
        return {}
    return {"dossiers": settings_change.as_data(change.consequences)}


def _setup_again(before: Mapping[str, Any], after: Mapping[str, Any]) -> bool:
    """Whether the wake plan changes and energy saving mode applies before or afterwards."""
    return any(before[key] != after[key] for key in time_rule.WAKE_KEYS) and any(
        time_rule.energy_saving(time_rule.quiet_rest(values.__getitem__))
        for values in (before, after)
    )


def _differences(
    read: _Read, content: backup.Content
) -> tuple[dict[str, tuple[Any, Any]], list[str]]:
    """Per setting that a backup changes its value now and afterwards; and the reasons if something
    that it switches on would not run (`_not_running`). A setting of an add-on that
    can only be loaded in one of the two states has its default in the other; one that is unknown
    afterwards has no value then and is left out. `RunImpossible` if a location is missing, which
    `_afterwards` does not check because saving cannot change it.

    Like `_afterwards`, it leaves language and search path as the backup has them."""
    config, raw = content.config, content.raw
    core, directory = _upfront(read, config, raw)
    for key in settings.LOCATIONS:
        if not Path(core[key]).is_absolute():
            raise domain.RunImpossible(f"{key} in {config} is not a full path: {core[key]!r}")
    _, addons = _usable(
        config,
        raw,
        directory,
        core.__getitem__,
        module_directory.offers(read.round.start.work_dir),
    )
    after = load.evaluate(config, raw, addons=addons, supplement=False, expand=False).values
    entries = registry.entries(addons)
    before = read.state["values"]

    def now(key: str) -> Any:
        if key in before:
            return before[key]
        return _plain(registry.default_value(key, entries[key], after["language"]))

    pairs = {key: (now(key), value) for key, value in after.items()}
    changes = {key: pair for key, pair in pairs.items() if pair[0] != pair[1]}
    return changes, _not_running(core, directory)


def _not_running(values: Mapping[str, Any], directory: module_directory.Directory) -> list[str]:
    """The reasons of the directory if an add-on, the connector or the calculator that `values`
    switch on does not run; without a calculator the connector does not run either. If all of them
    run, there is none, even if a folder is missing that nobody needs."""
    running = {addon.name for addon in directory.addons}
    ai_stopped = bool(values[CONNECTOR]) and directory.connector is None
    if not ai_stopped and running.issuperset(values[module_directory.ENABLED]):
        return []
    return [reason.text for reason in directory.findings]


# --- Object lists as they stand in the file ---------------------------------------------------


def _merged(entry: registry.Entry, value: Any, written: Any) -> Any:
    """The new `value` of a setting, for an object list with its entries as they are `written` in
    the file so far: an unchanged one exactly so, a changed one with only its changes. Which entry
    a changed one was: the one it has most in common with; if nothing is the same any more, the
    one at its place, as long as the list has not become longer or shorter."""
    if entry.type is not registry.Type.OBJECT or not isinstance(written, list | tuple):
        return value
    fields = registry.fields(entry)
    old = [_filled(entry, item) for item in written]
    new = [_filled(entry, item) for item in value]
    result = list(value)
    left = dict(enumerate(old))
    changed = []
    for place, item in enumerate(new):
        same = next((n for n, other in left.items() if other == item), None)
        if same is None:
            changed.append(place)
        else:
            result[place] = written[same]
            left.pop(same)
    pairs = sorted(
        (-_common(fields, new[place], other), abs(place - n), place, n)
        for place in changed
        for n, other in left.items()
    )
    for common, distance, place, n in pairs:
        in_place = distance == 0 and len(old) == len(new)
        if place in changed and n in left and (common or in_place):
            changed.remove(place)
            left.pop(n)
            result[place] = _merged_item(fields, value[place], written[n], new[place], old[n])
    return result


def _merged_item(
    fields: Mapping[str, registry.Entry],
    value: Mapping[str, Any],
    written: Mapping[str, Any],
    new: Mapping[str, Any],
    old: Mapping[str, Any],
) -> dict[str, Any]:
    """The `written` entry with the changed fields; `new` and `old` are both with every field."""
    result = {**written, **{key: value[key] for key in value if key not in fields}}
    for name, field in fields.items():
        if new[name] != old[name]:
            result[name] = _merged(field, value.get(name, new[name]), written.get(name))
    return result


def _filled(entry: registry.Entry, item: Mapping[str, Any]) -> dict[str, Any]:
    """An entry of an object list with all its fields, as the interface has it."""
    return load.value_check("", entry, [item], expand=False).value[0]


def _common(
    fields: Mapping[str, registry.Entry], new: Mapping[str, Any], old: Mapping[str, Any]
) -> int:
    """In how many fields two entries are the same, without those that only have the default."""
    return sum(
        new[name] == old[name] and new[name] != _plain(field.default)
        for name, field in fields.items()
    )


# --- Week -------------------------------------------------------------------------------------


def _window(window: time_rule.Rest, now: datetime) -> dict[str, Any]:
    """The hours at which a window is open, asked hour by hour at `time_rule`: per weekday, and on
    a day that is not a rest day. Holidays do not belong to a week in general."""
    window = dataclasses.replace(window, holiday=frozenset())
    by_hours = dataclasses.replace(window, rest_days=frozenset())
    monday = datetime.combine(now.date() - timedelta(days=now.weekday()), datetime.min.time())
    week = [[monday + timedelta(days=day, hours=hour) for hour in range(24)] for day in range(7)]
    return {
        "week": [[t.hour for t in day if time_rule.in_quiet_window(t, window)] for day in week],
        "hours": [t.hour for t in week[0] if time_rule.in_quiet_window(t, by_hours)],
    }
