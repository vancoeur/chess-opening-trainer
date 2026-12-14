"""Export und dauerhafte Speicherung von Theorieanalyse-Berichten (Auftrag 4).

* ``build_export(report, ...)`` -> versioniertes JSON-Dokument (maßgebliches
  Austauschformat für die externe Revision; zugleich das Speicherformat).
* ``report_from_export(doc)`` -> ``TheoryReport`` zurück (gespeicherte Berichte öffnen).
* ``write_csv_tables(doc, folder)`` -> getrennte CSV-Tabellen (UTF-8).
* ``chapter_summary(report)`` -> Kennzahlen je Eröffnungskapitel.
* ``export_folder(...)`` -> neuer Ordner mit JSON + CSV (+ annotierte PGN), der NIE
  einen vorhandenen Ordner/Bericht überschreibt.

Bewertungen stehen immer aus WEISS-Sicht, Matt als eigener Typ:
``{"type": "cp", "cp_white": 35}`` bzw. ``{"type": "mate", "mate_white": -3}``
(positiv = Weiß setzt matt; ``0`` = Matt ist bereits gegeben, dann ``winner``).
Spaltenbeschreibung: ``docs/EXPORT_FORMAT.md``.
"""
from __future__ import annotations

import csv
import hashlib
import json
import subprocess
from pathlib import Path

import chess

from opening_trainer import engine_eval as ee
from opening_trainer import theory as th
from opening_trainer.engine_analysis import Candidate

SCHEMA = "opening-trainer-theory-export"
SCHEMA_VERSION = 3          # 3 = + Revision/Datenbankläufe (Auftrag 6); 2 = + Datenbank (Auftrag 5); 1 und 2 werden gelesen
READABLE_VERSIONS = (1, 2, 3)

STATE_LABELS = {
    th.STATE_DONE: "complete",
    th.STATE_DONE_PARTIAL: "incomplete",
    th.STATE_CANCELLED: "cancelled",
    th.STATE_FAILED: "failed",
    th.STATE_RUNNING: "running",
    th.STATE_IDLE: "idle",
}


# --- Programm-/Quelldaten -------------------------------------------------------
def git_commit() -> str:
    """Git-Commit des Programms. Im gebauten App-Paket aus ``data/build_info.json``
    (vom Build-Skript gestempelt); aus dem Quellcode IMMER ``git rev-parse HEAD``
    (ein liegengebliebener Build-Stempel würde sonst einen alten Stand melden),
    mit ``+dirty`` bei nicht committeten Änderungen an Programmdateien; sonst »unknown«."""
    import sys
    if getattr(sys, "frozen", False) or getattr(sys, "_MEIPASS", None):
        for info in (Path(getattr(sys, "_MEIPASS", "")) / "opening_trainer" / "data" / "build_info.json",
                     Path(__file__).parent / "data" / "build_info.json"):
            try:
                c = json.loads(info.read_text(encoding="utf-8")).get("git_commit")
                if c:
                    return str(c)
            except (OSError, ValueError, AttributeError):
                continue
        return "unknown"
    here = Path(__file__).parent
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=here, capture_output=True, text=True, timeout=5)
        if out.returncode != 0 or not out.stdout.strip():
            return "unknown"
        commit = out.stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "opening_trainer", "qt_app", "qt_main.py"],
                               cwd=here.parent, capture_output=True, text=True, timeout=5)
        return commit + ("+dirty" if dirty.stdout.strip() else "")
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def sha256_file(path) -> str | None:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()


def source_entries(paths) -> list[dict]:
    """PGN-Quelldateien mit SHA-256 (zum Analysezeitpunkt festgehalten)."""
    out = []
    for p in paths:
        p = Path(p)
        out.append({"file": p.name, "path": str(p), "sha256": sha256_file(p)})
    return out


# --- Bewertungen ------------------------------------------------------------------
def eval_json(ev: ee.Evaluation | None) -> dict | None:
    if ev is None:
        return None
    if ev.is_mate:
        m = ev.white.mate()
        # Gewinner IMMER angeben (bei mate_white = 0 ist das Vorzeichen nicht lesbar)
        return {"type": "mate", "mate_white": m,
                "winner": "white" if ev.white > chess.engine.Cp(0) else "black"}
    return {"type": "cp", "cp_white": ev.white.score()}


def eval_from_json(d: dict | None) -> ee.Evaluation | None:
    if not d:
        return None
    if d.get("type") == "mate":
        m = int(d["mate_white"])
        if m == 0:
            return ee.Evaluation(chess.engine.MateGiven if d.get("winner") == "white"
                                 else -chess.engine.MateGiven)
        return ee.Evaluation.mate_in(m)
    return ee.Evaluation.cp(int(d["cp_white"]))


def _cand_json(c: Candidate) -> dict:
    return {"rank": c.rank, "move_uci": c.move_uci, "move_san": c.san, "eval": eval_json(c.eval),
            "pv_uci": list(c.pv_uci), "pv_san": list(c.pv_san), "depth": c.depth,
            "seldepth": c.seldepth}


def _cand_from(d: dict) -> Candidate:
    return Candidate(rank=int(d["rank"]), move_uci=d["move_uci"], san=d["move_san"],
                     eval=eval_from_json(d["eval"]), pv_uci=tuple(d["pv_uci"]),
                     pv_san=tuple(d["pv_san"]), depth=int(d["depth"]), seldepth=d.get("seldepth"))


# --- Kapitelzusammenfassung -----------------------------------------------------
def _rank(p: str) -> int:
    return th.PRIO_RANK.get(p, 0)


def _abs_sort_key(e) -> tuple:
    """Kritischste Endstellung zuerst: Matt gegen uns, dann größter Nachteil."""
    return (_rank(e.abs_priority) == _rank(th.PRIO_MATE),
            e.abs_disadvantage_cp if e.abs_disadvantage_cp is not None else -10**9)


def chapter_summary(report: th.TheoryReport, top_endpoints: int = 3) -> list[dict]:
    """Kennzahlen je Kapitel. Eindeutige Stellungen und Fundstellen werden getrennt
    gezählt (eine Stellung kann in mehreren Kapiteln/Varianten vorkommen)."""
    chapters = list(report.chapters) or sorted({o.chapter for o in report.own}
                                               | {e.chapter for e in report.endpoints})
    keys_of: dict[str, set] = {c: set() for c in chapters}
    occ_of: dict[str, int] = {c: 0 for c in chapters}
    status_of: dict[str, str] = {}
    for pos in report.positions:
        status_of[pos["position_key"]] = pos["status"]
        for o in pos["occurrences"]:
            keys_of.setdefault(o["chapter"], set()).add(pos["position_key"])
            occ_of[o["chapter"]] = occ_of.get(o["chapter"], 0) + 1
    out = []
    for ch in keys_of:
        keys = keys_of[ch]
        complete = sum(1 for k in keys if status_of.get(k) == "complete")
        own = [r for r in report.own if r.chapter == ch]
        opp = [r for r in report.opponent if r.position_key in keys]
        ends = [e for e in report.endpoints if e.chapter == ch]
        abs_rows = own + opp + ends
        endpoints_sorted = sorted(ends, key=_abs_sort_key, reverse=True)
        crit = [{"path": e.path, "fen": e.fen, "eval": eval_json(e.eval),
                 "abs_disadvantage_cp": e.abs_disadvantage_cp, "abs_priority": e.abs_priority}
                for e in endpoints_sorted[:top_endpoints] if _rank(e.abs_priority) > 0]
        out.append({
            "chapter": ch,
            "positions_unique": len(keys),
            "occurrences": occ_of.get(ch, 0),
            "positions_complete": complete,
            "completeness_pct": round(100.0 * complete / len(keys), 1) if keys else 0.0,
            "own_moves": len(own),
            "own_moves_investigate": sum(1 for r in own if _rank(r.priority) >= _rank(th.PRIO_CHECK)),
            "relative_high": sum(1 for r in own if r.priority == th.PRIO_HIGH),
            "relative_urgent": sum(1 for r in own if r.priority == th.PRIO_URGENT),
            "absolute_problems": sum(1 for r in abs_rows if _rank(r.abs_priority) >= _rank(th.PRIO_CHECK)),
            "absolute_high": sum(1 for r in abs_rows if r.abs_priority == th.PRIO_HIGH),
            "absolute_urgent": sum(1 for r in abs_rows if r.abs_priority == th.PRIO_URGENT),
            "mate_findings": (sum(1 for r in own if r.priority == th.PRIO_MATE)
                              + sum(1 for r in abs_rows if r.abs_priority == th.PRIO_MATE)
                              + sum(1 for r in opp for m in r.missing if m.mate_flag)),
            "opponent_positions_with_missing": sum(1 for r in opp if r.missing),
            "missing_opponent_candidates": sum(len(r.missing) for r in opp),
            "critical_endpoints": crit,
        })
    return out


