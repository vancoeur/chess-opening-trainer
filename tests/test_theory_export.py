"""Auftrag 4: absolute Stellungsqualität, JSON-/CSV-Export, annotierter PGN-Export
(Rückimport), Kapitelzusammenfassung, Speichern ohne Überschreiben, Referenzanalyse.
Ersatz-Engine (deterministisch); echte Engine: test_theory_export_real.py."""
import csv
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import chess.engine  # noqa: E402
import chess.pgn  # noqa: E402
import pytest  # noqa: E402

from opening_trainer import engine_eval as ee  # noqa: E402
from opening_trainer import theory as th  # noqa: E402
from opening_trainer import theory_export as tx  # noqa: E402
from opening_trainer import theory_pgn as tp  # noqa: E402
from opening_trainer.engine_config import DEFAULT_PROFILES  # noqa: E402
from opening_trainer.pgn_tree_import import import_pgn_text  # noqa: E402
from tests.test_analysis_cache import _epd  # noqa: E402
from tests.test_engine_infra import MultiPVEngine  # noqa: E402

ALAPIN = ("e2e4", "c7c5", "c2c3", "d7d5", "e4d5", "d8d5", "d2d4", "c8g4")
PGN = ('[Event "Italienisch"]\n[ChapterName "Italienisch"]\n\n'
       '{Einleitung} 1. e4 {Königsbauer} e5 2. Nf3! Nc6 3. Bc4 (3. Bb5 {Spanisch} a6 $6 (3... Nf6 4. O-O)) '
       '3... Bc5 $1 (3... Nf6 4. Ng5 d5 5. exd5 Na5) 4. c3 *\n\n'
       '[Event "Zugumstellung"]\n\n1. e4 e5 2. Bc4 Nc6 3. Nf3 Bc5 4. c3 *\n\n'
       '[Event "Alapin"]\n\n1. e4 c5 2. c3 d5 3. exd5 Qxd5 4. d4 Bg4 5. Nf3 *\n\n'
       '[Event "Matt"]\n\n1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7# *\n')
EVALS = {_epd(*ALAPIN, "d1g4"): (451, None), _epd(*ALAPIN, "g1f3"): (-17, None),
         _epd("e2e4", "e7e5", "g1f3", "b8c6", "f1b5"): (-130, None)}


def _run(text=PGN, color=chess.WHITE, evals=EVALS, **kw):
    plan = th.build_plan(import_pgn_text(text, "white" if color == chess.WHITE else "black"), color)
    eng = MultiPVEngine(evals)
    return th.TheoryRunner(plan, eng, DEFAULT_PROFILES["theorie"], "/sf", **kw).run(), eng


# --- Abschnitt 2: getrennte Prüfprioritäten --------------------------------------
@pytest.mark.parametrize("cp,prio", [(-49, th.PRIO_NONE), (-50, th.PRIO_CHECK), (-99, th.PRIO_CHECK),
                                     (-100, th.PRIO_HIGH), (-149, th.PRIO_HIGH), (-150, th.PRIO_URGENT),
                                     (300, th.PRIO_NONE), (0, th.PRIO_NONE)])
def test_absolute_thresholds_white_view(cp, prio):
    assert th.AbsThresholds().priority(ee.Evaluation.cp(cp), chess.WHITE) == prio


def test_absolute_thresholds_black_view_and_mate():
    a = th.AbsThresholds()
    assert a.priority(ee.Evaluation.cp(160), chess.BLACK) == th.PRIO_URGENT      # Weiß +1.60 = Schwarz -1.60
    assert a.disadvantage(ee.Evaluation.cp(160), chess.BLACK) == 160
    assert a.priority(ee.Evaluation.mate_in(-3), chess.WHITE) == th.PRIO_MATE   # Schwarz setzt matt
    assert a.priority(ee.Evaluation.mate_in(3), chess.WHITE) == th.PRIO_NONE    # wir setzen matt
    assert a.priority(ee.Evaluation(-chess.engine.MateGiven), chess.WHITE) == th.PRIO_MATE
    assert a.priority(None, chess.WHITE) == th.PRIO_NONE


def test_relative_and_absolute_priorities_are_independent():
    rep, _ = _run()
    nf3 = next(r for r in rep.own if r.move_san == "Nf3" and r.chapter == "Alapin")
    assert nf3.priority == th.PRIO_URGENT and nf3.abs_priority == th.PRIO_NONE   # -0.17: Stellung ok
    bb5 = next(r for r in rep.own if r.move_san == "Bb5")
    assert bb5.abs_disadvantage_cp == 130 and bb5.abs_priority == th.PRIO_HIGH
    assert all(r.position_key and r.mover == "white" for r in rep.own)


