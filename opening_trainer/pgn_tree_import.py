"""Import PGN into repertoire trees — preserving variations and comments.

Unlike ``pgn_loader`` (which keeps only ``mainline_moves``), this traverses the
full python-chess game tree via ``node.variations``, so every branch becomes a
tree branch (``variations[0]`` stays the main line) and ``node.comment`` is kept.
"""
from __future__ import annotations

import re

from pathlib import Path

import chess.pgn

from opening_trainer.comments import is_instructional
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
        comment = (variation.comment or "").strip()
        twin = tree.child_with_move(tree_node_id, move.uci())   # derselbe Zug steht doppelt in der Datei
        child = tree.add_child(tree_node_id, move.uci(), comment=comment,
                               nags=sorted(variation.nags))    # !, ?, !! … als NAGs erhalten
        if twin is not None:                                   # beide Kommentare und Zeichen behalten
            if comment and comment not in (child.comment or ""):
                child.comment = f"{child.comment} {comment}".strip()
            child.nags = sorted(set(child.nags) | set(variation.nags))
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


LEGACY_NAME = "_legacy_name"       # Name, den frühere Fassungen vergeben hätten (nur wenn abweichend)
# Spielerfelder, die nichts über die Eröffnung sagen
_GENERIC_PLAYERS = {"", "?", "weiss", "weiß", "schwarz", "white", "black", "gegner", "repertoire"}
_ECO_HEADER = re.compile(r"^\s*([A-E]\d\d(?:/\d+)?)\s*$")


def header_name(base: str, headers: dict, source_name: str = "") -> str:
    """Namenlose Kapitel (»?«) heißen nach den Angaben IN der Datei: Spielerfeld (z. B.
    »Katalanisch«) oder sonst Dateiname, davor der ECO-Code. Alle anderen behalten ``base``."""
    if (base or "").strip() not in ("", "?"):
        return base
    players = [v for v in (str(headers.get(k, "")).strip() for k in ("White", "Black"))
               if v.lower() not in _GENERIC_PLAYERS]
    label = " – ".join(players) or (Path(source_name).stem if source_name else "")
    # keine Tabs/Umbrüche (Trennzeichen der Seiten-Datei), nicht endlos lang
    label = " ".join(label.split())[:80].strip()
    # Heißt ein Spieler/eine Datei zufällig »Summary«, »Quiz« …, darf das Kapitel dadurch nicht
    # als Lehrmaterial aus dem Üben fallen
    if is_instructional(label):
        label = ""
    eco = _ECO_HEADER.match(str(headers.get("ECO", "")))
    return " · ".join(x for x in (eco.group(1) if eco else "", label) if x) or base   # ECO immer vorne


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


def unique_names(raw: list, headers: list, source_name: str = "") -> list:
    """Endgültige, innerhalb der Datei WIRKLICH eindeutige Kapitelnamen. Echte Namen aus
    der Datei haben Vorrang; erzeugte Namen und Wiederholungen weichen mit »(2)«, »(3)« … aus.
    Gemeinsam für Import und neue Fassungen (``revision_changes``)."""
    wanted = [header_name(b, h, source_name) for b, h in zip(raw, headers)]
    out: list = [None] * len(wanted)
    used: set = set()
    for i, (b, n) in enumerate(zip(raw, wanted)):          # 1. echte Namen, je das erste Vorkommen
        if n == b and n not in used:
            out[i] = n
            used.add(n)
    for i, n in enumerate(wanted):                         # 2. alles Übrige
        if out[i] is not None:
            continue
        cand, k = n, 1
        while not cand or cand in used:
            k += 1
            cand = f"{n} ({k})" if n else f"({k})"
        out[i] = cand
        used.add(cand)
    return out


def _apply_names(trees: list, source_name: str) -> None:
    """Endgültige Kapitelnamen; merkt den früheren Namen für Seite/Lernplan/Zurückschreiben."""
    raw = [tr.name for tr in trees]
    _dedupe_names(trees)
    old = [tr.name for tr in trees]
    new = unique_names(raw, [tr.headers for tr in trees], source_name)
    for tr, name, before in zip(trees, new, old):
        tr.name = name
        if tr.name != before:
            tr.headers[LEGACY_NAME] = before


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
    _apply_names([tr for tr, _g in kept], source_name)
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
