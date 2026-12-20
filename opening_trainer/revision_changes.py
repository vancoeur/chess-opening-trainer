"""Manuelle Änderungsvorschläge und neue Repertoirefassung (Auftrag 6, Abschnitt 10).

Ein Vorschlag ändert NIE das Original. Erst bestätigte Vorschläge werden auf eine KOPIE
der Original-PGN angewendet; das Ergebnis ist eine neue Datei (nie überschrieben).
Vorher geprüft: Legalität aller Züge, betroffene Haupt-/Nebenvarianten, unbeabsichtigte
Variantenverluste, Zugumstellungen (auch in andere Kapitel), Unterschied zur Ausgangsfassung.

Vorschlagsarten (``kind``):
  replace_move       eigenen Repertoirezug ersetzen (alter Zug wahlweise als Nebenvariante behalten)
  add_opponent_move  gegnerische Fortsetzung ergänzen (optional mit eigener Antwortlinie)
  extend_endpoint    Variantenende fortsetzen
  merge_redundant    redundante Variante entfernen — NUR wenn jeder ihrer Zugübergänge
                     (Stellung + Zug, einschließlich des Zugs in die Variante hinein) anderswo
                     in der Datei vorkommt und keine Kommentare/NAGs verloren gehen (sonst abgelehnt)

Kapitelzuordnung (Red-Team-Prüfung): Ein Vorschlag merkt sich Kapitelnamen (wie die App ihn
vergibt, gleichnamige Kapitel als »X«, »X (2)« …), Kapitelindex und Fingerabdrücke (SHA-256 der
Quelldatei und des Kapitels). Beim Anwenden wird das Kapitel neu aufgelöst; ist es nicht mehr
EINDEUTIG bestimmbar, wird der Vorschlag blockiert — nie »das erste passende Kapitel«.
  reorder            Zugreihenfolge ändern: Teilfolge ersetzen, die in DIESELBE Stellung führt;
                     die Fortsetzungen werden unverändert umgehängt
  add_comment        theoretischen Kommentar ergänzen
"""
from __future__ import annotations

import hashlib
import io
import uuid
from pathlib import Path

import chess
import chess.pgn

KINDS = ("replace_move", "add_opponent_move", "extend_endpoint", "merge_redundant", "reorder", "add_comment")
KIND_LABELS = {
    "replace_move": ("Repertoirezug ersetzen", "Replace repertoire move"),
    "add_opponent_move": ("Gegnerische Fortsetzung ergänzen", "Add opponent continuation"),
    "extend_endpoint": ("Variantenende erweitern", "Extend variation end"),
    "merge_redundant": ("Redundante Variante zusammenführen", "Merge redundant variation"),
    "reorder": ("Zugreihenfolge ändern", "Change move order"),
    "add_comment": ("Theoretischen Kommentar ergänzen", "Add theoretical comment"),
}
PROPOSED, CONFIRMED, REJECTED = "vorgeschlagen", "bestaetigt", "abgelehnt"


STATUS_LABELS = {PROPOSED: ("vorgeschlagen", "proposed"), CONFIRMED: ("bestätigt", "confirmed"),
                 REJECTED: ("abgelehnt", "rejected")}


