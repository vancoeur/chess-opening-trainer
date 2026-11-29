"""Auftrag 4 – ergänzende Red-Team-Abnahme: JSON-Schema, Zähler-Konsistenz,
referenzielle Integrität, Matt-Gewinner in CSV, Reproduzierbarkeit historienbezogener
Analysen, Analysegrundlage, vorhandene PGN-Annotationen, doppelte OT-Blöcke,
Wiederherstellung, Export abgebrochener/unvollständiger/fehlgeschlagener Läufe."""
import copy
import csv
import io
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import chess.engine  # noqa: E402
import chess.pgn  # noqa: E402
import pytest  # noqa: E402

from opening_trainer import export_schema as es  # noqa: E402
from opening_trainer import theory as th  # noqa: E402
from opening_trainer import theory_export as tx  # noqa: E402
from opening_trainer import theory_pgn as tp  # noqa: E402
from opening_trainer.engine_analysis import analysis_key  # noqa: E402
from opening_trainer.engine_config import DEFAULT_PROFILES  # noqa: E402
from opening_trainer.pgn_tree_import import import_pgn_text  # noqa: E402
from tests.test_analysis_cache import _epd  # noqa: E402
from tests.test_engine_infra import MultiPVEngine  # noqa: E402
from tests.test_theory_export import EVALS, PGN  # noqa: E402


def _run(text=PGN, history=False, engine=None, profile="theorie", **kw):
    plan = th.build_plan(import_pgn_text(text, "white"), chess.WHITE, history)
    return th.TheoryRunner(plan, engine or MultiPVEngine(EVALS), DEFAULT_PROFILES[profile], "/sf", **kw).run()


def _doc(rep):
    return json.loads(tx.dumps(tx.build_export(rep, "1.6.3", commit="abc")))


class _Boom(MultiPVEngine):
    def __init__(self, after, *a, **k):
        super().__init__(*a, **k)
        self.n, self.after = 0, after

    def analyse(self, *a, **k):
        self.n += 1
        if self.n > self.after:
            raise chess.engine.EngineTerminatedError("Engine abgestürzt")
        return super().analyse(*a, **k)


def _variants():
    state = {"n": 0}
    return {
        "complete": _run(),
        "history": _run(history=True),
        "cancelled": _run(on_progress=lambda p: state.update(n=p.done), should_cancel=lambda: state["n"] >= 4),
        "incomplete": _run(engine=MultiPVEngine(EVALS, depth_reached=8)),
        "failed": _run(engine=_Boom(6, EVALS)),
    }


# --- 1. Schema --------------------------------------------------------------------
def test_schema_file_is_valid_json_schema_2020_12():
    sch = es.load_schema()
    assert sch["$schema"].endswith("2020-12/schema") and sch["properties"]["schema_version"]["const"] == 3
    assert es.load_schema(2)["properties"]["schema_version"]["const"] == 2
    assert es.load_schema(1)["properties"]["schema_version"]["const"] == 1


@pytest.mark.parametrize("name", ["complete", "history", "cancelled", "incomplete", "failed"])
def test_every_export_variant_passes_schema_and_consistency(name):
    doc = _doc(_variants()[name])
    assert es.validate_schema(doc) == []
    assert es.consistency_problems(doc) == []


def test_schema_rejects_tampered_documents():
    good = _doc(_run())
    bad = []
    d = copy.deepcopy(good); del d["status"]["cache_hits"]; bad.append(d)
    d = copy.deepcopy(good); d["own_moves"][0]["relative_quality"]["priority"] = "egal"; bad.append(d)
    d = copy.deepcopy(good); d["own_moves"][0]["repertoire_move"]["uci"] = "e9e4"; bad.append(d)
    d = copy.deepcopy(good); d["endpoints"][-1]["eval"] = {"type": "mate", "mate_white": 0}; bad.append(d)  # ohne winner
    d = copy.deepcopy(good); d["own_moves"][0]["unbekannt"] = 1; bad.append(d)
    d = copy.deepcopy(good); d["schema_version"] = 4; bad.append(d)
    for d in bad:
        assert es.validate_schema(d), "Manipulation nicht erkannt"


