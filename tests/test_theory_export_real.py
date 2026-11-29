"""Auftrag 4 mit ECHTEM Stockfish 18: Export (JSON/CSV/PGN) eines kleinen
Testrepertoires inkl. Matt, Zugumstellung und verschachtelter Varianten,
Referenzanalyse einer kritischen Stellung."""
import json
import os
from dataclasses import replace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import chess.engine  # noqa: E402
import pytest  # noqa: E402

from opening_trainer import theory as th  # noqa: E402
from opening_trainer import theory_export as tx  # noqa: E402
from opening_trainer.engine_config import DEFAULT_PROFILES  # noqa: E402
from opening_trainer.pgn_tree_import import import_pgn_text  # noqa: E402
from qt_app.paths import bundled_stockfish  # noqa: E402
from tests.test_acceptance_a4_real import REP  # noqa: E402

SF = bundled_stockfish()
pytestmark = pytest.mark.skipif(SF is None, reason="keine mitgelieferte Stockfish-Datei")
PROF = replace(DEFAULT_PROFILES["theorie"], depth=12, multipv=3, threads=1, hash_mb=32)


@pytest.fixture
def engine():
    eng = chess.engine.SimpleEngine.popen_uci(str(SF))
    yield eng
    eng.quit()


def test_real_export_all_formats(engine, tmp_path):
    src = tmp_path / "Testrepertoire.pgn"
    src.write_text(REP, encoding="utf-8")
    plan = th.build_plan(import_pgn_text(REP, "white"), chess.WHITE)
    rep = th.TheoryRunner(plan, engine, PROF, str(SF)).run()
    rep.sources = tx.source_entries([src])
    res = tx.export_folder(rep, tmp_path, "1.6.3", {src.name: src})
    doc = json.loads(res["json"].read_text(encoding="utf-8"))
    m = doc["metadata"]
    assert m["engine"]["name"].startswith("Stockfish") and m["engine"]["version"]
    assert m["engine"]["binary_sha256"] and m["nnue"]                   # NNUE eingebettet
    assert m["pgn_sources"][0]["sha256"] == tx.sha256_file(src)
    alapin = next(r for r in doc["own_moves"] if r["repertoire_move"]["san"] == "Nf3"
                  and r["chapter"] == "Alapin")
    assert alapin["relative_quality"]["priority"] == th.PRIO_URGENT
    assert alapin["best_move"]["san"] == "Qxg4"
    mate = next(e for e in doc["endpoints"] if e["terminal"] == "checkmate")
    assert mate["eval"]["type"] == "mate"
    chk = res["pgn_checks"][0]
    assert chk["identical"] and chk["source_unchanged"], chk
    assert res["validation"] == []                                    # Schema + Konsistenz
    assert tx.report_from_export(doc).own[0].fen == rep.own[0].fen


def test_real_reference_analysis(engine):
    plan = th.build_plan(import_pgn_text(REP, "white"), chess.WHITE)
    rep = th.TheoryRunner(plan, engine, PROF, str(SF)).run()
    nf3 = next(r for r in rep.own if r.move_san == "Nf3" and r.chapter == "Alapin")
    ref = th.reference_analysis(engine, nf3, replace(DEFAULT_PROFILES["referenz"], depth=14, hash_mb=32),
                                str(SF))
    assert ref.complete and ref.candidates[0].san == "Qxg4"
    assert ref.cmp_loss_cp is not None and ref.cmp_loss_cp > 200 and ref.cmp_verdict == "patzer"
    assert ref.previous["loss_cp"] == nf3.loss_cp and engine.protocol.config["Threads"] == 1


def test_real_history_mode_export_and_reference(engine, tmp_path):
    from opening_trainer import export_schema as es
    plan = th.build_plan(import_pgn_text(REP, "white"), chess.WHITE, history=True)
    rep = th.TheoryRunner(plan, engine, PROF, str(SF)).run()
    row = next(r for r in rep.own if r.move_san == "Nf3" and r.chapter == "Alapin")
    pos = next(p for p in rep.positions if p["position_key"] == row.position_key)
    ref = th.reference_analysis(engine, row, replace(DEFAULT_PROFILES["referenz"], depth=12, hash_mb=32),
                                str(SF), history=True, board=th.board_for(pos, row.fen))
    assert ref.history and ref.complete and ref.candidates[0].san == "Qxg4"
    rep.reference.append(ref)
    doc = tx.build_export(rep, "1.6.3")
    assert es.check_export(json.loads(tx.dumps(doc))) == []
    back = tx.report_from_export(json.loads(tx.dumps(doc)))
    assert back.reference == rep.reference and back.own == rep.own


def test_real_cancelled_export_is_consistent(engine, tmp_path):
    import threading
    from opening_trainer import export_schema as es
    plan = th.build_plan(import_pgn_text(REP, "white"), chess.WHITE)
    flag = {"c": False}
    threading.Timer(2.0, lambda: flag.update(c=True)).start()
    rep = th.TheoryRunner(plan, engine, replace(DEFAULT_PROFILES["tiefe"], threads=1, hash_mb=32), str(SF),
                          should_cancel=lambda: flag["c"]).run()
    assert rep.state == th.STATE_CANCELLED
    res = tx.export_folder(rep, tmp_path, "1.6.3")
    assert res["validation"] == []