def describe(p: dict, de: bool = True) -> str:
    """Vorschlag in Klartext mit Zügen in SAN (statt Rohdaten)."""
    board = chess.Board()
    path_san = []
    try:
        for u in p.get("path_uci", []):
            mv = chess.Move.from_uci(u)
            num = f"{board.fullmove_number}." if board.turn == chess.WHITE else f"{board.fullmove_number}…"
            path_san.append(num + board.san(mv))
            board.push(mv)
    except (ValueError, AssertionError):
        return f"{p.get('kind')} {p.get('params')}"

    def seq(b, ucis):
        out, bb = [], b.copy()
        for u in ucis or []:
            try:
                mv = chess.Move.from_uci(u)
                num = f"{bb.fullmove_number}." if bb.turn == chess.WHITE else f"{bb.fullmove_number}…"
                out.append(num + bb.san(mv))
                bb.push(mv)
            except (ValueError, AssertionError):
                out.append(u)
        return " ".join(out)

    k, prm = p.get("kind"), p.get("params", {})
    where = (" ".join(path_san[-3:]) if path_san else ("Startstellung" if de else "start position"))
    if k == "replace_move":
        old, new = seq(board, [prm.get("old_uci")]), seq(board, [prm.get("new_uci")])
        nb = board.copy()
        try:
            nb.push(chess.Move.from_uci(prm.get("new_uci")))
            rest = seq(nb, prm.get("line_uci"))
        except (ValueError, AssertionError, TypeError):
            rest = ""
        keep = prm.get("keep_old")
        return (f"nach {where}: {old} → {new}" + (f" {rest}" if rest else "")
                + (" (alter Zug bleibt als Nebenvariante)" if keep else " (alter Zug wird entfernt)")) if de else (
               f"after {where}: {old} → {new}" + (f" {rest}" if rest else "")
               + (" (old move kept as sideline)" if keep else " (old move removed)"))
    if k == "add_opponent_move":
        return (f"nach {where}: Gegnerzug ergänzen " if de else f"after {where}: add opponent move ") + \
            seq(board, [prm.get("move_uci")] + list(prm.get("line_uci", [])))
    if k == "extend_endpoint":
        return (f"Variantenende {where} fortsetzen: " if de else f"extend end {where}: ") + seq(board, prm.get("line_uci"))
    if k == "merge_redundant":
        return (f"redundante Variante ab {where} entfernen" if de else f"remove redundant variation from {where}")
    if k == "reorder":
        return (f"nach {where}: Zugfolge {seq(board, prm.get('old_segment_uci'))} → {seq(board, prm.get('new_segment_uci'))}"
                if de else f"after {where}: move order {seq(board, prm.get('old_segment_uci'))} → "
                f"{seq(board, prm.get('new_segment_uci'))}")
    if k == "add_comment":
        return (f"Kommentar bei {where}: »{prm.get('text', '')}«" if de else f"comment at {where}: “{prm.get('text', '')}”")
    return f"{k} {prm}"


class ChangeError(ValueError):
    pass


class ReconfirmRequired(ChangeError):
    """Zielkapitel seit dem Vorschlag INHALTLICH verändert: der eindeutige Name allein genügt nicht —
    die Zuordnung muss ausdrücklich erneut bestätigt werden (``reconfirm_chapter``)."""
    def __init__(self, msg: str, index: int, chapter: str, chapter_sha: str):
        super().__init__(msg)
        self.index, self.chapter, self.chapter_sha = index, chapter, chapter_sha


def reconfirm_chapter(p: dict, chapter_sha: str, chapter: str, when: str | None = None) -> dict:
    """Ausdrückliche erneute Bestätigung: der Vorschlag gilt für GENAU diesen (veränderten) Kapitelinhalt.
    Ändert sich das Kapitel danach erneut, ist wieder eine Bestätigung nötig."""
    from datetime import datetime
    p["chapter_reconfirmed_sha256"] = chapter_sha
    p["chapter_reconfirmed_name"] = chapter
    p["chapter_reconfirmed_at"] = when or datetime.now().isoformat(timespec="seconds")
    return p


def new_proposal(kind: str, file: str, chapter_index: int, chapter: str, path_uci: list, params: dict,
                 reason: str = "", finding_id: str | None = None, fingerprint: dict | None = None) -> dict:
    """``fingerprint`` (aus :func:`chapter_fingerprint`): Prüfsummen von Quelldatei und Kapitel,
    damit der Vorschlag nach einer Änderung der Quelldatei sicher (oder gar nicht) zugeordnet wird."""
    from opening_trainer.revision import now
    if kind not in KINDS:
        raise ChangeError(f"unbekannte Vorschlagsart {kind}")
    p = {"id": uuid.uuid4().hex[:12], "kind": kind, "file": file, "chapter_index": int(chapter_index),
         "chapter": chapter, "path_uci": list(path_uci), "params": dict(params), "reason": reason,
         "finding_id": finding_id, "status": PROPOSED, "created_at": now(), "decided_at": None,
         "decision_reason": ""}
    for k in ("source_sha256", "chapter_sha256", "chapter_base"):
        if fingerprint and fingerprint.get(k) is not None:
            p[k] = fingerprint[k]
    return p