# --- JSON-Export ----------------------------------------------------------------
def _occ_lookup(report) -> dict:
    return {p["position_key"]: p["occurrences"] for p in report.positions}


def _history_of(report, key: str, chapter: str, path: str):
    """(root_fen, history_uci) der Fundstelle (Kapitel + Pfad) einer Stellung."""
    for p in report.positions:
        if p["position_key"] == key:
            for o in p["occurrences"]:
                if o["chapter"] == chapter and o["path"] == path:
                    return p.get("root_fen"), o.get("history_uci", p.get("history_uci"))
            return p.get("root_fen"), p.get("history_uci")
    return None, None


# Analysegrundlage der ENDGÜLTIGEN Bewertung/Priorität einer Zeile
BASIS_MULTIPV = "multipv"            # Kandidat aus der MultiPV-Suche der Stellung
BASIS_ROOT_MOVES = "root_moves"      # gesonderte Suche nur für diesen Zug (root_moves)
BASIS_TERMINAL = "terminal"          # Matt/Patt auf dem Brett, keine Suche
ROLE_CONTROL = "control_only"        # gemeinsame Kontrollsuche: nur zur Gegenprobe, ändert nichts
ROLE_REFERENCE = "supplementary"     # Referenzanalyse: ergänzend, ändert keine Priorität
BASIS_LEGEND = {
    "multipv": "Bewertung aus der MultiPV-Suche der Stellung",
    "root_moves": "Repertoirezug außerhalb der MultiPV-Kandidaten, gesondert per root_moves bewertet",
    "terminal": "Endstellung (Matt/Patt) ohne Suche",
    "control_only": "gemeinsame Kontrollsuche bester Zug + Repertoirezug (root_moves, MultiPV 2); "
                    "nur Gegenprobe, die Priorität stammt aus evaluation_basis",
    "supplementary": "Referenzanalyse (nachträglich); ändert keine Priorität des Laufs",
}


def _search(report, r_same: bool | None = None) -> dict:
    prof = report.profile or {}
    d = {"depth_requested": prof.get("depth"), "multipv_requested": prof.get("multipv"),
         "time_limit_s": prof.get("time_limit_s"), "threads": prof.get("threads"),
         "hash_mb": prof.get("hash_mb"), "clear_hash": prof.get("clear_hash"),
         "mode": "history" if report.history else "position"}
    if r_same is not None:
        d["repertoire_move_in_same_search"] = r_same
    return d


def _own_json(r: th.OwnMoveResult, report, occ) -> dict:
    ctrl = None
    if r.compare_verdict is not None or r.compare_loss_cp is not None:
        ctrl = {"best_move_eval": eval_json(r.compare_best_eval),
                "repertoire_move_eval": eval_json(r.compare_move_eval),
                "loss_cp": r.compare_loss_cp, "verdict": r.compare_verdict, "role": ROLE_CONTROL,
                "conditions": "best move and repertoire move in ONE search (root_moves, MultiPV 2)"}
    root_fen, hist = _history_of(report, r.position_key, r.chapter, r.path)
    basis = BASIS_MULTIPV if r.same_search else BASIS_ROOT_MOVES
    return {
        "position_key": r.position_key, "fen": r.fen, "chapter": r.chapter, "path": r.path,
        "occurrences": occ.get(r.position_key, []), "move_number": r.move_number,
        "mover": r.mover, "repertoire_move": {"uci": r.move_uci, "san": r.move_san},
        "best_move": {"uci": r.best_uci, "san": r.best_san},
        "best_eval": eval_json(r.best_eval), "repertoire_move_eval": eval_json(r.move_eval),
        "candidates": [_cand_json(c) for c in r.candidates],
        "relative_quality": {"loss_cp": r.loss_cp, "verdict": r.verdict, "priority": r.priority},
        "absolute_quality": {"eval_after_move": eval_json(r.move_eval),
                             "disadvantage_cp": r.abs_disadvantage_cp, "priority": r.abs_priority},
        "evaluation_basis": basis,
        "reached_depth": r.reached_depth, "search": _search(report, r.same_search),
        "control_search": ctrl, "complete": r.complete,
        "conflicts": _conflicts(r, report),
        "root_fen": root_fen, "history_uci": hist,
    }


def _conflicts(r, report) -> list:
    from opening_trainer.theory_db import analysis_conflicts
    refs = [x for x in report.reference if x.position_key == r.position_key]
    return analysis_conflicts(r, refs)


def _opp_json(r: th.OpponentResult, report, occ) -> dict:
    multipv_sans = {c.san for c in r.strongest}
    root_fen, hist = _history_of(report, r.position_key, r.chapter, r.path)
    return {
        "position_key": r.position_key, "fen": r.fen, "chapter": r.chapter, "path": r.path,
        "occurrences": occ.get(r.position_key, []), "move_number": r.move_number, "mover": r.mover,
        "strongest": [_cand_json(c) for c in r.strongest],
        "existing_replies": [{"san": s, "eval": eval_json(e),
                              "evaluation_basis": BASIS_MULTIPV if s in multipv_sans else BASIS_ROOT_MOVES}
                             for s, e in r.existing],
        "missing_candidates": [{"move_uci": m.move_uci, "move_san": m.san, "eval": eval_json(m.eval),
                                "pv_san": list(m.pv_san), "diff_cp_for_opponent": m.diff_cp,
                                "forces_mate": m.mate_flag, "priority": m.priority,
                                "note": "investigation candidate, not a confirmed gap"}
                               for m in r.missing],
        "relative_priority": r.priority,
        "absolute_quality": {"eval_best_play": eval_json(r.abs_eval),
                             "disadvantage_cp": r.abs_disadvantage_cp, "priority": r.abs_priority},
        "evaluation_basis": BASIS_MULTIPV if r.strongest else BASIS_TERMINAL,
        "also_in": list(r.also_in),
        "reached_depth": r.reached_depth, "search": _search(report), "complete": r.complete,
        "root_fen": root_fen, "history_uci": hist,
    }


def _end_json(e: th.EndpointResult, report, occ) -> dict:
    root_fen, hist = _history_of(report, e.position_key, e.chapter, e.path)
    return {
        "position_key": e.position_key, "fen": e.fen, "chapter": e.chapter, "path": e.path,
        "occurrences": occ.get(e.position_key, []), "move_number": e.move_number, "to_move": e.mover,
        "eval": eval_json(e.eval), "best_move_san": e.best_san, "pv_san": list(e.pv_san),
        "terminal": e.terminal,
        "absolute_quality": {"disadvantage_cp": e.abs_disadvantage_cp, "priority": e.abs_priority},
        "evaluation_basis": BASIS_TERMINAL if e.terminal else BASIS_MULTIPV,
        "reached_depth": e.reached_depth, "search": _search(report), "complete": e.complete,
        "root_fen": root_fen, "history_uci": hist,
    }


