"""Integrierte schachtheoretische Revision (Auftrag 6).

Führt die vorhandenen Einzelergebnisse STELLUNGSBEZOGEN zusammen, ohne sie zu
verändern: Theorieanalyse (relative/absolute Qualität, Kontrollsuchen,
Referenzanalysen), Meisterdatenbank (Vergleich, fehlende Gegnerzüge, Zeiträume),
Vollständigkeit und Zugumstellungen.

* ``build_findings`` -> je Stellung ein ``Finding`` mit Befundklassen A–K, einer
  Prüfpriorität und den Regeln, die sie begründen (kein verrechneter Gesamtscore).
* ``repertoire_gaps`` -> Lückenarten (fehlender Gegnerzug in ausgearbeiteter Variante,
  bewusstes / kritisches / offenes Variantenende, durch Zugumstellung abgedeckt,
  Zugumstellung ohne Fortsetzung, nicht untersucht).
* ``RevisionState`` -> Bearbeitungsstatus, Entscheidungen (Zeitstempel + Begründung),
  Kommentare, Endstellungs-Kennzeichnungen, Kandidatenvergleiche, Änderungsvorschläge;
  gespeichert in ``revision_state.json`` (Datenordner), nie im Repertoire.
* ``compare_candidates`` -> gemeinsame Suche ausgewählter Kandidaten (root_moves,
  MultiPV = Anzahl legaler Kandidaten) unter dem Referenzprofil.

Prioritäten ordnen die Durchsicht; sie entscheiden nichts. Eine unvollständige Analyse
erscheint nie als »keine Beanstandung«.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field, replace

import chess

from opening_trainer import engine_eval as ee
from opening_trainer import opening_db as odb
from opening_trainer import theory as th

# --- Befundklassen -------------------------------------------------------------------------
CLASSES = {
    "A": ("Gravierender Bewertungsverlust / Mattbefund", "Severe evaluation loss / mate finding"),
    "B": ("Relativer Bewertungsverlust des Repertoirezugs", "Relative evaluation loss of the repertoire move"),
    "C": ("Absolut problematische Stellung", "Absolutely problematic position"),
    "D": ("Fehlende relevante gegnerische Fortsetzung", "Missing relevant opponent continuation"),
    "E": ("Kritische Variantenendstellung", "Critical variation end"),
    "F": ("Widersprüchliche Engine-Bewertungen", "Conflicting engine evaluations"),
    "G": ("Abweichung Meisterpraxis ⇔ Engine", "Master practice ⇔ engine disagreement"),
    "H": ("Veränderte Popularität", "Changed popularity"),
    "I": ("Unzureichende Datenbasis", "Insufficient data"),
    "J": ("Unvollständige oder fehlgeschlagene Analyse", "Incomplete or failed analysis"),
    "K": ("Mehrfach vorkommende Stellung / Zugumstellung", "Repeated position / transposition"),
}

# --- Prüfprioritäten -------------------------------------------------------------------------
P_NONE, P_WATCH, P_DATA, P_CHECK, P_HIGH, P_URGENT, P_MATE = (
    "keine", "beobachten", "datenbasis", "untersuchen", "hoch", "dringend", "matt")
PRIORITY_RANK = {P_NONE: 0, P_WATCH: 1, P_DATA: 2, P_CHECK: 3, P_HIGH: 4, P_URGENT: 5, P_MATE: 6}
PRIORITY_LABELS = {
    P_NONE: ("Keine Beanstandung", "No finding"), P_WATCH: ("Beobachten", "Watch"),
    P_DATA: ("Unzureichende Datenbasis", "Insufficient data"), P_CHECK: ("Untersuchen", "Investigate"),
    P_HIGH: ("Hohe Priorität", "High priority"), P_URGENT: ("Dringende Revision", "Urgent revision"),
    P_MATE: ("Taktischer Mattbefund", "Tactical mate finding"),
}
_FROM_TH = {th.PRIO_CHECK: P_CHECK, th.PRIO_HIGH: P_HIGH, th.PRIO_URGENT: P_URGENT, th.PRIO_MATE: P_MATE}
TACTICAL_LOSS_CP = 300            # ab hier: gravierender Bewertungsverlust (Klasse A). »Taktisch« heißt er NUR,
                                  # wenn die Hauptvarianten einen Materialunterschied belegen (tactical_evidence)
TACTICAL_MATERIAL = 2             # Bauerneinheiten Unterschied am ruhigen Ende der Hauptvarianten
_PIECE_VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}


def _material(board: chess.Board, color: chess.Color) -> int:
    return sum(v * (len(board.pieces(pt, color)) - len(board.pieces(pt, not color))) for pt, v in _PIECE_VALUE.items())


TACTICAL_PLIES = 12               # nur die ersten Halbzüge einer Hauptvariante gelten als Beleg


def _pv_quiet_material(board: chess.Board, pv_uci, color: chess.Color):
    """Materialbilanz (Sicht ``color``) am letzten RUHIGEN Punkt der ersten ``TACTICAL_PLIES``
    Halbzüge der Hauptvariante (Zug davor kein Schlagzug und kein Schach — kein halber Abtausch).
    None, wenn es keinen solchen Punkt gibt oder die Variante nicht legal ist."""
    b = board.copy(stack=False)
    quiet = None
    for u in list(pv_uci or ())[:TACTICAL_PLIES]:
        try:
            mv = chess.Move.from_uci(u)
        except ValueError:
            return None
        if mv not in b.legal_moves:
            return None
        cap = b.is_capture(mv)
        b.push(mv)
        if not cap and not b.is_check():
            quiet = _material(b, color)
    return quiet


def tactical_evidence(row) -> dict | None:
    """Konkreter taktischer Beleg für einen gravierenden Bewertungsverlust (sonst None):
    - mit gespeicherter Variante des Repertoirezugs: am ruhigen Punkt der Hauptvarianten steht die
      ziehende Seite nach dem Repertoirezug um ≥ ``TACTICAL_MATERIAL`` Bauerneinheiten schlechter
      als nach dem besten Zug (Materialverlust bzw. verpasster Materialgewinn);
    - ohne sie (Einzelzugsuche): die Hauptvariante des besten Zugs gewinnt selbst ≥ ``TACTICAL_MATERIAL``
      Bauerneinheiten (verpasster Materialgewinn).
    Ohne solchen Beleg ist es »nur« ein gravierender Bewertungsverlust."""
    try:
        board = chess.Board(row.fen)
    except ValueError:
        return None
    cands = {c.move_uci: c for c in (row.candidates or ())}
    best, rep = cands.get(row.best_uci), cands.get(row.move_uci)
    if best is None or best is rep:
        return None
    color = board.turn
    m0 = _material(board, color)
    mb = _pv_quiet_material(board, best.pv_uci, color)
    if mb is None:
        return None
    if rep is not None:
        mr = _pv_quiet_material(board, rep.pv_uci, color)
        if mr is None or mb - mr < TACTICAL_MATERIAL:
            return None
        kind = "material_loss" if mr <= m0 - TACTICAL_MATERIAL else "missed_win"
        return {"kind": kind, "material_diff": mb - mr, "basis": "both_lines",
                "best_pv_san": list(best.pv_san[:10]), "move_pv_san": list(rep.pv_san[:10])}
    if mb - m0 < TACTICAL_MATERIAL:
        return None
    return {"kind": "missed_win", "material_diff": mb - m0, "basis": "best_line_only",
            "best_pv_san": list(best.pv_san[:10]), "move_pv_san": []}


def tactical_reason(row, tac) -> str:
    """Begründungstext zu einem gravierenden Bewertungsverlust (Klasse A)."""
    has_own_line = any(c.move_uci == row.move_uci for c in (row.candidates or ()))
    if tac is None and not has_own_line:
        # Ohne berechnete Variante des Repertoirezugs ist nichts geprüft — dann nicht
        # »keine Ursache« behaupten (Prüfung 2026-12-05, Lasker-Falle 6.Bxb4??).
        return ("taktische Ursache nicht geprüft (die Variante nach dem Repertoirezug wurde "
                "nicht berechnet; nur die des besten Zugs)")
    if tac is None:
        return ("keine taktische Ursache nachgewiesen (beide Hauptvarianten zeigen keinen "
                f"Materialunterschied ≥ {TACTICAL_MATERIAL} Bauerneinheiten)")
    if tac["kind"] == "missed_win":
        return (f"taktisch belegt: verpasster Materialgewinn ({tac['material_diff']} Bauerneinheiten; "
                f"{' '.join(tac['best_pv_san'][:6])} …)")
    return (f"taktisch belegt: Materialverlust nach {row.move_san} ({tac['material_diff']} Bauerneinheiten; "
            f"{' '.join(tac['move_pv_san'][:6])} …)")


# --- Bearbeitungsstatus -------------------------------------------------------------------------
STATUSES = {
    "offen": ("Offen", "Open"), "in_untersuchung": ("In Untersuchung", "Under investigation"),
    "nachanalyse": ("Nachanalyse erforderlich", "Re-analysis required"),
    "beibehalten": ("Beibehalten", "Kept"), "aenderung_vorgeschlagen": ("Änderung vorgeschlagen", "Change proposed"),
    "aenderung_bestaetigt": ("Änderung bestätigt", "Change confirmed"),
    "zurueckgestellt": ("Bewusst zurückgestellt", "Deliberately deferred"),
    # Achim 2026-12-17: Vorschlag als Anhang gespeichert — die Eröffnung bleibt unverändert
    "vorschlag_gespeichert": ("Vorschlag gespeichert", "Proposal saved"),
}
END_DELIBERATE, END_NEEDS_WORK = "bewusst_abgeschlossen", "weiter_untersuchen"
OPEN_STATUSES = ("offen", "in_untersuchung", "nachanalyse", "aenderung_vorgeschlagen")   # noch nicht entschieden
VAL_NEW_VERSION, VAL_COMPARISON = "new_version", "version_comparison"
FS_DONE, FS_OPEN, FS_NA = "erfuellt", "offen", "entfaellt"
FINAL_STAGES = (
    ("analysis_complete", "Analyse vollständig durchgeführt", "Analysis fully performed"),
    ("findings_processed", "Schachtheoretische Befunde vollständig bearbeitet", "Chess findings fully processed"),
    ("changes_validated", "Repertoireänderungen vollständig validiert", "Repertoire changes fully validated"),
    ("finally_revised", "Repertoire abschließend revidiert", "Repertoire finally revised"),
)


@dataclass
class Rule:
    """Eine Regel, die zur Priorität beiträgt — die Begründung bleibt sichtbar."""
    cls: str
    priority: str
    text: str
    source: dict = field(default_factory=dict)      # Verweis auf das Ursprungsergebnis


@dataclass
class Finding:
    id: str                         # = Stellungskennung (stellungsbezogen)
    position_key: str
    fen: str
    to_move: str
    occurrences: list
    classes: list
    priority: str
    insufficient_data: bool
    rules: list                     # Rule
    complete: bool                  # Analysegrundlage vollständig?

    @property
    def label(self) -> str:
        return self.priority


def _max_prio(rules: list) -> str:
    return max((r.priority for r in rules), key=lambda p: PRIORITY_RANK[p], default=P_NONE)


# --- Zusammenführung ---------------------------------------------------------------------------
def build_findings(report: th.TheoryReport, state: "RevisionState | None" = None) -> list:
    from opening_trainer import theory_db as tdb
    db = report.database
    pos_index = {p["position_key"]: p for p in report.positions}
    own_by: dict = {}
    for r in report.own:
        own_by.setdefault(r.position_key, []).append(r)
    opp_by = {r.position_key: r for r in report.opponent}
    end_by: dict = {}
    for e in report.endpoints:
        end_by.setdefault(e.position_key, []).append(e)
    same_board = _same_board_index(report)
    gaps_by: dict = {}
    for g in repertoire_gaps(report, state):
        gaps_by.setdefault(g["position_key"], []).append(g)
    out = []
    for p in report.positions:
        key = p["position_key"]
        rules: list = []
        # J — Vollständigkeit der Engine-Analyse
        if p["status"] != "complete":
            rules.append(Rule("J", P_DATA, "Engine-Analyse " + ("unvollständig" if p["status"] == "incomplete"
                                                                else "nicht durchgeführt"),
                              {"kind": "position", "status": p["status"]}))
        # A/B/C — eigene Züge
        for r in own_by.get(key, []):
            src = {"kind": "own_move", "chapter": r.chapter, "path": r.path, "move": r.move_san}
            if r.verdict in (ee.MISSED_MATE, ee.INTO_MATE):
                rules.append(Rule("A", P_MATE, f"{r.move_san}: {'Matt verpasst' if r.verdict == ee.MISSED_MATE else 'läuft ins Matt'}", src))
            elif r.loss_cp is not None and r.loss_cp >= TACTICAL_LOSS_CP:
                tac = tactical_evidence(r)
                why = tactical_reason(r, tac)
                rules.append(Rule("A", P_URGENT, f"{r.move_san}: gravierender Bewertungsverlust {r.loss_cp} cp "
                                                 f"≥ {TACTICAL_LOSS_CP} cp gegenüber {r.best_san} — {why}",
                                  {**src, "tactical": tac is not None,
                                   "tactical_kind": tac["kind"] if tac else None}))
            if r.priority in _FROM_TH and r.verdict not in (ee.MISSED_MATE, ee.INTO_MATE):
                rules.append(Rule("B", _FROM_TH[r.priority], f"{r.move_san}: Zugqualität {r.priority} "
                                                              f"(Verlust {r.loss_cp} cp, Grundlage "
                                                              f"{'MultiPV' if r.same_search else 'root_moves'})", src))
            if r.abs_priority in _FROM_TH:
                rules.append(Rule("C", _FROM_TH[r.abs_priority],
                                  f"Stellung nach {r.move_san}: Stellungsqualität {r.abs_priority}"
                                  + (f" ({r.abs_disadvantage_cp} cp Nachteil)" if r.abs_disadvantage_cp is not None else ""),
                                  src))
            if not r.complete:
                rules.append(Rule("J", P_DATA, f"{r.move_san}: Bewertung unvollständig", src))
            # F — Widersprüche
            refs = [x for x in report.reference if x.position_key == key]
            for c in tdb.analysis_conflicts(r, refs):
                rules.append(Rule("F", P_CHECK, f"{r.move_san}: {c['kind']} zwischen {' und '.join(c['between'])} "
                                                f"({c['original']} ⇔ {c['other']}) — Nachanalyse empfohlen", src))
            # G — Meisterpraxis ⇔ Engine
            if db is not None:
                cmp_ = tdb.own_comparison(report, db, r)
                if cmp_ and "practice_and_engine_disagree" in cmp_.get("flags", []):
                    bias = "rating_gap_possible_selection_bias" in cmp_["flags"]
                    rules.append(Rule("G", P_WATCH, f"{r.move_san}: Erfolgsquote und Engine ordnen Alternativen "
                                                    "gegenläufig (statistisch tragfähig)"
                                      + ("; Spielstärkeunterschied — mögliche Verzerrung" if bias else ""), src))
                if cmp_ and cmp_.get("repertoire") and cmp_["repertoire"]["small_sample"]:
                    rules.append(Rule("I", P_NONE, f"{r.move_san}: nur {cmp_['repertoire']['games']} Meisterpartien", src))
        # C/D — Gegnerstellung
        opp = opp_by.get(key)
        if opp is not None:
            src = {"kind": "opponent_position", "chapter": opp.chapter, "path": opp.path}
            if opp.abs_priority in _FROM_TH:
                rules.append(Rule("C", _FROM_TH[opp.abs_priority], f"Stellung bei bestem Gegenspiel: {opp.abs_priority}", src))
            for g in gaps_by.get(key, []):
                if g["kind"] == "missing_in_variation":
                    rules.append(Rule("D", g["priority"], f"fehlende Fortsetzung {g['san']}: {g['reason']}",
                                      {**src, "move": g["san"], "assessment": g.get("assessment")}))
                elif g["kind"] == "covered_by_transposition":
                    rules.append(Rule("K", P_NONE, f"{g['san']} führt in eine an anderer Stelle ausgearbeitete "
                                                   f"Stellung ({g['covered_in']})", {**src, "move": g["san"]}))
                elif g["kind"] == "transposition_without_continuation":
                    rules.append(Rule("D", P_CHECK, f"{g['san']} führt in eine bekannte Stellung ohne "
                                                    f"Repertoirefortsetzung ({g['covered_in']})", {**src, "move": g["san"]}))
        # E — Variantenenden
        for e in end_by.get(key, []):
            src = {"kind": "endpoint", "chapter": e.chapter, "path": e.path}
            mark = state.end_mark(key, e.chapter, e.path) if state else None
            if e.abs_priority in _FROM_TH:
                rules.append(Rule("E", _FROM_TH[e.abs_priority],
                                  f"Variantenende {_ev(e.eval)}: Stellungsqualität {e.abs_priority}"
                                  + (" (als bewusst abgeschlossen gekennzeichnet — bleibt kritisch)"
                                     if mark == END_DELIBERATE else ""), src))
            elif mark == END_NEEDS_WORK:
                rules.append(Rule("E", P_WATCH, "Variantenende als »weiter untersuchen« gekennzeichnet", src))
        # H — Popularitätsänderung (mehrere Datenbankläufe)
        runs = ([db] if db is not None else []) + list(report.db_runs)
        if len(runs) >= 2:
            from opening_trainer.theory_db import compare_runs
            cr = compare_runs(runs, key)
            for m in (cr or {}).get("moves", []):
                for ch in m["changes"]:
                    rules.append(Rule("H", P_WATCH, f"{m['san']}: {ch['kind']}"
                                      + (f" ({ch['delta_pp']:+} Prozentpunkte)" if "delta_pp" in ch else "")
                                      + (" — Zeiträume überlappen" if cr["overlapping_periods"] else ""),
                                      {"kind": "db_runs", "move": m["san"]}))
        # I/J — Datenbank
        if db is not None and key in db.results:
            r = db.results[key]
            if r.status in (odb.ST_FAILED, odb.ST_NOT_QUERIED):
                rules.append(Rule("J", P_DATA, "Datenbankabfrage " + ("fehlgeschlagen" if r.status == odb.ST_FAILED
                                                                     else "nicht durchgeführt"),
                                  {"kind": "database", "status": r.status}))
            elif r.status == odb.ST_OK and r.total < int(db.settings.get("min_games", 20)):
                rules.append(Rule("I", P_NONE, f"nur {r.total} Meisterpartien in dieser Stellung — "
                                               "Praxisvergleich wenig aussagekräftig",
                                  {"kind": "database", "games": r.total}))
            elif r.status == odb.ST_EMPTY:
                rules.append(Rule("I", P_NONE, "keine Meisterpartien mit dieser Stellung — kein Praxisvergleich möglich",
                                  {"kind": "database", "games": 0}))
        # K — Zugumstellung über anderen 50-Züge-Zähler (gleiches Brett, getrennt analysiert)
        twins = [k for k in same_board.get(_board_id(key), []) if k != key]
        if twins:
            chs = sorted({o["chapter"] for k in twins for o in pos_index[k]["occurrences"]})
            rules.append(Rule("K", P_NONE, "gleiche Stellung auch über eine andere Zugfolge erreicht (anderer "
                                           f"50-Züge-Zähler, getrennt bewertet; Kapitel: {', '.join(chs)})",
                              {"kind": "position", "same_board_keys": twins}))
        # K — Zugumstellung / Mehrfachvorkommen
        occ = p["occurrences"]
        if len({(o["chapter"], o["path"]) for o in occ}) > 1:
            chs = sorted({o["chapter"] for o in occ})
            rules.append(Rule("K", P_NONE, f"Stellung kommt {len(occ)}× vor"
                                           + (f" (Kapitel: {', '.join(chs)})" if len(chs) > 1 else ""),
                              {"kind": "position", "occurrences": len(occ)}))
        classes = sorted({r.cls for r in rules})
        insufficient = any(r.cls in ("I", "J") for r in rules)
        missing_basis = any(r.cls == "J" for r in rules)
        prio = _max_prio([r for r in rules if r.priority != P_DATA])
        if missing_basis and PRIORITY_RANK[prio] < PRIORITY_RANK[P_CHECK]:
            prio = P_DATA                          # nie »keine Beanstandung« bei fehlender/abgebrochener Grundlage
        out.append(Finding(key, key, p["fen"], p["to_move"], occ, classes, prio, insufficient, rules,
                           p["status"] == "complete" and not any(r.cls == "J" for r in rules)))
    return out


def _ev(ev) -> str:
    if ev is None:
        return "—"
    if ev.is_mate:
        m = ev.white.mate()
        return "Matt" if m == 0 else f"#{m}"
    return f"{ev.white.score() / 100:+.2f}"


# --- Lückenarten (Abschnitt 6) --------------------------------------------------------------------
def _board_id(key: str) -> str:
    """Stellungskennung ohne 50-Züge-Zähler (nur für den Zugumstellungs-Abgleich, nicht für den Cache)."""
    return key.rsplit(" hmc", 1)[0]


def _same_board_index(report: th.TheoryReport) -> dict:
    """Brettstellung (EPD) -> alle Stellungskennungen, die sich nur im 50-Züge-Zähler unterscheiden.
    Im historienbezogenen Modus nicht anwendbar (dort zählt der Zugverlauf mit) -> leer."""
    if report.history:
        return {}
    out: dict = {}
    for p in report.positions:
        out.setdefault(_board_id(p["position_key"]), []).append(p["position_key"])
    return out


# --- Klasse D: fehlende Gegnerzüge getrennt bewerten (Restabnahme) ---------------------------------
D_VERY_FREQUENT = 0.50     # Anteil der Meisterpartien: »sehr häufig« -> praktische Dringlichkeit dringend
D_FREQUENT = 0.20          # »häufig« -> hoch; ab Häufigkeitsschwelle (Standard 5 %) -> untersuchen


D_LEVEL = {P_NONE: "gering", P_CHECK: "untersuchen", P_HIGH: "hoch", P_URGENT: "dringend", P_MATE: "Matt"}


def _color_de(color: chess.Color) -> str:
    return "Weiß" if color == chess.WHITE else "Schwarz"


def _thresholds_of(report) -> "th.ThresholdSettings":
    try:
        return th.ThresholdSettings.from_dict(report.thresholds)
    except Exception:                       # noqa: BLE001 — ältere Berichte ohne Schwellen
        return th.ThresholdSettings()


def _cap(prio: str, limit: str) -> str:
    return prio if PRIORITY_RANK[prio] <= PRIORITY_RANK[limit] else limit


def missing_move_assessment(report, opp, san: str, engine_miss, db_item, om) -> dict:
    """Fehlender Gegnerzug (Klasse D), fünf GETRENNTE Angaben — nichts wird verrechnet:
    1. relativer Bewertungsgewinn des fehlenden Zugs gegenüber der stärksten vorbereiteten
       gegnerischen Fortsetzung (Sicht des Gegners, cp);
    2. absolute Stellungsbewertung nach dem fehlenden Zug aus Sicht der Repertoirefarbe;
    3. Häufigkeit und Partienzahl in der Meisterpraxis;
    4. schachtheoretische Gefährdung = max(absolute Stufe, relative Stufe höchstens »hoch«) —
       »dringend« nur, wenn die Stellung auch absolut schlecht für die Repertoirefarbe ist;
    5. praktische Dringlichkeit der Ergänzung aus der Häufigkeit (sehr häufig ≥ 50 % -> dringend,
       häufig ≥ 20 % -> hoch, ab Häufigkeitsschwelle -> untersuchen; bei zu kleiner Stichprobe
       höchstens »untersuchen«).
    Priorität des Befunds = höhere von 4 und 5 (mindestens »untersuchen«). Fehlt eine Grundlage,
    steht das ausdrücklich da (``basis_missing``)."""
    color = report.color
    opp_color = not color
    thr = _thresholds_of(report)
    notes: list = []
    # vorbereitete Antworten
    prepared = [(s_, e) for s_, e in opp.existing if e is not None]
    best_prep = max(prepared, key=lambda x: x[1].for_side(opp_color)) if prepared else None
    # Engine-Bewertung des fehlenden Zugs
    ev = engine_miss.eval if engine_miss is not None else (db_item or {}).get("engine_eval")
    basis = "MultiPV" if engine_miss is not None else (db_item or {}).get("engine_basis")
    mate_flag = bool(engine_miss is not None and engine_miss.mate_flag)
    # 1. relativ
    rel = None
    if engine_miss is not None:
        rel = engine_miss.diff_cp
    elif db_item is not None:
        rel = db_item.get("engine_diff_cp_for_opponent")
    if rel is None:
        if ev is None:
            notes.append("keine Engine-Bewertung des fehlenden Zugs")
        elif best_prep is None:
            notes.append("keine bewertete vorbereitete Antwort — kein relativer Vergleich möglich")
        else:
            notes.append("Mattbewertung — relativer Vergleich in cp nicht möglich")
    # 2. absolut (Repertoirefarbe)
    abs_cp = ev.cp_for(color) if ev is not None and not ev.is_mate else None
    abs_mate = ev.mate_for(color) if ev is not None and ev.is_mate else None
    prep_cp = best_prep[1].cp_for(color) if best_prep and not best_prep[1].is_mate else None
    # 3. Meisterpraxis
    db = report.database
    db_status = (om or {}).get("db_status") if om is not None else (None if db is None else "not_queried")
    pos_games = (om or {}).get("position_games")
    games = (db_item or {}).get("games")
    freq = (db_item or {}).get("frequency")
    if db is None:
        notes.append("Meisterpraxis nicht abgefragt")
    elif om is None or db_status not in (odb.ST_OK, odb.ST_EMPTY):
        notes.append("keine Meisterdaten für diese Stellung")
    elif not pos_games:
        notes.append("keine Meisterpartien in dieser Stellung")
    if db is not None and om is not None and db_status in (odb.ST_OK, odb.ST_EMPTY) and pos_games and games is None:
        games, freq = 0, 0.0                    # Zug kommt in der Meisterpraxis nicht vor
    min_games = int(db.settings.get("min_games", 20)) if db is not None else 20
    freq_thr = float(db.settings.get("freq_threshold_pct", 5.0)) / 100 if db is not None else 0.05
    small = bool(pos_games) and pos_games < min_games
    # 4. schachtheoretische Gefährdung
    if mate_flag or (ev is not None and ev.is_mate and ev.is_lost_for(color)):
        theo = P_MATE
    else:
        abs_p = _FROM_TH.get(thr.absolute.priority(ev, color), P_NONE) if ev is not None else P_NONE
        rel_p = _FROM_TH.get(thr.relative.priority(rel), P_NONE) if rel is not None else P_NONE
        theo = _max_prio([Rule("D", abs_p, "", {}), Rule("D", _cap(rel_p, P_HIGH), "", {})])
    # 5. praktische Dringlichkeit
    if freq is None or not pos_games:
        prac, prac_txt = P_NONE, "keine Datengrundlage"
    else:
        if freq >= D_VERY_FREQUENT:
            prac, prac_txt = P_URGENT, "sehr häufig"
        elif freq >= D_FREQUENT:
            prac, prac_txt = P_HIGH, "häufig"
        elif freq >= freq_thr:
            prac, prac_txt = P_CHECK, "gelegentlich"
        else:
            prac, prac_txt = P_NONE, "selten"
        if small and PRIORITY_RANK[prac] > PRIORITY_RANK[P_CHECK]:
            prac = P_CHECK
            prac_txt += f", aber nur {pos_games} Partien in der Stellung — Stichprobe zu klein"
    prio = _max_prio([Rule("D", theo, "", {}), Rule("D", prac, "", {}), Rule("D", P_CHECK, "", {})])
    # Text
    opp_de, col_de = _color_de(opp_color), _color_de(color)
    parts = []
    if rel is not None and best_prep is not None:
        parts.append(f"relativ: {rel:+d} cp für {opp_de} gegenüber der vorbereiteten Antwort {best_prep[0]}")
    else:
        parts.append("relativ: keine belastbare Vergleichsbasis")
    if abs_cp is not None:
        parts.append(f"absolut nach {san}: {abs_cp / 100:+.2f} aus Sicht von {col_de}"
                     + (f" (nach {best_prep[0]}: {prep_cp / 100:+.2f})" if prep_cp is not None else ""))
    elif abs_mate is not None:
        parts.append(f"absolut nach {san}: Matt in {abs(abs_mate)} "
                     + ("für " + col_de if abs_mate > 0 else "gegen " + col_de))
    else:
        parts.append("absolut: keine Engine-Bewertung")
    if freq is not None and pos_games:
        parts.append(f"Meisterpraxis: {games} von {pos_games} Partien ({100 * freq:.1f} %)")
    else:
        parts.append("Meisterpraxis: keine Daten")
    parts.append(f"theoretische Gefährdung: {D_LEVEL[theo]}")
    parts.append(f"praktische Dringlichkeit: {D_LEVEL[prac]} ({prac_txt})")
    text = " · ".join(parts) + (" — Hinweis: " + "; ".join(notes) if notes else "")
    data = {"relative_gain_cp_for_opponent": rel,
            "prepared_best": best_prep[0] if best_prep else None,
            "eval_after_for_repertoire_cp": abs_cp, "eval_after_mate_for_repertoire": abs_mate,
            "eval_after_prepared_for_repertoire_cp": prep_cp,
            "repertoire_color": "white" if color == chess.WHITE else "black",
            "engine_basis": basis,
            "master_games": games, "master_position_games": pos_games, "master_frequency": freq,
            "master_db_status": db_status, "small_sample": small,
            "theoretical_risk": theo, "practical_urgency": prac,
            "basis_missing": notes}
    return {"priority": prio, "text": text, "data": data}


def repertoire_gaps(report: th.TheoryReport, state: "RevisionState | None" = None) -> list:
    """Unterscheidet Lückenarten. Fehlende Gegnerzüge: Engine-Kandidaten (Priorität ≥ untersuchen)
    und — falls vorhanden — Datenbankkandidaten (häufig / Engine-kritisch / beides). Für jeden wird
    geprüft, ob die Folgestellung an anderer Stelle MIT Repertoirefortsetzung existiert."""
    from opening_trainer import theory_db as tdb
    from opening_trainer.engine_analysis import analysis_key
    color = report.color
    pos_index = {p["position_key"]: p for p in report.positions}
    own_keys = {r.position_key for r in report.own}
    same_board = _same_board_index(report)
    gaps = []
    db = report.database
    for opp in report.opponent:
        p = pos_index.get(opp.position_key)
        if p is None:
            continue
        board = th.board_for(p, p["fen"])
        cands: dict = {}                       # uci -> {"san", "engine": MissingReply|None, "db": dict|None}
        for m in opp.missing:
            if th.PRIO_RANK[m.priority] >= th.PRIO_RANK[th.PRIO_CHECK] or m.mate_flag:
                cands[m.move_uci] = {"san": m.san, "engine": m, "db": None}
        om = tdb.opponent_missing(report, db, opp) if db is not None else None
        for m in (om or {}).get("missing", []):
            if m["uci"] in cands:
                cands[m["uci"]]["db"] = m
            elif m["classification"] in (tdb.MISS_BOTH, tdb.MISS_ENGINE, tdb.MISS_FREQUENT):
                cands[m["uci"]] = {"san": m["san"], "engine": None, "db": m}
        assessed = {}
        for uci, c in cands.items():
            a = missing_move_assessment(report, opp, c["san"], c["engine"], c["db"], om)
            assessed[uci] = (c["san"], a["priority"], a["text"], a)
        for uci, (san, prio, why, assess) in assessed.items():
            mv = chess.Move.from_uci(uci)
            if mv not in board.legal_moves:
                continue
            nb = board.copy(stack=report.history)
            nb.push(mv)
            k2 = analysis_key(nb, report.history)
            if k2 not in pos_index and not report.history:
                # gleiche Brettstellung, nur anderer 50-Züge-Zähler (Zugumstellung) — bevorzugt mit Fortsetzung
                same = same_board.get(_board_id(k2), [])
                k2 = next((k for k in same if k in own_keys), same[0] if same else k2)
            target = pos_index.get(k2)
            if target is not None and k2 in own_keys:
                o = next(o for o in target["occurrences"] if o["kind"] == "own")
                gaps.append({"kind": "covered_by_transposition", "position_key": opp.position_key, "san": san,
                             "uci": uci, "priority": P_NONE, "reason": why, "target_key": k2,
                             "covered_in": f"{o['chapter']} · {o['path']}"})
            elif target is not None:
                o = target["occurrences"][0]
                gaps.append({"kind": "transposition_without_continuation", "position_key": opp.position_key,
                             "san": san, "uci": uci, "priority": P_CHECK, "reason": why, "target_key": k2,
                             "covered_in": f"{o['chapter']} · {o['path']}"})
            else:
                gaps.append({"kind": "missing_in_variation", "position_key": opp.position_key, "san": san,
                             "uci": uci, "priority": prio, "reason": why, "target_key": k2,
                             "assessment": assess["data"]})
    for e in report.endpoints:
        mark = state.end_mark(e.position_key, e.chapter, e.path) if state else None
        if e.abs_priority in _FROM_TH:
            kind = "critical_end"
        elif mark == END_DELIBERATE:
            kind = "deliberate_end"
        elif mark == END_NEEDS_WORK:
            kind = "end_needs_work"
        else:
            kind = "open_end"                  # nicht gekennzeichnet — KEINE automatische Lücke
        gaps.append({"kind": kind, "position_key": e.position_key, "chapter": e.chapter, "path": e.path,
                     "mark": mark, "priority": _FROM_TH.get(e.abs_priority, P_NONE)})
    for p in report.positions:
        if p["status"] == "unchecked":
            gaps.append({"kind": "not_examined", "position_key": p["position_key"], "priority": P_DATA})
    return gaps


# --- Bearbeitungsstand (Abschnitt 9) ----------------------------------------------------------------
def now() -> str:
    return odb.now_iso()


@dataclass
class RevisionState:
    findings: dict = field(default_factory=dict)      # id -> {status, history[], comments[]}
    end_marks: dict = field(default_factory=dict)     # "key|chapter|path" -> {mark, at, reason}
    comparisons: list = field(default_factory=list)   # CandidateComparison (als dict)
    proposals: list = field(default_factory=list)     # Vorschläge (als dict, siehe revision_changes)
    validations: list = field(default_factory=list)   # Nachweise: neue Fassung erzeugt / Fassungsvergleich

    def record_validation(self, kind: str, **data) -> dict:
        if kind not in (VAL_NEW_VERSION, VAL_COMPARISON):
            raise ValueError("unbekannte Validierungsart")
        e = {"kind": kind, "at": now(), **data}
        self.validations.append(e)
        return e

    # Status / Entscheidungen
    def status(self, fid: str) -> str:
        return self.findings.get(fid, {}).get("status", "offen")

    def set_status(self, fid: str, status: str, reason: str = "") -> dict:
        if status not in STATUSES:
            raise ValueError(f"unbekannter Status {status}")
        e = self.findings.setdefault(fid, {"status": "offen", "history": [], "comments": []})
        entry = {"at": now(), "from": e["status"], "to": status, "reason": reason.strip()}
        e["history"].append(entry)
        e["status"] = status
        return entry

    def add_comment(self, fid: str, text: str) -> dict:
        if not text.strip():
            raise ValueError("leerer Kommentar")
        e = self.findings.setdefault(fid, {"status": "offen", "history": [], "comments": []})
        c = {"at": now(), "text": text.strip()}
        e["comments"].append(c)
        return c

    # Variantenenden
    @staticmethod
    def _end_key(key: str, chapter: str, path: str) -> str:
        return f"{key}|{chapter}|{path}"

    def end_mark(self, key: str, chapter: str, path: str) -> str | None:
        return (self.end_marks.get(self._end_key(key, chapter, path)) or {}).get("mark")

    def mark_end(self, key: str, chapter: str, path: str, mark: str | None, reason: str = "") -> None:
        k = self._end_key(key, chapter, path)
        if mark is None:
            self.end_marks.pop(k, None)
            return
        if mark not in (END_DELIBERATE, END_NEEDS_WORK):
            raise ValueError("unbekannte Kennzeichnung")
        self.end_marks[k] = {"mark": mark, "at": now(), "reason": reason.strip()}

    # Speicherung
    def to_dict(self) -> dict:
        return {"format": 1, "findings": self.findings, "end_marks": self.end_marks,
                "comparisons": self.comparisons, "proposals": self.proposals, "validations": self.validations}

    @classmethod
    def from_dict(cls, d) -> "RevisionState":
        if not isinstance(d, dict):
            return cls()
        return cls(dict(d.get("findings", {})), dict(d.get("end_marks", {})),
                   list(d.get("comparisons", [])), list(d.get("proposals", [])), list(d.get("validations", [])))

    @classmethod
    def load(cls, path) -> "RevisionState":
        try:
            with open(path, encoding="utf-8") as fh:
                return cls.from_dict(json.load(fh))
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError):
            from opening_trainer.atomic_io import keep_damaged_copy
            try:
                keep_damaged_copy(path)
            except OSError:
                pass
            return cls()

    def save(self, path) -> None:
        from opening_trainer.atomic_io import atomic_write_text
        atomic_write_text(path, json.dumps(self.to_dict(), ensure_ascii=False, indent=1))


# --- Vergleichbare Nachanalyse (Abschnitt 7) -------------------------------------------------------
def reference_profile():
    """Referenzbedingungen laut Auftrag 6: Tiefe 30, MultiPV 3 (uneingeschränkte Suche),
    1 Thread, Hash 512 MB, Hash leeren, kein Zeitlimit."""
    from opening_trainer.engine_config import AnalysisProfile
    return AnalysisProfile("referenz", depth=30, multipv=3, threads=1, hash_mb=512,
                           time_limit_s=None, clear_hash=True)


def candidate_sources(report: th.TheoryReport, key: str, fen: str) -> list[dict]:
    """Kandidaten einer Stellung mit Herkunft: Repertoirezug, bester Zug der ursprünglichen
    Analyse, Meisterdatenbank (≥ Häufigkeitsschwelle oder ≥ Mindestpartien), ergänzende
    root_moves-Analysen. Jeder Eintrag nennt die bisher vorhandene Bewertung + Grundlage."""
    from opening_trainer import theory_db as tdb
    board = chess.Board(fen)
    found: dict = {}

    def add(uci, why):
        try:
            mv = chess.Move.from_uci(uci)
        except ValueError:
            return
        if mv not in board.legal_moves:
            return
        e = found.setdefault(uci, {"uci": uci, "san": board.san(mv), "sources": []})
        if why not in e["sources"]:
            e["sources"].append(why)

    for r in report.own:
        if r.position_key == key:
            add(r.move_uci, "repertoire")
            if r.best_uci:
                add(r.best_uci, "engine_best")
            for c in r.candidates:
                add(c.move_uci, "engine_multipv")
    for o in report.opponent:
        if o.position_key == key:
            for c in o.strongest:
                add(c.move_uci, "engine_multipv")
    db = report.database
    if db is not None and key in db.results and db.results[key].status == odb.ST_OK:
        r = db.results[key]
        thr = float(db.settings.get("freq_threshold_pct", 5.0)) / 100
        mg = int(db.settings.get("min_games", 20))
        for m in r.moves:
            if (odb.frequency(m.total, r.total) or 0) >= thr or m.total >= mg:
                add(m.uci, "master_database")
        for s in db.supplemental:
            if s.position_key == key:
                add(s.move_uci, "db_supplemental_root_moves")
    for e in found.values():
        ev, basis = tdb.engine_eval_for(report, db, key, e["uci"])
        e["previous_eval"], e["previous_basis"] = ev, basis
    return list(found.values())


def compare_candidates(engine, board: chess.Board, moves_uci: list, profile=None,
                       engine_path: str | None = None, history: bool = False, should_stop=None,
                       sources: dict | None = None, position_key: str = "") -> dict:
    """Gemeinsame Suche (root_moves) aller legalen Kandidaten, MultiPV = Anzahl der Kandidaten,
    unter dem Referenzprofil. Dokumentiert Bedingungen, erreichte Tiefe je Kandidat,
    Vollständigkeit und die Vergleichbarkeit mit früheren Bewertungen."""
    from opening_trainer.engine_analysis import (_candidate, _info_complete, clear_hash,
                                                 engine_fingerprint, position_only, run_search)
    profile = profile or reference_profile()
    should_stop = should_stop or (lambda: False)
    legal = []
    rejected = []
    for u in dict.fromkeys(moves_uci):
        try:
            mv = chess.Move.from_uci(u)
        except ValueError:
            rejected.append(u)
            continue
        (legal if mv in board.legal_moves else rejected).append(mv if mv in board.legal_moves else u)
    if not legal:
        raise ValueError("keine legalen Kandidaten")
    try:
        engine.configure(profile.engine_options())
    except Exception:  # noqa: BLE001
        pass
    if profile.clear_hash:
        clear_hash(engine)
    b = board.copy() if history else position_only(board)
    infos = run_search(engine, b, profile.limit(), multipv=len(legal), root_moves=legal, should_stop=should_stop)
    if isinstance(infos, dict):
        infos = [infos]
    results = []
    complete = len(infos) >= len(legal) and not should_stop()
    for info in infos:
        if not info.get("pv"):
            complete = False
            continue
        ok = _info_complete(info, profile.depth)
        complete = complete and ok
        c = _candidate(b, info, len(results) + 1)
        results.append({"uci": c.move_uci, "san": c.san, "eval": c.eval, "depth": c.depth, "seldepth": c.seldepth,
                        "pv_san": list(c.pv_san), "complete": ok,
                        "sources": (sources or {}).get(c.move_uci, [])})
    got = {r["uci"] for r in results}
    missing = [m.uci() for m in legal if m.uci() not in got]
    eff = {}
    try:
        eff = {k: v for k, v in dict(engine.protocol.config).items() if k in ("Threads", "Hash")}
    except AttributeError:
        pass
    return {
        "id": uuid.uuid4().hex[:12], "position_key": position_key, "fen": board.fen(),
        "analysed_at": now(), "profile": asdict(profile), "effective_options": eff,
        "multipv": len(legal), "root_moves": [m.uci() for m in legal], "rejected_moves": rejected,
        "history": bool(history and board.move_stack),
        "engine_fingerprint": engine_fingerprint(engine, engine_path, len(legal), profile.clear_hash, history),
        "results": results, "missing_results": missing,
        "complete": complete and not missing,
        "comparability": ("Alle Kandidaten in EINER Suche unter denselben Bedingungen — direkt vergleichbar. "
                          "Frühere Bewertungen aus anderen Suchen (andere Tiefe/MultiPV/Hash/root_moves) sind "
                          "damit nur eingeschränkt vergleichbar."),
    }


def comparison_to_json(c: dict) -> dict:
    from opening_trainer.theory_export import eval_json
    return {**c, "results": [{**r, "eval": eval_json(r["eval"]) if isinstance(r["eval"], ee.Evaluation) else r["eval"]}
                             for r in c["results"]]}


# --- Abschlussstatus (vier getrennte Stufen) -----------------------------------------------------
def final_status(report: th.TheoryReport, state: "RevisionState | None", findings: list | None = None) -> dict:
    """Vier ausdrücklich getrennte Stufen — keine folgt automatisch aus einer anderen:
    1. Analyse vollständig durchgeführt (Engine + Datenbank, keine Klasse J),
    2. Befunde ab »untersuchen« alle entschieden (kein offener Status, kein unentschiedener Vorschlag),
    3. bestätigte Änderungen in einer neuen Fassung erzeugt UND diese Fassung vollständig nachgeprüft
       (»entfällt«, wenn keine Änderung bestätigt ist),
    4. abschließend revidiert: 1–3 erfüllt, nichts zurückgestellt, im letzten Fassungsvergleich nur
       noch bewusst beibehaltene Befunde, keine neuen kritischen Stellungen."""
    from opening_trainer import revision_changes as rc
    state = state or RevisionState()
    findings = findings if findings is not None else build_findings(report, state)
    out: dict = {}
    # 1
    r1 = []
    if report.state != th.STATE_DONE:
        r1.append(f"Engine-Analyse nicht abgeschlossen ({report.state})")
    inc = sum(1 for p in report.positions if p["status"] != "complete")
    if inc:
        r1.append(f"{inc} Stellung(en) nicht vollständig analysiert")
    db = report.database
    if db is None:
        r1.append("keine Datenbankabfrage")
    else:
        c = db.counts()
        if c.get(odb.ST_FAILED, 0) or c.get(odb.ST_NOT_QUERIED, 0):
            r1.append(f"Datenbank: {c.get(odb.ST_FAILED, 0)} fehlgeschlagen, {c.get(odb.ST_NOT_QUERIED, 0)} nicht abgefragt")
    j = sum(1 for f in findings if "J" in f.classes)
    if j:
        r1.append(f"{j} Befund(e) mit unvollständiger/fehlgeschlagener Grundlage (Klasse J)")
    out["analysis_complete"] = {"state": FS_OPEN if r1 else FS_DONE, "reasons": r1}
    # 2
    rel = [f for f in findings if PRIORITY_RANK[f.priority] >= PRIORITY_RANK[P_CHECK]]
    undecided = [f for f in rel if state.status(f.id) in OPEN_STATUSES]
    pending = [p for p in state.proposals if p.get("status") == rc.PROPOSED]
    r2 = []
    if undecided:
        r2.append(f"{len(undecided)} von {len(rel)} Befund(en) ab »untersuchen« noch nicht entschieden")
    if pending:
        r2.append(f"{len(pending)} Änderungsvorschlag/-vorschläge weder bestätigt noch abgelehnt")
    out["findings_processed"] = {"state": FS_OPEN if r2 else FS_DONE, "reasons": r2,
                                 "relevant": len(rel), "undecided": len(undecided)}
    # 3
    confirmed = [p for p in state.proposals if p.get("status") == rc.CONFIRMED]
    versions = [v for v in state.validations if v.get("kind") == VAL_NEW_VERSION and v.get("ok")]
    comps = [v for v in state.validations if v.get("kind") == VAL_COMPARISON]
    r3 = []
    last_v = None
    if not confirmed:
        s3 = FS_NA
        r3.append("keine bestätigten Änderungen")
    else:
        covered = set().union(*(set(v.get("proposal_ids", [])) for v in versions)) if versions else set()
        miss = [p for p in confirmed if p["id"] not in covered]
        if miss:
            r3.append(f"{len(miss)} bestätigte Änderung(en) noch in keiner geprüften neuen Fassung")
        last_v = max((v["at"] for v in versions), default=None)
        later = [c for c in comps if last_v is not None and c["at"] >= last_v]
        if last_v is None or not later:
            r3.append("neue Fassung noch nicht neu analysiert und mit der Ausgangsfassung verglichen")
        elif not later[-1].get("fully_examined"):
            r3.append("Fassungsvergleich NICHT vollständig untersucht: " + "; ".join(later[-1].get("reasons", [])))
        s3 = FS_OPEN if r3 else FS_DONE
    out["changes_validated"] = {"state": s3, "reasons": r3 if s3 != FS_DONE else [],
                                "confirmed": len(confirmed)}
    # 4
    r4 = [f"Stufe »{lbl}« nicht erfüllt" for key, lbl, _en in FINAL_STAGES[:3]
          if out[key]["state"] == FS_OPEN]
    deferred = [f for f in rel if state.status(f.id) == "zurueckgestellt"]
    if deferred:
        r4.append(f"{len(deferred)} Befund(e) bewusst zurückgestellt")
    if confirmed:
        later = [c for c in comps if last_v is not None and c["at"] >= last_v]
        if later:
            lc = later[-1]
            not_kept = [k for k in lc.get("open_keys", []) if state.status(k) != "beibehalten"]
            if not_kept:
                r4.append(f"{len(not_kept)} Befund(e) in der neuen Fassung weiter offen (nicht bewusst beibehalten)")
            if lc.get("new_critical_keys"):
                r4.append(f"{len(lc['new_critical_keys'])} neue kritische Stellung(en) in der neuen Fassung")
    out["finally_revised"] = {"state": FS_OPEN if r4 else FS_DONE, "reasons": r4}
    for key, de, en in FINAL_STAGES:
        out[key]["label"] = de
    return out


# --- Serialisierung der Befunde ------------------------------------------------------------------
def finding_to_json(f: Finding, state: RevisionState | None) -> dict:
    st = (state.findings.get(f.id) if state else None) or {"status": "offen", "history": [], "comments": []}
    return {"id": f.id, "position_key": f.position_key, "fen": f.fen, "to_move": f.to_move,
            "occurrences": f.occurrences, "classes": f.classes,
            "class_labels": [CLASSES[c][0] for c in f.classes],
            "priority": f.priority, "priority_label": PRIORITY_LABELS[f.priority][0],
            "insufficient_data": f.insufficient_data, "analysis_complete": f.complete,
            "reasons": [asdict(r) for r in f.rules],
            "status": st["status"], "status_label": STATUSES[st["status"]][0],
            "decisions": st.get("history", []), "comments": st.get("comments", [])}