def decide(proposal: dict, status: str, reason: str = "") -> dict:
    from opening_trainer.revision import now
    if status not in (CONFIRMED, REJECTED, PROPOSED):
        raise ChangeError("unbekannter Status")
    proposal["status"] = status
    proposal["decided_at"] = now()
    proposal["decision_reason"] = reason.strip()
    return proposal


# --- PGN-Hilfen ------------------------------------------------------------------------------
def read_games(text: str) -> list:
    games, stream = [], io.StringIO(text)
    while True:
        g = chess.pgn.read_game(stream)
        if g is None:
            break
        games.append(g)
    return games


def _walk(node):
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.variations))


def lines_of(games) -> set:
    """Alle Varianten (Wurzel → Blatt) als (Kapitelindex, Zugfolge uci)."""
    out = set()
    for i, g in enumerate(games):
        stack = [(g, ())]
        while stack:
            n, path = stack.pop()
            if not n.variations:
                out.add((i, path))
            for v in n.variations:
                stack.append((v, path + (v.move.uci(),)))
    return out


def positions_of(games) -> dict:
    """EPD -> Liste (Kapitelindex, Zugfolge) aller Stellungen der Datei."""
    out: dict = {}
    for i, g in enumerate(games):
        stack = [(g, g.board(), ())]
        while stack:
            n, b, path = stack.pop()
            out.setdefault(b.epd(), []).append((i, path))
            for v in n.variations:
                nb = b.copy()
                nb.push(v.move)
                stack.append((v, nb, path + (v.move.uci(),)))
    return out


def find_node(game, path_uci: list):
    node = game
    for u in path_uci:
        nxt = next((v for v in node.variations if v.move.uci() == u), None)
        if nxt is None:
            raise ChangeError(f"Zug {u} nicht im Kapitel gefunden (Pfad {' '.join(path_uci)})")
        node = nxt
    return node


# --- Kapitelidentifikation --------------------------------------------------------------------
def source_sha256(data) -> str:
    """Prüfsumme der Quelldatei (Bytes) bzw. des PGN-Textes (UTF-8)."""
    return hashlib.sha256(data if isinstance(data, bytes) else str(data).encode("utf-8")).hexdigest()


def chapter_names(games, source_name: str = "") -> tuple[list, list]:
    """(Grundnamen, App-Namen) je Spiel — genau wie der Import sie vergibt: Name aus
    ChapterName/Event/…, gleichnamige Kapitel einer Datei als »X«, »X (2)«, …; Spiele mit
    ungültiger Startstellung übernimmt der Import nicht (None)."""
    from opening_trainer.pgn_loader import _build_name
    from opening_trainer.pgn_tree_import import unique_names
    base: list = []
    raw: list = []
    heads: list = []
    for g in games:
        try:
            b = g.board()
        except ValueError:
            base.append(None)
            continue
        sans = []
        for mv in g.mainline_moves():
            sans.append(b.san(mv))
            b.push(mv)
        headers = {str(k): str(v) for k, v in g.headers.items()}
        raw.append(_build_name(headers, sans, None))
        heads.append(headers)
        base.append(len(raw) - 1)
    from opening_trainer.pgn_tree_import import header_name
    final = unique_names(raw, heads, source_name)
    shown = [None if i is None else final[i] for i in base]
    base = [None if i is None else header_name(raw[i], heads[i], source_name) for i in base]
    return base, shown


def chapter_sha256(game) -> str:
    """Fingerabdruck eines Kapitels: Kopfzeilen + kompletter Variantenbaum mit Kommentaren/NAGs."""
    text = game.accept(chess.pgn.StringExporter(headers=True, variations=True, comments=True))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def chapter_fingerprint(raw, games, index: int, source_name: str = "") -> dict:
    base, _shown = chapter_names(games, source_name)
    return {"source_sha256": source_sha256(raw), "chapter_sha256": chapter_sha256(games[index]),
            "chapter_base": base[index]}


def _has_path(game, path_uci) -> bool:
    try:
        find_node(game, path_uci)
        return True
    except ChangeError:
        return False