def build_export(report: th.TheoryReport, program_version: str = "", commit: str | None = None,
                 exported_at: str | None = None) -> dict:
    """Vollständiges, versioniertes Export-/Speicherdokument."""
    from opening_trainer.theory import _now_iso
    occ = _occ_lookup(report)
    p = report.progress
    prof = report.profile or {}
    meta = {
        "program": {"name": "Opening Trainer", "version": program_version,
                    "git_commit": commit if commit is not None else git_commit()},
        "analysis_id": report.analysis_id,
        "exported_at": exported_at or _now_iso(),
        "analysis_started_at": report.started_at, "analysis_finished_at": report.finished_at,
        "pgn_sources": list(report.sources),
        "repertoire_color": "white" if report.color == chess.WHITE else "black",
        "chapters": list(report.chapters),
        "engine": {**report.engine_info, "fingerprint": report.engine_id},
        "nnue": (report.engine_info or {}).get("networks", {}),
        "profile_key": report.profile_key, "profile": dict(prof),
        "search": _search(report),
        "compare_same_conditions": report.compare_same_conditions,
        "thresholds": report.thresholds,
        "analysis_mode": "history" if report.history else "position",
        "max_plies": report.max_plies,       # None = ganze Linien; sonst nur bis zu dieser Halbzug-Grenze
        "evaluation_basis_legend": BASIS_LEGEND,
    }
    status = {
        "state": STATE_LABELS.get(report.state, report.state), "state_internal": report.state,
        "is_complete": report.state == th.STATE_DONE,
        "positions_planned": p.total, "positions_complete": p.done,
        "positions_incomplete": p.incomplete, "positions_unchecked": p.remaining,
        "occurrences": report.occurrences,
        "cache_hits": p.from_cache, "runtime_s": round(p.elapsed_s, 1),
        "pgn_validation": report.pgn_validation, "message": report.message,
    }
    return {
        "schema": SCHEMA, "schema_version": SCHEMA_VERSION,
        "metadata": meta, "status": status,
        "chapter_summary": chapter_summary(report),
        "positions": report.positions,
        "own_moves": [_own_json(r, report, occ) for r in report.own],
        "opponent_positions": [_opp_json(r, report, occ) for r in report.opponent],
        "endpoints": [_end_json(e, report, occ) for e in report.endpoints],
        "reference_analyses": [reference_json(x) for x in report.reference],
        "database": db_json(report),
        "database_runs": [db_json(report, x) for x in report.db_runs],
        "revision": revision_json(report),
    }


def dumps(doc: dict) -> str:
    return json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=False)


# --- Wiederladen ------------------------------------------------------------------
class ExportFormatError(ValueError):
    pass


def report_from_export(doc: dict) -> th.TheoryReport:
    """Gespeicherten Bericht wieder öffnen (Ergebnisse identisch; Lauf-Objekte frisch)."""
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise ExportFormatError("kein Theorieanalyse-Bericht")
    if int(doc.get("schema_version", 0)) > SCHEMA_VERSION:
        raise ExportFormatError(f"Berichtformat {doc.get('schema_version')} ist neuer als dieses Programm")
    if int(doc.get("schema_version", 0)) not in READABLE_VERSIONS:
        raise ExportFormatError(f"Berichtformat {doc.get('schema_version')} unbekannt")
    # Migration 1 -> 2: Version 1 hat keinen Datenbankteil und keine Widerspruchsliste
    # (diese ist abgeleitet und wird beim nächsten Export neu berechnet). Nichts sonst ändert sich.
    m, st = doc["metadata"], doc["status"]
    prog = th.Progress(total=st["positions_planned"], done=st["positions_complete"],
                       from_cache=st["cache_hits"], incomplete=st["positions_incomplete"],
                       elapsed_s=float(st["runtime_s"]), state=st["state_internal"])
    rep = th.TheoryReport(
        state=st["state_internal"], progress=prog, message=st.get("message", ""),
        engine_id=m["engine"].get("fingerprint", ""), profile_key=m.get("profile_key", ""),
        color=chess.WHITE if m["repertoire_color"] == "white" else chess.BLACK,
        history=m["analysis_mode"] == "history", analysis_id=m["analysis_id"],
        started_at=m.get("analysis_started_at", ""), finished_at=m.get("analysis_finished_at", ""),
        profile=dict(m.get("profile", {})),
        engine_info={k: v for k, v in m["engine"].items() if k != "fingerprint"},
        thresholds=m.get("thresholds", {}), compare_same_conditions=m.get("compare_same_conditions", True),
        chapters=list(m.get("chapters", [])), occurrences=st.get("occurrences", 0),
        max_plies=m.get("max_plies"),
        positions=list(doc.get("positions", [])), sources=list(m.get("pgn_sources", [])),
        pgn_validation=st.get("pgn_validation", {}))
    for r in doc.get("own_moves", []):
        c = r.get("control_search") or {}
        rep.own.append(th.OwnMoveResult(
            r["chapter"], r["path"], r["move_number"], r["fen"], r["repertoire_move"]["uci"],
            r["repertoire_move"]["san"], r["best_move"]["uci"], r["best_move"]["san"],
            tuple(_cand_from(x) for x in r["candidates"]), eval_from_json(r["repertoire_move_eval"]),
            eval_from_json(r["best_eval"]), r["relative_quality"]["loss_cp"],
            r["relative_quality"]["verdict"], r["reached_depth"], r["complete"],
            r["search"].get("repertoire_move_in_same_search", True), r["relative_quality"]["priority"],
            c.get("loss_cp"), c.get("verdict"), eval_from_json(c.get("best_move_eval")),
            eval_from_json(c.get("repertoire_move_eval")), r["position_key"], r["mover"],
            r["absolute_quality"]["disadvantage_cp"], r["absolute_quality"]["priority"]))
    for r in doc.get("opponent_positions", []):
        rep.opponent.append(th.OpponentResult(
            r["chapter"], r["path"], r["move_number"], r["fen"],
            tuple(_cand_from(x) for x in r["strongest"]),
            tuple((x["san"], eval_from_json(x["eval"])) for x in r["existing_replies"]),
            tuple(th.MissingReply(x["move_uci"], x["move_san"], eval_from_json(x["eval"]),
                                  tuple(x["pv_san"]), x["diff_cp_for_opponent"], x["forces_mate"],
                                  x["priority"]) for x in r["missing_candidates"]),
            r["reached_depth"], r["complete"], r["relative_priority"],
            tuple(r["also_in"]),
            r["position_key"], r["mover"], eval_from_json(r["absolute_quality"]["eval_best_play"]),
            r["absolute_quality"]["disadvantage_cp"], r["absolute_quality"]["priority"]))
    for e in doc.get("endpoints", []):
        rep.endpoints.append(th.EndpointResult(
            e["chapter"], e["path"], e["move_number"], e["fen"], eval_from_json(e["eval"]),
            e["best_move_san"], tuple(e["pv_san"]), e["terminal"], e["reached_depth"], e["complete"],
            e["position_key"], e["to_move"], e["absolute_quality"]["disadvantage_cp"],
            e["absolute_quality"]["priority"]))
    rep.reference = [reference_from_json(x) for x in doc.get("reference_analyses", [])]
    rep.database = db_from_json(doc.get("database"))
    # Migration 2 -> 3: Version 2 hat keine weiteren Datenbankläufe und keinen Revisionsteil.
    rep.db_runs = [db_from_json(x) for x in doc.get("database_runs", []) if x]
    rep.revision = revision_from_json(doc.get("revision"))
    return rep


def load_report(path) -> th.TheoryReport:
    with open(path, encoding="utf-8") as fh:
        try:
            return report_from_export(json.load(fh))
        except (KeyError, TypeError) as exc:
            raise ExportFormatError(f"Bericht unvollständig: {exc}") from exc


# --- Referenzanalyse (Ergebnis-Serialisierung) ------------------------------------
def reference_json(x) -> dict:
    return {
        "position_key": x.position_key, "fen": x.fen, "chapter": x.chapter, "path": x.path,
        "repertoire_move": {"uci": x.move_uci, "san": x.move_san} if x.move_uci else None,
        "analysed_at": x.analysed_at, "profile": dict(x.profile), "engine_fingerprint": x.engine_id,
        "candidates": [_cand_json(c) for c in x.candidates],
        "control_search": ({"best_move_eval": eval_json(x.cmp_best_eval),
                            "repertoire_move_eval": eval_json(x.cmp_move_eval),
                            "loss_cp": x.cmp_loss_cp, "verdict": x.cmp_verdict}
                           if x.cmp_verdict is not None or x.cmp_loss_cp is not None else None),
        "previous": x.previous, "complete": x.complete, "role": ROLE_REFERENCE,
        "analysis_mode": "history" if x.history else "position",
        "root_fen": x.root_fen, "history_uci": list(x.history_uci),
    }


def reference_from_json(d) -> th.ReferenceResult:
    c = d.get("control_search") or {}
    mv = d.get("repertoire_move") or {}
    return th.ReferenceResult(
        d["position_key"], d["fen"], d["chapter"], d["path"], mv.get("uci"), mv.get("san"),
        d["analysed_at"], dict(d["profile"]), d["engine_fingerprint"],
        tuple(_cand_from(x) for x in d["candidates"]), eval_from_json(c.get("best_move_eval")),
        eval_from_json(c.get("repertoire_move_eval")), c.get("loss_cp"), c.get("verdict"),
        d.get("previous") or {}, d["complete"], d.get("analysis_mode") == "history",
        d.get("root_fen", ""), tuple(d.get("history_uci", [])))