def test_absolute_quality_applies_to_endpoints_and_opponent_positions():
    # Variantenende nach 4.c3 (Schwarz am Zug): Schwarz' bester Zug ...Nf6 ergibt -2.00 für Weiß
    end_moves = ("e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5", "c2c3", "g8f6")
    rep, _ = _run(evals={**EVALS, _epd(*end_moves): (-200, None)})
    c3 = next(e for e in rep.endpoints if e.path.endswith("4.c3") and e.chapter == "Italienisch")
    assert c3.mover == "black" and c3.best_san == "Nf6"
    assert c3.abs_disadvantage_cp == 200 and c3.abs_priority == th.PRIO_URGENT
    mate = next(e for e in rep.endpoints if e.terminal == "checkmate")
    assert mate.abs_priority == th.PRIO_NONE                      # Schwarz ist matt: kein Problem für Weiß
    assert all(o.abs_priority in th.PRIO_RANK for o in rep.opponent)


def test_absolute_thresholds_are_configurable_and_persisted(tmp_path):
    s = th.ThresholdSettings(th.Thresholds(10, 20, 40), th.AbsThresholds(20, 40, 80))
    s.save(tmp_path / "t.json")
    s2 = th.ThresholdSettings.load(tmp_path / "t.json")
    assert s2 == s
    rep, _ = _run(abs_thresholds=s2.absolute, thresholds=s2.relative)
    assert rep.thresholds == {"relative": s.to_dict()["relative"], "absolute": s.to_dict()["absolute"]}
    assert th.ThresholdSettings.from_dict({"absolute": {"investigate": 90, "high": 10, "urgent": 5}}).absolute \
        == th.AbsThresholds()                                       # unsinnige Reihenfolge -> Standard
    assert th.ThresholdSettings.load(tmp_path / "fehlt.json") == th.ThresholdSettings()


# --- Abschnitt 3: JSON ----------------------------------------------------------------
def test_json_has_all_required_metadata_and_roundtrips(tmp_path):
    rep, _ = _run()
    rep.sources = tx.source_entries([tmp_path / "x.pgn"])
    rep.pgn_validation = {"released": True, "issues": 0}
    doc = tx.build_export(rep, "1.6.3", commit="abc123")
    m, st = doc["metadata"], doc["status"]
    assert doc["schema"] == tx.SCHEMA and doc["schema_version"] == 3
    assert m["program"] == {"name": "Opening Trainer", "version": "1.6.3", "git_commit": "abc123"}
    for k in ("analysis_id", "exported_at", "analysis_started_at", "analysis_finished_at", "pgn_sources",
              "repertoire_color", "chapters", "engine", "nnue", "profile", "search", "thresholds",
              "analysis_mode"):
        assert k in m, k
    assert m["engine"]["fingerprint"] == rep.engine_id and m["analysis_mode"] == "position"
    assert m["profile"]["depth"] == 22 and m["thresholds"]["absolute"]["urgent"] == 150
    for k in ("state", "positions_planned", "positions_complete", "positions_incomplete",
              "positions_unchecked", "cache_hits", "runtime_s", "pgn_validation"):
        assert k in st, k
    assert st["state"] == "complete" and st["is_complete"] is True
    own = doc["own_moves"][0]
    for k in ("position_key", "fen", "chapter", "occurrences", "path", "move_number", "mover",
              "repertoire_move", "best_move", "candidates", "relative_quality", "absolute_quality",
              "reached_depth", "search", "control_search", "complete"):
        assert k in own, k
    c = own["candidates"][0]
    assert c["pv_uci"] and c["pv_san"] and c["eval"]["type"] in ("cp", "mate")
    text = json.dumps(doc)                                          # serialisierbar
    back = tx.report_from_export(json.loads(text))
    assert tx.build_export(back, "1.6.3", commit="abc123", exported_at=m["exported_at"]) == doc


def test_json_mate_is_its_own_type():
    assert tx.eval_json(ee.Evaluation.mate_in(-3)) == {"type": "mate", "mate_white": -3, "winner": "black"}
    assert tx.eval_json(ee.Evaluation.cp(35)) == {"type": "cp", "cp_white": 35}
    given = tx.eval_json(ee.Evaluation(-chess.engine.MateGiven))
    assert given == {"type": "mate", "mate_white": 0, "winner": "black"}
    for ev in (ee.Evaluation.mate_in(5), ee.Evaluation.cp(-12), ee.Evaluation(chess.engine.MateGiven)):
        assert tx.eval_from_json(tx.eval_json(ev)) == ev