def locate_chapters(games, chapter: str, path_uci: list, source_name: str = "") -> list:
    """Alle Kapitelindizes, deren App-Name ``chapter`` ist UND die die Zugfolge enthalten."""
    _base, shown = chapter_names(games, source_name)
    return [i for i, g in enumerate(games) if shown[i] == chapter and _has_path(g, path_uci)]


def resolve_chapter(games, p: dict, current_sha: str) -> tuple[int, str]:
    """Kapitelindex eines Vorschlags in der AKTUELLEN Quelldatei. Rückgabe (Index, Hinweis).
    Unverändert (gleiche Datei-Prüfsumme): gespeicherter Index, aber Name + Zugfolge müssen passen.
    Verändert: zuerst das inhaltsgleiche Kapitel (Kapitel-Prüfsumme), sonst Name — jeweils nur
    bei GENAU einem Treffer; Mehrdeutigkeit oder kein Treffer -> ChangeError (blockiert)."""
    idx, name, path = int(p.get("chapter_index", -1)), p.get("chapter", ""), p.get("path_uci", [])
    source_name = p.get("file", "")
    base, shown = chapter_names(games, source_name)
    if p.get("source_sha256") and p["source_sha256"] == current_sha:
        if 0 <= idx < len(games) and shown[idx] == name and _has_path(games[idx], path):
            return idx, ""
        raise ChangeError(f"Kapitel »{name}« passt nicht zum gespeicherten Index {idx + 1}")
    if p.get("chapter_sha256"):
        same = [i for i, g in enumerate(games) if chapter_sha256(g) == p["chapter_sha256"] and _has_path(g, path)]
        if len(same) == 1:
            note = "" if same[0] == idx else f"Kapitel verschoben: jetzt Nr. {same[0] + 1} (vorher {idx + 1})"
            return same[0], ("Quelldatei seit dem Vorschlag verändert; Kapitel unverändert gefunden. " + note).strip()
        if len(same) > 1:
            raise ChangeError(f"Kapitel »{name}« ist mehrdeutig (mehrere inhaltsgleiche Kapitel) — "
                              "Vorschlag blockiert, bitte neu anlegen")
    # Kapitelinhalt verändert oder alter Vorschlag ohne Fingerabdruck: nur bei eindeutigem Namen
    grund = p.get("chapter_base")
    if grund is None:                          # Altbestand: Grundname aus dem App-Namen unbekannt
        grund = base[idx] if 0 <= idx < len(games) and shown[idx] == name else None
    same_base = [i for i, b in enumerate(base) if b is not None and b == grund] if grund is not None else []
    if len(same_base) > 1:
        raise ChangeError(f"Quelldatei verändert und mehrere Kapitel heißen »{grund}« — Zuordnung nicht "
                          "eindeutig, Vorschlag blockiert (bitte neu anlegen)")
    hits = [i for i in locate_chapters(games, name, path, source_name)]
    if len(hits) != 1:
        raise ChangeError(f"Quelldatei verändert: Kapitel »{name}« mit dieser Zugfolge "
                          + ("nicht mehr gefunden" if not hits else "mehrdeutig") + " — Vorschlag blockiert")
    # Kapitelinhalt verändert (oder alter Vorschlag ohne Kapitel-Fingerabdruck): eindeutiger Name genügt
    # NICHT — nur mit ausdrücklicher erneuter Bestätigung für genau diesen Kapitelinhalt.
    cur = chapter_sha256(games[hits[0]])
    if p.get("chapter_reconfirmed_sha256") == cur:
        return hits[0], (f"Quelldatei seit dem Vorschlag verändert; Kapitel »{name}« (Nr. {hits[0] + 1}) inhaltlich "
                         f"verändert — Zuordnung am {p.get('chapter_reconfirmed_at', '?')} ausdrücklich erneut bestätigt")
    raise ReconfirmRequired(f"Kapitel »{name}« (jetzt Nr. {hits[0] + 1}) wurde seit dem Vorschlag inhaltlich verändert — "
                            "erneute ausdrückliche Bestätigung nötig, Vorschlag bis dahin blockiert",
                            hits[0], name, cur)