# --- Datenbankteil (Auftrag 5) ------------------------------------------------------
SOURCE_LABELS = {"masters": "Lichess Masters Opening Explorer (Meisterpartien am Brett)",
                 "lichess": "Lichess Opening Explorer – Lichess-Spielerpartien (gewertet)"}


def _game_json(g) -> dict:
    from opening_trainer import opening_db as odb
    return {"id": g.id, "source": g.source, "uci": g.uci,
            "white": {"name": g.white.name, "rating": g.white.rating, "title": g.white.title},
            "black": {"name": g.black.name, "rating": g.black.rating, "title": g.black.title},
            "year": g.year, "month": g.month, "winner": g.winner, "result": g.result,
            "pgn_url": g.pgn_url,
            "page_url": None, "event": None,
            "unavailable": ["event (nicht in der API-Antwort; nur in der PGN über pgn_url)",
                            "page_url (Link zur Originalpartie nicht dokumentiert)"]
            + ([] if g.source == odb.SOURCE_MASTERS else ["pgn_url (PGN-Abruf nur für Meisterpartien dokumentiert)"])}


def _db_move_json(report, db, key: str, r, m) -> dict:
    import chess as _c
    from opening_trainer import opening_db as odb
    from opening_trainer.theory_db import engine_eval_for
    ev, basis = engine_eval_for(report, db, key, m.uci)
    return {"uci": m.uci, "san": m.san, "games": m.total, "white": m.white, "draws": m.draws, "black": m.black,
            "frequency": odb.frequency(m.total, r.total),
            "score_white": odb.score(m.white, m.draws, m.black, _c.WHITE),
            "score_black": odb.score(m.white, m.draws, m.black, _c.BLACK),
            "average_rating": m.average_rating, "engine_eval": eval_json(ev), "engine_basis": basis}


def _db_position_json(report, db, key: str, r) -> dict:
    import chess as _c
    from opening_trainer import opening_db as odb
    days = int(db.settings.get("stale_days", 90))
    ok = r.status in (odb.ST_OK, odb.ST_EMPTY)
    return {
        "position_key": key, "fen": r.params.get("fen"), "status": r.status,
        "fetched_at": r.fetched_at, "from_cache": r.from_cache,
        "stale": bool(ok and r.is_stale(days)), "params": dict(r.params),
        "error": None if r.error is None else {"kind": r.error.kind, "message": r.error.message,
                                                "http_status": r.error.http_status},
        "games_total": r.total if ok else None, "white": r.white if ok else None,
        "draws": r.draws if ok else None, "black": r.black if ok else None,
        "score_white": odb.score(r.white, r.draws, r.black, _c.WHITE) if ok else None,
        "score_black": odb.score(r.white, r.draws, r.black, _c.BLACK) if ok else None,
        "returned_games": r.moves_total if ok else None, "list_limited": bool(ok and r.truncated),
        "uncovered_games": r.uncovered_games if ok else None,
        "coverage": r.coverage if ok else None,
        "opening": r.opening,
        "moves": [_db_move_json(report, db, key, r, m) for m in r.moves],
        "reference_games": [_game_json(g) for g in r.top_games],
    }


