"""Annotierter PGN-Export einer Theorieanalyse (Auftrag 4, Abschnitt 5).

Erzeugt eine NEUE PGN-Datei; die Quelldatei wird nur gelesen. Erhalten bleiben
alle Partien (= Kapitel) mit Kopfzeilen, sämtliche Haupt- und Nebenvarianten in
ihrer Reihenfolge, vorhandene Kommentare (auch vor Varianten) und NAGs. Es werden
KEINE Züge oder Varianten eingefügt und keine Repertoirezüge geändert.

Ergänzt wird je analysierter Stellung ein eindeutig markierter Block AM ENDE des
Kommentars hinter dem Zug, der zu ihr führt::

    { vorhandener Kommentar
    OT-Analyse: … [%eval 0.35] [%depth 22] }

``[%eval x]`` ist die Stellungsbewertung aus Weiß-Sicht in Bauerneinheiten
(Matt: ``#3`` / ``#-3``), ``[%depth n]`` die tatsächlich erreichte Suchtiefe.
Der Block beginnt immer mit ``OT-Analyse:`` in einer eigenen Zeile; ``strip_annotation``
entfernt ihn wieder (Rückimport-Vergleich).
"""
from __future__ import annotations

import io
from pathlib import Path

import chess
import chess.engine
import chess.pgn

from opening_trainer import theory as th
from opening_trainer.engine_analysis import analysis_key

MARK_WORD = "OT-Analyse"
MARK = "OT-Analyse:"          # (Format bis Auftrag 4 Teil 1; wird beim Entfernen mit erkannt)
SEP = "\n" + MARK

_PRIO_DE = {th.PRIO_CHECK: "untersuchen", th.PRIO_HIGH: "hoch", th.PRIO_URGENT: "dringend",
            th.PRIO_MATE: "MATT"}


def _eval_tag(ev) -> str:
    if ev is None:
        return ""
    if ev.is_mate:
        m = ev.white.mate()
        if m == 0:                     # Matt steht bereits auf dem Brett
            return "[%eval #0]" if ev.white > chess.engine.Cp(0) else "[%eval #-0]"
        return f"[%eval #{m}]" if m > 0 else f"[%eval #-{-m}]"
    return f"[%eval {ev.white.score() / 100:.2f}]"


def _ev_text(ev) -> str:
    if ev is None:
        return "—"
    if ev.is_mate:
        m = ev.white.mate()
        return "Matt" if m == 0 else (f"#{m}" if m > 0 else f"#-{-m}")
    return f"{ev.white.score() / 100:+.2f}"


def _prio(p: str) -> str:
    return _PRIO_DE.get(p, "")


def strip_annotation(comment: str) -> str:
    """Entfernt ALLE OT-Analyse-Zeilen (auch aus früheren Exporten) — und nur diese.
    Jede OT-Zeile beginnt mit »OT-Analyse«; alles andere bleibt unverändert."""
    if MARK_WORD not in comment:
        return comment
    kept = [ln for ln in comment.split("\n") if not ln.lstrip().startswith(MARK_WORD)]
    return "\n".join(kept).rstrip()


def count_blocks(comment: str) -> int:
    return sum(1 for ln in comment.split("\n") if ln.lstrip().startswith(MARK_WORD))


def has_foreign_tags(comment: str) -> bool:
    """Enthält der Kommentar (ohne OT-Zeilen) schon [%eval] oder [%depth] von anderswo?"""
    c = strip_annotation(comment)
    return "[%eval" in c or "[%depth" in c


def _append(node, text: str) -> None:
    """Alte OT-Zeilen ersetzen (nie doppelt), dann die neue Zeile anhängen."""
    if not text:
        return
    base = strip_annotation(node.comment)
    node.comment = f"{base}\n{text}" if base else text


