"""Linien-Katalog: leitet die »Eröffnungen«-Liste (früher ``self.lines``, separat
aus PGN geladen) aus den Repertoire-Bäumen ab — so sind die Bäume die EINZIGE
Quelle, kein paralleler PGN-Katalog mehr.

Jeder Auto-Baum (aus einer PGN-Quelle erzeugt, Marke ``headers["_auto"]=="1"``)
liefert genau einen Katalog-Eintrag: Name, Quelle, Hauptpfad-Züge und Seite —
dieselben Felder, die die Bibliothek/Partien-Auswertung/Seiten-Zuordnung früher von
einer ``OpeningLine`` gelesen haben. Editor-eigene Bäume (ohne Marke) haben kein
Linien-Pendant und bleiben außen vor (die Bibliothek zeigt sie als eigene Sektion).

Reines Modul (kein Qt), testbar.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from opening_trainer.tree_session import tree_mainline_uci

AUTO = "_auto"


@dataclass
class CatalogEntry:
    """Eine Eröffnung im Katalog — abgeleitet aus einem Auto-Baum. Bewusst OHNE
    ``id``-Feld, damit die Oberfläche sie von einem Baum unterscheidet."""

    name: str
    source_name: str
    moves_uci: list = field(default_factory=list)
    side: str = "none"           # "white" | "black" | "none"
    tree: object = None          # Rück-Verweis auf den Quell-Baum (Training/Notizen)


def build_catalog(trees) -> list:
    """Einen Katalog-Eintrag je Auto-Baum. Reihenfolge wie ``trees``."""
    entries: list = []
    for tree in trees:
        if tree.headers.get(AUTO) != "1":
            continue
        entries.append(
            CatalogEntry(
                name=tree.name,
                source_name=tree.headers.get("_source", ""),
                moves_uci=tree_mainline_uci(tree),
                side=tree.side,
                tree=tree,
            )
        )
    return entries


def mainline_text(moves_uci, max_plies: int = 16, start_fen: str | None = None) -> str:
    """Hauptlinie als Buch-Zugfolge »1.e4 d6 2.d4 Nf6 …« (englische Notation), auf
    ``max_plies`` Halbzüge gekürzt (dann mit »…«). Unterscheidet Einträge, die denselben
    ECO-Namen tragen. Leer, wenn keine Züge da sind oder ein Zug nicht passt."""
    import chess
    board = chess.Board(start_fen) if start_fen else chess.Board()
    parts: list = []
    moves = list(moves_uci or [])
    try:
        for i, u in enumerate(moves[:max_plies]):
            mv = chess.Move.from_uci(u)
            san = board.san(mv)
            if board.turn == chess.WHITE:
                parts.append(f"{board.fullmove_number}.{san}")
            elif i == 0:
                parts.append(f"{board.fullmove_number}…{san}")
            else:
                parts.append(san)
            board.push(mv)
    except (ValueError, AssertionError):
        return " ".join(parts)
    text = " ".join(parts)
    return text + " …" if len(moves) > max_plies else text


def line_labels(entries, base: int = 12, longest: int = 16) -> list:
    """Zugfolge-Unterzeilen für Zeilen mit DEMSELBEN Titel, sodass keine zwei gleich
    aussehen (Achim 2026-12-10). ``entries`` = [(Züge UCI, Start-FEN, Kapitelname), …].
    Bis zur ersten Abweichung zeigen; liegt sie spät, Anfang + »…« + die Stelle selbst.
    Geht das mit der Hauptlinie nicht, kommt der Kapitelname bzw. eine Nummer dazu."""
    import chess
    labels = []
    for i, (moves, fen, _name) in enumerate(entries):
        others = [e[0] for j, e in enumerate(entries) if j != i]
        need = distinguishing_plies(moves, others, minimum=base)
        if need is None or need <= longest:
            labels.append(mainline_text(moves, max_plies=need or base, start_fen=fen))
            continue
        board = chess.Board(fen) if fen else chess.Board()
        for u in moves[:need - 4]:
            board.push_uci(u)
        tail = mainline_text(moves[need - 4:need], max_plies=4, start_fen=board.fen())
        more = " …" if len(moves) > need else ""
        labels.append(f"{mainline_text(moves, max_plies=6, start_fen=fen)} {tail}{more}")
    same = [lbl for lbl in labels if labels.count(lbl) > 1]
    for i, lbl in enumerate(labels):
        if lbl in same:
            own = entries[i][2].strip()
            own = own if len(own) <= 30 else own[:29] + "…"
            if own.strip("? "):
                labels[i] = f"{lbl} · {own}"
    seen: dict = {}
    for i, lbl in enumerate(labels):
        seen[lbl] = seen.get(lbl, 0) + 1
        if seen[lbl] > 1:
            labels[i] = f"{lbl} ({seen[lbl]})"
    return labels


def picker_entries(items) -> list:
    """Einträge für eine Auswahlliste: ``items`` = [(Anzeigetext, Wert), …].

    Sortiert nach Anzeigetext (ECO-Code vorn → B19 steht bei B19, und Tippen springt
    dorthin) und macht völlig gleiche Texte unterscheidbar (» (2)«, » (3)« …), damit
    nie zwei identische Zeilen in der Liste stehen. Reihenfolge gleicher Texte bleibt
    wie übergeben.
    """
    ordered = sorted(items, key=lambda it: it[0].casefold())
    seen: dict[str, int] = {}
    totals: dict[str, int] = {}
    for text, _v in ordered:
        totals[text] = totals.get(text, 0) + 1
    out = []
    for text, value in ordered:
        if totals[text] > 1:
            seen[text] = seen.get(text, 0) + 1
            if seen[text] > 1:
                text = f"{text} ({seen[text]})"
        out.append((text, value))
    return out


def distinguishing_plies(moves, others, minimum: int = 10):
    """Wie viele Halbzüge der Hauptlinie ``moves`` muss man zeigen, damit sie sich von
    jeder Linie in ``others`` unterscheidet? Mindestens ``minimum`` (bzw. die ganze Linie,
    wenn sie kürzer ist). ``None``, wenn das mit der Hauptlinie allein nicht geht (gleiche
    Linie oder Anfangsstück einer anderen) — dann muss ein anderes Merkmal her."""
    moves = list(moves)
    need = minimum
    for other in others:
        other = list(other)
        common = 0
        for a, b in zip(moves, other):
            if a != b:
                break
            common += 1
        if common >= len(moves):          # gleich oder Anfangsstück der anderen Linie
            return None
        need = max(need, common + 1)
    return min(need, len(moves))
