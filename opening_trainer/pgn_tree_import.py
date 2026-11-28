"""Import PGN into repertoire trees — preserving variations and comments.

Unlike ``pgn_loader`` (which keeps only ``mainline_moves``), this traverses the
full python-chess game tree via ``node.variations``, so every branch becomes a
tree branch (``variations[0]`` stays the main line) and ``node.comment`` is kept.
"""
from __future__ import annotations

from pathlib import Path

import chess.pgn

from opening_trainer.pgn_loader import _build_name
from opening_trainer import pgn_errors
from opening_trainer.repertoire_tree import RepertoireTree


def _mainline_san(game: chess.pgn.Game) -> list[str]:
    board = game.board()
    sans: list[str] = []
    for move in game.mainline_moves():
        sans.append(board.san(move))
        board.push(move)
    return sans


def _add_variations(tree: RepertoireTree, pgn_node: chess.pgn.GameNode, tree_node_id: str) -> None:
    for variation in pgn_node.variations:        # [0] = Hauptlinie, dann Nebenvarianten
        move = variation.move
        if move is None:
            continue
        child = tree.add_child(tree_node_id, move.uci(),
                               comment=(variation.comment or "").strip(),
                               nags=sorted(variation.nags))    # !, ?, !! … als NAGs erhalten
        _add_variations(tree, variation, child.id)


def tree_from_game(game: chess.pgn.Game, side: str) -> RepertoireTree:
    headers = {str(k): str(v) for k, v in game.headers.items()}
    name = _build_name(headers, _mainline_san(game), None)
    start_fen = headers.get("FEN") or None
    tree = RepertoireTree.new(name=name, side=side, start_fen=start_fen)
    tree.headers = headers
    tree.root.comment = (game.comment or "").strip()   # Kapitel-Intro (Kommentar vor 1. Zug)
    _add_variations(tree, game, tree.root_id)
    return tree


def _dedupe_names(trees: list[RepertoireTree]) -> None:
    """Macht Kapitelnamen INNERHALB einer Quelle eindeutig (»X«, »X (2)«, …).
    Sonst teilten sich gleichnamige Kapitel (z. B. mehrere namenlose Studien-Spiele,
    die alle auf »Gegner – Repertoire« zurückfallen) EINEN Seiten-/Lernplan-Schlüssel
    und ließen sich in der Bibliothek nicht auseinanderhalten."""
    seen: dict[str, int] = {}
    for tr in trees:
        base = tr.name or ""
        seen[base] = seen.get(base, 0) + 1
        if seen[base] > 1:
            tr.name = f"{base} ({seen[base]})" if base else f"({seen[base]})"


def import_pgn_text(pgn_text: str, side: str = "none", source_name: str = "",
                    issues: list | None = None) -> list[RepertoireTree]:
    """Ein Baum pro Spiel im PGN-Text (Varianten erhalten).

    Nichts geht stillschweigend verloren: jedes Problem landet als
    ``pgn_errors.PgnIssue`` in ``issues`` (falls übergeben).
    - Kapitel mit ungültiger Startstellung (FEN) oder ganz ohne Züge werden NICHT
      übernommen (vorher: Absturz der ganzen Datei bzw. leeres Kapitel »?«).
    - An einem illegalen/unlesbaren Zug bleibt der gültige Teil davor erhalten
      (wie bisher), die abgeschnittene Stelle wird aber mit Ort protokolliert."""
    log = issues if issues is not None else []
    kept: list = []
    for game in pgn_errors.read_games_traced(pgn_text):
        headers = {str(k): str(v) for k, v in game.headers.items()}
        try:
            game.board()                                   # FEN-Kopf gültig?
        except ValueError as exc:
            log.append(pgn_errors.PgnIssue(
                file=source_name, chapter=_build_name(headers, [], None),
                kind=pgn_errors.BAD_START, detail=str(exc)[:160]))
            continue
        tree = tree_from_game(game, side)
        kept.append((tree, game))
    _dedupe_names([tr for tr, _g in kept])
    trees: list[RepertoireTree] = []
    for tree, game in kept:
        log.extend(pgn_errors.issues_for_game(game, source_name, tree.name))
        if len(tree.nodes) <= 1:                           # nur die Wurzel: kein einziger Zug
            log.append(pgn_errors.PgnIssue(
                file=source_name, chapter=tree.name, kind=pgn_errors.EMPTY_CHAPTER))
            continue
        trees.append(tree)
    return trees


def import_pgn_file(path: str | Path, side: str = "none",
                    issues: list | None = None) -> list[RepertoireTree]:
    p = Path(path)
    return import_pgn_text(p.read_text(encoding="utf-8-sig"), side=side,
                           source_name=p.name, issues=issues)
