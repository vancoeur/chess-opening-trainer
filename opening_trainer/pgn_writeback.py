"""Ein im Editor geändertes Kapitel in seine PGN-Datei zurückschreiben.

Entscheidung Achim 2026-12-06 (B6): **die PGN-Datei hat Vorrang.** Statt ein
bearbeitetes Kapitel von seiner Datei abzukoppeln, wird genau dieses eine Kapitel
in der Datei ersetzt — alle anderen Kapitel bleiben Zeichen für Zeichen gleich.

Sicherungen (alle müssen greifen, sonst wird NICHT geschrieben):
- das Kapitel muss in der Datei EINDEUTIG wiederzufinden sein (Name + Zugfolgen
  des Stands vor der Änderung);
- Kommentare, Zeichen, Reihenfolge und Kopfzeilen in der Datei müssen noch dem Stand
  entsprechen, den die App geladen hat (sonst ginge eine Ergänzung von außen, z. B. aus
  ChessBase, still verloren — Redteam 2026-12-18);
- das Kapitel muss sich fehlerfrei einlesen lassen (sonst gingen nicht lesbare
  Teile beim Zurückschreiben verloren);
- der neu geschriebene Text muss beim Wiedereinlesen genau den geänderten Baum
  ergeben;
- vor dem ersten Schreiben wird eine Sicherungskopie der Datei abgelegt.
"""
from __future__ import annotations

import io
import shutil
from datetime import datetime
from pathlib import Path

import chess.pgn

from opening_trainer.atomic_io import atomic_write_text
from opening_trainer.pgn_tree_export import tree_to_game


class WritebackError(ValueError):
    """Zurückschreiben abgelehnt (mit lesbarem Grund)."""


def game_slices(text: str) -> list[tuple[int, int]]:
    """(Anfang, Ende) jeder Partie/jedes Kapitels im PGN-Text."""
    stream = io.StringIO(text)
    out: list[tuple[int, int]] = []
    while True:
        start = stream.tell()
        game = chess.pgn.read_game(stream)
        if game is None:
            break
        out.append((start, stream.tell()))
    return out


def _paths(tree) -> set:
    from opening_trainer.tree_sync import tree_move_paths
    return tree_move_paths(tree)


def _comments(tree) -> dict:
    """Kommentare je Zugpfad (für den Vergleich nach dem Wiedereinlesen)."""
    out: dict = {}

    def walk(node, path):
        for cid in node.children_ids:
            child = tree.nodes[cid]
            p = path + (child.move_uci,)
            out[p] = (child.comment or "").strip()
            walk(child, p)
    walk(tree.root, ())
    out[()] = (tree.root.comment or "").strip()
    return out


def snapshot(tree) -> dict:
    """Alles, was beim Zurückschreiben überschrieben würde: Züge samt Reihenfolge, Kommentare,
    Zeichen und Kopfzeilen des Kapitels."""
    marks: dict = {}

    def walk(node, path):
        marks[path] = ((node.comment or "").strip(), tuple(sorted(node.nags or ())),
                       tuple(tree.nodes[c].move_uci for c in node.children_ids))
        for cid in node.children_ids:
            walk(tree.nodes[cid], path + (tree.nodes[cid].move_uci,))
    walk(tree.root, ())
    heads = {k: v for k, v in tree.headers.items() if not k.startswith("_") and v not in ("", "?", "????.??.??", "*")}
    return {"paths": _paths(tree), "marks": marks, "headers": heads}


def _changed_outside(found, before: dict) -> bool:
    now = snapshot(found)
    return now["marks"] != before["marks"] or now["headers"] != before["headers"]


def _import_one(chunk: str, side):
    from opening_trainer.pgn_tree_import import import_pgn_text
    issues: list = []
    trees = import_pgn_text(chunk, side or "none", issues=issues)
    return (trees[0] if len(trees) == 1 else None), issues


_RESULTS = {"*", "1-0", "0-1", "1/2-1/2"}


def _tree_sans(tree) -> set:
    """Alle Züge des Baums in Kurzschrift (ohne +/#)."""
    out: set = set()
    start = chess.Board(tree.start_fen) if tree.start_fen else chess.Board()

    def walk(node, board):
        for cid in node.children_ids:
            child = tree.nodes[cid]
            try:
                mv = chess.Move.from_uci(child.move_uci)
                out.add(board.san(mv).rstrip("+#"))
            except ValueError:
                continue
            board.push(mv)
            walk(child, board)
            board.pop()
    walk(tree.root, start)
    return out


def unknown_tokens(chunk: str, tree) -> list:
    """Wörter im Zugteil, die keinem Zug des Baums entsprechen (z. B. Zeichenmüll,
    den der Leser still übergeht) — die gingen beim Zurückschreiben verloren."""
    import re
    body = "\n".join(ln for ln in chunk.splitlines() if not ln.lstrip().startswith("["))
    body = re.sub(r"\{[^}]*\}", " ", body)            # Kommentare
    body = re.sub(r";[^\n]*", " ", body)                # Zeilenkommentare
    body = body.replace("(", " ").replace(")", " ")
    sans = _tree_sans(tree)
    bad = []
    for tok in body.split():
        tok = re.sub(r"^\d+\.+", "", tok)               # »12.« / »12...« / »1.e4«
        tok = re.sub(r"[!?]+$", "", tok).rstrip("+#")
        if not tok or tok in _RESULTS or re.fullmatch(r"\$\d+", tok):
            continue
        if tok.replace("0", "O") in sans or tok in sans:
            continue
        bad.append(tok)
    return bad


