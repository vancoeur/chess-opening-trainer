"""Einen gespeicherten Vorschlag in EIN Kapitel aufnehmen — oder nur vermerken — und wieder
zurücknehmen (Achim 2026-12-17).

Grundsätze:
- Erst auf ausdrücklichen Wunsch wird die PGN-Datei geändert, und dann nur das eine Kapitel
  (``pgn_writeback.write_chapter_back``: alle anderen Kapitel bleiben Zeichen für Zeichen
  gleich, das Kapitel muss sich verlustfrei wieder einlesen lassen, Sicherungskopie vorher).
- **Zählprobe:** jede alte Zugfolge des Kapitels steht danach noch drin; dazu kommen genau die
  Züge des Vorschlags — sonst wird nichts geschrieben.
- Aufgenommen wird nur eine Runde (Hauptlinie des Vorschlags, höchstens ``max_plies``
  Halbzüge) und sie **endet auf einem eigenen Zug** — so entstehen keine Schein-Lücken.
- Achims bisheriger Zug bleibt; als Voreinstellung bleibt er auch Hauptzug (= die Lösung
  beim Üben).
- **Zurücknehmen** entfernt genau die aufgenommenen Züge (nicht: Sicherung zurückspielen —
  sonst gingen spätere Änderungen verloren). Hat Achim die Variante inzwischen erweitert,
  wird nicht still gelöscht. Nur wenn die Datei seit dem Aufnehmen völlig unberührt ist,
  kommt ihr alter Text Zeichen für Zeichen zurück (sonst änderten sich Zeilenumbrüche).
"""
from __future__ import annotations

import copy
import re
import hashlib
from pathlib import Path

import chess

from opening_trainer import proposals as pr
from opening_trainer.atomic_io import atomic_write_text
from opening_trainer.pgn_writeback import write_chapter_back
from opening_trainer.tree_sync import tree_move_paths

MODE_SIDE = "variation"       # dein Zug bleibt Hauptzug
MODE_MAIN = "main"            # Vorschlag wird Hauptzug


class AdoptError(ValueError):
    """Aufnehmen/Zurücknehmen abgelehnt (lesbarer Grund)."""


def find_node(tree, epd: str, with_child: str | None = None, path=None):
    """Knoten in ``tree`` mit Stellung ``epd``. Steht ``path`` (die Zugfolge der gewählten
    Fundstelle) genau so im Kapitel, gilt DIESE Stelle — sonst die erste mit ``with_child``."""
    if path:
        node = tree.root
        for u in path:
            node = tree.child_with_move(node.id, u)
            if node is None:
                break
        if node is not None and (with_child is None or tree.child_with_move(node.id, with_child) is not None):
            b = chess.Board(tree.start_fen) if tree.start_fen else chess.Board()
            for u in path:
                b.push(chess.Move.from_uci(u))
            if b.epd() == epd:
                return node
    board = chess.Board(tree.start_fen) if tree.start_fen else chess.Board()
    stack = [(tree.root, board)]
    hits = []
    while stack:
        node, b = stack.pop()
        if b.epd() == epd:
            hits.append(node)
        for cid in node.children_ids:
            child = tree.nodes[cid]
            try:
                mv = chess.Move.from_uci(child.move_uci)
            except (ValueError, TypeError):
                continue
            if mv in b.legal_moves:
                nb = b.copy()
                nb.push(mv)
                stack.append((child, nb))
    if with_child:
        hits = [n for n in hits if tree.child_with_move(n.id, with_child) is not None] or hits
    return hits[0] if hits else None


def line_to_add(item: dict, max_plies: int = 10, known: dict | None = None) -> list[str]:
    """Hauptlinie des Vorschlags (erstes Kind je Stufe), höchstens ``max_plies`` Halbzüge,
    gekürzt bis sie auf einem EIGENEN Zug endet. Ohne Vergleichsrechnung: nur der neue Zug.
    ``known`` = {epd: {eigene Züge}} des Repertoires: erreicht die Linie eine Stellung, in der du
    schon einen eigenen Zug hast, endet sie VORHER — sonst stünden dort zwei eigene Züge."""
    tree = (((item.get("analysis") or {}).get("strands") or {}).get("new") or {}).get("tree")
    line = []
    nodes = tree or [{"uci": item["new_uci"], "children": []}]
    while nodes and len(line) < max_plies:
        line.append(nodes[0]["uci"])
        nodes = nodes[0].get("children") or []
    if not line or line[0] != item["new_uci"]:
        line = [item["new_uci"]]
    if known:
        b = pr.board_after(item["path_uci"])
        for i, u in enumerate(line):
            if i > 0 and i % 2 == 0 and b.epd() in known:      # eigener Zug in bekannter Stellung
                line = line[:i - 1]
                break
            b.push(chess.Move.from_uci(u))
    # eigener Zug = Halbzüge 1, 3, 5 … ab dem neuen Zug -> ungerade Länge
    if len(line) % 2 == 0:
        line = line[:-1]
    return line or [item["new_uci"]]