def edges_of(games) -> dict:
    """(EPD, Zug) -> Liste (Kapitelindex, Zugfolge bis einschließlich dieses Zugs, Knoten)."""
    out: dict = {}
    for i, g in enumerate(games):
        stack = [(g, g.board(), ())]
        while stack:
            n, b, path = stack.pop()
            epd = b.epd()
            for v in n.variations:
                p2 = path + (v.move.uci(),)
                out.setdefault((epd, v.move.uci()), []).append((i, p2, v))
                nb = b.copy()
                nb.push(v.move)
                stack.append((v, nb, p2))
    return out


def _annotation(node) -> tuple:
    return ((node.comment or "").strip(), (node.starting_comment or "").strip(), tuple(sorted(node.nags)))


def _push_line(node, line_uci: list) -> None:
    board = node.board()
    for u in line_uci:
        mv = _legal(board, u)
        existing = next((v for v in node.variations if v.move == mv), None)
        node = existing if existing is not None else node.add_variation(mv)
        board.push(mv)


def _legal(board: chess.Board, uci: str) -> chess.Move:
    try:
        mv = chess.Move.from_uci(uci)
    except ValueError as e:
        raise ChangeError(f"ungültiger Zug {uci}") from e
    if mv not in board.legal_moves:
        raise ChangeError(f"illegaler Zug {uci} in {board.fen()}")
    return mv


