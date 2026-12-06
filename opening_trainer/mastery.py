"""Pure mastery classification per opening (for the progress overview).

Engine-/UI-independent and testable. From the existing training data
(attempts + accuracy) a simple bucket is derived:

- ``"neu"``     — never or hardly practised (< 1/4 of its positions)
- ``"wackelt"`` — practised, but accuracy below the threshold or < 3/4 covered
- ``"sitzt"``   — accuracy above the threshold and >= 3/4 of positions practised
"""
from __future__ import annotations

SITZT_ACCURACY = 0.85   # ab hier gilt eine geübte Eröffnung als „sitzt"

BUCKETS = ("sitzt", "wackelt", "neu")


NEU_COVERAGE = 0.25     # weniger als ein Viertel der Stellungen geübt = noch »neu«
SITZT_COVERAGE = 0.75   # »sitzt« erst, wenn mindestens drei Viertel geübt sind


def mastery_bucket(attempts: int, accuracy: float, coverage: float = 1.0) -> str:
    """Stuft eine Eröffnung anhand Versuche, Trefferquote (0..1) und Abdeckung
    (Anteil der geübten eigenen Stellungen, 0..1) ein. Ohne Abdeckung würde ein
    Kapitel schon »sitzen«, wenn nur seine ersten, mit anderen Kapiteln geteilten
    Züge geübt sind."""
    if attempts <= 0 or coverage < NEU_COVERAGE:
        return "neu"
    if accuracy >= SITZT_ACCURACY and coverage >= SITZT_COVERAGE:
        return "sitzt"
    return "wackelt"


def summarize_mastery(items: list[tuple[int, float]]) -> dict[str, int]:
    """Zählt, wie viele Eröffnungen in jeden Eimer fallen.

    ``items`` ist eine Liste von ``(versuche, trefferquote)`` oder
    ``(versuche, trefferquote, abdeckung)``.
    """
    counts = {b: 0 for b in BUCKETS}
    for item in items:
        counts[mastery_bucket(*item)] += 1
    return counts
