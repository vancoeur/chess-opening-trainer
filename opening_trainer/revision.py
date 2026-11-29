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
    "A": ("Taktischer Fehler", "Tactical error"),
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
TACTICAL_LOSS_CP = 300            # ab hier gilt ein Repertoirezug als taktischer Fehler (Klasse A)

# --- Bearbeitungsstatus -------------------------------------------------------------------------
STATUSES = {
    "offen": ("Offen", "Open"), "in_untersuchung": ("In Untersuchung", "Under investigation"),
    "nachanalyse": ("Nachanalyse erforderlich", "Re-analysis required"),
    "beibehalten": ("Beibehalten", "Kept"), "aenderung_vorgeschlagen": ("Änderung vorgeschlagen", "Change proposed"),
    "aenderung_bestaetigt": ("Änderung bestätigt", "Change confirmed"),
    "zurueckgestellt": ("Bewusst zurückgestellt", "Deliberately deferred"),
}
END_DELIBERATE, END_NEEDS_WORK = "bewusst_abgeschlossen", "weiter_untersuchen"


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
                rules.append(Rule("A", P_URGENT, f"{r.move_san}: Verlust {r.loss_cp} cp ≥ {TACTICAL_LOSS_CP} cp "
                                                 f"gegenüber {r.best_san}", src))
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
                                      {**src, "move": g["san"]}))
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
def repertoire_gaps(report: th.TheoryReport, state: "RevisionState | None" = None) -> list:
    """Unterscheidet Lückenarten. Fehlende Gegnerzüge: Engine-Kandidaten (Priorität ≥ untersuchen)
    und — falls vorhanden — Datenbankkandidaten (häufig / Engine-kritisch / beides). Für jeden wird
    geprüft, ob die Folgestellung an anderer Stelle MIT Repertoirefortsetzung existiert."""
    from opening_trainer import theory_db as tdb
    from opening_trainer.engine_analysis import analysis_key
    color = report.color
    pos_index = {p["position_key"]: p for p in report.positions}
    own_keys = {r.position_key for r in report.own}
    gaps = []
    db = report.database
    for opp in report.opponent:
        p = pos_index.get(opp.position_key)
        if p is None:
            continue
        board = th.board_for(p, p["fen"])
        cands: dict = {}
        for m in opp.missing:
            if th.PRIO_RANK[m.priority] >= th.PRIO_RANK[th.PRIO_CHECK] or m.mate_flag:
                cands[m.move_uci] = (m.san, _FROM_TH.get(m.priority, P_CHECK),
                                     f"Engine-Kandidat ({m.priority}"
                                     + (f", {m.diff_cp:+d} cp für den Gegner" if m.diff_cp is not None else "") + ")")
        if db is not None:
            om = tdb.opponent_missing(report, db, opp)
            for m in (om or {}).get("missing", []):
                prio = {tdb.MISS_BOTH: P_HIGH, tdb.MISS_ENGINE: P_CHECK, tdb.MISS_FREQUENT: P_CHECK}.get(m["classification"])
                if prio is None:
                    continue
                old = cands.get(m["uci"])
                why = f"Meisterpraxis: {m['classification']}" + (
                    f", {m['games']} Partien ({100 * m['frequency']:.1f} %)" if m["frequency"] is not None else "")
                if old is None or PRIORITY_RANK[prio] > PRIORITY_RANK[old[1]]:
                    cands[m["uci"]] = (m["san"], prio, why if old is None else old[2] + "; " + why)
                else:
                    cands[m["uci"]] = (old[0], old[1], old[2] + "; " + why)
        for uci, (san, prio, why) in cands.items():
            mv = chess.Move.from_uci(uci)
            if mv not in board.legal_moves:
                continue
            nb = board.copy(stack=report.history)
            nb.push(mv)
            k2 = analysis_key(nb, report.history)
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
                             "uci": uci, "priority": prio, "reason": why, "target_key": k2})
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
                "comparisons": self.comparisons, "proposals": self.proposals}

    @classmethod
    def from_dict(cls, d) -> "RevisionState":
        if not isinstance(d, dict):
            return cls()
        return cls(dict(d.get("findings", {})), dict(d.get("end_marks", {})),
                   list(d.get("comparisons", [])), list(d.get("proposals", [])))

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
