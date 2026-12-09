"""Absicherung für python-chess 1.11.2 (siehe docs/ABHAENGIGKEITEN.md).

Wird eine Engine weggeworfen, während sie noch rechnet (z. B. weil sie nicht antwortet
und die Zeitgrenze abläuft), ruft die Bibliothek beim Aufräumen
``AnalysisResult.set_exception`` auf ein schon erledigtes Ergebnis auf. Unter
Python 3.14 löst das ``InvalidStateError`` aus, das Aufräumen bricht ab und der
Hintergrund-Faden der Engine läuft für immer weiter (die Testreihe beendete sich
deshalb nicht; in der App blieb je weggeworfener Engine ein toter Faden zurück).

Die Absicherung tut nur dann nichts, wenn das Ergebnis schon feststeht — genau wie
``set_finished`` derselben Klasse es selbst bereits macht."""
from __future__ import annotations

_installed = False


def install() -> None:
    global _installed
    if _installed:
        return
    import chess.engine
    cls = getattr(chess.engine, "AnalysisResult", None)
    original = getattr(cls, "set_exception", None)
    if cls is None or original is None:
        return

    def set_exception(self, exc):
        finished = getattr(self, "_finished", None)
        if finished is not None and finished.done():
            self._kork()                 # wartende Leser trotzdem aufwecken (wie set_finished)
            return
        original(self, exc)

    cls.set_exception = set_exception
    _installed = True
