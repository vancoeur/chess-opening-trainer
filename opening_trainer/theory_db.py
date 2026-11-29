"""Theorieanalyse + Eröffnungsdatenbank (Auftrag 5): Meisterpraxis je Stellung,
Vergleich mit Repertoire und Engine, fehlende gegnerische Fortsetzungen,
ergänzende Stockfish-Analyse (root_moves), Kennzeichnung widersprüchlicher
Engine-Ergebnisse (Auftrag 5, Punkt 0).

Grundsätze:
* Datenbankbefunde sind Untersuchungskandidaten — keine bestätigten Lücken, keine
  Ablehnung seltener Züge, keine »Beweise« durch hohe Erfolgsquoten.
* Eine fehlgeschlagene oder nicht durchgeführte Abfrage ist NIE »keine Meisterpraxis«.
* Engine-Ergebnisse des Theorielaufs werden nie verändert; ergänzende Analysen und
  Datenbankdaten stehen getrennt daneben.
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field

import chess

from opening_trainer import engine_eval as ee
from opening_trainer import opening_db as odb
from opening_trainer import theory as th

DB_STATE_DONE = "complete"            # alle Stellungen erfolgreich (ok/leer)
DB_STATE_PARTIAL = "incomplete"       # durchgelaufen, aber Fehler bei einzelnen Stellungen
DB_STATE_CANCELLED = "cancelled"
DB_STATE_STOPPED = "stopped_rate_limit"


# --- Lauf --------------------------------------------------------------------------------
@dataclass
class DbAnalysis:
    profile: dict                      # aufgelöstes DbProfile (Quelle, Zeitraum, Filter …)
    settings: dict                     # Schwellen (Häufigkeit, Mindestpartien, Alter)
    started_at: str = ""
    finished_at: str = ""
    state: str = DB_STATE_DONE
    results: dict = field(default_factory=dict)        # position_key -> DbResult
    supplemental: list = field(default_factory=list)   # SupplementalEval
    message: str = ""
    run_id: str = ""                   # eindeutige Kennung des Laufs (Vergleiche, Export)
    scope: list | None = None          # None = alle Stellungen, sonst gezielt abgefragte Stellungen
    purpose: str = "full"              # full | requery_limit | period_comparison

    @property
    def source(self) -> str:
        return self.profile.get("source", "")

    def counts(self, stale_days: int | None = None) -> dict:
        c = {odb.ST_OK: 0, odb.ST_EMPTY: 0, odb.ST_FAILED: 0, odb.ST_NOT_QUERIED: 0, "from_cache": 0,
             "stale": 0, "limited": 0}
        days = stale_days if stale_days is not None else int(self.settings.get("stale_days", 90))
        for r in self.results.values():
            c[r.status] += 1
            c["from_cache"] += r.from_cache
            c["stale"] += bool(r.status in (odb.ST_OK, odb.ST_EMPTY) and r.is_stale(days))
            c["limited"] += r.truncated
        c["planned"] = len(self.results)
        return c


def db_position_entries(report: th.TheoryReport) -> list[dict]:
    """Abzufragende Stellungen: alle eindeutigen Stellungen des Berichts mit legalen Zügen."""
    out = []
    for p in report.positions:
        b = chess.Board(p["fen"])
        if b.is_game_over():
            continue
        out.append(p)
    return out


class DbRunner:
    """Fragt je Stellung die Datenbank ab (Cache zuerst). Bei Rate Limit: einmal
    ``rate_wait_s`` warten und wiederholen; bleibt es dabei, wird der Lauf GESTOPPT und
    der Rest als »nicht abgefragt« markiert (nie als »keine Partien«)."""

    def __init__(self, report, client, profile: odb.DbProfile, settings: odb.DbSettings,
                 cache: odb.DbCache | None = None, refresh: str = "none",
                 should_cancel=None, on_progress=None, on_save=None,
                 rate_wait_s: float = 60.0, sleep=time.sleep, keys=None, purpose: str = "full") -> None:
        self.report, self.client, self.profile, self.settings = report, client, profile, settings
        self.cache = cache
        self.refresh = refresh            # "none" | "stale" | "all"
        self.should_cancel = should_cancel or (lambda: False)
        self.on_progress = on_progress or (lambda done, total, key: None)
        self.on_save = on_save or (lambda: None)
        self.rate_wait_s, self.sleep = rate_wait_s, sleep
        self.keys = list(keys) if keys is not None else None
        self.purpose = purpose

    def _from_cache(self, params):
        if self.cache is None or self.refresh == "all":
            return None
        r = self.cache.get(self.profile.source, params)
        if r is None:
            return None
        if self.refresh == "stale" and r.is_stale(self.settings.stale_days):
            return None
        return r

    def run(self) -> DbAnalysis:
        ana = DbAnalysis(profile={**asdict(self.profile), "speeds": list(self.profile.speeds),
                                  "ratings": list(self.profile.ratings)},
                         settings=self.settings.to_dict(), started_at=odb.now_iso())
        import uuid
        ana.run_id, ana.scope, ana.purpose = uuid.uuid4().hex[:12], self.keys, self.purpose
        entries = db_position_entries(self.report)
        if self.keys is not None:
            entries = [p for p in entries if p["position_key"] in set(self.keys)]
        for p in entries:
            ana.results[p["position_key"]] = odb.DbResult(odb.ST_NOT_QUERIED, self.profile.source, self.profile.key,
                                                          self.profile.params(p["fen"]))
        stopped = None
        for i, p in enumerate(entries, 1):
            if self.should_cancel():
                stopped = DB_STATE_CANCELLED
                break
            params = self.profile.params(p["fen"])
            r = self._from_cache(params)
            if r is None:
                r = self.client.query(self.profile, p["fen"])
                if r.error and r.error.kind == odb.ERR_RATE:
                    if self.should_cancel():
                        stopped = DB_STATE_CANCELLED
                        break
                    self.sleep(self.rate_wait_s)
                    r = self.client.query(self.profile, p["fen"])
                    if r.error and r.error.kind == odb.ERR_RATE:
                        ana.results[p["position_key"]] = r
                        stopped = DB_STATE_STOPPED
                        ana.message = r.error.message
                        break
                if r.error and r.error.kind == odb.ERR_AUTH:
                    ana.results[p["position_key"]] = r
                    stopped = DB_STATE_STOPPED
                    ana.message = r.error.message
                    break
                if self.cache is not None:
                    self.cache.put(r)
            ana.results[p["position_key"]] = r
            self.on_progress(i, len(entries), p["position_key"])
            if i % 20 == 0:
                self.on_save()
        self.on_save()
        c = ana.counts()
        if stopped:
            ana.state = stopped
        else:
            ana.state = DB_STATE_DONE if c[odb.ST_FAILED] == 0 and c[odb.ST_NOT_QUERIED] == 0 else DB_STATE_PARTIAL
        ana.finished_at = odb.now_iso()
        return ana


# --- Ergänzende Stockfish-Analyse (root_moves) ---------------------------------------------
@dataclass(frozen=True)
class SupplementalEval:
    position_key: str
    fen: str
    move_uci: str
    san: str
    eval: ee.Evaluation | None
    depth: int | None
    complete: bool
    profile: dict
    engine_id: str
    analysed_at: str
    reason: str                       # warum nachanalysiert (z. B. »häufig in der Meisterpraxis«)
    basis: str = "db_supplemental_root_moves"


def engine_eval_for(report: th.TheoryReport, db: DbAnalysis | None, key: str, uci: str):
    """Vorhandene Stockfish-Bewertung eines Zuges (Weiß-Sicht) + ihre Grundlage:
    1. MultiPV-Kandidat des Theorielaufs, 2. Repertoirezug per root_moves,
    3. ergänzende Datenbank-Nachanalyse. Sonst (None, None)."""
    for r in report.own:
        if r.position_key == key:
            for c in r.candidates:
                if c.move_uci == uci:
                    return c.eval, "multipv"
            if r.move_uci == uci and r.move_eval is not None:
                return r.move_eval, "multipv" if r.same_search else "root_moves"
    for r in report.opponent:
        if r.position_key == key:
            for c in r.strongest:
                if c.move_uci == uci:
                    return c.eval, "multipv"
    if db is not None:
        for s in reversed(db.supplemental):
            if s.position_key == key and s.move_uci == uci and s.eval is not None:
                return s.eval, s.basis
    return None, None


def relevant_db_moves(report, db: DbAnalysis, key: str) -> list:
    """Datenbankzüge ohne Stockfish-Bewertung, die nach den Schwellen relevant sind."""
    r = db.results.get(key)
    if r is None or r.status != odb.ST_OK:
        return []
    thr = float(db.settings.get("freq_threshold_pct", 5.0)) / 100
    min_games = int(db.settings.get("min_games", 20))
    out = []
    for m in r.moves:
        f = odb.frequency(m.total, r.total) or 0
        if (f >= thr or m.total >= min_games) and engine_eval_for(report, db, key, m.uci)[0] is None:
            out.append(m)
    return out


def supplemental_analysis(engine, report, db: DbAnalysis, profile, engine_path: str | None = None,
                          keys=None, should_stop=None) -> list:
    """Bewertet datenbankrelevante Züge außerhalb der MultiPV-Kandidaten gezielt per
    root_moves. Ergebnisse werden an ``db.supplemental`` ANGEHÄNGT (nie überschrieben)."""
    from opening_trainer.engine_analysis import analyse_move, engine_fingerprint
    should_stop = should_stop or (lambda: False)
    try:
        engine.configure(profile.engine_options())
    except Exception:  # noqa: BLE001
        pass
    eid = engine_fingerprint(engine, engine_path, 1, profile.clear_hash, report.history)
    pos_index = {p["position_key"]: p for p in report.positions}
    new = []
    for key in (keys if keys is not None else list(db.results)):
        p = pos_index.get(key)
        if p is None:
            continue
        board = th.board_for(p, p["fen"])
        for m in relevant_db_moves(report, db, key):
            if should_stop():
                db.supplemental.extend(new)
                return new
            mv = chess.Move.from_uci(m.uci)
            if mv not in board.legal_moves:
                continue
            if profile.clear_hash:
                from opening_trainer.engine_analysis import clear_hash
                clear_hash(engine)
            try:
                cand, ok = analyse_move(engine, board, mv, profile.limit(), report.history, should_stop=should_stop)
            except Exception:  # noqa: BLE001 — Abbruch/Engine-Fehler: diesen Zug nicht werten
                if should_stop():
                    db.supplemental.extend(new)
                    return new
                continue
            new.append(SupplementalEval(key, p["fen"], m.uci, m.san, cand.eval, cand.depth,
                                        bool(ok and not should_stop()), asdict(profile), eid, odb.now_iso(),
                                        "Datenbankzug außerhalb der MultiPV-Kandidaten"))
    db.supplemental.extend(new)
    return new


# --- Vergleich Repertoire ⇔ Meisterpraxis ⇔ Engine ------------------------------------------
def _pov_cp(ev: ee.Evaluation | None, color: chess.Color):
    if ev is None:
        return None
    return ev.for_side(color).score(mate_score=100000)


def own_comparison(report, db: DbAnalysis, row: th.OwnMoveResult) -> dict | None:
    """Vergleich eines eigenen Repertoirezugs mit der Meisterpraxis und der Engine."""
    r = db.results.get(row.position_key)
    if r is None:
        return None
    mover = chess.WHITE if row.mover == "white" else chess.BLACK
    min_games = int(db.settings.get("min_games", 20))
    base = {"position_key": row.position_key, "chapter": row.chapter, "path": row.path,
            "repertoire_move": row.move_san, "repertoire_uci": row.move_uci, "db_status": r.status}
    if r.status not in (odb.ST_OK, odb.ST_EMPTY):
        base["note"] = ("Abfrage fehlgeschlagen — keine Aussage über die Meisterpraxis" if r.status == odb.ST_FAILED
                        else "nicht abgefragt — keine Aussage über die Meisterpraxis")
        return base
    moves = []
    for m in r.moves:
        ev, basis = engine_eval_for(report, db, row.position_key, m.uci)
        st = odb.score_stats(m.white, m.draws, m.black, mover)
        moves.append({"uci": m.uci, "san": m.san, "games": m.total,
                      "frequency": odb.frequency(m.total, r.total),
                      "score_mover": st["score"] if st else None,
                      # Unsicherheit, Stichprobe und Auswahl/Spielstärke getrennt:
                      "uncertainty": None if not st else {"se": st["se"], "ci95": list(st["ci95"]),
                                                          "variance": st["variance"]},
                      "small_sample": m.total < min_games, "average_rating": m.average_rating,
                      "engine_eval": ev, "engine_basis": basis,
                      "is_repertoire": m.uci == row.move_uci, "_stats": st})
    rep = next((x for x in moves if x["is_repertoire"]), None)
    most = max(moves, key=lambda x: x["games"], default=None)
    flags = []
    if r.status == odb.ST_EMPTY:
        flags.append("position_not_in_database")
    elif rep is None:
        flags.append("repertoire_move_not_in_returned_list"
                     + ("_list_limited" if r.truncated else ""))
    elif rep["small_sample"]:
        flags.append("repertoire_move_small_sample")
    if most and row.best_uci and most["uci"] != row.best_uci:
        flags.append("most_played_differs_from_engine_best")
    if most and row.best_uci and most["uci"] == row.best_uci:
        flags.append("most_played_equals_engine_best")
    if rep and most and rep["uci"] == most["uci"]:
        flags.append("repertoire_move_is_most_played")
    # Erfolgsquote vs. Engine gegenläufig? Nur mit ausreichender Stichprobe beider Züge und wenn der
    # Unterschied der Erfolgsquoten ≥ 3 Prozentpunkte UND ≥ 2 Standardfehler (Varianz aus 1/½/0) ist.
    selection = []
    if rep and not rep["small_sample"] and rep["_stats"]:
        for x in moves:
            if x is rep or x["small_sample"] or not x["_stats"]:
                continue
            e_rep, e_x = _pov_cp(rep["engine_eval"], mover), _pov_cp(x["engine_eval"], mover)
            if e_rep is None or e_x is None:
                continue
            gap = x["score_mover"] - rep["score_mover"]
            if gap * (e_x - e_rep) < 0 and abs(e_x - e_rep) >= DISAGREE_MIN_CP \
                    and abs(gap) >= max(DISAGREE_MIN_SCORE, 2 * odb.diff_se(rep["_stats"], x["_stats"])):
                flags.append("practice_and_engine_disagree")
                if rep["average_rating"] and x["average_rating"] \
                        and abs(rep["average_rating"] - x["average_rating"]) >= RATING_GAP:
                    flags.append("rating_gap_possible_selection_bias")
                break
    # Spielstärkeunterschiede als mögliche Verzerrung — unabhängig vom Widerspruch
    if rep and rep["average_rating"]:
        for x in moves:
            if x is not rep and x["average_rating"] and not x["small_sample"] \
                    and abs(x["average_rating"] - rep["average_rating"]) >= RATING_GAP:
                selection.append({"san": x["san"], "rating_diff": x["average_rating"] - rep["average_rating"]})
    for x in moves:
        x.pop("_stats", None)
    base.update({"position_games": r.total, "returned_games": r.moves_total, "list_limited": r.truncated,
                 "coverage": r.coverage, "unassigned_games": r.uncovered_games,
                 "selection_bias": {"rating_differences": selection,
                                    "note": "Unterschiede der Durchschnittswertung können Erfolgsquoten verzerren "
                                            f"(Hinweis ab {RATING_GAP} Punkten)."},
                 "repertoire": rep, "alternatives": [x for x in moves if not x["is_repertoire"]],
                 "flags": flags,
                 "note": "Häufigkeit und Erfolgsquote beschreiben die Praxis, nicht die objektive Zugqualität; "
                         "seltene Züge sind nicht automatisch schlechter."})
    return base


DISAGREE_MIN_CP = 30          # Engine-Unterschied, ab dem eine gegenläufige Erfolgsquote erwähnt wird
DISAGREE_MIN_SCORE = 0.03     # … und Unterschied der Erfolgsquote (3 Prozentpunkte)

RATING_GAP = 50              # Unterschied der Durchschnittswertung, ab dem auf Verzerrung hingewiesen wird


MISS_FREQUENT = "frequent"
MISS_RARE = "rare"
MISS_ENGINE = "engine_critical"
MISS_BOTH = "frequent_and_engine_critical"
MISS_THIN = "insufficient_data"


def opponent_missing(report, db: DbAnalysis, opp: th.OpponentResult) -> dict | None:
    """Gegnerzüge aus Datenbank UND Engine, die im ausgewählten Repertoire fehlen."""
    r = db.results.get(opp.position_key)
    if r is None:
        return None
    pos = next((p for p in report.positions if p["position_key"] == opp.position_key), None)
    replies = {u for o in (pos or {}).get("occurrences", []) if o["kind"] == "opp" for u in o["moves"]}
    thr = float(db.settings.get("freq_threshold_pct", 5.0)) / 100
    min_games = int(db.settings.get("min_games", 20))
    opp_color = chess.WHITE if opp.mover == "white" else chess.BLACK
    eng_crit = {m.move_uci: m for m in opp.missing
                if th.PRIO_RANK[m.priority] >= th.PRIO_RANK[th.PRIO_CHECK] or m.mate_flag}
    # Bewertung der besten vorhandenen Antwort (für ergänzende Engine-Kandidaten)
    best_existing = max((e for _s, e in opp.existing if e is not None),
                        key=lambda e: e.for_side(opp_color), default=None)
    items = []
    ok = r.status in (odb.ST_OK, odb.ST_EMPTY)
    db_moves = {m.uci: m for m in r.moves} if ok else {}
    for uci in sorted(set(db_moves) | set(eng_crit), key=lambda u: -(db_moves[u].total if u in db_moves else -1)):
        if uci in replies:
            continue
        m = db_moves.get(uci)
        games = m.total if m else 0
        f = odb.frequency(games, r.total) if ok else None
        ev, basis = engine_eval_for(report, db, opp.position_key, uci)
        diff = None
        if uci in eng_crit:
            diff = eng_crit[uci].diff_cp
        elif ev is not None and best_existing is not None and not ev.is_mate and not best_existing.is_mate:
            diff = ev.cp_for(opp_color) - best_existing.cp_for(opp_color)
        critical = uci in eng_crit or (diff is not None and diff >= th.Thresholds().investigate)
        frequent = f is not None and f >= thr
        if critical and frequent:
            cls = MISS_BOTH
        elif critical:
            cls = MISS_ENGINE
        elif m is not None and games < min_games:
            cls = MISS_THIN
        elif frequent:
            cls = MISS_FREQUENT
        else:
            cls = MISS_RARE
        san = m.san if m else next((x.san for x in opp.missing if x.move_uci == uci), uci)
        items.append({"uci": uci, "san": san, "games": games if ok else None, "frequency": f,
                      "score_opponent": odb.score(m.white, m.draws, m.black, opp_color) if m else None,
                      "in_database_list": m is not None, "engine_eval": ev, "engine_basis": basis,
                      "engine_diff_cp_for_opponent": diff, "classification": cls,
                      "small_sample": m is not None and games < min_games,
                      "note": "Untersuchungskandidat, keine bestätigte Repertoirelücke"})
    return {"position_key": opp.position_key, "chapter": opp.chapter, "path": opp.path,
            "db_status": r.status, "position_games": r.total if ok else None,
            "list_limited": r.truncated, "repertoire_replies": sorted(replies), "missing": items}


# --- Widersprüchliche Engine-Ergebnisse (Auftrag 5, Punkt 0) --------------------------------
def analysis_conflicts(row: th.OwnMoveResult, references: list) -> list[dict]:
    """Vergleicht ursprüngliche Analyse, gemeinsame Kontrollsuche und Referenzanalysen.
    Nur Kennzeichnung — kein Ergebnis wird verändert."""
    t = th.Thresholds()
    out = []
    base_prio = row.priority
    if row.compare_verdict is not None and row.compare_loss_cp is not None:
        cp = t.priority(row.compare_loss_cp, row.compare_verdict in (ee.MISSED_MATE, ee.INTO_MATE))
        if cp != base_prio:
            out.append({"kind": "priority_mismatch", "between": ["original", "control_search"],
                        "original": base_prio, "other": cp,
                        "original_loss_cp": row.loss_cp, "other_loss_cp": row.compare_loss_cp})
    for i, ref in enumerate(references):
        if ref.move_uci and ref.move_uci != row.move_uci:
            continue
        best = ref.candidates[0] if ref.candidates else None
        if best is not None and row.best_uci and best.move_uci != row.best_uci:
            out.append({"kind": "best_move_mismatch", "between": ["original", f"reference[{i}]"],
                        "original": row.best_san, "other": best.san})
        if ref.cmp_loss_cp is not None or ref.cmp_verdict is not None:
            rp = t.priority(ref.cmp_loss_cp, ref.cmp_verdict in (ee.MISSED_MATE, ee.INTO_MATE))
            if rp != base_prio:
                out.append({"kind": "priority_mismatch", "between": ["original", f"reference[{i}]"],
                            "original": base_prio, "other": rp,
                            "original_loss_cp": row.loss_cp, "other_loss_cp": ref.cmp_loss_cp})
    return out


# --- Serialisierung ----------------------------------------------------------------------------
def db_to_dict(db: DbAnalysis) -> dict:
    from opening_trainer.theory_export import eval_json
    return {"profile": db.profile, "settings": db.settings, "started_at": db.started_at,
            "finished_at": db.finished_at, "state": db.state, "message": db.message,
            "results": {k: odb.result_to_dict(v) for k, v in db.results.items()},
            "supplemental": [{**{k: v for k, v in asdict(s).items() if k != "eval"}, "eval": eval_json(s.eval)}
                             for s in db.supplemental]}


def db_from_dict(d: dict) -> DbAnalysis:
    from opening_trainer.theory_export import eval_from_json
    db = DbAnalysis(dict(d["profile"]), dict(d["settings"]), d.get("started_at", ""), d.get("finished_at", ""),
                    d.get("state", DB_STATE_DONE), message=d.get("message", ""))
    db.results = {k: odb.result_from_dict(v) for k, v in d.get("results", {}).items()}
    db.supplemental = [SupplementalEval(**{**{k: v for k, v in s.items() if k != "eval"},
                                           "eval": eval_from_json(s.get("eval"))}) for s in d.get("supplemental", [])]
    return db


# --- Mehrere Datenbankläufe: Zeiträume vergleichen, gezielte Nachabfrage (Auftrag 6, 3–4) -----
def period_profiles(boundaries, settings: odb.DbSettings | None = None) -> list:
    """Disjunkte Meister-Zeiträume aus Jahresgrenzen, z. B. [2000, 2010, 2020] ->
    bis 1999 · 2000–2009 · 2010–2019 · ab 2020 (``until`` = Dezember des Jahres laut API)."""
    settings = settings or odb.DbSettings()
    b = sorted({int(x) for x in boundaries})
    spans = []
    prev = None
    for y in b:
        spans.append((prev, y - 1))
        prev = y
    spans.append((prev, None))
    out = []
    for since, until in spans:
        key = f"zeitraum_{since or 'anfang'}-{until or 'heute'}"
        out.append(odb.DbProfile(key, odb.SOURCE_MASTERS, str(since) if since else None,
                                 str(until) if until else None, settings.moves, settings.top_games))
    return out


def requery_profile(profile: odb.DbProfile, moves: int = 100) -> odb.DbProfile:
    """Gleiche Abfrage mit erhöhter Kandidatenbegrenzung (API: kein Maximum dokumentiert;
    das Programm erlaubt bis 100)."""
    from dataclasses import replace
    return replace(profile, key=f"{profile.key}_moves{moves}", moves=int(moves))


def _span(profile: dict) -> tuple:
    def y(v, default):
        return int(str(v)[:4]) if v else default
    return y(profile.get("since"), 1952), y(profile.get("until"), 9999)


def periods_overlap(a: dict, b: dict) -> bool:
    (a0, a1), (b0, b1) = _span(a), _span(b)
    return a0 <= b1 and b0 <= a1


POP_MIN_PP = 0.05             # Popularitätsänderung erst ab 5 Prozentpunkten …
POP_MIN_GAMES = 20            # … und mindestens so vielen Partien je Zeitraum


def compare_runs(runs: list, key: str) -> dict | None:
    """Stellungsbezogener Vergleich mehrerer Datenbankläufe (keiner wird überschrieben).
    Vergleicht Häufigkeit, Partienzahl, Erfolgsquote (mit Unsicherheit), Stichprobe,
    Durchschnittswertung, neue Fortsetzungen und Popularitätsänderungen. Überlappende
    Zeiträume werden gekennzeichnet. Ergebnis ist ein Untersuchungsanlass, keine Neubewertung."""
    import math
    rows = [(run, run.results.get(key)) for run in runs]
    rows = [(run, r) for run, r in rows if r is not None and r.status in (odb.ST_OK, odb.ST_EMPTY)]
    if len(rows) < 2:
        return None
    rows.sort(key=lambda x: _span(x[0].profile))          # chronologisch nach Zeitraumbeginn
    mover = chess.Board(rows[0][1].params["fen"]).turn
    sources = {run.source for run, _ in rows}
    periods = [{"run_id": run.run_id, "profile_key": run.profile.get("key"), "source": run.source,
                "since": run.profile.get("since"), "until": run.profile.get("until"),
                "moves_limit": r.params.get("moves"), "games_total": r.total, "fetched_at": r.fetched_at,
                "coverage": r.coverage, "list_limited": r.truncated}
               for run, r in rows]
    overlaps = [[periods[i]["run_id"], periods[j]["run_id"]]
                for i in range(len(rows)) for j in range(i + 1, len(rows))
                if periods_overlap(rows[i][0].profile, rows[j][0].profile)]
    ucis = []
    for _run, r in rows:
        for m in r.moves:
            if m.uci not in ucis:
                ucis.append(m.uci)
    moves = []
    for u in ucis:
        per = []
        for run, r in rows:
            m = r.move(u)
            st = odb.score_stats(m.white, m.draws, m.black, mover) if m else None
            per.append({"run_id": run.run_id, "games": m.total if m else 0,
                        "frequency": odb.frequency(m.total, r.total) if m else (0.0 if r.total else None),
                        "score_mover": st["score"] if st else None, "se": st["se"] if st else None,
                        "average_rating": m.average_rating if m else None,
                        "listed": m is not None, "list_limited": r.truncated})
        san = next((r.move(u).san for _run, r in rows if r.move(u)), u)
        changes = []
        for i in range(len(per)):
            # Vergleich nur mit dem unmittelbar vorangehenden, GETRENNTEN Zeitraum derselben Quelle;
            # überlappende Läufe (z. B. »gesamt«) werden nur gekennzeichnet, nie verglichen.
            s_i = _span(rows[i][0].profile)
            prev = [j for j in range(len(rows)) if j != i and rows[j][0].source == rows[i][0].source
                    and _span(rows[j][0].profile)[1] < s_i[0]]
            if not prev:
                continue
            j = max(prev, key=lambda k: _span(rows[k][0].profile)[1])
            a, b = per[j], per[i]
            ra, rb = rows[j][1], rows[i][1]
            if a["frequency"] is None or b["frequency"] is None:
                continue
            if not a["listed"] and b["listed"] and b["games"] >= POP_MIN_GAMES and not ra.truncated:
                changes.append({"kind": "new_continuation", "from": a["run_id"], "to": b["run_id"]})
            d = b["frequency"] - a["frequency"]
            se = math.sqrt(a["frequency"] * (1 - a["frequency"]) / max(1, ra.total)
                           + b["frequency"] * (1 - b["frequency"]) / max(1, rb.total))
            if abs(d) >= POP_MIN_PP and abs(d) >= 2 * se and min(ra.total, rb.total) >= POP_MIN_GAMES:
                changes.append({"kind": "popularity_up" if d > 0 else "popularity_down",
                                "from": a["run_id"], "to": b["run_id"], "delta_pp": round(100 * d, 2)})
        moves.append({"uci": u, "san": san, "per_run": per, "changes": changes})
    return {"position_key": key, "fen": rows[0][1].params["fen"], "periods": periods,
            "overlapping_periods": overlaps, "mixed_sources": len(sources) > 1,
            "moves": moves,
            "note": "Popularitätsänderungen sind Untersuchungsanlässe, keine theoretische Neubewertung. "
                    + ("ACHTUNG: überlappende Zeiträume — Partien zählen mehrfach. " if overlaps else "")
                    + ("ACHTUNG: unterschiedliche Datenquellen. " if len(sources) > 1 else "")}