# --- Anwendung einzelner Vorschläge -------------------------------------------------------------
def _apply_one(games, p: dict, color: chess.Color | None) -> dict:
    g = games[p["chapter_index"]]
    node = find_node(g, p["path_uci"])
    board = node.board()
    k, prm = p["kind"], p["params"]
    intended_removed, intended_edges = [], []
    if k == "replace_move":
        if color is not None and board.turn != color:
            raise ChangeError("Ersetzen nur für eigene Züge (Repertoirefarbe am Zug)")
        if not prm.get("keep_old", False):
            # Achim 2026-12-17: ein eigener Zug wird NIE mehr samt Fortsetzung gelöscht.
            # Vorschläge werden als Anhang gespeichert (opening_trainer/proposals.py).
            raise ChangeError("Zug ersetzen ohne den alten Zug zu behalten ist abgeschaltet — "
                              "der Vorschlag wird als Anhang gespeichert")
        old = next((v for v in node.variations if v.move.uci() == prm["old_uci"]), None)
        if old is None:
            raise ChangeError(f"zu ersetzender Zug {prm['old_uci']} nicht vorhanden")
        new_mv = _legal(board, prm["new_uci"])
        if any(v.move == new_mv for v in node.variations):
            raise ChangeError("neuer Zug ist bereits vorhanden")
        idx = node.variations.index(old)
        new_node = node.add_variation(new_mv, comment=prm.get("comment", ""))
        node.variations.remove(new_node)
        node.variations.insert(idx, new_node)                 # Hauptlinie bleibt Hauptlinie
        _push_line(new_node, prm.get("line_uci", []))
        if not prm.get("keep_old", False):
            intended_removed.append((p["chapter_index"], tuple(p["path_uci"]) + (prm["old_uci"],)))
            node.remove_variation(old)
    elif k == "add_opponent_move":
        if color is not None and board.turn == color:
            raise ChangeError("Gegnerzug nur in Stellungen, in denen der Gegner am Zug ist")
        mv = _legal(board, prm["move_uci"])
        if any(v.move == mv for v in node.variations):
            raise ChangeError("Fortsetzung ist bereits enthalten")
        nn = node.add_variation(mv, comment=prm.get("comment", ""))
        _push_line(nn, prm.get("line_uci", []))
    elif k == "extend_endpoint":
        if node.variations:
            raise ChangeError("Stellung ist kein Variantenende")
        if not prm.get("line_uci"):
            raise ChangeError("keine Züge angegeben")
        _push_line(node, prm["line_uci"])
    elif k == "merge_redundant":
        if not p["path_uci"]:
            raise ChangeError("das ganze Kapitel kann nicht zusammengeführt werden")
        ci, prefix = p["chapter_index"], tuple(p["path_uci"])

        def inside(occ):
            return occ[0] == ci and occ[1][:len(prefix)] == prefix

        edges = edges_of(games)
        region = [(key, o) for key, occs in edges.items() for o in occs if inside(o)]
        missing, lost_notes = [], []
        for key, (_i, path, node) in region:
            outside = [o for o in edges[key] if not inside(o)]
            if not outside:
                missing.append(path)
            elif any(_annotation(node)) and not any(_annotation(o[2]) == _annotation(node) for o in outside):
                lost_notes.append(path)
        if missing:
            raise ChangeError(f"nicht redundant: {len(missing)} Zugübergang/-übergänge (Stellung + Zug) kommen nur "
                              "in dieser Variante vor — Zusammenführung würde Repertoireabdeckung verlieren")
        if lost_notes:
            raise ChangeError(f"nicht verlustfrei: {len(lost_notes)} Kommentar(e)/Bewertungszeichen (NAG) kommen "
                              "nur in dieser Variante vor — bitte zuerst an der verbleibenden Stelle übernehmen")
        intended_removed.append((ci, prefix))
        node.parent.remove_variation(node)
    elif k == "reorder":
        old_seg, new_seg = list(prm["old_segment_uci"]), list(prm["new_segment_uci"])
        end_old = find_node(node, old_seg) if old_seg else node
        b_old, b_new = board.copy(), board.copy()
        for u in old_seg:
            b_old.push(_legal(b_old, u))
        for u in new_seg:
            b_new.push(_legal(b_new, u))
        if b_old.epd() != b_new.epd():
            raise ChangeError("neue Zugreihenfolge führt nicht in dieselbe Stellung")
        _push_line(node, new_seg)
        end_new = find_node(node, new_seg)
        if end_new.variations:
            raise ChangeError("an der neuen Zugfolge hängen bereits Fortsetzungen")
        for v in list(end_old.variations):                  # Fortsetzungen unverändert umhängen
            end_old.remove_variation(v)
            end_new.variations.append(v)
            v.parent = end_new
        # alte Teilfolge entfernen, soweit sie keine weiteren Abzweige hat
        n = end_old
        while n is not node and not n.variations:
            parent = n.parent
            parent.remove_variation(n)
            n = parent
        intended_removed.append((p["chapter_index"], tuple(p["path_uci"]) + tuple(old_seg)))
        base_path = tuple(p["path_uci"])                       # Übergänge der alten Teilfolge entfallen gewollt
        intended_edges += [(p["chapter_index"], base_path + tuple(old_seg[:j])) for j in range(1, len(old_seg) + 1)]
    elif k == "add_comment":
        text = str(prm.get("text", "")).strip()
        if not text:
            raise ChangeError("leerer Kommentar")
        node.comment = (node.comment + "\n" + text) if node.comment else text
    else:
        raise ChangeError(f"unbekannte Vorschlagsart {k}")
    return {"intended_removed": intended_removed, "intended_edges": intended_edges}


def _subgame(node):
    """Teilbaum ab ``node`` als eigene Partie (für Stellungsvergleiche)."""
    g = chess.pgn.Game()
    g.setup(node.board())
    def copy(src, dst):
        for v in src.variations:
            copy(v, dst.add_variation(v.move))
    copy(node, g)
    return g


