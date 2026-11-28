"""Einheitliche Stellungsbewertung und Zug-Urteil (rein, ohne laufende Engine).

Regeln (Entwicklungsauftrag 2, Bewertungslogik):
1. Gespeichert/exportiert wird IMMER aus Weiß-Sicht (``Evaluation.white``).
2. Ein Centibauern-Verlust wird IMMER aus Sicht der ziehenden Partei gerechnet.
3. Matt ist ein eigener Datentyp (python-chess ``Mate``/``MateGiven``), keine
   Ersatzzahl.
4. Verpasstes erzwungenes Matt und Zug ins Matt werden ausdrücklich gekennzeichnet.
5. Zwischen Matt- und Normalbewertung wird KEIN künstlicher Centibauern-Verlust
   gebildet: sobald eine der beiden Seiten des Vergleichs ein Matt ist, ist der
   Verlust ``None`` und das Urteil folgt allein der Matt-Logik.
"""
from __future__ import annotations

from dataclasses import dataclass

import chess
import chess.engine

from opening_trainer.engine_review import classify_loss, mate_issue

OK = "ok"
INACCURACY = "ungenau"
BLUNDER = "patzer"
MISSED_MATE = "matt_verpasst"
INTO_MATE = "ins_matt"


@dataclass(frozen=True)
class Evaluation:
    """Bewertung einer Stellung aus WEISS-Sicht (python-chess-Score)."""

    white: chess.engine.Score

    # --- Erzeugen ---------------------------------------------------------
    @classmethod
    def from_pov(cls, score: chess.engine.PovScore) -> "Evaluation":
        return cls(score.white())

    @classmethod
    def cp(cls, cp_white: int) -> "Evaluation":
        return cls(chess.engine.Cp(int(cp_white)))

    @classmethod
    def mate_in(cls, n_white: int) -> "Evaluation":
        """Matt in N aus Weiß-Sicht (positiv: Weiß setzt matt)."""
        return cls(chess.engine.Mate(int(n_white)))

    # --- Lesen ------------------------------------------------------------
    @property
    def is_mate(self) -> bool:
        return self.white.is_mate()

    def for_side(self, color: chess.Color) -> chess.engine.Score:
        return self.white if color == chess.WHITE else -self.white

    def cp_for(self, color: chess.Color) -> int | None:
        """Centibauern aus Sicht von ``color`` — ``None`` bei Matt."""
        return None if self.is_mate else self.for_side(color).score()

    def mate_for(self, color: chess.Color) -> int | None:
        """Matt in N aus Sicht von ``color`` (positiv = ``color`` setzt matt) —
        ``None`` ohne Matt. Bereits gegebenes Matt: 0 (gewonnen) bzw. -0 → 0
        mit ``is_won``/``is_lost`` unterscheiden."""
        return self.for_side(color).mate() if self.is_mate else None

    def is_lost_for(self, color: chess.Color) -> bool:
        s = self.for_side(color)
        return s.is_mate() and s < chess.engine.Cp(0)

    # --- Speichern --------------------------------------------------------
    def to_dict(self) -> dict:
        if self.is_mate:
            m = self.white.mate()
            return {"mate": m, "winning": bool(self.white > chess.engine.Cp(0))}
        return {"cp": self.white.score()}

    @classmethod
    def from_dict(cls, d: dict) -> "Evaluation":
        if "mate" in d:
            m = int(d["mate"])
            if m == 0:
                return cls(chess.engine.MateGiven if d.get("winning") else -chess.engine.MateGiven)
            return cls(chess.engine.Mate(m))
        return cls(chess.engine.Cp(int(d["cp"])))


@dataclass(frozen=True)
class Verdict:
    kind: str                       # OK | INACCURACY | BLUNDER | MISSED_MATE | INTO_MATE
    loss_cp: int | None             # nur ohne Matt, sonst None (Regel 5)
    best_mate: int | None = None    # Matt in N aus Sicht des Ziehenden nach dem besten Zug
    played_mate: int | None = None  # dito nach dem gespielten Zug

    @property
    def severity(self) -> str | None:
        """Kompatible Einstufung für die bestehende Anzeige: patzer/ungenau/None."""
        if self.kind in (BLUNDER, MISSED_MATE, INTO_MATE):
            return "patzer"
        if self.kind == INACCURACY:
            return "ungenau"
        return None


def cp_loss(best: Evaluation, played: Evaluation, mover: chess.Color) -> int | None:
    """Verlust in Centibauern aus Sicht des Ziehenden; ``None``, sobald Matt im
    Spiel ist (kein künstlicher Verlust aus Matt-Ersatzzahlen)."""
    b, p = best.cp_for(mover), played.cp_for(mover)
    if b is None or p is None:
        return None
    return b - p


def judge(best: Evaluation, played: Evaluation, mover: chess.Color,
          same_move: bool = False) -> Verdict:
    """Urteil über einen Zug: Bewertung nach dem besten Zug vs. nach dem gespielten
    Zug (beide als Weiß-Sicht-``Evaluation``), aus Sicht von ``mover``."""
    bm, pm = best.mate_for(mover), played.mate_for(mover)
    loss = cp_loss(best, played, mover)
    if same_move:
        return Verdict(OK, 0 if loss is not None else None, bm, pm)
    mi = mate_issue(bm, pm)
    if mi == "matt_verpasst":
        return Verdict(MISSED_MATE, None, bm, pm)
    if mi == "ins_matt":
        return Verdict(INTO_MATE, None, bm, pm)
    if loss is None:
        # Matt auf mindestens einer Seite, aber kein Fehler im Matt-Sinn
        # (langsameres eigenes Matt, ohnehin verlorene Stellung …).
        return Verdict(OK, None, bm, pm)
    sev = classify_loss(loss, played.cp_for(mover))
    kind = BLUNDER if sev == "patzer" else INACCURACY if sev == "ungenau" else OK
    return Verdict(kind, loss, bm, pm)
