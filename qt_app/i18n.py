"""Tiny language system for the interface (German / English).

Texts are kept bilingually inline in the code: ``t("Üben", "Train")``. The
current language is set once at startup (from the settings); a change takes
effect after a restart. This keeps it simple, with no live rebuild.
"""
from __future__ import annotations

_LANG = "de"


def set_language(lang: str) -> None:
    """Setzt die aktuelle Sprache (\"de\" oder \"en\")."""
    global _LANG
    _LANG = "en" if str(lang).lower().startswith("en") else "de"


def language() -> str:
    return _LANG


def t(de: str, en: str) -> str:
    """Gibt je nach aktueller Sprache den deutschen oder englischen Text zurück."""
    return en if _LANG == "en" else de


def n_(n: int, de_one: str, de_many: str, en_one: str, en_many: str) -> str:
    """Zahl mit passendem Wort in der aktuellen Sprache: ``n_(1, "Stellung",
    "Stellungen", "position", "positions")`` → »1 Stellung«, bei 3 → »3 Stellungen«."""
    one = n == 1
    word = (de_one if one else de_many) if _LANG == "de" else (en_one if one else en_many)
    return f"{n} {word}"


def plural_(n: int, de_one: str, de_many: str, en_one: str, en_many: str) -> str:
    """Wie ``n_``, aber OHNE vorangestellte Zahl — für ganze Sätze, die die Zahl selbst
    enthalten: ``plural_(k, "1 Partie", f"{k} Partien", "1 game", f"{k} games")``."""
    one = n == 1
    return (de_one if one else de_many) if _LANG == "de" else (en_one if one else en_many)