def _summary(item: dict) -> str:
    an = item.get("analysis") or {}
    root = an.get("root") or {}
    m = an.get("masters") or {}
    bits = [f"Vorschlag {item['new_label']} statt {item['old_label']}"]
    if root.get("new_cp") is not None:
        bits.append(f"Stockfish {pr.cp_text(item, root.get('new_cp'))} statt "
                    f"{pr.cp_text(item, root.get('old_cp'))} (+ = Weiß besser)")
    if m.get("new_games") or m.get("old_games"):
        bits.append(f"Meisterpartien {m.get('new_games', 0)} gegen {m.get('old_games', 0)}")
    return " · ".join(bits)


def plan(item: dict, tree, mode: str = MODE_SIDE, max_plies: int = 10, known: dict | None = None) -> dict:
    """Was beim Aufnehmen passieren würde — ohne etwas zu schreiben (für die Vorschau)."""
    node = find_node(tree, item["epd"], item["old_uci"], item.get("path_uci"))
    if node is None:
        raise AdoptError("Die Stellung steht nicht (mehr) in diesem Kapitel")
    if tree.child_with_move(node.id, item["old_uci"]) is None:
        raise AdoptError("Dein bisheriger Zug steht an dieser Stelle nicht (mehr) im Kapitel")
    if tree.child_with_move(node.id, item["new_uci"]) is not None:
        raise AdoptError("Der vorgeschlagene Zug steht schon im Kapitel")
    line = line_to_add(item, max_plies, known)
    board = chess.Board(tree.start_fen) if tree.start_fen else chess.Board()
    for u in tree.path_to(node.id):
        board.push(chess.Move.from_uci(u))
    user = board.turn
    b, own_new = board.copy(), 0
    for i, u in enumerate(line):
        if i % 2 == 0 and not (known and b.epd() in known):
            own_new += 1
        b.push(chess.Move.from_uci(u))
    return {"parent_path": tree.path_to(node.id), "line": line, "line_text": pr.book_line(line, board),
            "where_text": pr.book_line(tree.path_to(node.id)) if not tree.start_fen else "",
            "mode": mode, "own_new_positions": own_new, "old_paths": len(tree_move_paths(tree)),
            "user_white": user == chess.WHITE}


def adopt(item: dict, tree, pgn_path, backup_dir, mode: str = MODE_SIDE, max_plies: int = 10,
          known: dict | None = None) -> dict:
    """Nimmt den Vorschlag in das Kapitel ``tree`` (Auto-Baum dieser Datei) auf und schreibt das
    Kapitel zurück. Liefert den Eintrag für ``item["adopted"]``."""
    p = plan(item, tree, mode, max_plies, known)
    before = tree_move_paths(tree)
    new_tree = copy.deepcopy(tree)
    node = new_tree.root
    for u in p["parent_path"]:
        node = new_tree.child_with_move(node.id, u)
    parent = node
    added_comments = []
    for i, u in enumerate(p["line"]):
        cm = f"{_summary(item)} — aufgenommen {pr.now_iso()[:10]}" if i == 0 else ""
        parent = new_tree.add_child(parent.id, u, comment=cm)
        added_comments.append(cm)
    first = new_tree.child_with_move(node.id, item["new_uci"])
    if mode == MODE_MAIN:
        new_tree.promote(first.id)
    after = tree_move_paths(new_tree)
    added = {tuple(p["parent_path"]) + tuple(p["line"][:k]) for k in range(1, len(p["line"]) + 1)}
    if not before <= after or after - before != added:
        raise AdoptError("Zählprobe fehlgeschlagen — es wird nichts geschrieben")
    res = write_chapter_back(pgn_path, before, new_tree, backup_dir, make_backup=True)
    return {"chapter": tree.name, "parent_path": p["parent_path"], "added_uci": p["line"], "mode": mode,
            "file_after": _digest(pgn_path),
            "added_comments": added_comments,
            "backup": res.get("backup"), "at": pr.now_iso(), "old_paths": len(before),
            "kept_paths": len(before & after)}