def test_validator_refuses_unsupported_keywords():
    with pytest.raises(ValueError):
        es.validate_schema({}, {"type": "object", "dependentRequired": {}})


@pytest.mark.parametrize("name", ["complete", "history", "cancelled", "incomplete", "failed"])
def test_cross_check_with_reference_implementation(name):
    """Unabhängige Gegenprobe mit der Referenzbibliothek jsonschema (Auftrag 5, Punkt 0)."""
    jsonschema = pytest.importorskip("jsonschema")
    v = jsonschema.Draft202012Validator(es.load_schema())
    jsonschema.Draft202012Validator.check_schema(es.load_schema())
    v.validate(_doc(_variants()[name]))


def test_reference_implementation_rejects_the_same_tampering():
    jsonschema = pytest.importorskip("jsonschema")
    v = jsonschema.Draft202012Validator(es.load_schema())
    d = _doc(_run())
    d["endpoints"][-1]["eval"] = {"type": "mate", "mate_white": 0}
    assert list(v.iter_errors(d)) and es.validate_schema(d)


# --- 2. Zähler + Integrität -----------------------------------------------------------
def test_consistency_detects_broken_counters_and_references():
    good = _doc(_run())
    d = copy.deepcopy(good); d["status"]["positions_complete"] -= 1
    assert es.consistency_problems(d)
    d = copy.deepcopy(good); d["own_moves"][0]["position_key"] = "gibt es nicht"
    assert any("unbekannte" in x for x in es.consistency_problems(d))
    d = copy.deepcopy(good); d["positions"][0]["status"] = "unchecked"
    assert es.consistency_problems(d)
    d = copy.deepcopy(good); d["own_moves"].append(copy.deepcopy(d["own_moves"][0]))
    assert any("own_moves" in x for x in es.consistency_problems(d))
    d = copy.deepcopy(good); d["chapter_summary"][0]["positions_unique"] += 1
    assert any("chapter_summary" in x for x in es.consistency_problems(d))
    d = copy.deepcopy(good); d["status"]["state"] = "complete"; d["status"]["positions_unchecked"] = 1
    assert es.consistency_problems(d)


def test_cancel_during_additional_search_rolls_back_the_position():
    """Mangel (nachgewiesen an d6e05ed): Abbruch während der root_moves-Zusatzsuche ließ eine
    UNVOLLSTÄNDIGE Zeile zurück, die Stellung zählte aber als »vollständig«."""
    n = {"root": 0}

    class E(MultiPVEngine):
        def analyse(self, board, limit, root_moves=None, multipv=None, **kw):
            if root_moves and len(root_moves) == 1:
                n["root"] += 1
                self.depth_reached = 3
            return super().analyse(board, limit, root_moves=root_moves, multipv=multipv, **kw)

    rep = _run(text='[Event "A"]\n\n1. e4 e5 2. a3 (2. h3) *\n', engine=E({}), profile="schnell",
               should_cancel=lambda: n["root"] >= 1)
    doc = _doc(rep)
    assert rep.state == th.STATE_CANCELLED and rep.own == [] and rep.progress.done == 0
    assert es.consistency_problems(doc) == []


def test_incomplete_additional_search_makes_the_position_incomplete():
    class E(MultiPVEngine):
        def analyse(self, board, limit, root_moves=None, multipv=None, **kw):
            self.depth_reached = 3 if (root_moves and len(root_moves) == 1) else None
            return super().analyse(board, limit, root_moves=root_moves, multipv=multipv, **kw)

    rep = _run(text='[Event "A"]\n\n1. e4 e5 2. a3 *\n', engine=E({}), profile="schnell")
    doc = _doc(rep)
    assert rep.state == th.STATE_DONE_PARTIAL and doc["status"]["state"] == "incomplete"
    assert es.consistency_problems(doc) == []


