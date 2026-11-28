"""Analyse-Bausteine für den künftigen Theorie-Modus (ohne Qt).

- ``analyse_position``: MultiPV-Analyse einer Stellung mit vollständiger
  Hauptvariante je Kandidat und ehrlichem Vollständigkeits-Kennzeichen.
- ``analyse_move``: einen bestimmten Zug (z. B. den Repertoirezug) gezielt per
  ``root_moves`` bewerten — auch wenn er nicht unter den MultiPV-Kandidaten ist.
- ``evaluate_repertoire_move``: beides zusammen + Urteil (``engine_eval.judge``).
- ``engine_fingerprint``: Identität einer laufenden Engine für den
  Zwischenspeicher (Name, Binärdatei, Netz, ergebnisrelevante Optionen).

Analysiert wird immer die REINE Stellung (FEN ohne Zugverlauf): so hängt das
Ergebnis nur von der Stellung ab (inkl. 50-Züge-Zähler) und nicht davon, auf
welchem Weg sie erreicht wurde — Voraussetzung für korrektes Zwischenspeichern.
"""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass

import chess
import chess.engine

from opening_trainer.engine_eval import Evaluation, Verdict, judge

# Optionen ohne Einfluss auf das Suchergebnis (Protokoll, Zeitverwaltung, Anzeige).
_IRRELEVANT_OPTIONS = {"Debug Log File", "Ponder", "Move Overhead", "nodestime",
                       "UCI_ShowWDL", "NumaPolicy", "Clear Hash"}


def position_only(board: chess.Board) -> chess.Board:
    """Dieselbe Stellung ohne Zugverlauf (Engine bekommt nur die FEN)."""
    return chess.Board(board.fen(), chess960=board.chess960)


def position_key(board: chess.Board) -> str:
    """Vollständiger ergebnisrelevanter Stellungszustand: EPD (Figuren, Zugrecht,
    Rochaderechte, en passant) + 50-Züge-Zähler. Die Zugnummer ist irrelevant."""
    return f"{board.epd()} hmc{board.halfmove_clock}"


def engine_fingerprint(engine, path: str | None = None, multipv: int = 1) -> str:
    """Kurzer, stabiler Schlüssel für »dieselbe Engine mit denselben Einstellungen«.

    Enthält: Name/Autor, Binärdatei (Größe + Änderungszeit, falls Pfad bekannt),
    neuronales Netz (EvalFile/EvalFileSmall) und alle ergebnisrelevanten
    aktuell gesetzten UCI-Optionen (Threads, Hash, Skill Level, Syzygy …) sowie
    MultiPV."""
    parts = [str(engine.id.get("name", "")), str(engine.id.get("author", ""))]
    if path:
        try:
            st = os.stat(path)
            parts.append(f"bin:{st.st_size}:{int(st.st_mtime)}")
        except OSError:
            parts.append(f"bin:{path}")
    config = {}
    try:
        config = dict(engine.protocol.config)          # aktuelle, wirksame Werte
    except AttributeError:
        try:
            config = {k: o.default for k, o in engine.options.items()}
        except AttributeError:
            config = {}
    relevant = sorted((k, str(v)) for k, v in config.items()
                      if k not in _IRRELEVANT_OPTIONS and k != "MultiPV")
    parts.append(f"mpv:{int(multipv)}")
    digest = hashlib.sha256(repr((parts, relevant)).encode("utf-8")).hexdigest()[:16]
    name = str(engine.id.get("name", "engine"))
    return f"{name}#{digest}"


@dataclass(frozen=True)
class Candidate:
    rank: int                     # 1 = bester Zug
    move_uci: str
    san: str
    eval: Evaluation              # Weiß-Sicht, nach diesem Zug (Suche ab der Stellung)
    pv_uci: tuple                 # vollständige Hauptvariante (UCI)
    pv_san: tuple                 # dieselbe in SAN
    depth: int
    seldepth: int | None = None


@dataclass(frozen=True)
class PositionAnalysis:
    fen: str
    engine_id: str
    depth_requested: int | None
    multipv_requested: int
    candidates: tuple             # Candidate, nach Rang
    complete: bool                # alle angeforderten Linien in voller Tiefe?

    @property
    def best(self) -> Candidate | None:
        return self.candidates[0] if self.candidates else None

    def candidate_for(self, move_uci: str) -> Candidate | None:
        return next((c for c in self.candidates if c.move_uci == move_uci), None)


