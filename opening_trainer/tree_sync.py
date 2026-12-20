"""Hält automatisch erzeugte Repertoire-Bäume + Positions-Karten mit den geladenen
PGN-Quellen in Sync, damit die positions-basierte Tagessitzung (»Heute fällig«) für
JEDES geladene Repertoire funktioniert — nicht nur für die einmal migrierten Daten.

Ein Auto-Baum trägt ``headers["_auto"] == "1"``. Bei jedem Sync werden alle
Auto-Bäume verworfen und varianten-erhaltend (``import_pgn_file``) aus den aktuellen
Quellen neu gebaut. **Editor-/manuell erstellte Bäume (ohne Marke) bleiben
unangetastet.** Zusätzlich werden alte, unmarkierte Bäume entfernt, die ein neuer
Auto-Baum VOLLSTÄNDIG enthält (= die einmal-migrierten Einzweig-Bäume) — so
entstehen keine Dubletten, ohne Editor-/Import-Bäume zu verlieren.

Reines Modul (kein Qt) — wie ``migration_v2`` aufgebaut und testbar.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import chess

from opening_trainer.repertoire_tree import RepertoireTree, WHITE, BLACK, NONE
from opening_trainer.pgn_tree_import import import_pgn_file
from opening_trainer import pgn_errors
from opening_trainer.scheduler import is_new

AUTO = "_auto"
EDITED = "_edited"          # ein im Editor übernommener (ehemals Auto-)Baum
FROM_SOURCE = "_from_source"  # Herkunfts-Quelle eines übernommenen Baums (für den Kapitel-Abgleich)
MIGRATED = "_migrated"      # einmal aus linearen Alt-Daten migrierter Einzweig-Baum
_SIDE_COLOR = {WHITE: chess.WHITE, BLACK: chess.BLACK}
_SEP = "\t"


@dataclass
class SyncReport:
    trees: int = 0
    sided: int = 0
    positions_seeded: int = 0
    removed_legacy: int = 0
    # Alles, was beim Einlesen nicht (vollständig) übernommen wurde — nichts wird
    # mehr kommentarlos übersprungen (``pgn_errors.PgnIssue``).
    issues: list = field(default_factory=list)


def dominant_side(sides, source_name: str) -> str:
    """Häufigste zugeordnete Farbe der Eröffnungen EINER Quelle (Datei).
    Robust gegen Namensunterschiede zwischen den beiden Ladern — die Seite hängt
    an der Quelle, nicht am einzelnen Liniennamen."""
    counts: Counter = Counter()
    for key, side in sides.sides.items():
        sn, _, _ln = key.partition(_SEP)
        if sn == source_name and side in (WHITE, BLACK):
            counts[side] += 1
    return counts.most_common(1)[0][0] if counts else NONE


def pgn_files_of_source(path) -> list[Path]:
    """Eine Quelle (Datei ODER Ordner) zu konkreten .pgn-Dateien auflösen."""
    p = Path(path)
    if p.is_dir():
        return sorted(f for f in p.glob("*.pgn") if f.is_file())
    return [p] if p.is_file() else []


def tree_move_paths(tree: RepertoireTree) -> set:
    """Menge aller Wurzel-zu-Knoten-Zugpfade (UCI-Tupel) eines Baums."""
    paths: set = set()

    def walk(node, path):
        for cid in node.children_ids:
            child = tree.nodes[cid]
            p = path + (child.move_uci,)
            paths.add(p)
            walk(child, p)

    walk(tree.root, ())
    return paths


def same_content(a: RepertoireTree, b: RepertoireTree) -> bool:
    """Gleicher Inhalt (Startstellung, Züge in gleicher Reihenfolge, Kommentare, NAGs)?
    Iterativ, weil Bäume sehr tief sein können."""
    if (a.start_fen or None) != (b.start_fen or None):
        return False
    stack = [(a.root, b.root)]
    while stack:
        x, y = stack.pop()
        if x.comment != y.comment or list(x.nags) != list(y.nags):
            return False
        if len(x.children_ids) != len(y.children_ids):
            return False
        for cx, cy in zip(x.children_ids, y.children_ids):
            nx, ny = a.nodes[cx], b.nodes[cy]
            if nx.move_uci != ny.move_uci:
                return False
            stack.append((nx, ny))
    return True


def _seed_missing(tree: RepertoireTree, side_color, card, position_schedule,
                  report: SyncReport) -> None:
    """Trägt die lineare Karte nur auf NOCH NICHT vorhandene Stellungen des
    Hauptpfades ein — aktiver Lernfortschritt (bereits vorhandene Karten) bleibt
    unangetastet."""
    board = chess.Board(tree.start_fen) if tree.start_fen else chess.Board()
    node = tree.root
    while node.children_ids:
        if board.turn == side_color:
            epd = board.epd()
            if epd not in position_schedule.cards:
                position_schedule.cards[epd] = card
                report.positions_seeded += 1
        child = tree.nodes[node.children_ids[0]]
        move = chess.Move.from_uci(child.move_uci) if child.move_uci else None
        if move is None or move not in board.legal_moves:
            break
        board.push(move)
        node = child


def sync_auto_trees(sources, sides, schedule, tree_store, position_schedule) -> SyncReport:
    """Baut die Auto-Bäume aus den Quellen neu und seedet die Positions-Karten.

    ``sources``: iterierbar über Quell-Pfade (Datei oder Ordner).
    ``sides``: OpeningSides. ``schedule``: linearer ScheduleStore.
    ``tree_store``/``position_schedule`` werden in-place aktualisiert."""
    report = SyncReport()

    # 1) bisherige Auto-Bäume verwerfen (Editor-Bäume ohne Marke bleiben)
    # Entfernte Bäume merken: unveränderte Kapitel behalten Objekt und Kennungen.
    old_by_key: dict = {}
    for t in [t for t in tree_store.all() if t.headers.get(AUTO) == "1"]:
        old_by_key.setdefault((t.headers.get("_source"), t.name), []).append(t)
        tree_store.remove(t.id)

    # Kapitel, die der Editor übernommen hat (bearbeitet) -> NICHT als Auto-Baum
    #    neu bauen, sonst stünde die Eröffnung doppelt da (Editor-Version + frische
    #    Auto-Version) und die Bearbeitung ginge verloren.
    owned = {(t.headers.get(FROM_SOURCE), t.name)
             for t in tree_store.all() if t.headers.get(EDITED) == "1"}

    # 2) pro Quelldatei varianten-erhaltend neu bauen + Karten seeden
    auto_paths_by_side: dict = {}
    seen_files: set = set()                # aufgelöste Dateipfade -> jede Datei NUR EINMAL
    built_keys: set = set()                # (Quellname, Kapitelname) -> nie zwei gleiche Einträge
    for src in sources:
        if not Path(src).exists():
            report.issues.append(pgn_errors.PgnIssue(
                file=Path(src).name, chapter="", kind=pgn_errors.MISSING_SOURCE,
                detail=str(src)))
            continue
        for f in pgn_files_of_source(src):
            try:
                key = f.resolve()          # dieselbe PGN über Ordner UND Datei geladen? nur 1×
            except OSError:
                key = f
            if key in seen_files:
                continue                   # schon über eine andere Quelle gebaut -> keine Dublette
            seen_files.add(key)
            source_name = f.name
            side = dominant_side(sides, source_name)
            try:
                trees = import_pgn_file(f, side=side, issues=report.issues)
            except Exception as exc:  # noqa: BLE001 — eine kaputte Quelle blockiert die anderen nicht …
                # … wird aber PROTOKOLLIERT statt still übersprungen.
                cause = ("Zeichenkodierung ist kein UTF-8" if isinstance(exc, UnicodeDecodeError)
                         else f"{type(exc).__name__}: {exc}")
                report.issues.append(pgn_errors.PgnIssue(
                    file=source_name, chapter="", kind=pgn_errors.UNREADABLE_FILE,
                    detail=cause[:160]))
                continue
            for tr in trees:
                old_name = tr.headers.get("_legacy_name", tr.name)
                if (source_name, tr.name) in owned or (source_name, old_name) in owned:
                    continue                       # vom Editor übernommen -> nicht doppeln
                # Nur ECHTE Dubletten (gleicher Name UND gleicher Inhalt) überspringen —
                # ein gleichnamiges Kapitel mit ANDEREM Inhalt (zwei verschiedene Dateien
                # mit gleichem Dateinamen) darf NICHT verschwinden.
                sig = (source_name, tr.name, tuple(sorted(tree_move_paths(tr))))
                if sig in built_keys:
                    continue
                built_keys.add(sig)
                # Seite PRO KAPITEL: eine Datei kann Weiß- UND Schwarz-Kapitel
                # enthalten; die per-Kapitel-Zuordnung schlägt die Datei-Mehrheit,
                # damit Minderheits-Kapitel nicht auf der falschen Seite landen.
                chap_side = sides.side_of(source_name, tr.name) or sides.side_of(source_name, old_name)
                if chap_side in _SIDE_COLOR or chap_side == NONE:
                    tr.side = chap_side            # ausdrücklich »keine« gilt (Karten bleiben unberührt)
                tr.headers[AUTO] = "1"
                tr.headers["_source"] = source_name
                cands = old_by_key.get((source_name, tr.name), [])
                for i, old in enumerate(cands):
                    if same_content(old, tr):
                        del cands[i]
                        old.side = tr.side
                        old.headers = tr.headers
                        tr = old
                        break
                tree_store.add(tr)
                report.trees += 1
                auto_paths_by_side.setdefault(tr.side, []).append(tree_move_paths(tr))
                if tr.side in _SIDE_COLOR:
                    report.sided += 1
                    card = schedule.card_for(source_name, tr.name)
                    if is_new(card):
                        card = schedule.card_for(source_name, old_name)
                    if not is_new(card):
                        _seed_missing(tr, _SIDE_COLOR[tr.side], card, position_schedule, report)

    # 3) NUR einmal-migrierte Einzweig-Bäume entfernen, die ein Auto-Baum
    #    derselben Seite VOLLSTÄNDIG enthält (= Alt-Dubletten aus der Migration).
    #    Editor-, Import- und selbst gebaute Bäume tragen KEINE Migrations-Marke und
    #    bleiben erhalten — auch dann, wenn sie zufällig Teilmenge eines Auto-Baums
    #    sind (früher wurden sie hier fälschlich mitgelöscht = Datenverlust).
    for t in list(tree_store.all()):
        if t.headers.get(MIGRATED) != "1":
            continue
        paths = tree_move_paths(t)
        if paths and any(paths <= ap for ap in auto_paths_by_side.get(t.side, [])):
            tree_store.remove(t.id)
            report.removed_legacy += 1

    return report