def test_transpositions_list_all_occurrences():
    rep, _ = _run()
    doc = tx.build_export(rep, commit="x")
    multi = [p for p in doc["positions"] if len(p["occurrences"]) > 1]
    assert multi and {o["chapter"] for p in multi for o in p["occurrences"]} >= {"Italienisch", "Zugumstellung"}
    own = [r for r in doc["own_moves"] if len(r["occurrences"]) > 1]
    assert own


def test_cancelled_report_is_marked_incomplete():
    state = {"n": 0}
    rep, _ = _run(on_progress=lambda p: state.update(n=p.done), should_cancel=lambda: state["n"] >= 3)
    doc = tx.build_export(rep, commit="x")
    assert doc["status"]["state"] == "cancelled" and doc["status"]["is_complete"] is False
    assert doc["status"]["positions_unchecked"] > 0
    assert any(p["status"] == "unchecked" for p in doc["positions"])
    assert tx.default_name(rep).endswith("_UNVOLLSTAENDIG")


def test_unknown_schema_is_rejected():
    with pytest.raises(tx.ExportFormatError):
        tx.report_from_export({"schema": "anders"})
    with pytest.raises(tx.ExportFormatError):
        tx.report_from_export({"schema": tx.SCHEMA, "schema_version": 99})


# --- Abschnitt 4: CSV -------------------------------------------------------------------
def test_csv_tables_utf8_with_documented_columns(tmp_path):
    rep, _ = _run()
    doc = tx.build_export(rep, commit="x")
    files = tx.write_csv_tables(doc, tmp_path)
    assert {f.name for f in files} >= {"own_moves.csv", "opponent_positions.csv", "endpoints.csv",
                                       "chapter_summary.csv", "metadata.csv"}
    with open(tmp_path / "own_moves.csv", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert list(rows[0].keys()) == tx.OWN_COLUMNS
    nf3 = next(r for r in rows if r["repertoire_move_san"] == "Nf3" and r["chapter"] == "Alapin")
    assert nf3["relative_priority"] == "dringend" and nf3["absolute_priority"] == "keine"
    assert nf3["move_eval_type"] == "cp" and nf3["move_eval_cp_white"] == "-17" and nf3["move_eval_mate_white"] == ""
    assert nf3["complete"] == "true"
    with open(tmp_path / "endpoints.csv", encoding="utf-8-sig", newline="") as fh:
        ends = list(csv.DictReader(fh))
    mate = next(r for r in ends if r["terminal"] == "checkmate")
    assert mate["eval_type"] == "mate" and mate["eval_cp_white"] == ""
    with open(tmp_path / "chapter_summary.csv", encoding="utf-8-sig", newline="") as fh:
        assert any(r["chapter"] == "Italienisch" for r in csv.DictReader(fh))
    raw = (tmp_path / "metadata.csv").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and "Königsbauer".encode() not in raw   # UTF-8 (BOM)


# --- Abschnitt 5: annotierte PGN ----------------------------------------------------------
def test_annotated_pgn_roundtrip_keeps_tree_comments_nags(tmp_path):
    rep, _ = _run()
    src = tmp_path / "rep.pgn"
    src.write_text(PGN, encoding="utf-8")
    before = src.read_bytes()
    check = tp.annotate_pgn_file(src, tmp_path / "out.pgn", rep)
    assert check["identical"], check["differences"]
    assert check["source_unchanged"] and src.read_bytes() == before
    assert check["chapters"] == 4 and check["annotated_positions"] > 10
    text = (tmp_path / "out.pgn").read_text(encoding="utf-8")
    assert "[%eval" in text and "[%depth 22]" in text and "Königsbauer" in text and "$6" in text
    assert "Repertoirezug Nf3" in text and "dringend" in text
    # Standard-Leser versteht die Bewertungen
    g = chess.pgn.read_game(open(tmp_path / "out.pgn", encoding="utf-8"))
    assert g.next().eval() is not None
    # keine neuen Züge: Knotenzahl je Kapitel gleich
    def count(n):
        return 1 + sum(count(v) for v in n.variations)
    import io
    orig = chess.pgn.read_game(io.StringIO(PGN))
    assert count(orig) == count(g)


def test_annotated_pgn_marks_missing_candidates_and_never_overwrites(tmp_path):
    rep, _ = _run(evals={**EVALS, _epd("e2e4", "e7e5", "g1f3", "d7d6"): (-90, None)},
                  thresholds=th.Thresholds(1, 2, 3))
    src = tmp_path / "rep.pgn"
    src.write_text(PGN, encoding="utf-8")
    out = tmp_path / "out.pgn"
    out.write_text("ALT", encoding="utf-8")
    check = tp.annotate_pgn_file(src, out, rep)
    assert out.read_text() == "ALT" and check["output"].endswith("out (2).pgn")
    text = open(check["output"], encoding="utf-8").read()
    assert "Untersuchungskandidaten des Gegners" in text and "keine festgestellte Lücke" in text


def test_strip_annotation_only_removes_own_block():
    assert tp.strip_annotation("Idee\nOT-Analyse: x [%eval 0.1]") == "Idee"
    assert tp.strip_annotation("OT-Analyse: x") == ""
    assert tp.strip_annotation("[%eval 0.3] eigener Kommentar") == "[%eval 0.3] eigener Kommentar"


def test_compare_trees_detects_changes():
    other = PGN.replace("4. c3 *", "4. d3 *", 1)
    assert tp.compare_trees(PGN, other)["identical"] is False


def test_black_repertoire_root_comment_and_eval(tmp_path):
    text = '[Event "Caro"]\n\n1. e4 c6 2. d4 d5 *\n'
    rep, _ = _run(text=text, color=chess.BLACK, evals={})
    annotated, n = tp.annotate_text(text, rep)
    assert n >= 3 and tp.compare_trees(text, annotated)["identical"]


# --- Abschnitt 6: Kapitelzusammenfassung --------------------------------------------------------
def test_chapter_summary_separates_unique_positions_and_occurrences():
    rep, _ = _run()
    summ = {c["chapter"]: c for c in tx.chapter_summary(rep)}
    assert set(summ) == {"Italienisch", "Zugumstellung", "Alapin", "Matt"}
    al = summ["Alapin"]
    assert al["relative_urgent"] == 1 and al["own_moves_investigate"] >= 1
    assert al["completeness_pct"] == 100.0
    tot_unique = len(rep.positions)
    assert sum(c["occurrences"] for c in summ.values()) == rep.occurrences
    assert sum(c["positions_unique"] for c in summ.values()) > tot_unique    # geteilte Stellungen zählen je Kapitel
    it = summ["Italienisch"]
    assert it["absolute_high"] >= 1 and it["critical_endpoints"] is not None


# --- Abschnitt 7: Speichern ohne Überschreiben -------------------------------------------------
def test_save_never_overwrites_and_loads_back(tmp_path):
    rep, _ = _run()
    p1 = tx.save_report(rep, tmp_path / "b.json")
    p2 = tx.save_report(rep, tmp_path / "b.json")
    assert p1 != p2 and p1.exists() and p2.exists()
    back = tx.load_report(p1)
    assert len(back.own) == len(rep.own) and back.state == th.STATE_DONE


def test_export_folder_creates_new_folder_each_time(tmp_path):
    rep, _ = _run()
    src = tmp_path / "rep.pgn"
    src.write_text(PGN, encoding="utf-8")
    a = tx.export_folder(rep, tmp_path, "1.6.3", {"rep.pgn": src})
    b = tx.export_folder(rep, tmp_path, "1.6.3", {"rep.pgn": src})
    assert a["folder"] != b["folder"]
    assert a["json"].exists() and len(a["csv"]) >= 5 and a["pgn_checks"][0]["identical"]


# --- Abschnitt 8: Referenzanalyse -----------------------------------------------------------------
def test_reference_analysis_keeps_previous_result():
    rep, _ = _run()
    nf3 = next(r for r in rep.own if r.move_san == "Nf3" and r.chapter == "Alapin")
    eng = MultiPVEngine({**EVALS, _epd(*ALAPIN, "d1g4"): (400, None)})
    ref = th.reference_analysis(eng, nf3, DEFAULT_PROFILES["referenz"], "/sf")
    assert ref.previous["loss_cp"] == 468 and ref.previous["priority"] == th.PRIO_URGENT
    assert ref.candidates and ref.candidates[0].move_uci == "d1g4"       # uneingeschränkte Suche
    assert ref.cmp_loss_cp == 417 and ref.cmp_verdict == "patzer"        # gezielter Vergleich
    assert any(c[1] == ("d1g4", "g1f3") for c in eng.calls)             # root_moves = beide
    assert ref.complete and ref.profile["clear_hash"] is True
    rep.reference.append(ref)
    assert nf3.loss_cp == 468                                            # Original unverändert
    back = tx.report_from_export(json.loads(json.dumps(tx.build_export(rep, commit="x"))))
    assert back.reference[0].cmp_loss_cp == 417 and back.reference[0].previous["loss_cp"] == 468


def test_reference_analysis_for_endpoint_without_move():
    rep, _ = _run()
    end = rep.endpoints[0]
    ref = th.reference_analysis(MultiPVEngine(EVALS), end, DEFAULT_PROFILES["referenz"], "/sf")
    assert ref.move_uci is None and ref.cmp_verdict is None and ref.previous["kind"] == "endpoint"