def _jsonable(x):
    if isinstance(x, ee.Evaluation):
        return eval_json(x)
    if isinstance(x, dict):
        return {k: _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    return x


def db_json(report, db=None) -> dict | None:
    db = report.database if db is None else db
    if db is None:
        return None
    from opening_trainer import opening_db as odb
    from opening_trainer.theory_db import opponent_missing, own_comparison
    return {
        "run_id": db.run_id, "scope": db.scope, "purpose": db.purpose,
        "source": db.source, "source_label": SOURCE_LABELS.get(db.source, db.source),
        "api": odb.HOST, "api_doc": odb.API_DOC,
        "profile": dict(db.profile), "settings": dict(db.settings),
        "started_at": db.started_at, "finished_at": db.finished_at, "state": db.state, "message": db.message,
        "counts": db.counts(),
        "positions": [_db_position_json(report, db, k, r) for k, r in db.results.items()],
        "own_comparisons": [_jsonable(c) for c in (own_comparison(report, db, r) for r in report.own) if c],
        "opponent_missing": [_jsonable(c) for c in (opponent_missing(report, db, r) for r in report.opponent) if c],
        "supplemental": [{"position_key": s.position_key, "fen": s.fen, "move_uci": s.move_uci, "san": s.san,
                          "eval": eval_json(s.eval), "depth": s.depth, "complete": s.complete,
                          "profile": s.profile, "engine_fingerprint": s.engine_id, "analysed_at": s.analysed_at,
                          "reason": s.reason, "basis": s.basis} for s in db.supplemental],
    }


def db_from_json(d):
    if not d:
        return None
    from opening_trainer import opening_db as odb
    from opening_trainer.theory_db import DbAnalysis, SupplementalEval
    db = DbAnalysis(dict(d["profile"]), dict(d["settings"]), d.get("started_at", ""), d.get("finished_at", ""),
                    d.get("state", ""), message=d.get("message", ""), run_id=d.get("run_id", ""),
                    scope=d.get("scope"), purpose=d.get("purpose", "full"))
    for p in d.get("positions", []):
        err = p.get("error")
        ok = p["status"] in (odb.ST_OK, odb.ST_EMPTY)
        db.results[p["position_key"]] = odb.DbResult(
            p["status"], d["source"], db.profile.get("key", ""), dict(p["params"]), p.get("fetched_at"),
            int(p["white"] or 0) if ok else 0, int(p["draws"] or 0) if ok else 0, int(p["black"] or 0) if ok else 0,
            tuple(odb.DbMove(m["uci"], m["san"], m["white"], m["draws"], m["black"], m.get("average_rating"))
                  for m in p.get("moves", [])),
            tuple(odb.RefGame(g["id"], g["source"], g.get("uci"), odb.GamePlayer(**g["white"]),
                              odb.GamePlayer(**g["black"]), g.get("year"), g.get("month"), g.get("winner"))
                  for g in p.get("reference_games", [])),
            p.get("opening"), odb.DbError(err["kind"], err["message"], err.get("http_status")) if err else None,
            bool(p.get("from_cache", False)))
    db.supplemental = [SupplementalEval(s["position_key"], s["fen"], s["move_uci"], s["san"], eval_from_json(s["eval"]),
                                        s["depth"], s["complete"], dict(s["profile"]), s["engine_fingerprint"],
                                        s["analysed_at"], s["reason"], s.get("basis", "db_supplemental_root_moves"))
                       for s in d.get("supplemental", [])]
    return db


# --- Revisionsteil (Auftrag 6) ------------------------------------------------------
def revision_json(report) -> dict:
    """Integrierte Befunde, Lücken, Bearbeitungsstand, Vergleiche, Vorschläge. Die Befunde werden
    aus den (unveränderten) Einzelergebnissen abgeleitet; der Bearbeitungsstand stammt aus
    ``report.revision``."""
    from opening_trainer import revision as rv
    from opening_trainer.theory_db import compare_runs
    state = report.revision or rv.RevisionState()
    findings = rv.build_findings(report, state)
    gaps = rv.repertoire_gaps(report, state)
    runs = ([report.database] if report.database is not None else []) + list(report.db_runs)
    db_cmp = []
    if len(runs) >= 2:
        for p in report.positions:
            c = compare_runs(runs, p["position_key"])
            if c:
                db_cmp.append(c)
    db = report.database
    dbc = db.counts() if db is not None else None
    return {
        "rules": {"tactical_loss_cp": rv.TACTICAL_LOSS_CP, "tactical_material_pawns": rv.TACTICAL_MATERIAL,
                  "priorities": [{"key": k, "label": v[0]} for k, v in rv.PRIORITY_LABELS.items()],
                  "classes": [{"key": k, "label": v[0]} for k, v in rv.CLASSES.items()],
                  "note": "Priorität = höchste Stufe der ausgelösten Regeln (Begründungen in reasons); keine "
                          "Verrechnung von Engine- und Statistikwerten. Fehlt eine Analysegrundlage (Klassen I/J), "
                          "ist die Priorität mindestens »Unzureichende Datenbasis«."},
        "findings": [rv.finding_to_json(f, state) for f in findings],
        "gaps": gaps,
        "remaining_gaps": [g for g in gaps if g["kind"] in ("missing_in_variation", "transposition_without_continuation",
                                                              "not_examined", "end_needs_work")],
        "critical_ends": [g for g in gaps if g["kind"] == "critical_end"],
        "end_marks": state.end_marks,
        "candidate_comparisons": state.comparisons,
        "proposals": state.proposals,
        "confirmed_changes": [p for p in state.proposals if p.get("status") == "bestaetigt"],
        "db_period_comparisons": db_cmp,
        "completeness": {"engine_state": report.state, "engine_complete": report.state == th.STATE_DONE,
                         "database_present": db is not None, "database_counts": dbc,
                         "database_complete": bool(db is not None and dbc["failed"] == 0 and dbc["not_queried"] == 0)},
        "validations": state.validations,
        "final_status": rv.final_status(report, state, findings),
    }


def revision_from_json(d):
    if not d:
        return None
    from opening_trainer import revision as rv
    st = rv.RevisionState()
    for f in d.get("findings", []):
        if f.get("decisions") or f.get("comments") or f.get("status", "offen") != "offen":
            st.findings[f["id"]] = {"status": f.get("status", "offen"), "history": list(f.get("decisions", [])),
                                    "comments": list(f.get("comments", []))}
    st.end_marks = dict(d.get("end_marks", {}))
    st.comparisons = list(d.get("candidate_comparisons", []))
    st.proposals = list(d.get("proposals", []))
    st.validations = list(d.get("validations", []))
    return st


# --- CSV ----------------------------------------------------------------------------
EV_SUFFIXES = ("type", "cp_white", "mate_white", "mate_winner")


def _ev_cols(prefix: str, ev: dict | None) -> dict:
    """Bewertung in vier eindeutige Spalten: Typ, Centibauern (Weiß), Matt (Weiß),
    Gewinner bei Matt (white/black — eindeutig auch bei mate_white = 0)."""
    if ev is None:
        return {f"{prefix}_{k}": "" for k in EV_SUFFIXES}
    if ev["type"] == "mate":
        return {f"{prefix}_type": "mate", f"{prefix}_cp_white": "", f"{prefix}_mate_white": ev["mate_white"],
                f"{prefix}_mate_winner": ev["winner"]}
    return {f"{prefix}_type": "cp", f"{prefix}_cp_white": ev["cp_white"], f"{prefix}_mate_white": "",
            f"{prefix}_mate_winner": ""}


def _b(v) -> str:
    return "true" if v else "false"


def _none(v):
    return "" if v is None else v


OWN_COLUMNS = (["chapter", "path", "move_number", "mover", "position_key", "fen", "occurrences",
                "repertoire_move_san", "repertoire_move_uci", "best_move_san", "best_move_uci"]
               + [f"best_eval_{k}" for k in EV_SUFFIXES]
               + [f"move_eval_{k}" for k in EV_SUFFIXES]
               + ["relative_loss_cp", "relative_verdict", "relative_priority",
                  "absolute_disadvantage_cp", "absolute_priority", "reached_depth",
                  "evaluation_basis", "same_search", "control_loss_cp", "control_verdict", "best_pv_san",
                  "complete", "history_uci"])
OPP_COLUMNS = (["chapter", "path", "move_number", "mover", "position_key", "fen", "occurrences",
                "existing_replies", "missing_candidates", "missing_count", "relative_priority",
                "strongest_san"]
               + [f"best_play_eval_{k}" for k in EV_SUFFIXES]
               + ["absolute_disadvantage_cp", "absolute_priority", "evaluation_basis", "reached_depth",
                  "complete", "history_uci"])
END_COLUMNS = (["chapter", "path", "move_number", "to_move", "position_key", "fen", "occurrences"]
               + [f"eval_{k}" for k in EV_SUFFIXES]
               + ["terminal", "best_move_san", "pv_san", "absolute_disadvantage_cp",
                  "absolute_priority", "evaluation_basis", "reached_depth", "complete", "history_uci"])
SUMMARY_COLUMNS = ["chapter", "positions_unique", "occurrences", "positions_complete",
                   "completeness_pct", "own_moves", "own_moves_investigate", "relative_high",
                   "relative_urgent", "absolute_problems", "absolute_high", "absolute_urgent",
                   "mate_findings", "opponent_positions_with_missing", "missing_opponent_candidates",
                   "critical_endpoints"]


def _ev_short(ev: dict | None) -> str:
    if ev is None:
        return "—"
    if ev["type"] == "mate":
        return f"#{ev['mate_white']}"
    return f"{ev['cp_white'] / 100:+.2f}"


def csv_rows(doc: dict) -> dict[str, tuple[list, list[dict]]]:
    """Tabellen als {dateiname: (spalten, zeilen)}."""
    own = []
    for r in doc["own_moves"]:
        ctrl = r["control_search"] or {}
        best = r["candidates"][0] if r["candidates"] else None
        own.append({
            "chapter": r["chapter"], "path": r["path"], "move_number": r["move_number"],
            "mover": r["mover"], "position_key": r["position_key"], "fen": r["fen"],
            "occurrences": len(r["occurrences"]),
            "repertoire_move_san": r["repertoire_move"]["san"], "repertoire_move_uci": r["repertoire_move"]["uci"],
            "best_move_san": _none(r["best_move"]["san"]), "best_move_uci": _none(r["best_move"]["uci"]),
            **_ev_cols("best_eval", r["best_eval"]), **_ev_cols("move_eval", r["repertoire_move_eval"]),
            "relative_loss_cp": _none(r["relative_quality"]["loss_cp"]),
            "relative_verdict": r["relative_quality"]["verdict"],
            "relative_priority": r["relative_quality"]["priority"],
            "absolute_disadvantage_cp": _none(r["absolute_quality"]["disadvantage_cp"]),
            "absolute_priority": r["absolute_quality"]["priority"],
            "reached_depth": _none(r["reached_depth"]), "evaluation_basis": r["evaluation_basis"],
            "same_search": _b(r["search"].get("repertoire_move_in_same_search")),
            "control_loss_cp": _none(ctrl.get("loss_cp")), "control_verdict": _none(ctrl.get("verdict")),
            "best_pv_san": " ".join(best["pv_san"]) if best else "", "complete": _b(r["complete"]),
            "history_uci": " ".join(r["history_uci"] or [])})
    opp = []
    for r in doc["opponent_positions"]:
        opp.append({
            "chapter": r["chapter"], "path": r["path"], "move_number": r["move_number"],
            "mover": r["mover"], "position_key": r["position_key"], "fen": r["fen"],
            "occurrences": len(r["occurrences"]),
            "existing_replies": " | ".join(f"{x['san']} ({_ev_short(x['eval'])})" for x in r["existing_replies"]),
            "missing_candidates": " | ".join(f"{m['move_san']} ({_ev_short(m['eval'])})"
                                             for m in r["missing_candidates"]),
            "missing_count": len(r["missing_candidates"]), "relative_priority": r["relative_priority"],
            "strongest_san": r["strongest"][0]["move_san"] if r["strongest"] else "",
            **_ev_cols("best_play_eval", r["absolute_quality"]["eval_best_play"]),
            "absolute_disadvantage_cp": _none(r["absolute_quality"]["disadvantage_cp"]),
            "absolute_priority": r["absolute_quality"]["priority"], "evaluation_basis": r["evaluation_basis"],
            "reached_depth": _none(r["reached_depth"]), "complete": _b(r["complete"]),
            "history_uci": " ".join(r["history_uci"] or [])})
    end = []
    for e in doc["endpoints"]:
        end.append({
            "chapter": e["chapter"], "path": e["path"], "move_number": e["move_number"],
            "to_move": e["to_move"], "position_key": e["position_key"], "fen": e["fen"],
            "occurrences": len(e["occurrences"]), **_ev_cols("eval", e["eval"]),
            "terminal": _none(e["terminal"]), "best_move_san": _none(e["best_move_san"]),
            "pv_san": " ".join(e["pv_san"]),
            "absolute_disadvantage_cp": _none(e["absolute_quality"]["disadvantage_cp"]),
            "absolute_priority": e["absolute_quality"]["priority"], "evaluation_basis": e["evaluation_basis"],
            "reached_depth": _none(e["reached_depth"]), "complete": _b(e["complete"]),
            "history_uci": " ".join(e["history_uci"] or [])})
    summ = []
    for c in doc["chapter_summary"]:
        row = {k: c[k] for k in SUMMARY_COLUMNS if k != "critical_endpoints"}
        row["critical_endpoints"] = " | ".join(f"{x['path']} ({_ev_short(x['eval'])}, {x['abs_priority']})"
                                               for x in c["critical_endpoints"])
        summ.append(row)
    meta_rows = [{"key": k, "value": v} for k, v in _flatten(
        {"schema": doc["schema"], "schema_version": doc["schema_version"],
         "metadata": doc["metadata"], "status": doc["status"]}).items()]
    tables = {
        "own_moves.csv": (OWN_COLUMNS, own),
        "opponent_positions.csv": (OPP_COLUMNS, opp),
        "endpoints.csv": (END_COLUMNS, end),
        "chapter_summary.csv": (SUMMARY_COLUMNS, summ),
        "metadata.csv": (["key", "value"], meta_rows),
    }
    if doc.get("database"):
        tables.update(db_csv_rows(doc))
    if doc.get("revision"):
        tables.update(revision_csv_rows(doc))
    return tables


FINDING_COLUMNS = ["id", "fen", "to_move", "chapters", "paths", "occurrences", "classes", "class_labels", "priority",
                   "priority_label", "insufficient_data", "analysis_complete", "status", "status_label",
                   "reasons", "last_decision_at", "last_decision_reason", "comments"]
REASON_COLUMNS = ["finding_id", "class", "priority", "text", "source_kind", "source_chapter", "source_path",
                  "source_move"]
GAP_COLUMNS = ["kind", "position_key", "san", "uci", "priority", "reason", "covered_in", "chapter", "path", "mark"]
LOG_COLUMNS = ["finding_id", "type", "at", "from", "to", "text"]
PROPOSAL_COLUMNS = ["id", "kind", "status", "file", "chapter", "path_uci", "params", "reason", "finding_id",
                    "created_at", "decided_at", "decision_reason"]
CMP_COLUMNS = ["comparison_id", "position_key", "fen", "analysed_at", "depth_requested", "multipv", "threads",
               "hash_mb", "clear_hash", "complete", "move_uci", "san", "sources"] \
              + [f"eval_{k}" for k in EV_SUFFIXES] + ["depth", "seldepth", "pv_san", "move_complete"]
PERIOD_COLUMNS = ["position_key", "move_uci", "san", "run_id", "profile_key", "since", "until", "games", "frequency",
                  "score_mover", "se", "average_rating", "listed", "changes", "overlapping_periods"]


def revision_csv_rows(doc: dict) -> dict:
    r = doc["revision"]
    fr, rr, log = [], [], []
    for f in r["findings"]:
        last = f["decisions"][-1] if f["decisions"] else {}
        fr.append({"id": f["id"], "fen": f["fen"], "to_move": f["to_move"],
                   "chapters": " | ".join(sorted({o["chapter"] for o in f["occurrences"]})),
                   "paths": " | ".join(o["path"] for o in f["occurrences"]), "occurrences": len(f["occurrences"]),
                   "classes": "".join(f["classes"]), "class_labels": " | ".join(f["class_labels"]),
                   "priority": f["priority"], "priority_label": f["priority_label"],
                   "insufficient_data": _b(f["insufficient_data"]), "analysis_complete": _b(f["analysis_complete"]),
                   "status": f["status"], "status_label": f["status_label"],
                   "reasons": " | ".join(x["text"] for x in f["reasons"]), "last_decision_at": last.get("at", ""),
                   "last_decision_reason": last.get("reason", ""),
                   "comments": " | ".join(c["text"] for c in f["comments"])})
        for x in f["reasons"]:
            src = x.get("source") or {}
            rr.append({"finding_id": f["id"], "class": x["cls"], "priority": x["priority"], "text": x["text"],
                       "source_kind": src.get("kind", ""), "source_chapter": src.get("chapter", ""),
                       "source_path": src.get("path", ""), "source_move": src.get("move", "")})
        for d in f["decisions"]:
            log.append({"finding_id": f["id"], "type": "decision", "at": d["at"], "from": d["from"], "to": d["to"],
                        "text": d["reason"]})
        for c in f["comments"]:
            log.append({"finding_id": f["id"], "type": "comment", "at": c["at"], "from": "", "to": "", "text": c["text"]})
    gaps = [{k: _none(g.get(k)) for k in GAP_COLUMNS} for g in r["gaps"]]
    props = [{"id": p["id"], "kind": p["kind"], "status": p["status"], "file": p["file"], "chapter": p["chapter"],
              "path_uci": " ".join(p["path_uci"]), "params": json.dumps(p["params"], ensure_ascii=False),
              "reason": p.get("reason", ""), "finding_id": _none(p.get("finding_id")), "created_at": p["created_at"],
              "decided_at": _none(p.get("decided_at")), "decision_reason": p.get("decision_reason", "")}
             for p in r["proposals"]]
    cmps = []
    for c in r["candidate_comparisons"]:
        pr = c["profile"]
        for x in c["results"]:
            cmps.append({"comparison_id": c["id"], "position_key": c["position_key"], "fen": c["fen"],
                         "analysed_at": c["analysed_at"], "depth_requested": pr.get("depth"), "multipv": c["multipv"],
                         "threads": pr.get("threads"), "hash_mb": pr.get("hash_mb"), "clear_hash": _b(pr.get("clear_hash")),
                         "complete": _b(c["complete"]), "move_uci": x["uci"], "san": x["san"],
                         "sources": " | ".join(x.get("sources", [])), **_ev_cols("eval", x["eval"]),
                         "depth": _none(x["depth"]), "seldepth": _none(x.get("seldepth")),
                         "pv_san": " ".join(x.get("pv_san", [])), "move_complete": _b(x["complete"])})
    per = []
    for c in r["db_period_comparisons"]:
        periods = {x["run_id"]: x for x in c["periods"]}
        for m in c["moves"]:
            for x in m["per_run"]:
                pp = periods[x["run_id"]]
                per.append({"position_key": c["position_key"], "move_uci": m["uci"], "san": m["san"],
                            "run_id": x["run_id"], "profile_key": pp["profile_key"], "since": _none(pp["since"]),
                            "until": _none(pp["until"]), "games": x["games"], "frequency": _pct(x["frequency"]),
                            "score_mover": _pct(x["score_mover"]), "se": _pct(x["se"]),
                            "average_rating": _none(x["average_rating"]), "listed": _b(x["listed"]),
                            "changes": " | ".join(ch["kind"] for ch in m["changes"]),
                            "overlapping_periods": _b(bool(c["overlapping_periods"]))})
    return {"rev_findings.csv": (FINDING_COLUMNS, fr), "rev_reasons.csv": (REASON_COLUMNS, rr),
            "rev_gaps.csv": (GAP_COLUMNS, gaps), "rev_log.csv": (LOG_COLUMNS, log),
            "rev_proposals.csv": (PROPOSAL_COLUMNS, props), "rev_candidate_comparisons.csv": (CMP_COLUMNS, cmps),
            "db_period_comparison.csv": (PERIOD_COLUMNS, per)}


DB_POS_COLUMNS = ["source", "position_key", "fen", "status", "error_kind", "error_message", "fetched_at",
                  "from_cache", "stale", "games_total", "white", "draws", "black", "score_white", "score_black",
                  "returned_games", "list_limited", "moves_returned", "reference_games", "opening_eco", "opening_name",
                  "since", "until", "moves_param", "top_games_param", "speeds", "ratings"]
DB_MOVE_COLUMNS = ["source", "position_key", "fen", "uci", "san", "games", "frequency", "white", "draws", "black",
                   "score_white", "score_black", "average_rating"] + [f"engine_eval_{k}" for k in EV_SUFFIXES] \
                  + ["engine_basis"]
DB_CMP_COLUMNS = ["source", "chapter", "path", "position_key", "repertoire_move", "db_status", "position_games",
                  "repertoire_games", "repertoire_frequency", "repertoire_score_mover", "repertoire_small_sample",
                  "most_played", "most_played_games", "alternatives", "flags", "list_limited"]
DB_MISS_COLUMNS = ["source", "chapter", "path", "position_key", "db_status", "position_games", "san", "uci",
                   "classification", "games", "frequency", "score_opponent", "in_database_list", "small_sample",
                   "engine_diff_cp_for_opponent", "engine_basis"] + [f"engine_eval_{k}" for k in EV_SUFFIXES] \
                  + ["note"]
DB_GAME_COLUMNS = ["source", "position_key", "game_id", "uci", "white_name", "white_title", "white_rating",
                   "black_name", "black_title", "black_rating", "year", "month", "result", "pgn_url", "page_url",
                   "event", "unavailable"]
DB_SUPP_COLUMNS = ["position_key", "fen", "move_uci", "san"] + [f"eval_{k}" for k in EV_SUFFIXES] \
                  + ["depth", "complete", "basis", "reason", "analysed_at", "profile_key", "engine_fingerprint"]


def _pct(x):
    return "" if x is None else round(100 * x, 2)


def db_csv_rows(doc: dict) -> dict:
    d = doc["database"]
    src = d["source"]
    pos, mv, games = [], [], []
    for p in d["positions"]:
        e = p["error"] or {}
        pa = p["params"]
        pos.append({"source": src, "position_key": p["position_key"], "fen": p["fen"], "status": p["status"],
                    "error_kind": e.get("kind", ""), "error_message": e.get("message", ""),
                    "fetched_at": _none(p["fetched_at"]), "from_cache": _b(p["from_cache"]), "stale": _b(p["stale"]),
                    "games_total": _none(p["games_total"]), "white": _none(p["white"]), "draws": _none(p["draws"]),
                    "black": _none(p["black"]), "score_white": _pct(p["score_white"]),
                    "score_black": _pct(p["score_black"]), "returned_games": _none(p["returned_games"]),
                    "list_limited": _b(p["list_limited"]), "moves_returned": len(p["moves"]),
                    "reference_games": len(p["reference_games"]),
                    "opening_eco": (p["opening"] or {}).get("eco", ""), "opening_name": (p["opening"] or {}).get("name", ""),
                    "since": pa.get("since", ""), "until": pa.get("until", ""), "moves_param": pa.get("moves", ""),
                    "top_games_param": pa.get("topGames", ""), "speeds": pa.get("speeds", ""),
                    "ratings": pa.get("ratings", "")})
        for m in p["moves"]:
            mv.append({"source": src, "position_key": p["position_key"], "fen": p["fen"], "uci": m["uci"],
                       "san": m["san"], "games": m["games"], "frequency": _pct(m["frequency"]), "white": m["white"],
                       "draws": m["draws"], "black": m["black"], "score_white": _pct(m["score_white"]),
                       "score_black": _pct(m["score_black"]), "average_rating": _none(m["average_rating"]),
                       **_ev_cols("engine_eval", m["engine_eval"]), "engine_basis": _none(m["engine_basis"])})
        for g in p["reference_games"]:
            games.append({"source": src, "position_key": p["position_key"], "game_id": g["id"], "uci": _none(g["uci"]),
                          "white_name": _none(g["white"]["name"]), "white_title": _none(g["white"]["title"]),
                          "white_rating": _none(g["white"]["rating"]), "black_name": _none(g["black"]["name"]),
                          "black_title": _none(g["black"]["title"]), "black_rating": _none(g["black"]["rating"]),
                          "year": _none(g["year"]), "month": _none(g["month"]), "result": g["result"],
                          "pgn_url": _none(g["pgn_url"]), "page_url": "nicht verfügbar",
                          "event": "nicht verfügbar", "unavailable": " | ".join(g["unavailable"])})
    cmp_rows = []
    for c in d["own_comparisons"]:
        rep_ = c.get("repertoire") or {}
        alts = c.get("alternatives") or []
        most = max(alts + ([rep_] if rep_ else []), key=lambda x: x["games"], default=None)
        cmp_rows.append({"source": src, "chapter": c["chapter"], "path": c["path"], "position_key": c["position_key"],
                         "repertoire_move": c["repertoire_move"], "db_status": c["db_status"],
                         "position_games": _none(c.get("position_games")),
                         "repertoire_games": _none(rep_.get("games")) if rep_ else (0 if c["db_status"] == "ok" else ""),
                         "repertoire_frequency": _pct(rep_.get("frequency")) if rep_ else "",
                         "repertoire_score_mover": _pct(rep_.get("score_mover")) if rep_ else "",
                         "repertoire_small_sample": _b(rep_.get("small_sample")) if rep_ else "",
                         "most_played": most["san"] if most else "", "most_played_games": most["games"] if most else "",
                         "alternatives": " | ".join(f"{a['san']} ({a['games']})" for a in alts),
                         "flags": " | ".join(c.get("flags", [])), "list_limited": _b(c.get("list_limited"))})
    miss = []
    for o in d["opponent_missing"]:
        for m in o["missing"]:
            miss.append({"source": src, "chapter": o["chapter"], "path": o["path"], "position_key": o["position_key"],
                         "db_status": o["db_status"], "position_games": _none(o["position_games"]), "san": m["san"],
                         "uci": m["uci"], "classification": m["classification"], "games": _none(m["games"]),
                         "frequency": _pct(m["frequency"]), "score_opponent": _pct(m["score_opponent"]),
                         "in_database_list": _b(m["in_database_list"]), "small_sample": _b(m["small_sample"]),
                         "engine_diff_cp_for_opponent": _none(m["engine_diff_cp_for_opponent"]),
                         "engine_basis": _none(m["engine_basis"]), **_ev_cols("engine_eval", m["engine_eval"]),
                         "note": m["note"]})
    supp = [{"position_key": s["position_key"], "fen": s["fen"], "move_uci": s["move_uci"], "san": s["san"],
             **_ev_cols("eval", s["eval"]), "depth": _none(s["depth"]), "complete": _b(s["complete"]),
             "basis": s["basis"], "reason": s["reason"], "analysed_at": s["analysed_at"],
             "profile_key": s["profile"].get("key", ""), "engine_fingerprint": s["engine_fingerprint"]}
            for s in d["supplemental"]]
    return {"db_positions.csv": (DB_POS_COLUMNS, pos), "db_moves.csv": (DB_MOVE_COLUMNS, mv),
            "db_comparisons.csv": (DB_CMP_COLUMNS, cmp_rows), "db_missing.csv": (DB_MISS_COLUMNS, miss),
            "db_reference_games.csv": (DB_GAME_COLUMNS, games), "db_supplemental.csv": (DB_SUPP_COLUMNS, supp)}


def _flatten(d, prefix: str = "") -> dict:
    out = {}
    for k, v in d.items():
        key = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict):
            out.update(_flatten(v, key))
        elif isinstance(v, list):
            out[key] = json.dumps(v, ensure_ascii=False)
        else:
            out[key] = "" if v is None else v
    return out