class _Index:
    """Ergebnisse nach Stellungskennung."""

    def __init__(self, report: th.TheoryReport) -> None:
        self.history = report.history
        self.label = (f"{MARK_WORD} [Lauf {report.analysis_id[:8] or '?'}, "
                      f"{(report.engine_info or {}).get('name') or 'Engine'}]:")
        self.replaced = 0              # Kommentare mit OT-Zeilen früherer Exporte (ersetzt)
        self.foreign = 0               # Kommentare mit fremdem [%eval]/[%depth] (bleiben, OT-Werte als %ot_…)
        self.color = report.color
        self.own: dict[tuple, th.OwnMoveResult] = {}
        for r in report.own:
            self.own.setdefault((r.position_key, r.move_uci), r)
        self.opp = {r.position_key: r for r in report.opponent}
        self.end = {}
        for e in report.endpoints:
            self.end.setdefault(e.position_key, e)
        self.pos = {p["position_key"]: p for p in report.positions}
        # Stellungsbewertung je Stellung (Weiß-Sicht) + erreichte Tiefe
        self.value: dict[str, tuple] = {}
        for r in report.own:
            self.value.setdefault(r.position_key, (r.best_eval, r.reached_depth))
        for r in report.opponent:
            self.value.setdefault(r.position_key, (r.abs_eval, r.reached_depth))
        for e in report.endpoints:
            self.value.setdefault(e.position_key, (e.eval, e.reached_depth))


def _position_block(idx: _Index, key: str, board: chess.Board, is_leaf: bool) -> list[str]:
    """Analyse-Aussagen zur Stellung selbst (Bewertung, fehlende Gegnerzüge, Variantenende)."""
    parts = []
    opp = idx.opp.get(key)
    if opp is not None:
        flagged = [m for m in opp.missing if th.PRIO_RANK[m.priority] >= th.PRIO_RANK[th.PRIO_CHECK]]
        if flagged:
            parts.append("Untersuchungskandidaten des Gegners (nicht im Repertoire, keine "
                         "festgestellte Lücke): " + ", ".join(
                             f"{m.san} {_ev_text(m.eval)} ({_prio(m.priority)})" for m in flagged))
        if th.PRIO_RANK[opp.abs_priority] >= th.PRIO_RANK[th.PRIO_CHECK]:
            parts.append(f"Stellung bei bestem Gegenspiel {_ev_text(opp.abs_eval)} "
                         f"(Stellungsqualität: {_prio(opp.abs_priority)})")
    end = idx.end.get(key) if is_leaf else None
    if end is not None:
        txt = f"Variantenende {_ev_text(end.eval)}"
        if end.best_san:
            txt += f", Fortsetzung {end.best_san}"
        if th.PRIO_RANK[end.abs_priority] >= th.PRIO_RANK[th.PRIO_CHECK]:
            txt += f" (Stellungsqualität: {_prio(end.abs_priority)})"
        if not end.complete:
            txt += " [unvollständig]"
        parts.append(txt)
    st = idx.pos.get(key)
    if st is not None and st["status"] != "complete" and not (end is not None and not end.complete):
        parts.append("Analyse " + ("unvollständig" if st["status"] == "incomplete" else "nicht durchgeführt"))
    return parts


def _move_block(idx: _Index, parent_key: str, move_uci: str) -> list[str]:
    """Aussage zum Repertoirezug, der zu dieser Stellung führt (nur bei Befund)."""
    r = idx.own.get((parent_key, move_uci))
    if r is None:
        return []
    rel = th.PRIO_RANK[r.priority] >= th.PRIO_RANK[th.PRIO_CHECK]
    ab = th.PRIO_RANK[r.abs_priority] >= th.PRIO_RANK[th.PRIO_CHECK]
    if not (rel or ab):
        return []
    txt = f"Repertoirezug {r.move_san}"
    if rel:
        loss = f"Verlust {r.loss_cp} cp" if r.loss_cp is not None else r.verdict
        txt += f": {loss} gegenüber {r.best_san} {_ev_text(r.best_eval)} (Zugqualität: {_prio(r.priority)})"
        if r.compare_verdict is not None:
            txt += f"; Kontrollsuche gleiche Bedingungen: Verlust {r.compare_loss_cp} cp"
    if ab:
        txt += f"; Stellung danach {_ev_text(r.move_eval)} (Stellungsqualität: {_prio(r.abs_priority)})"
    return [txt]


