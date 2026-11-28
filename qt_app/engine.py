"""Stockfish integration for the repertoire check.

Finds the Stockfish executable on the machine and evaluates positions. The
*judgement* logic (blunder/inaccuracy) is kept separate in
``opening_trainer/engine_review.py`` and is testable there without an engine.
"""
from __future__ import annotations

import os
import shutil
import stat
from pathlib import Path

import chess
import chess.engine

from opening_trainer.engine_review import MoveIssue, classify_loss, judge_deviation, mate_issue
from qt_app.paths import bundled_stockfish

# Übliche Orte, an denen Stockfish liegt (Homebrew, manuelle Installation).
_CANDIDATES = [
    "/opt/homebrew/bin/stockfish",
    "/usr/local/bin/stockfish",
    "/usr/bin/stockfish",
    "/opt/local/bin/stockfish",
]


def _ensure_executable(path: Path) -> None:
    """Stellt sicher, dass die Datei ausführbar ist (das Verpacken kann das
    Ausführbar-Bit verlieren)."""
    try:
        mode = path.stat().st_mode
        path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    except OSError:
        pass


def find_stockfish() -> Path | None:
    """Sucht die Stockfish-Programmdatei.

    Zuerst die mit der App ausgelieferte Datei (damit es auch ohne Homebrew
    läuft), dann eine System-Installation. Gibt ``None`` zurück, wenn keine
    gefunden wird.
    """
    bundled = bundled_stockfish()
    if bundled is not None:
        _ensure_executable(bundled)
        return bundled
    found = shutil.which("stockfish")
    if found:
        return Path(found)
    for cand in _CANDIDATES:
        if Path(cand).exists():
            return Path(cand)
    return None


# Mate-Bewertungen auf eine große Zahl abbilden, damit sie als Centibauern rechnen.
_MATE_CP = 10000


def _cp(score: chess.engine.PovScore, side: chess.Color) -> int:
    return score.pov(side).score(mate_score=_MATE_CP)


def judge_user_move(
    engine: chess.engine.SimpleEngine,
    fen_before: str,
    expected_san: str,
    played_uci: str,
    limit: chess.engine.Limit,
) -> dict | None:
    """Beurteilt einen vom Repertoire abweichenden Zug beim Üben.

    Vergleicht die Stellung nach dem gespielten Zug mit der nach dem
    Repertoire-Zug (beide aus Sicht des Ziehenden) und stuft ein:
    gleichwertig / ungenau / fehler. Gibt ``None`` zurück, wenn die Züge
    nicht deutbar sind.
    """
    board = chess.Board(fen_before)
    side = board.turn
    try:
        expected_move = board.parse_san(expected_san)
        played_move = chess.Move.from_uci(played_uci)
    except (ValueError, chess.InvalidMoveError):
        return None
    if expected_move not in board.legal_moves or played_move not in board.legal_moves:
        return None

    def eval_after(move: chess.Move) -> int:
        b = board.copy()
        b.push(move)
        return _cp(engine.analyse(b, limit)["score"], side)

    expected_cp = eval_after(expected_move)
    played_cp = eval_after(played_move)
    loss = expected_cp - played_cp
    return {
        "category": judge_deviation(loss, played_cp),
        "loss_cp": loss,
        "eval_after_cp": played_cp,
        "expected_san": expected_san,
    }


def engine_name(engine) -> str:
    """Name der laufenden Engine (z. B. »Stockfish 18«) — Teil des Cache-Schlüssels."""
    try:
        return str(engine.id.get("name") or "stockfish")
    except AttributeError:
        return "stockfish"


def _ev(score: chess.engine.PovScore, side: chess.Color) -> dict:
    pov = score.pov(side)
    return {"cp": pov.score(mate_score=_MATE_CP), "mate": pov.mate()}


def review_line(
    engine: chess.engine.SimpleEngine,
    moves_uci: list[str],
    side: chess.Color,
    limit: chess.engine.Limit,
    start_fen: str | None = None,
    cache=None,
) -> list[MoveIssue]:
    """Prüft EINE Linie und meldet verdächtige Züge *der eigenen Seite*.

    Für jeden Halbzug, in dem ``side`` am Zug ist, vergleicht die Funktion den
    gespielten Zug mit Stockfishs Lieblingszug. Reicht der Unterschied an
    ``classify_loss`` als Patzer/Ungenauigkeit durch, landet er in der Liste.
    Matt wird gesondert geprüft (``mate_issue``): ein verpasstes erzwungenes Matt
    ist ein Patzer, auch wenn die Stellung danach noch gewonnen aussieht.
    ``start_fen`` = Startstellung der Linie (eigener PGN-FEN-Kopf), sonst normal.
    ``cache`` (``AnalysisCache``, optional): schon berechnete Stellungen werden
    wiederverwendet statt neu gerechnet — nur bei fester Suchtiefe.
    """
    use_cache = (cache is not None and limit.depth is not None and limit.time is None
                 and limit.nodes is None and limit.mate is None)
    name = engine_name(engine) if use_cache else ""
    depth = limit.depth or 0
    issues: list[MoveIssue] = []
    board = chess.Board(start_fen) if start_fen else chess.Board()
    for ply, uci in enumerate(moves_uci):
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            break
        if move not in board.legal_moves:
            break  # defekte Linie — nicht weiter prüfen
        if board.turn == side:
            epd = board.epd()
            best_move = best_ev = None
            hit = cache.best(name, depth, epd) if use_cache else None
            if hit is not None:
                cand = chess.Move.from_uci(hit[0])
                if cand in board.legal_moves:
                    best_move, best_ev = cand, hit[1]
            if best_move is None:
                info = engine.analyse(board, limit)
                pv = info.get("pv") or []
                if not pv:                      # Engine liefert keinen Zug -> Stellung überspringen
                    board.push(move)
                    continue
                best_move, best_ev = pv[0], _ev(info["score"], side)
                if use_cache:
                    cache.put_best(name, depth, epd, best_move.uci(), best_ev["cp"], best_ev["mate"])
            if move == best_move:
                played_ev = best_ev             # gleicher Zug -> keine zweite Rechnung nötig
            else:
                played_ev = cache.move(name, depth, epd, move.uci()) if use_cache else None
                if played_ev is None:
                    info = engine.analyse(board, limit, root_moves=[move])
                    played_ev = _ev(info["score"], side)
                    if use_cache:
                        cache.put_move(name, depth, epd, move.uci(), played_ev["cp"], played_ev["mate"])
            loss = best_ev["cp"] - played_ev["cp"]
            severity = None
            if move != best_move:
                severity = ("patzer" if mate_issue(best_ev["mate"], played_ev["mate"])
                            else classify_loss(loss, played_ev["cp"]))
            if severity:
                issues.append(
                    MoveIssue(
                        ply=ply,
                        move_number=board.fullmove_number,
                        san=board.san(move),
                        best_san=board.san(best_move),
                        loss_cp=loss,
                        eval_after_cp=played_ev["cp"],
                        severity=severity,
                        best_mate=best_ev["mate"],
                        eval_after_mate=played_ev["mate"],
                    )
                )
        board.push(move)
    return issues