def write_csv_tables(doc: dict, folder) -> list[Path]:
    """CSV-Dateien (UTF-8 mit BOM, Komma, RFC 4180) in ``folder`` schreiben."""
    folder = Path(folder)
    written = []
    for name, (cols, rows) in csv_rows(doc).items():
        p = folder / name
        with open(p, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, extrasaction="raise")
            w.writeheader()
            w.writerows(rows)
        written.append(p)
    return written


# --- Ordner-Export (nie überschreiben) -----------------------------------------------
def unique_path(path) -> Path:
    """``path`` oder – falls vorhanden – ``path (2)``, ``path (3)`` …; überschreibt nie."""
    path = Path(path)
    if not path.exists():
        return path
    stem, suffix = path.stem if path.suffix else path.name, path.suffix
    n = 2
    while True:
        cand = path.with_name(f"{stem} ({n}){suffix}")
        if not cand.exists():
            return cand
        n += 1


def default_name(report: th.TheoryReport) -> str:
    stamp = (report.started_at or "")[:16].replace(":", "-").replace("T", "_") or "ohne-Datum"
    color = "Weiss" if report.color == chess.WHITE else "Schwarz"
    flag = "" if report.state == th.STATE_DONE else "_UNVOLLSTAENDIG"
    return f"Theorieanalyse_{color}_{stamp}{flag}"


