"""Vorschläge als Anhang zu einer Eröffnungsdatei (Achim 2026-12-17, Ablauf A+B).

Ein Stockfish-/Meistervorschlag ändert die Eröffnung NIE von selbst. Er wird als Anhang
gespeichert und erst später entschieden: nur vermerken, als Variante aufnehmen, verwerfen.

- **Einzige maßgebliche Quelle** ist ``vorschlaege.json`` im Datenordner. Die PGN-Datei je
  Eröffnungsdatei (``Vorschlaege/<Datei> - Vorschlaege.pgn``) wird daraus erzeugt — zum
  Ansehen, auch in ChessBase. Sie liegt NICHT in einem Quellordner und wird nie geübt.
- **Anker ist die Stellung** (EPD) + alter Zug + neuer Zug + Dateiname — nicht der
  Kapitelname (den leitet die App selbst ab) und nicht die Kapitelnummer.
- Ein zweites Speichern desselben Vorschlags legt kein Duplikat an, sondern frischt den
  vorhandenen auf.

Reines Modul (kein Qt), getestet in ``tests/test_proposals.py``.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path

import chess
import chess.pgn

from opening_trainer.atomic_io import atomic_write_text

FORMAT = 1
FILE_NAME = "vorschlaege.json"
FOLDER_NAME = "Vorschlaege"

OPEN = "offen"
NOTED = "vermerkt"
ADOPTED = "aufgenommen"
REJECTED = "verworfen"
STATUSES = (OPEN, NOTED, ADOPTED, REJECTED)
STATUS_TEXT = {OPEN: ("offen", "open"), NOTED: ("vermerkt", "noted"),
               ADOPTED: ("aufgenommen", "adopted"), REJECTED: ("verworfen", "rejected")}

# Zustand der Hintergrund-Rechnung (Vergleich über die Strecke)
AN_WAITING = "wartet"
AN_RUNNING = "läuft"
AN_DONE = "fertig"
AN_FAILED = "fehler"


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def position_key(board: chess.Board) -> str:
    return board.epd()


def board_after(path_uci) -> chess.Board:
    b = chess.Board()
    for u in path_uci:
        b.push(chess.Move.from_uci(u))
    return b


def book_line(path_uci, start: chess.Board | None = None) -> str:
    """Zugfolge wie im Buch: »1.e4 d6 2.d4 Nf6«; Schwarz am Anfang mit »5…«."""
    b = (start or chess.Board()).copy()
    out = []
    for i, u in enumerate(path_uci):
        mv = chess.Move.from_uci(u)
        san = b.san(mv)
        if b.turn == chess.WHITE:
            out.append(f"{b.fullmove_number}.{san}")
        else:
            out.append(f"{b.fullmove_number}…{san}" if i == 0 else san)
        b.push(mv)
    return " ".join(out)


def move_label(board: chess.Board, uci: str) -> str:
    """»5…Nc6« / »6.e5« für einen Zug in ``board``."""
    mv = chess.Move.from_uci(uci)
    san = board.san(mv)
    return f"{board.fullmove_number}.{san}" if board.turn == chess.WHITE else f"{board.fullmove_number}…{san}"


class ProposalError(ValueError):
    """Vorschlag ungültig (lesbarer Grund)."""


def new_item(file: str, path_uci: list, old_uci: str, new_uci: str, *, color: str,
             chapters=(), source: str = "", reason: str = "", finding_id: str = "",
             instructional: bool = False) -> dict:
    board = board_after(path_uci)
    for u in (old_uci, new_uci):
        if chess.Move.from_uci(u) not in board.legal_moves:
            raise ProposalError(f"Zug {u} ist in dieser Stellung nicht möglich")
    if old_uci == new_uci:
        raise ProposalError("alter und neuer Zug sind gleich")
    return {
        "id": uuid.uuid4().hex[:12], "file": file, "color": color, "path_uci": list(path_uci),
        "epd": position_key(board), "old_uci": old_uci, "new_uci": new_uci,
        "old_label": move_label(board, old_uci), "new_label": move_label(board, new_uci),
        "chapters": list(chapters), "source": source, "reason": reason, "finding_id": finding_id,
        "instructional": bool(instructional),
        "created_at": now_iso(), "updated_at": now_iso(), "status": OPEN, "decided_at": None,
        "analysis": {"state": AN_WAITING}, "adopted": None, "history": [],
    }


_REQUIRED = ("id", "file", "color", "path_uci", "epd", "old_uci", "new_uci", "old_label", "new_label", "status")


def _complete(x: dict) -> bool:
    return all(k in x for k in _REQUIRED) and x.get("status") in STATUSES


def _keep_copy(p: Path) -> None:
    from opening_trainer.atomic_io import keep_damaged_copy
    try:
        keep_damaged_copy(p)
    except OSError:
        pass


class ProposalStore:
    """Alle Vorschläge (alle Dateien) — eine JSON-Datei im Datenordner."""

    def __init__(self) -> None:
        self.items: list[dict] = []

    # ---------- Laden / Speichern ----------
    @classmethod
    def load(cls, path) -> "ProposalStore":
        st = cls()
        p = Path(path)
        if not p.exists():
            return st
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            from opening_trainer.atomic_io import keep_damaged_copy
            try:
                keep_damaged_copy(p)
            except OSError:
                pass
            return st
        if isinstance(data, dict) and data.get("format") == FORMAT:
            st.items = [dict(x) for x in data.get("items", []) if isinstance(x, dict) and _complete(x)]
            if len(st.items) != len(data.get("items", [])):
                _keep_copy(p)                                # unvollständige Einträge nicht still verwerfen
        else:                                                # unbekanntes Format: Kopie behalten, nie still überschreiben
            _keep_copy(p)
        return st

    def save(self, path) -> None:
        atomic_write_text(path, json.dumps({"format": FORMAT, "items": self.items}, ensure_ascii=False, indent=1))

    # ---------- Abfragen ----------
    def get(self, pid: str) -> dict | None:
        return next((x for x in self.items if x["id"] == pid), None)

    def find(self, file: str, epd: str, old_uci: str, new_uci: str) -> dict | None:
        return next((x for x in self.items if x["file"] == file and x["epd"] == epd
                     and x["old_uci"] == old_uci and x["new_uci"] == new_uci), None)

    def open_items(self) -> list[dict]:
        return [x for x in self.items if x["status"] == OPEN]

    def for_position(self, file: str, epd: str, statuses=(OPEN,)) -> list[dict]:
        return [x for x in self.items if x["file"] == file and x["epd"] == epd and x["status"] in statuses]

    def files(self) -> list[str]:
        return sorted({x["file"] for x in self.items})

    # ---------- Ändern ----------
    def add(self, item: dict) -> tuple[dict, bool]:
        """Neuen Vorschlag aufnehmen. Gibt es ihn schon (gleiche Datei, Stellung, Züge), wird der
        vorhandene aufgefrischt und wieder geöffnet — kein Duplikat. Liefert (Eintrag, neu?)."""
        old = self.find(item["file"], item["epd"], item["old_uci"], item["new_uci"])
        if old is None:
            self.items.append(item)
            return item, True
        old.setdefault("history", []).append({"at": now_iso(), "event": "erneut gespeichert", "status": old["status"]})
        if old["status"] == ADOPTED:                         # aufgenommen bleibt aufgenommen (Zurücknehmen braucht den Vermerk)
            old["updated_at"] = now_iso()
            return old, False
        for k in ("chapters", "reason", "source", "path_uci"):
            if item.get(k):
                old[k] = item[k]
        if old["status"] in (REJECTED, NOTED):
            old["status"] = OPEN
            old["decided_at"] = None
        if (old.get("analysis") or {}).get("state") != AN_DONE:    # fertiger Vergleich bleibt
            old["analysis"] = {"state": AN_WAITING}
        old["updated_at"] = now_iso()
        return old, False

    def set_status(self, pid: str, status: str, note: str = "") -> dict:
        if status not in STATUSES:
            raise ProposalError(f"unbekannter Status {status}")
        x = self.get(pid)
        if x is None:
            raise ProposalError("Vorschlag nicht gefunden")
        x["history"].append({"at": now_iso(), "event": f"{x['status']} → {status}", "note": note})
        x["status"] = status
        x["decided_at"] = None if status == OPEN else now_iso()
        x["updated_at"] = now_iso()
        return x

    def set_analysis(self, pid: str, analysis: dict) -> None:
        x = self.get(pid)
        if x is not None:
            x["analysis"] = dict(analysis)
            x["updated_at"] = now_iso()


# ---------- Zuordnung zur aktuellen Datei ------------------------------------------------------
def locate(item: dict, trees) -> dict:
    """Wo steht die Stellung (mit Achims altem Zug) heute in den Bäumen der Datei?
    ``trees``: Repertoire-Bäume DIESER Datei. Liefert {"chapters": [...], "orphan": bool}.
    Verwaist = Stellung oder alter Zug nicht mehr vorhanden (Datei geändert) — der Vorschlag
    bleibt trotzdem erhalten."""
    hits = []
    for tr in trees:
        board = chess.Board(tr.start_fen) if tr.start_fen else chess.Board()
        stack = [(tr.root, board)]
        found = False
        while stack and not found:
            node, b = stack.pop()
            if b.epd() == item["epd"]:
                kids = {tr.nodes[c].move_uci for c in node.children_ids}
                if item["old_uci"] in kids or item["new_uci"] in kids:
                    found = True
                    break
            for cid in node.children_ids:
                child = tr.nodes[cid]
                try:
                    mv = chess.Move.from_uci(child.move_uci)
                except (ValueError, TypeError):
                    continue
                if mv not in b.legal_moves:
                    continue
                nb = b.copy()
                nb.push(mv)
                stack.append((child, nb))
        if found:
            hits.append(tr.name)
    return {"chapters": hits, "orphan": not hits}


def position_index(trees) -> dict:
    """{epd: [(Kapitel, {Züge dort})]} für ALLE Stellungen der Bäume — einmal rechnen, dann
    ``locate_in`` je Vorschlag nachschlagen (statt jede Datei je Vorschlag neu zu durchlaufen)."""
    idx: dict = {}
    for tr in trees:
        board = chess.Board(tr.start_fen) if tr.start_fen else chess.Board()
        stack = [(tr.root, board)]
        seen: dict = {}
        while stack:
            node, b = stack.pop()
            kids = set()
            for cid in node.children_ids:
                child = tr.nodes[cid]
                try:
                    mv = chess.Move.from_uci(child.move_uci)
                except (ValueError, TypeError):
                    continue
                if mv not in b.legal_moves:
                    continue
                kids.add(child.move_uci)
                nb = b.copy()
                nb.push(mv)
                stack.append((child, nb))
            if kids:
                seen.setdefault(b.epd(), set()).update(kids)
        for epd, kids in seen.items():
            idx.setdefault(epd, []).append((tr.name, kids))
    return idx


def locate_in(item: dict, idx: dict) -> dict:
    hits = [name for name, kids in idx.get(item["epd"], ()) if item["old_uci"] in kids or item["new_uci"] in kids]
    return {"chapters": hits, "orphan": not hits}


# ---------- Anhang als PGN ---------------------------------------------------------------------
def attachment_name(file: str) -> str:
    stem = Path(file).stem
    return f"{stem} - Vorschlaege.pgn"


def white_cp(item: dict, cp):
    """Gespeichert wird aus Sicht des Repertoire-Spielers, GEZEIGT immer wie in der Schachliteratur:
    + = Weiß steht besser (Achim 2026-12-18 — zwei Vorzeichen-Regeln im selben Programm täuschen)."""
    return None if cp is None else (cp if item["color"] == "white" else -cp)


def cp_text(item: dict, cp) -> str:
    return _fmt(white_cp(item, cp))


EVEN_CP = 25            # bis hierher »ausgeglichen«
MISTAKE_CP = 75         # so viel schlechter als die stärkste Antwort = Fehler des Gegners


def better_side(white: int | None) -> str:
    """"white" / "black" / "even" zu einer Bewertung aus Weiß-Sicht."""
    if white is None or abs(white) <= EVEN_CP:
        return "even"
    return "white" if white > 0 else "black"


def opponent_mistakes(item: dict) -> list[str]:
    """Vorbereitete Gegnerantworten, die NACH DEM NEUEN ZUG deutlich schwächer sind als die stärkste."""
    rep = (item.get("analysis") or {}).get("replies") or {}
    best = (rep.get("best_new") or {}).get("cp")
    if best is None:
        return []
    return [r["uci"] for r in rep.get("rows", ()) if r["new_cp"] is not None and r["new_cp"] - best >= MISTAKE_CP]


_PIECE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}


def material(board, color) -> int:
    """Materialunterschied in Bauern aus Sicht von ``color``."""
    return sum(_PIECE[p.piece_type] * (1 if p.color == color else -1) for p in board.piece_map().values())


def settled(vals) -> int:
    """Es zählt nur, was beim letzten ruhigen Halbzug UND am Ende gilt — ein laufender Abtausch zählt nicht."""
    i = len(vals) - 1
    while i > 0 and vals[i] != vals[i - 1]:
        i -= 1
    quiet, end = vals[i], vals[-1]
    if i == 0:                              # nur Schlagen bis zum Schluss: es gilt das Ende
        return end
    return 0 if quiet * end <= 0 else min(quiet, end, key=abs)


def material_balance(item: dict, key: str) -> int | None:
    """Dein Material am Ende der Hauptlinie gegenüber dem Gegner (in Bauern, − = du hast weniger).
    Es zählt nur, was beim letzten ruhigen Halbzug UND am Ende gilt — ein laufender Abtausch zählt nicht."""
    tree = (((item.get("analysis") or {}).get("strands") or {}).get(key) or {}).get("tree")
    if not tree:
        return None
    b = board_after(item["path_uci"])
    me = chess.WHITE if item["color"] == "white" else chess.BLACK
    vals = [material(b, me)]
    while tree:
        mv = chess.Move.from_uci(tree[0]["uci"])
        if mv not in b.legal_moves:
            break
        b.push(mv)
        vals.append(material(b, me))
        tree = tree[0].get("children")
    return settled(vals)


def material_cost(item: dict) -> int:
    """So viele Bauern hast du nach dem neuen Zug WENIGER als der Gegner — 0, wenn du sie nach dem
    bisherigen Zug genauso hergibst."""
    new, old = material_balance(item, "new"), material_balance(item, "old")
    return -new if new is not None and new < 0 and new < (old or 0) else 0


def master_games(item: dict) -> tuple[int, int, int] | None:
    """(Partien neuer Zug, Partien bisheriger Zug, nötige Zahl) — ``None``, wenn nicht verglichen."""
    an = item.get("analysis") or {}
    m = an.get("masters")
    if an.get("state") != AN_DONE or an.get("skipped") or m is None:
        return None
    return m.get("new_games", 0), m.get("old_games", 0), (an.get("settings") or {}).get("min_games", 20)


def _fmt(cp) -> str:
    if cp is None:
        return "–"
    if abs(cp) >= 9000:
        return "+Matt" if cp > 0 else "−Matt"            # Vorzeichen = wer mattsetzt
    v = cp / 100
    return ("±0,00" if abs(v) < 0.005 else f"{v:+.2f}").replace(".", ",").replace("-", "−")


def _graft(dst, tree_nodes, item):
    for n in tree_nodes or ():
        comment = n.get("comment", "")
        if n.get("end_cp") is not None:
            comment = f"{comment.split(' · Ende ')[0]} · Ende {cp_text(item, n['end_cp'])}"
        child = dst.add_variation(chess.Move.from_uci(n["uci"]), comment=comment)
        _graft(child, n.get("children"), item)


def item_game(item: dict) -> chess.pgn.Game:
    """Ein Vorschlag als PGN-Partie: Züge bis zur Stellung, dann Vorschlagsbaum, dann Achims Zug
    (mit seiner Fortsetzung laut Vergleichsrechnung) als Vergleichsvariante."""
    g = chess.pgn.Game()
    g.headers["Event"] = f"Vorschlag: {item['new_label']} statt {item['old_label']}"
    g.headers["Site"] = item["file"]
    g.headers["Date"] = item["created_at"][:10].replace("-", ".")
    g.headers["Round"] = "-"
    g.headers["White"] = "?"
    g.headers["Black"] = "?"
    g.headers["Result"] = "*"
    g.headers["Status"] = item["status"]
    g.headers["Kapitel"] = "; ".join(item.get("chapters") or []) or "-"
    g.headers["Stellung"] = item["epd"]
    node = g
    for u in item["path_uci"]:
        node = node.add_variation(chess.Move.from_uci(u))
    an = item.get("analysis") or {}
    parts = []
    root = an.get("root") or {}
    if root:
        parts.append(f"Stockfish an der Stellung (Tiefe {root.get('depth', '?')}, + = Weiß besser): "
                     f"{item['new_label']} {cp_text(item, root.get('new_cp'))}, "
                     f"{item['old_label']} {cp_text(item, root.get('old_cp'))}.")
    m = an.get("masters") or {}
    if m:
        parts.append(f"Meisterpartien: {item['new_label']} {m.get('new_games', 0)}, {item['old_label']} {m.get('old_games', 0)}.")
    for key, lab in (("new", item["new_label"]), ("old", item["old_label"])):
        s = (an.get("strands") or {}).get(key)
        if s:
            parts.append(f"{lab} nach {an.get('horizon_moves', 10)} Zügen: {cp_text(item, s.get('main_cp'))}, "
                         f"ungünstigster Fall {cp_text(item, s.get('worst_cp'))}.")
    if item.get("reason"):
        parts.append(item["reason"])
    node.comment = " ".join(parts)
    strands = an.get("strands") or {}
    new_tree = (strands.get("new") or {}).get("tree") or [{"uci": item["new_uci"], "children": []}]
    old_tree = (strands.get("old") or {}).get("tree") or [{"uci": item["old_uci"], "children": []}]
    _graft(node, new_tree, item)
    _graft(node, old_tree, item)
    if len(node.variations) > 1:
        node.variations[1].starting_comment = "bisher"
    return g


def export_pgn_text(store: ProposalStore, file: str) -> str:
    games = [item_game(x) for x in store.items if x["file"] == file]
    return "\n\n".join(str(g) for g in games) + ("\n" if games else "")


def write_attachments(store: ProposalStore, data_dir) -> list[Path]:
    """Anhang-PGN je Eröffnungsdatei neu erzeugen (aus der JSON — nie umgekehrt)."""
    folder = Path(data_dir) / FOLDER_NAME
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for f in store.files():
        p = folder / attachment_name(f)
        atomic_write_text(p, export_pgn_text(store, f))
        out.append(p)
    return out


def store_path(data_dir) -> Path:
    return Path(data_dir) / FILE_NAME
