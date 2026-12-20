"""Katalog der Anzeigetexte: je Sprache ein Wörterbuch Schlüssel → Wortlaut, und die eine Sprache
der Installation.

Die Sprachen stehen nirgends als Liste: eine Sprache ist eine Sprachdatei `<code>.py` (zwei
Kleinbuchstaben, für eine Landesvariante dazu `_` und zwei weitere, etwa `en_gb`) mit `TEXTS` im
Paket eines Teils; die Sprachen der Installation sind die
Sprachdateien des Kerns (`CORE`), die dort zusätzlich `NAME` tragen (der englische Name der
Sprache für den Auftrag an die KI). Eine neue Sprache ist also nur eine neue Datei.

Die Sprachen der Installation werden einmal ermittelt (`recognize`, beim ersten Gebrauch) und
gelten danach fest — eine Quelle für die Auswahl der Einstellung `language` und für `use`; danach
liest keiner der beiden den Ordner. Eine Sprachdatei, die zur Laufzeit dazukommt, gilt erst nach
einem Neustart (oder einem ausdrücklichen `recognize`).

Die Sprache setzt `use` (der Start eines Befehls, der Dauerbetrieb in jeder Runde); sie ist der
einzige Zustand. Anfangs gilt `en`. Ein fehlender Schlüssel ist ein `KeyError` — es gibt keinen
Rückgriff auf eine andere Sprache.
"""

import importlib
import importlib.util
import pkgutil
import re
from collections.abc import Mapping
from types import MappingProxyType, ModuleType

# The package of the core language files: their codes are the languages of the installation.
CORE = "vbkb.render.wording"

_CODE = re.compile(r"[a-z]{2}(?:_[a-z]{2})?")

_state: dict[str, object] = {"language": "en", "languages": None, "core": CORE}


def _codes(package: str) -> tuple[str, ...]:
    """The codes of the language files in the package, sorted; reads only the package folder."""
    spec = importlib.util.find_spec(package)
    if spec is None or spec.submodule_search_locations is None:
        raise ValueError(f"{package} is not a package")
    return tuple(
        sorted(
            found.name
            for found in pkgutil.iter_modules(spec.submodule_search_locations)
            if not found.ispkg and _CODE.fullmatch(found.name)
        )
    )


def _language_file(package: str, code: str) -> ModuleType:
    return importlib.import_module(f"{package}.{code}")


def language_files(package: str) -> Mapping[str, ModuleType]:
    """The language files of a package: code → module, as found in its folder."""
    return MappingProxyType({code: _language_file(package, code) for code in _codes(package)})


def recognize(package: str = CORE) -> tuple[str, ...]:
    """Determines the languages of the installation from the language files of `package` (the
    core) and fixes them; reads its folder. Called on first use; a test calls it with its own
    package and afterwards with `CORE` again."""
    _state["languages"] = _codes(package)
    _state["core"] = package
    return _state["languages"]


def languages() -> tuple[str, ...]:
    """The languages of the installation: the codes of the core language files, determined once
    (`recognize`)."""
    if _state["languages"] is None:
        return recognize()
    return _state["languages"]


def use(language: str) -> None:
    """Stellt die Sprache aller Kataloge ein; eine Sprache ohne Sprachdatei des Kerns ist ein
    `ValueError`, der die vorhandenen nennt."""
    present = languages()
    if language not in present:
        raise ValueError(f"unknown language {language!r}, known: {', '.join(present)}")
    _state["language"] = language


def language() -> str:
    """Die eingestellte Sprache."""
    return _state["language"]


def language_name() -> str:
    """Der Name der eingestellten Sprache für den Auftrag an die KI (`NAME` ihrer Sprachdatei
    des Kerns), etwa `German`."""
    return _language_file(_state["core"], language()).NAME


class Catalog:
    """Die Texte eines Teils (Kern oder Paket), je Sprache ein Wörterbuch. Welche Sprachen, ist
    Sache des Teils (mindestens eine, je benannt mit ihrem Code). Die Wörterbücher werden nicht
    kopiert: wer eines ändert (Tests), ändert den Katalog."""

    def __init__(self, **per_language: Mapping[str, str]) -> None:
        if not per_language:
            raise ValueError("catalog without a language")
        wrong = [lang for lang in per_language if not _CODE.fullmatch(lang)]
        if wrong:
            raise ValueError(
                f"not a language code (two lowercase letters, optionally _ and two more): {wrong}"
            )
        self.per_language: Mapping[str, Mapping[str, str]] = MappingProxyType(dict(per_language))

    @classmethod
    def of_package(cls, package: str) -> "Catalog":
        """The catalog from the language files of a package (`TEXTS` of each); a package without
        a language file is a `ValueError`."""
        files = language_files(package)
        if not files:
            raise ValueError(f"{package} has no language file (<code>.py with TEXTS)")
        return cls(**{code: file.TEXTS for code, file in files.items()})

    def text(self, key: str, **values: object) -> str:
        """Der Wortlaut zum Schlüssel in der eingestellten Sprache mit gefüllten Platzhaltern;
        unbekannter Schlüssel oder fehlender Wert ist ein `KeyError`."""
        return self.per_language[language()][key].format(**values)

    def keys(self, language: str) -> frozenset[str]:
        """Alle Schlüssel einer Sprache."""
        return frozenset(self.per_language[language])

    def has(self, key: str) -> bool:
        """Ob der Schlüssel in der eingestellten Sprache steht."""
        return key in self.per_language[language()]