def save_report(report: th.TheoryReport, path, program_version: str = "",
                problems: list | None = None) -> Path:
    """Bericht (vollständig ODER unvollständig) als JSON speichern; vorhandene Datei
    wird NIE überschrieben (dann eindeutiger Name). ``problems`` erhält das Ergebnis
    der Schema- und Konsistenzprüfung (leer = in Ordnung)."""
    from opening_trainer.atomic_io import atomic_write_text
    from opening_trainer.export_schema import check_export
    doc = build_export(report, program_version)
    text = dumps(doc)
    if problems is not None:
        problems.extend(check_export(json.loads(text)))
    target = unique_path(path)
    atomic_write_text(target, text)
    return target


def export_folder(report: th.TheoryReport, parent, program_version: str = "",
                  source_paths: dict | None = None, name: str | None = None) -> dict:
    """Legt einen NEUEN Ordner an mit ``bericht.json``, CSV-Tabellen und – falls die
    Quelldateien vorliegen – annotierten PGN-Kopien. Rückgabe: Übersicht der Dateien."""
    import shutil
    from opening_trainer.export_schema import SCHEMA_FILE, check_export, schema_path
    folder = unique_path(Path(parent) / (name or default_name(report)))
    folder.mkdir(parents=True)
    doc = build_export(report, program_version)
    text = dumps(doc)
    (folder / "bericht.json").write_text(text, encoding="utf-8")
    shutil.copyfile(schema_path(), folder / SCHEMA_FILE)            # Schema zum Nachprüfen beilegen
    (folder / "revisionsbericht.md").write_text(revision_markdown(doc), encoding="utf-8")
    files = {"json": folder / "bericht.json", "schema": folder / SCHEMA_FILE, "markdown": folder / "revisionsbericht.md",
             "validation": check_export(json.loads((folder / "bericht.json").read_text(encoding="utf-8"))),
             "csv": write_csv_tables(doc, folder), "pgn": [], "pgn_checks": []}
    if source_paths:
        from opening_trainer.theory_pgn import annotate_pgn_file
        for fname, src in sorted(source_paths.items()):
            out = folder / f"{Path(fname).stem}_annotiert.pgn"
            check = annotate_pgn_file(src, out, report)
            files["pgn"].append(out)
            files["pgn_checks"].append(check)
    files["folder"] = folder
    return files