def _digest(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _original_text(rec: dict, pgn_path) -> tuple[str, bool]:
    """(Text der Sicherung von vor dem Aufnehmen, True) — nur wenn die Datei seitdem unberührt ist."""
    try:
        if rec.get("backup") and rec.get("file_after") == _digest(pgn_path):
            return Path(rec["backup"]).read_bytes().decode("utf-8"), True
    except (OSError, UnicodeDecodeError):
        pass
    return "", False


def tree_paths_in(text: str, name: str, side, source_name: str) -> set | None:
    """Zugfolgen des Kapitels ``name`` im PGN-Text; ``None``, wenn es nicht eindeutig ist."""
    from opening_trainer.pgn_tree_import import import_pgn_text
    hits = [tr for tr in import_pgn_text(text, side or "none", source_name)
            if name in (tr.name, tr.headers.get("_legacy_name"))]
    return tree_move_paths(hits[0]) if len(hits) == 1 else None


def undo(item: dict, tree, pgn_path, backup_dir) -> dict:
    """Entfernt genau die aufgenommenen Züge wieder aus dem Kapitel ``tree``."""
    rec = item.get("adopted") or {}
    if not rec:
        raise AdoptError("Dieser Vorschlag wurde nicht aufgenommen")
    new_tree = copy.deepcopy(tree)
    node = new_tree.root
    for u in rec["parent_path"]:
        node = new_tree.child_with_move(node.id, u)
        if node is None:
            raise AdoptError("Die Stelle steht nicht mehr im Kapitel — bitte im Editor entfernen")
    first = new_tree.child_with_move(node.id, item["new_uci"])
    if first is None:
        raise AdoptError("Die aufgenommene Variante steht nicht mehr im Kapitel")
    base = tuple(new_tree.path_to(node.id))
    allowed = {base + tuple(rec["added_uci"][:k]) for k in range(1, len(rec["added_uci"]) + 1)}
    sub = {p for p in tree_move_paths(new_tree) if p[:len(base) + 1] == base + (item["new_uci"],)}
    if not sub <= allowed:
        raise AdoptError("Du hast die Variante inzwischen erweitert — bitte im Editor entfernen, "
                         "damit nichts Eigenes verloren geht")
    # Kommentare/Zeichen, die du später an die aufgenommenen Züge geschrieben hast, nie still löschen
    recorded = rec.get("added_comments") or [""] * len(rec["added_uci"])
    n = first
    for k in range(len(rec["added_uci"])):
        if n is None:
            break
        if (n.comment or "").strip() != (recorded[k] if k < len(recorded) else "").strip() or n.nags:
            raise AdoptError("Du hast an der aufgenommenen Variante inzwischen Kommentare oder Zeichen ergänzt — "
                             "bitte im Editor entfernen, damit nichts Eigenes verloren geht")
        nxt = rec["added_uci"][k + 1] if k + 1 < len(rec["added_uci"]) else None
        n = new_tree.child_with_move(n.id, nxt) if nxt else None
    original, untouched = _original_text(rec, pgn_path)
    before = tree_move_paths(tree)
    new_tree.delete_subtree(first.id)
    old = new_tree.child_with_move(node.id, item["old_uci"])
    if rec.get("mode") == MODE_MAIN and old is not None:
        new_tree.promote(old.id)
    after = tree_move_paths(new_tree)
    if before - after != sub or not after <= before:
        raise AdoptError("Zählprobe fehlgeschlagen — es wird nichts geschrieben")
    res = write_chapter_back(pgn_path, before, new_tree, backup_dir, make_backup=True)
    if untouched and after == tree_paths_in(original, tree.name, tree.side, Path(pgn_path).name):
        atomic_write_text(pgn_path, original)           # Zeichen für Zeichen der Stand vor dem Aufnehmen
    return {"undone_at": pr.now_iso(), "backup": res.get("backup"), "removed": len(sub)}


def note(item: dict, tree, pgn_path, backup_dir) -> dict:
    """»Nur vermerken«: Kommentar an deinem bisherigen Zug, nichts zum Üben."""
    new_tree = copy.deepcopy(tree)
    node = find_node(new_tree, item["epd"], item["old_uci"], item.get("path_uci"))
    old = new_tree.child_with_move(node.id, item["old_uci"]) if node is not None else None
    if old is None:
        raise AdoptError("Dein bisheriger Zug steht an dieser Stelle nicht (mehr) im Kapitel")
    text = f"[{_summary(item)}, vermerkt {pr.now_iso()[:10]}]"
    if f"[{_summary(item)}, vermerkt" in (old.comment or ""):
        raise AdoptError("Schon vermerkt")
    before = tree_move_paths(tree)
    # ein früherer Vermerk zum selben Vorschlag (andere Zahlen, altes Vorzeichen) wird ersetzt, nicht verdoppelt
    head = f"[Vorschlag {item['new_label']} statt {item['old_label']}"
    rest = re.sub(re.escape(head) + r"[^\]]*, vermerkt [0-9-]+\]\s*", "", old.comment or "").strip()
    old.comment = f"{rest} {text}".strip()
    res = write_chapter_back(pgn_path, before, new_tree, backup_dir, make_backup=True)
    return {"chapter": tree.name, "comment": text, "backup": res.get("backup"), "at": pr.now_iso()}