# --- 3. Matt-Gewinner in CSV ----------------------------------------------------------------
def test_csv_has_unique_winner_for_mate_zero(tmp_path):
    rep = _run()
    tx.write_csv_tables(_doc(rep), tmp_path)
    rows = list(csv.DictReader(open(tmp_path / "endpoints.csv", encoding="utf-8-sig")))
    mate = next(r for r in rows if r["terminal"] == "checkmate")
    assert mate["eval_mate_white"] == "0" and mate["eval_mate_winner"] == "white"
    cp = next(r for r in rows if r["eval_type"] == "cp")
    assert cp["eval_mate_winner"] == ""
    black_mates = tx._ev_cols("x", tx.eval_json(th.ee.Evaluation(-chess.engine.MateGiven)))
    assert black_mates["x_mate_winner"] == "black" and black_mates["x_mate_white"] == 0


# --- 4. Historienbezogene Reproduzierbarkeit ------------------------------------------------
def test_history_positions_are_reproducible_from_exported_fields():
    doc = _doc(_run(history=True))
    for p in doc["positions"]:
        b = chess.Board(p["root_fen"])
        for u in p["history_uci"]:
            b.push_uci(u)
        assert b.fen() == p["fen"]
        assert analysis_key(b, True) == p["position_key"]
        assert p["position_key"].endswith("hist:" + p["history_hash"][:16])
        assert th.history_hash(p["root_fen"], p["history_uci"]) == p["history_hash"]
        for o in p["occurrences"]:
            assert o["history_uci"] == p["history_uci"]               # historienbezogen: genau ein Weg
    for r in doc["own_moves"]:
        assert r["history_uci"] is not None and r["root_fen"]


def test_position_mode_keeps_every_occurrence_history():
    doc = _doc(_run())
    multi = [p for p in doc["positions"] if len(p["occurrences"]) > 1]
    assert any(len({tuple(o["history_uci"]) for o in p["occurrences"]}) > 1 for p in multi)   # Zugumstellung


def test_reference_analysis_in_history_mode_uses_the_move_history():
    rep = _run(history=True)
    row = next(r for r in rep.own if r.move_san == "Nf3" and r.chapter == "Alapin")
    pos = next(p for p in rep.positions if p["position_key"] == row.position_key)
    eng = MultiPVEngine(EVALS)
    ref = th.reference_analysis(eng, row, DEFAULT_PROFILES["referenz"], "/sf", history=True,
                                board=th.board_for(pos, row.fen))
    assert ref.history and ref.history_uci == tuple(pos["history_uci"]) and max(eng.stacks) > 0
    rep.reference.append(ref)
    d = _doc(rep)
    assert d["reference_analyses"][0]["analysis_mode"] == "history"
    assert es.check_export(d) == []


# --- 5. Analysegrundlage ------------------------------------------------------------------------
def test_evaluation_basis_is_explicit(tmp_path):
    rep = _run()
    rep.reference.append(th.reference_analysis(MultiPVEngine(EVALS), rep.own[0], DEFAULT_PROFILES["referenz"]))
    doc = _doc(rep)
    bases = {r["evaluation_basis"] for r in doc["own_moves"]}
    assert bases <= {"multipv", "root_moves"} and "root_moves" in bases
    nf3 = next(r for r in doc["own_moves"] if r["repertoire_move"]["san"] == "Nf3" and r["chapter"] == "Alapin")
    assert nf3["evaluation_basis"] == "root_moves" and nf3["control_search"]["role"] == "control_only"
    assert doc["reference_analyses"][0]["role"] == "supplementary"
    assert {e["evaluation_basis"] for e in doc["endpoints"]} == {"multipv", "terminal"}
    assert set(doc["metadata"]["evaluation_basis_legend"]) >= {"multipv", "root_moves", "control_only", "supplementary"}
    tx.write_csv_tables(doc, tmp_path)
    rows = list(csv.DictReader(open(tmp_path / "own_moves.csv", encoding="utf-8-sig")))
    assert {r["evaluation_basis"] for r in rows} == bases


# --- 6./7. PGN: vorhandene Annotationen, keine doppelten Blöcke ---------------------------------
FOREIGN = '[Event "Z"]\n\n1. e4 {[%eval 0.17] [%depth 30] Lichess-Analyse} e5 {[%clk 0:05:00]} 2. Nf3 *\n'