# --- Menschenlesbarer Revisionsbericht ------------------------------------------------------
def revision_markdown(doc: dict) -> str:
    m, st, r = doc["metadata"], doc["status"], doc.get("revision") or {}
    color = "Weiß" if m["repertoire_color"] == "white" else "Schwarz"
    L = [f"# Revisionsbericht — Repertoire {color}", "",
         f"Analyse {m['analysis_id'][:8]} vom {m['analysis_started_at'][:16].replace('T', ' ')} · Programm "
         f"{m['program']['version']} ({m['program']['git_commit'][:7]}) · Engine {m['engine'].get('name', '')} · "
         f"Profil {m['profile_key']} (Tiefe {m['profile'].get('depth')}, MultiPV {m['profile'].get('multipv')})", ""]
    comp = r.get("completeness", {})
    L += ["## Vollständigkeit", "",
          f"- Engine-Analyse: {st['state']} — {st['positions_complete']}/{st['positions_planned']} Stellungen vollständig, "
          f"{st['positions_incomplete']} unvollständig, {st['positions_unchecked']} ungeprüft",
          f"- Datenbank: " + ("keine Abfrage" if not comp.get("database_present") else
                              f"{doc['database']['state']} — " + ", ".join(f"{k} {v}" for k, v in comp["database_counts"].items())),
          ""]
    fs = r.get("final_status")
    if fs:
        mark = {"erfuellt": "✓ erfüllt", "offen": "✗ offen", "entfaellt": "– entfällt"}
        L += ["## Abschlussstatus (vier getrennte Stufen)", ""]
        for i, key in enumerate(("analysis_complete", "findings_processed", "changes_validated", "finally_revised"), 1):
            e = fs[key]
            L.append(f"{i}. {e['label']}: **{mark.get(e['state'], e['state'])}**"
                     + (f" — {'; '.join(e['reasons'])}" if e["reasons"] and e["state"] != "erfuellt" else ""))
        L.append("")
    if st["state"] != "complete" or (comp.get("database_present") and not comp.get("database_complete")):
        L += ["> **Achtung:** Die Untersuchung ist NICHT vollständig. Fehlende Prüfungen gelten nicht als bestanden.", ""]
    f_rel = [f for f in r.get("findings", []) if f["priority"] not in ("keine",)]
    order = {"matt": 0, "dringend": 1, "hoch": 2, "untersuchen": 3, "datenbasis": 4, "beobachten": 5}
    f_rel.sort(key=lambda f: (order.get(f["priority"], 9), f["occurrences"][0]["chapter"] if f["occurrences"] else ""))
    L += [f"## Befunde ({len(f_rel)} mit Priorität)", "",
          "Priorität = höchste ausgelöste Regel; Klassen A–K siehe unten. Alles sind Untersuchungsanlässe, "
          "keine automatischen Entscheidungen.", ""]
    for f in f_rel:
        o = f["occurrences"][0] if f["occurrences"] else {"chapter": "?", "path": ""}
        L.append(f"### {f['priority_label']} — {o['chapter']} · {o['path'] or '(Start)'}")
        L.append(f"Klassen: {', '.join(f'{c} ({lbl})' for c, lbl in zip(f['classes'], f['class_labels']))} · "
                 f"Status: {f['status_label']}" + ("" if f["analysis_complete"] else " · **Analyse unvollständig**"))
        L += [f"- [{x['cls']} · {x['priority']}] {x['text']}" for x in f["reasons"]]
        for d in f["decisions"]:
            L.append(f"- Entscheidung {d['at'][:16].replace('T', ' ')}: {d['from']} → {d['to']}"
                     + (f" — {d['reason']}" if d["reason"] else ""))
        L += [f"- Kommentar {c['at'][:16].replace('T', ' ')}: {c['text']}" for c in f["comments"]]
        L.append("")
    gaps = r.get("remaining_gaps", [])
    L += [f"## Verbleibende Repertoirelücken ({len(gaps)})", ""]
    L += [f"- {g['kind']}: {g.get('san', '')} {g.get('reason', '')}".rstrip() for g in gaps] or ["- keine"]
    L += ["", f"## Kritische Variantenenden ({len(r.get('critical_ends', []))})", ""]
    L += [f"- {g['chapter']} · {g['path']} (Priorität {g['priority']})" for g in r.get("critical_ends", [])] or ["- keine"]
    L += ["", f"## Kandidatenvergleiche ({len(r.get('candidate_comparisons', []))})", ""]
    for c in r.get("candidate_comparisons", []):
        pr = c["profile"]
        L.append(f"- {c['fen']} · Tiefe {pr.get('depth')}, MultiPV {c['multipv']}, {pr.get('threads')} Thread, Hash "
                 f"{pr.get('hash_mb')} MB, Hash geleert {pr.get('clear_hash')} · "
                 + ("vollständig" if c["complete"] else "UNVOLLSTÄNDIG"))
        for x in c["results"]:
            ev = x["eval"]
            evs = "—" if not ev else (f"#{ev['mate_white']}" if ev["type"] == "mate" else f"{ev['cp_white'] / 100:+.2f}")
            L.append(f"  - {x['san']}: {evs} (Tiefe {x['depth']}; Herkunft {', '.join(x.get('sources', [])) or '—'})")
    L += ["", f"## Änderungsvorschläge ({len(r.get('proposals', []))})", ""]
    for p in r.get("proposals", []):
        from opening_trainer.revision_changes import STATUS_LABELS, describe
        L.append(f"- [{STATUS_LABELS.get(p['status'], (p['status'],))[0]}] {p['chapter']}: {describe(p)}"
                 + (f" — {p['reason']}" if p.get("reason") else ""))
    L += ["", "## Klassen", ""] + [f"- {c['key']}: {c['label']}" for c in r.get("rules", {}).get("classes", [])]
    L += ["", "_Hinweis: Statistische Erfolgsquoten sind kein Beweis für Zugqualität; Prioritäten ordnen die "
          "Durchsicht. Das Programm ändert das Repertoire nicht selbst._", ""]
    return "\n".join(L)