def has_starting_comments(chunk: str) -> bool:
    """Kommentar VOR einem Variantenzug, z. B. ``( {Idee} 5...Nc6 )``: der Repertoire-Baum
    kennt ihn nicht, beim Zurückschreiben ginge er still verloren (Redteam 2026-12-17, B2)."""
    game = chess.pgn.read_game(io.StringIO(chunk))
    if game is None:
        return False
    stack = list(game.variations)
    while stack:
        n = stack.pop()
        if (n.starting_comment or "").strip():
            return True
        stack.extend(n.variations)
    return False


def locate_chapter(text: str, name: str, before: dict, side,
                   source_name: str = "") -> tuple[int, int]:
    """Den Ausschnitt des Kapitels finden. Zuordnung über die Reihenfolge in der
    Datei (die App nummeriert gleichnamige Kapitel intern, z. B. »? (2)«); Name UND
    Zugfolgen des Stands vor der Änderung müssen eindeutig passen."""
    from opening_trainer.pgn_tree_import import import_pgn_text
    before_paths = before["paths"]
    slices = game_slices(text)
    whole = import_pgn_text(text, side or "none", source_name)
    if len(whole) != len(slices):
        raise WritebackError("Datei enthält Kapitel, die die App nicht lesen kann — Zuordnung unsicher")
    hits = [k for k, tr in enumerate(whole) if name in (tr.name, tr.headers.get("_legacy_name")) and _paths(tr) == before_paths]
    if not hits:
        raise WritebackError("Kapitel in der Datei nicht wiedergefunden (wurde die Datei inzwischen geändert?)")
    if len(hits) > 1:
        raise WritebackError("Kapitel kommt in der Datei mehrfach gleich vor — nicht eindeutig")
    start, end = slices[hits[0]]
    found_tree, issues = _import_one(text[start:end], side)
    if found_tree is None or _paths(found_tree) != before_paths:
        raise WritebackError("Kapitel-Ausschnitt passt nicht zum Kapitel — Zuordnung unsicher")
    if _changed_outside(whole[hits[0]], before):
        raise WritebackError("Das Kapitel wurde außerhalb der App geändert (Kommentar, Zeichen oder Kopfzeile). "
                             "Damit nichts davon verloren geht: App beenden, neu öffnen, dann noch einmal")
    if has_starting_comments(text[start:end]):
        raise WritebackError("Kapitel enthält Kommentare vor einer Nebenvariante — die App kann sie nicht "
                             "erhalten, Zurückschreiben würde sie löschen")
    if issues or unknown_tokens(text[start:end], found_tree):
        raise WritebackError("Kapitel enthält Stellen, die die App nicht lesen kann — "
                             "Zurückschreiben würde sie löschen")
    return start, end


def write_chapter_back(path, before: dict, after_tree, backup_dir, *, make_backup: bool = True) -> dict:
    """Ersetzt das Kapitel ``after_tree.name`` (Stand vorher: ``before`` aus ``snapshot``) in
    ``path`` durch ``after_tree``. Liefert ``{"backup": Pfad|None}``."""
    p = Path(path)
    raw = p.read_bytes().decode("utf-8")
    crlf = "\r\n" in raw                    # Zeilenenden der Datei beibehalten
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    side = after_tree.side if after_tree.side in ("white", "black") else None
    start, end = locate_chapter(text, after_tree.name, before, side, p.name)
    old = text[start:end]
    lead = old[: len(old) - len(old.lstrip())]
    trail = old[len(old.rstrip()):] or "\n"
    game = tree_to_game(after_tree)
    # leere Pflicht-Kopfzeilen (Site "?", Date "????.??.??" …), die vorher nicht in der
    # Datei standen, nicht neu hineinschreiben — die Datei bleibt so ruhig wie möglich
    for key in list(game.headers.keys()):
        if key != "Event" and key not in after_tree.headers \
                and game.headers[key] in ("?", "????.??.??", "*"):
            del game.headers[key]
    new_game = str(game)
    check, issues = _import_one(new_game, side)
    if check is None or issues or snapshot(check)["marks"] != snapshot(after_tree)["marks"]:
        raise WritebackError("Neu geschriebenes Kapitel ließe sich nicht verlustfrei wieder einlesen")
    new_text = text[:start] + lead + new_game + trail + text[end:]
    if not trail.endswith("\n\n") and text[end:].strip():
        new_text = text[:start] + lead + new_game + "\n\n" + text[end:].lstrip("\n")
    backup = None
    if make_backup:
        bdir = Path(backup_dir)
        bdir.mkdir(parents=True, exist_ok=True)
        base, k = f"{p.stem}_{datetime.now():%Y-%m-%d_%H%M%S}", 1
        backup = bdir / f"{base}{p.suffix}"
        while backup.exists():               # eine vorhandene Sicherung nie überschreiben
            k += 1
            backup = bdir / f"{base}_{k}{p.suffix}"
        shutil.copy2(p, backup)
    atomic_write_text(p, new_text.replace("\n", "\r\n") if crlf else new_text)
    return {"backup": str(backup) if backup else None}