def test_existing_eval_annotations_are_kept_and_ours_are_distinguishable():
    rep = _run(text=FOREIGN, engine=MultiPVEngine({_epd("e2e4"): (55, None)}), profile="schnell")
    stats = {}
    txt, _ = tp.annotate_text(FOREIGN, rep, stats)
    g = chess.pgn.read_game(io.StringIO(txt))
    n1 = g.next()
    assert n1.comment.startswith("[%eval 0.17] [%depth 30] Lichess-Analyse")     # unverändert, vorne
    assert "[%ot_eval" in n1.comment and "[%ot_depth" in n1.comment
    assert n1.comment.count("[%eval") == 1                                     # kein zweites Standard-eval
    assert n1.eval().white().score() == 17                                     # Leser bekommen die fremde Angabe
    assert "[%clk 0:05:00]" in n1.next().comment                               # andere Befehle bleiben
    assert stats["foreign_eval_comments"] == 1
    assert tp.compare_trees(FOREIGN, txt)["identical"]


def test_reexport_replaces_old_blocks_and_is_idempotent():
    rep = _run()
    once, _ = tp.annotate_text(PGN, rep)
    stats = {}
    twice, _ = tp.annotate_text(once, rep, stats)
    assert twice == once and stats["replaced_old_blocks"] > 0
    rep2 = _run(engine=MultiPVEngine({**EVALS, _epd("e2e4"): (99, None)}))
    other, _ = tp.annotate_text(once, rep2)                                     # anderer Lauf
    for node in tp._walk(chess.pgn.read_game(io.StringIO(other))):
        assert tp.count_blocks(node.comment) <= 1
    assert rep2.analysis_id[:8] in other and rep.analysis_id[:8] not in other
    assert tp.compare_trees(PGN, other)["identical"]


def test_old_format_blocks_are_recognised():
    old = '[Event "A"]\n\n1. e4 {Idee\nOT-Analyse: alt [%eval 0.10]} e5 *\n'
    rep = _run(text=old, profile="schnell")
    txt, _ = tp.annotate_text(old, rep)
    c = chess.pgn.read_game(io.StringIO(txt)).next().comment
    assert c.startswith("Idee") and "alt" not in c and tp.count_blocks(c) == 1


# --- 8. Wiederherstellung -------------------------------------------------------------------------
def test_full_restore_including_reference_and_metadata():
    rep = _run(text=PGN + '\n[Event "Ende"]\n\n1. e4 e5 2. Nf3 *\n')   # Stellung ist Ende UND Gegnerstellung
    rep.reference.append(th.reference_analysis(MultiPVEngine(EVALS), rep.own[3], DEFAULT_PROFILES["referenz"]))
    rep.sources = [{"file": "x.pgn", "path": "/x.pgn", "sha256": "0" * 64}]
    back = tx.report_from_export(_doc(rep))
    for f in ("own", "opponent", "endpoints", "reference", "positions", "chapters", "sources", "thresholds",
              "profile", "engine_info", "engine_id", "analysis_id", "started_at", "finished_at", "state",
              "color", "history", "occurrences", "compare_same_conditions", "profile_key"):
        assert getattr(back, f) == getattr(rep, f), f
    for f in ("total", "done", "from_cache", "incomplete", "state"):
        assert getattr(back.progress, f) == getattr(rep.progress, f), f


@pytest.mark.parametrize("name", ["cancelled", "incomplete", "failed", "history"])
def test_restore_of_every_state(name):
    rep = _variants()[name]
    doc = _doc(rep)
    back = tx.report_from_export(doc)
    assert back.state == rep.state and back.own == rep.own and back.endpoints == rep.endpoints
    assert tx.build_export(back, "1.6.3", commit="abc", exported_at=doc["metadata"]["exported_at"]) == doc


