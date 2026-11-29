"""Abschlussprüfung einer revidierten Repertoirefassung (Auftrag 6, Abschnitt 12).

Vergleicht zwei Theorieanalyse-Berichte (ursprüngliche ⇔ revidierte Fassung): Varianten,
Repertoirezüge, Befunde (behoben / offen / neu), kritische Stellungen, Abdeckung und
Vollständigkeit. Die Fassung gilt NUR dann als »abschließend geprüft«, wenn die neue
Engine-Analyse vollständig ist, die Datenbankabfragen vollständig sind und kein Befund
auf fehlende oder abgebrochene Untersuchungen hinweist.
"""
from __future__ import annotations

from opening_trainer import opening_db as odb
from opening_trainer import revision as rv
from opening_trainer import theory as th


def _lines(report) -> set:
    out = set()
    for p in report.positions:
        for o in p["occurrences"]:
            if o["kind"] == "end":
                out.add((p.get("root_fen", ""), tuple(o.get("history_uci", []))))
    return out


def _own_moves(report) -> dict:
    out: dict = {}
    for p in report.positions:
        for o in p["occurrences"]:
            if o["kind"] == "own":
                out.setdefault(p["position_key"], set()).update(o["moves"])
    return out


def _san_line(root_fen: str, ucis) -> str:
    import chess
    b = chess.Board(root_fen) if root_fen else chess.Board()
    out = []
    for u in ucis:
        mv = chess.Move.from_uci(u)
        out.append(b.san(mv))
        b.push(mv)
    return " ".join(out)


def compare_versions(old: th.TheoryReport, new: th.TheoryReport, state: rv.RevisionState | None = None) -> dict:
    lo, ln = _lines(old), _lines(new)
    mo, mn = _own_moves(old), _own_moves(new)
    changed = []
    for k in sorted(set(mo) & set(mn)):
        if mo[k] != mn[k]:
            fen = next(p["fen"] for p in new.positions if p["position_key"] == k)
            changed.append({"position_key": k, "fen": fen, "before": sorted(mo[k]), "after": sorted(mn[k])})
    fo = {f.id: f for f in rv.build_findings(old, state)}
    fn = {f.id: f for f in rv.build_findings(new, state)}
    relevant = rv.PRIORITY_RANK[rv.P_CHECK]

    def rel(f):
        return rv.PRIORITY_RANK[f.priority] >= relevant

    resolved, still_open, new_critical = [], [], []
    for fid, f in fo.items():
        if not rel(f):
            continue
        g = fn.get(fid)
        entry = {"position_key": fid, "classes_before": f.classes, "priority_before": f.priority}
        if g is None:
            resolved.append({**entry, "how": "Stellung nicht mehr im Repertoire"})
        elif not rel(g):
            resolved.append({**entry, "how": f"Priorität jetzt {g.priority}", "classes_after": g.classes})
        else:
            still_open.append({**entry, "priority_after": g.priority, "classes_after": g.classes})
    for fid, g in fn.items():
        if rel(g) and (fid not in fo or not rel(fo[fid])):
            new_critical.append({"position_key": fid, "priority": g.priority, "classes": g.classes})

    def coverage(rep):
        gaps = rv.repertoire_gaps(rep, state)
        return {"positions": len(rep.positions),
                "own_positions": sum(1 for p in rep.positions if "own" in p["kinds"]),
                "opponent_positions": sum(1 for p in rep.positions if "opp" in p["kinds"]),
                "variations": len(_lines(rep)),
                "missing_relevant_opponent_moves": sum(1 for g in gaps if g["kind"] == "missing_in_variation"),
                "critical_ends": sum(1 for g in gaps if g["kind"] == "critical_end")}

    def completeness(rep):
        p = rep.progress
        db = rep.database
        dbc = db.counts() if db is not None else None
        return {"engine_state": rep.state, "engine_complete": rep.state == th.STATE_DONE,
                "positions_incomplete": p.incomplete, "positions_unchecked": p.remaining,
                "database_present": db is not None,
                "database_complete": bool(db is not None and dbc[odb.ST_FAILED] == 0 and dbc[odb.ST_NOT_QUERIED] == 0
                                          and set(db.results) >= {x["position_key"] for x in rep.positions
                                                                   if not _terminal(x["fen"])}),
                "database_counts": dbc}

    comp_new = completeness(new)
    reasons = []
    if not comp_new["engine_complete"]:
        reasons.append(f"Engine-Analyse der neuen Fassung nicht vollständig ({new.state})")
    if not comp_new["database_present"]:
        reasons.append("keine Datenbankabfrage zur neuen Fassung")
    elif not comp_new["database_complete"]:
        reasons.append("Datenbankabfragen der neuen Fassung unvollständig (fehlgeschlagen/nicht abgefragt/fehlende Stellungen)")
    j = [fid for fid, g in fn.items() if "J" in g.classes]
    if j:
        reasons.append(f"{len(j)} Stellung(en) mit unvollständiger/fehlgeschlagener Untersuchung")
    return {
        "old": {"analysis_id": old.analysis_id, "started_at": old.started_at},
        "new": {"analysis_id": new.analysis_id, "started_at": new.started_at},
        "added_variations": [_san_line(r, u) for r, u in sorted(ln - lo)],
        "removed_variations": [_san_line(r, u) for r, u in sorted(lo - ln)],
        "changed_repertoire_moves": changed,
        "findings_resolved": resolved, "findings_open": still_open, "new_critical_positions": new_critical,
        "coverage_before": coverage(old), "coverage_after": coverage(new),
        "completeness_before": completeness(old), "completeness_after": comp_new,
        "fully_examined": not reasons,
        "examination_reasons": reasons or ["alle vorgesehenen Untersuchungen vollständig"],
        "open_findings_remaining": len(still_open) + len(new_critical),
        "verdict": ("NICHT abschließend geprüft: " + "; ".join(reasons)) if reasons else (
            "vollständig untersucht" + (f", aber {len(still_open) + len(new_critical)} Befund(e) weiter offen"
                                        if still_open or new_critical else ", keine offenen Befunde ab »untersuchen«")),
        "note": "»Vollständig untersucht« bedeutet nur: alle vorgesehenen Untersuchungen liefen vollständig. "
                "Es ist keine theoretische Garantie.",
    }


def _terminal(fen: str) -> bool:
    import chess
    return chess.Board(fen).is_game_over()