# --- Neue Fassung ---------------------------------------------------------------------------------
def apply_confirmed(pgn_text: str, proposals: list, color: chess.Color | None = None,
                    file: str | None = None, source_sha: str | None = None) -> dict:
    """Wendet NUR bestätigte Vorschläge (dieser Datei) auf eine Kopie an. Alles-oder-nichts:
    schlägt eine Prüfung fehl, entsteht keine neue Fassung. ``source_sha`` = Prüfsumme der
    Quelldatei (Bytes); ohne Angabe die des Textes."""
    before_games = read_games(pgn_text)
    games = read_games(pgn_text)
    sha = source_sha or source_sha256(pgn_text)
    todo = [p for p in proposals if p["status"] == CONFIRMED and (file is None or p["file"] == file)]
    errors, intended, notes, resolved, intended_edges = [], [], [], [], set()
    for p in todo:
        try:
            idx, note = resolve_chapter(games, p, sha)
            if note:
                notes.append({"id": p["id"], "note": note})
            q = {**p, "chapter_index": idx}
            res1 = _apply_one(games, q, color)
            intended += [(x, q["kind"]) for x in res1["intended_removed"]]
            intended_edges |= set(res1["intended_edges"])
            resolved.append(q)
        except ReconfirmRequired as e:
            errors.append({"id": p["id"], "kind": p["kind"], "error": str(e), "needs_reconfirmation": True,
                           "chapter_index": e.index, "chapter": e.chapter, "chapter_sha256": e.chapter_sha})
        except (ChangeError, IndexError, KeyError) as e:
            errors.append({"id": p["id"], "kind": p["kind"], "error": str(e)})
    before, after = lines_of(before_games), lines_of(games)

    def _extended(line):                       # alte Linie lebt als Anfang einer längeren weiter
        i, path = line
        return any(j == i and len(q) > len(path) and q[:len(path)] == path for j, q in after)

    extended = sorted(x for x in before - after if _extended(x))
    removed, added = sorted(x for x in before - after if not _extended(x)), sorted(after - before)

    def _intended(line, kinds=None):           # beabsichtigt = im SELBEN Kapitel unter einem entfernten Präfix
        i, path = line
        return any(ci == i and path[:len(x)] == x and (kinds is None or kd in kinds) for (ci, x), kd in intended)

    reordered_ends = {q["chapter_index"] for q in resolved if q["kind"] == "reorder"}
    unintended = [line for line in removed if not _intended(line)
                  and not (line[0] in reordered_ends and _end_preserved(before_games, games, line))]
    # Abdeckung: jeder Zugübergang (Stellung + Zug), der ganz verschwindet, muss einer gewollten
    # Ersetzung/Umstellung zuzuordnen sein — eine Zusammenführung darf nie Abdeckung kosten
    e_before, e_after = edges_of(before_games), edges_of(games)
    coverage_losses = []
    for key in set(e_before) - set(e_after):
        occs = e_before[key]
        if not all(_intended((i, path), ("replace_move",)) or (i, path) in intended_edges for i, path, _n in occs):
            i, path, _n = occs[0]
            coverage_losses.append((i, path))
    pos_before, pos_after = positions_of(before_games), positions_of(games)
    new_positions = [e for e in pos_after if e not in pos_before]
    touched = {q["chapter_index"] for q in resolved}
    other_chapter_effects = []
    for epd, occ in pos_after.items():
        chs = {i for i, _ in occ}
        if chs & touched and chs - touched and (epd in new_positions or epd not in pos_before
                                                or set(map(tuple, pos_before.get(epd, []))) != set(map(tuple, occ))):
            other_chapter_effects.append({"epd": epd, "chapters": sorted(chs)})
    transpositions = [{"epd": e, "occurrences": len(occ)} for e, occ in pos_after.items()
                      if len(occ) > 1 and len(occ) > len(pos_before.get(e, []))]
    exporter_text = "\n\n".join(g.accept(chess.pgn.StringExporter(headers=True, variations=True, comments=True))
                                for g in games) + "\n"
    # Legalität der GANZEN neuen Fassung (Rückimport)
    reread = read_games(exporter_text)
    reimport_errors = [f"Kapitel {i + 1}: {g.errors[0]}" for i, g in enumerate(reread) if g.errors]
    ok = not errors and not unintended and not coverage_losses and not reimport_errors and bool(todo)
    names = [n or f"Kapitel {i + 1}" for i, n in enumerate(chapter_names(before_games, file or (todo[0]["file"] if todo else ""))[1])]

    def fmt(line):
        i, path = line
        b = before_games[i].board() if i < len(before_games) else chess.Board()
        san = []
        for u in path:
            mv = chess.Move.from_uci(u)
            san.append(b.san(mv))
            b.push(mv)
        return {"chapter": names[i] if i < len(names) else str(i), "uci": list(path), "san": " ".join(san)}

    def fmt_after(line):
        i, path = line
        b = games[i].board()
        san = []
        for u in path:
            mv = chess.Move.from_uci(u)
            san.append(b.san(mv))
            b.push(mv)
        return {"chapter": names[i], "uci": list(path), "san": " ".join(san)}

    return {"ok": ok, "text": exporter_text if ok else None, "applied": [p["id"] for p in todo] if ok else [],
            "errors": errors, "reimport_errors": reimport_errors,
            "removed_lines": [fmt(x) for x in removed], "added_lines": [fmt_after(x) for x in added],
            "extended_lines": [fmt(x) for x in extended],
            "unintended_losses": [fmt(x) for x in unintended],
            "coverage_losses": [fmt(x) for x in sorted(coverage_losses)],
            "assignment_notes": notes,
            "new_positions": len(new_positions), "new_transpositions": transpositions,
            "other_chapter_effects": other_chapter_effects,
            "lines_before": len(before), "lines_after": len(after)}