# --- 9. Export abgebrochener/unvollständiger/fehlgeschlagener Läufe --------------------------------
def test_export_of_unfinished_runs_is_marked(tmp_path):
    v = _variants()
    expect = {"cancelled": "cancelled", "incomplete": "incomplete", "failed": "failed"}
    for name, label in expect.items():
        res = tx.export_folder(v[name], tmp_path, "1.6.3")
        doc = json.loads(res["json"].read_text(encoding="utf-8"))
        assert doc["status"]["state"] == label and doc["status"]["is_complete"] is False
        assert res["validation"] == [] and "_UNVOLLSTAENDIG" in res["folder"].name
        assert (res["folder"] / es.SCHEMA_FILE).exists()
    failed = json.loads(tx.export_folder(v["failed"], tmp_path)["json"].read_text())
    assert "Engine abgestürzt" in failed["status"]["message"]


def test_every_csv_column_is_documented():
    from pathlib import Path
    doc = (Path(__file__).parent.parent / "docs" / "EXPORT_FORMAT.md").read_text(encoding="utf-8")
    cols = set(tx.OWN_COLUMNS) | set(tx.OPP_COLUMNS) | set(tx.END_COLUMNS) | set(tx.SUMMARY_COLUMNS)
    cols |= set(tx.DB_POS_COLUMNS) | set(tx.DB_MOVE_COLUMNS) | set(tx.DB_CMP_COLUMNS) \
        | set(tx.DB_MISS_COLUMNS) | set(tx.DB_GAME_COLUMNS) | set(tx.DB_SUPP_COLUMNS)
    cols |= set(tx.FINDING_COLUMNS) | set(tx.REASON_COLUMNS) | set(tx.GAP_COLUMNS) | set(tx.LOG_COLUMNS) \
        | set(tx.PROPOSAL_COLUMNS) | set(tx.CMP_COLUMNS) | set(tx.PERIOD_COLUMNS)
    missing = sorted(c for c in cols if c not in doc)
    assert missing == []


def test_git_commit_from_source_ignores_stale_build_stamp(tmp_path, monkeypatch):
    import subprocess
    from pathlib import Path
    stamp = Path(tx.__file__).parent / "data" / "build_info.json"
    old = stamp.read_text() if stamp.exists() else None
    try:
        stamp.write_text('{"git_commit": "veraltet"}')
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=Path(tx.__file__).parent,
                              capture_output=True, text=True).stdout.strip()
        assert tx.git_commit().startswith(head) and "veraltet" not in tx.git_commit()
        import sys
        monkeypatch.setattr(sys, "frozen", True, raising=False)        # wie im App-Paket
        assert tx.git_commit() == "veraltet"
    finally:
        if old is None:
            stamp.unlink()
        else:
            stamp.write_text(old)


# --- Auftrag 5: Rückwärtskompatibilität (Schema 1 -> 2) ----------------------------------------
def test_version_1_report_opens_validates_and_is_not_modified(tmp_path):
    from pathlib import Path
    src = Path(__file__).parent.parent / "docs" / "beispiel_export_auftrag4" / "Theorieanalyse_Beispiel" / "bericht.json"
    raw = src.read_bytes()
    doc = json.loads(raw)
    assert doc["schema_version"] == 1
    assert es.check_export(doc) == []                                  # gegen Schema 1 geprüft
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.Draft202012Validator(es.load_schema(1)).validate(doc)
    rep = tx.report_from_export(doc)
    assert rep.database is None and len(rep.own) == len(doc["own_moves"])
    new = tx.build_export(rep, "1.6.3", commit="x")                       # Migration: neues Dokument, Version 2
    assert new["schema_version"] == 3 and new["database"] is None
    assert es.check_export(json.loads(tx.dumps(new))) == []
    for k in ("own_moves", "opponent_positions", "endpoints"):
        old_rows = [{f: v for f, v in r.items() if f != "conflicts"} for r in doc[k]]
        new_rows = [{f: v for f, v in r.items() if f != "conflicts"} for r in new[k]]
        assert old_rows == new_rows, k                                  # Engine-Ergebnisse unverändert
    saved = tx.save_report(rep, tmp_path / "neu.json")
    assert src.read_bytes() == raw and saved.exists()                   # Original nie verändert