def annotate_game(game: chess.pgn.Game, idx: _Index) -> int:
    """Annotiert eine Partie an Ort und Stelle; Rückgabe = Zahl annotierter Stellungen."""
    count = 0
    stack = [(game, game.board())]
    while stack:
        node, board = stack.pop()
        key = analysis_key(board, idx.history)
        parts = []
        if node.parent is not None:
            pkey = analysis_key(node.parent.board(), idx.history)
            parts += _move_block(idx, pkey, node.move.uci())
        parts += _position_block(idx, key, board, not node.variations)
        value = idx.value.get(key)
        tags = ""
        if value is not None and value[0] is not None:
            tags = _eval_tag(value[0]) + (f" [%depth {value[1]}]" if value[1] else "")
        if parts or tags:
            if count_blocks(node.comment):
                idx.replaced += 1
            if has_foreign_tags(node.comment) and tags:
                # Vorhandene [%eval]/[%depth] bleiben unangetastet und »vorne«; unsere Werte
                # bekommen eigene Befehle, damit kein Leser die beiden verwechselt.
                tags = tags.replace("[%eval ", "[%ot_eval ").replace("[%depth ", "[%ot_depth ")
                idx.foreign += 1
            text = " ".join(x for x in (idx.label, " · ".join(parts), tags) if x)
            _append(node, text)
            count += 1
        for child in node.variations:
            b = board.copy()
            b.push(child.move)
            stack.append((child, b))
    return count


def _read_games(text: str) -> list:
    games = []
    stream = io.StringIO(text)
    while True:
        g = chess.pgn.read_game(stream)
        if g is None:
            break
        games.append(g)
    return games


def _structure(node, strip: bool = True) -> tuple:
    """Vergleichbare Form eines Variantenbaums: Züge, NAGs, Kommentare (ohne OT-Zeilen),
    Kommentare vor Varianten, Reihenfolge."""
    c = strip_annotation(node.comment) if strip else node.comment
    sc = getattr(node, "starting_comment", "")
    head = (node.move.uci() if node.move else None, tuple(sorted(node.nags)), c.strip(), sc.strip())
    return head, tuple(_structure(v, strip) for v in node.variations)


def compare_trees(original_text: str, exported_text: str) -> dict:
    """Rückimport-Vergleich mit python-chess: identisch bis auf die OT-Analyse-Blöcke?"""
    a, b = _read_games(original_text), _read_games(exported_text)
    diffs = []
    if len(a) != len(b):
        diffs.append(f"Kapitelzahl {len(a)} ≠ {len(b)}")
    for i, (ga, gb) in enumerate(zip(a, b), 1):
        if dict(ga.headers) != dict(gb.headers):
            diffs.append(f"Kapitel {i}: Kopfzeilen verschieden")
        if _structure(ga) != _structure(gb):
            diffs.append(f"Kapitel {i} ({ga.headers.get('Event', '?')}): Variantenbaum verschieden")
        if gb.errors:
            diffs.append(f"Kapitel {i}: Rückimport meldet Fehler {gb.errors[:1]}")
        for node in _walk(gb):
            if count_blocks(node.comment) > 1:
                diffs.append(f"Kapitel {i}: mehrere OT-Analyse-Zeilen in einem Kommentar")
                break
    src_errors = [f"Kapitel {i}: {g.errors[0]}" for i, g in enumerate(a, 1) if g.errors]
    return {"chapters": len(a), "identical": not diffs, "differences": diffs,
            "source_errors": src_errors}


def _walk(node):
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(n.variations)


def annotate_text(text: str, report: th.TheoryReport, stats: dict | None = None) -> tuple[str, int]:
    idx = _Index(report)
    games = _read_games(text)
    out = []
    n = 0
    for g in games:
        n += annotate_game(g, idx)
        exporter = chess.pgn.StringExporter(headers=True, variations=True, comments=True)
        out.append(g.accept(exporter))
    if stats is not None:
        stats.update(replaced_old_blocks=idx.replaced, foreign_eval_comments=idx.foreign)
    return "\n\n".join(out) + "\n", n


def annotate_pgn_file(src, out, report: th.TheoryReport) -> dict:
    """Quelldatei lesen (nicht verändern), annotierte Kopie nach ``out`` schreiben
    (nie überschreiben), danach Rückimport-Vergleich. Rückgabe: Prüfergebnis."""
    from opening_trainer.theory_export import unique_path
    src = Path(src)
    raw = src.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    stats: dict = {}
    annotated, n = annotate_text(text, report, stats)
    target = unique_path(out)
    target.write_text(annotated, encoding="utf-8")
    check = compare_trees(text, target.read_text(encoding="utf-8"))
    check.update(stats)
    check.update({"source": str(src), "output": str(target), "annotated_positions": n,
                  "source_unchanged": src.read_bytes() == raw})
    return check