def _pv_san(board: chess.Board, pv) -> tuple:
    b = board.copy(stack=False)
    out = []
    for mv in pv:
        if mv not in b.legal_moves:
            break
        out.append(b.san(mv))
        b.push(mv)
    return tuple(out)


def _info_complete(info: dict, depth_requested: int | None) -> bool:
    if "score" not in info or not info.get("pv"):
        return False
    if depth_requested is None:
        return True
    if info["score"].is_mate():
        return True                       # Matt gefunden: Suche darf früher enden
    return int(info.get("depth", 0)) >= depth_requested


def _candidate(board: chess.Board, info: dict, rank: int) -> Candidate:
    pv = list(info["pv"])
    return Candidate(rank=rank, move_uci=pv[0].uci(), san=board.san(pv[0]),
                     eval=Evaluation.from_pov(info["score"]),
                     pv_uci=tuple(m.uci() for m in pv), pv_san=_pv_san(board, pv),
                     depth=int(info.get("depth", 0)), seldepth=info.get("seldepth"))


def analyse_position(engine, board: chess.Board, limit: chess.engine.Limit,
                     multipv: int = 1, engine_id: str = "") -> PositionAnalysis:
    """MultiPV-Analyse der Stellung (ohne Zugverlauf). ``complete`` ist nur True,
    wenn so viele Linien wie möglich (min(multipv, legale Züge)) vorliegen und
    jede die verlangte Tiefe erreicht hat — ein Zeitlimit, das früher greift,
    ergibt also ``complete=False``."""
    b = position_only(board)
    n_legal = b.legal_moves.count()
    want = max(1, min(int(multipv), n_legal)) if n_legal else 0
    infos = engine.analyse(b, limit, multipv=max(1, int(multipv))) if n_legal else []
    if isinstance(infos, dict):
        infos = [infos]
    cands = []
    complete = n_legal > 0 and len(infos) >= want
    for rank, info in enumerate(infos, 1):
        if not info.get("pv"):
            complete = False
            continue
        if not _info_complete(info, limit.depth):
            complete = False
        cands.append(_candidate(b, info, rank))
    return PositionAnalysis(fen=b.fen(), engine_id=engine_id, depth_requested=limit.depth,
                            multipv_requested=int(multipv), candidates=tuple(cands),
                            complete=complete and len(cands) >= want)


def analyse_move(engine, board: chess.Board, move: chess.Move,
                 limit: chess.engine.Limit) -> tuple[Candidate, bool]:
    """Bewertet GENAU diesen Zug (``root_moves``) — unabhängig davon, ob er unter
    den MultiPV-Kandidaten ist. Rückgabe: (Kandidat, vollständig?)."""
    b = position_only(board)
    if move not in b.legal_moves:
        raise ValueError(f"illegaler Zug {move.uci()} in {b.fen()}")
    info = engine.analyse(b, limit, root_moves=[move])
    if not info.get("pv"):
        info = {**info, "pv": [move]}
    cand = _candidate(b, info, rank=0)
    return cand, _info_complete(info, limit.depth)


@dataclass(frozen=True)
class MoveEvaluation:
    analysis: PositionAnalysis
    played: Candidate
    played_complete: bool
    verdict: Verdict
    from_multipv: bool            # True: Zug war unter den MultiPV-Kandidaten

    @property
    def complete(self) -> bool:
        return self.analysis.complete and self.played_complete


def evaluate_repertoire_move(engine, board: chess.Board, move: chess.Move,
                             limit: chess.engine.Limit, multipv: int = 1,
                             engine_id: str = "") -> MoveEvaluation:
    """Stellung per MultiPV analysieren und den Repertoirezug beurteilen. Ist der
    Zug kein Kandidat, wird er separat per ``root_moves`` gerechnet."""
    pa = analyse_position(engine, board, limit, multipv, engine_id)
    mover = board.turn
    played = pa.candidate_for(move.uci())
    from_mpv = played is not None
    played_complete = pa.complete
    if played is None:
        played, played_complete = analyse_move(engine, board, move, limit)
    best = pa.best
    if best is None:
        verdict = Verdict("ok", None)
    else:
        verdict = judge(best.eval, played.eval, mover, same_move=(best.move_uci == played.move_uci))
    return MoveEvaluation(pa, played, played_complete, verdict, from_mpv)