def _end_preserved(before_games, after_games, line) -> bool:
    i, path = line
    b = before_games[i].board()
    for u in path:
        b.push_uci(u)
    return b.epd() in positions_of([after_games[i]])


def _inside(path: Path, folders) -> bool:
    try:
        rp = path.resolve()
    except OSError:
        rp = path
    for f in folders or ():
        try:
            fp = Path(f).resolve()
        except OSError:
            fp = Path(f)
        if fp == rp or fp in rp.parents:
            return True
    return False


def write_revised_version(src, proposals: list, out_dir=None, color: chess.Color | None = None,
                          forbidden_dirs=()) -> dict:
    """Neue Repertoirefassung als NEUE Datei neben das Ziel (nie überschreiben); Original
    bleibt byte-gleich. Rückgabe: Prüfergebnis inkl. Pfad."""
    from datetime import date

    from opening_trainer.theory_export import unique_path
    src = Path(src)
    target_dir = Path(out_dir or src.parent)
    if _inside(target_dir, forbidden_dirs):
        # Eine neue Fassung in einem geladenen Quellordner würde sofort mitgeladen und doppelt geübt.
        raise ChangeError("Dieser Ordner wird als Repertoire geladen — die neue Fassung würde doppelt "
                          "geübt. Bitte einen anderen Ordner wählen.")
    raw = src.read_bytes()
    res = apply_confirmed(raw.decode("utf-8", "replace"), proposals, color, file=src.name,
                          source_sha=source_sha256(raw))
    if res["ok"]:
        target = unique_path(target_dir / f"{src.stem}_revidiert_{date.today().isoformat()}.pgn")
        target.write_text(res["text"], encoding="utf-8")
        res["output"] = str(target)
    res["source_unchanged"] = src.read_bytes() == raw
    return res


def diff_markdown(res: dict) -> str:
    lines = ["# Unterschied zur Ausgangsfassung", "",
             f"Varianten vorher: {res['lines_before']} · nachher: {res['lines_after']}", ""]
    for title, key in (("Hinzugefügte Varianten", "added_lines"), ("Verlängerte Varianten", "extended_lines"),
                       ("Entfernte Varianten (beabsichtigt)", "removed_lines"),
                       ("UNBEABSICHTIGTE Variantenverluste", "unintended_losses"),
                       ("VERLUST an Repertoireabdeckung (Zugübergänge)", "coverage_losses")):
        lines.append(f"## {title}")
        lines += [f"- {x['chapter']}: {x['san']}" for x in res.get(key, [])] or ["- keine"]
        lines.append("")
    lines.append("## Zugumstellungen / Auswirkungen auf andere Kapitel")
    lines += [f"- Stellung {x['epd']} kommt {x['occurrences']}× vor" for x in res["new_transpositions"]] or ["- keine neuen"]
    lines += [f"- Stellung {x['epd']} betrifft Kapitel {', '.join(str(c + 1) for c in x['chapters'])}"
              for x in res["other_chapter_effects"]]
    if res.get("assignment_notes"):
        lines += ["", "## Kapitelzuordnung"] + [f"- {x['note']}" for x in res["assignment_notes"]]
    if res["errors"] or res["reimport_errors"]:
        lines += ["", "## Fehler (keine neue Fassung erzeugt)"]
        lines += [f"- {e['kind']}: {e['error']}" for e in res["errors"]] + [f"- {e}" for e in res["reimport_errors"]]
    return "\n".join(lines) + "\n"
