"""Theorieanalyse mit der ECHTEN Stockfish-18-Engine (Integration, Auftrag 3).
Flache Tiefe -> schnell. Übersprungen ohne mitgelieferte Engine."""
import os
from dataclasses import replace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import chess.engine  # noqa: E402
import pytest  # noqa: E402

from opening_trainer import theory as th  # noqa: E402
from opening_trainer.analysis_cache import AnalysisCache  # noqa: E402
from opening_trainer.engine_config import DEFAULT_PROFILES  # noqa: E402
from opening_trainer.pgn_tree_import import import_pgn_text  # noqa: E402
from qt_app.paths import bundled_stockfish  # noqa: E402

SF = bundled_stockfish()
pytestmark = pytest.mark.skipif(SF is None, reason="keine mitgelieferte Stockfish-Datei")
PROF = replace(DEFAULT_PROFILES["theorie"], depth=10, multipv=2, threads=1, hash_mb=32)

NESTED = ('[Event "Italienisch"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 (3. Bb5 a6 (3... Nf6 4. O-O)) '
          '3... Bc5 (3... Nf6 4. Ng5 d5 5. exd5 Na5) 4. c3 *\n\n'
          '[Event "Zugumstellung"]\n\n1. e4 e5 2. Bc4 Nc6 3. Nf3 Bc5 *\n\n'
          '[Event "Damenausflug"]\n\n1. e4 e5 2. Qh5 Nc6 3. Qxf7+ *\n')


@pytest.fixture
def engine():
    eng = chess.engine.SimpleEngine.popen_uci(str(SF))
    yield eng
    eng.quit()


def test_real_full_run_nested_pgn(engine):
    plan = th.build_plan(import_pgn_text(NESTED, "white"), chess.WHITE)
    assert any(len(t.occurrences) == 2 for t in plan.tasks)          # Zugumstellung zusammengelegt
    cache = AnalysisCache()
    rep = th.TheoryRunner(plan, engine, PROF, str(SF), cache=cache).run()
    assert rep.state == th.STATE_DONE and rep.progress.done == plan.total
    qxf7 = next(r for r in rep.own if r.move_san == "Qxf7+")
    assert qxf7.priority == th.PRIO_URGENT and qxf7.loss_cp > 300
    assert all(r.reached_depth >= 10 and r.complete for r in rep.own)
    assert all(len(c.pv_uci) >= 1 for r in rep.own for c in r.candidates)
    assert rep.endpoints and all(e.complete for e in rep.endpoints)
    assert rep.opponent and all(o.strongest for o in rep.opponent)
    # zweiter Lauf: alles aus dem Cache, gleiche Ergebnisse
    rep2 = th.TheoryRunner(plan, engine, PROF, str(SF), cache=cache).run()
    assert rep2.progress.from_cache == plan.total
    assert [(r.move_san, r.loss_cp) for r in rep2.own] == [(r.move_san, r.loss_cp) for r in rep.own]


def test_real_missed_mate_and_mate_endpoint(engine):
    text = ('[Event "Matt"]\n[FEN "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4"]\n'
            '[SetUp "1"]\n\n1. d3 (1. Qxf7#) *\n')
    plan = th.build_plan(import_pgn_text(text, "white"), chess.WHITE)
    rep = th.TheoryRunner(plan, engine, PROF, str(SF)).run()
    d3 = next(r for r in rep.own if r.move_san == "d3")
    assert d3.verdict == "matt_verpasst" and d3.priority == th.PRIO_MATE and d3.loss_cp is None
    end = next(e for e in rep.endpoints if e.path.endswith("Qxf7#"))
    assert end.terminal == "checkmate" and end.complete


def test_real_cancel_then_resume(engine):
    plan = th.build_plan(import_pgn_text(NESTED, "white"), chess.WHITE)
    cache = AnalysisCache()
    state = {"done": 0}
    rep = th.TheoryRunner(plan, engine, PROF, str(SF), cache=cache,
                          on_progress=lambda p: state.update(done=p.done),
                          should_cancel=lambda: state["done"] >= 4).run()
    assert rep.state == th.STATE_CANCELLED and rep.progress.remaining > 0
    rep2 = th.TheoryRunner(plan, engine, PROF, str(SF), cache=cache).run()
    assert rep2.state == th.STATE_DONE and rep2.progress.from_cache >= 4


def test_real_reference_profile_clears_hash_and_runs(engine):
    prof = replace(DEFAULT_PROFILES["referenz"], depth=8, hash_mb=16)
    plan = th.build_plan(import_pgn_text('[Event "K"]\n\n1. e4 e5 2. Nf3 *\n', "white"), chess.WHITE)
    rep = th.TheoryRunner(plan, engine, prof, str(SF)).run()
    assert rep.state == th.STATE_DONE and engine.protocol.config["Threads"] == 1


def test_real_cancel_interrupts_the_running_search_quickly(engine):
    import threading
    import time
    plan = th.build_plan(import_pgn_text('[Event "K"]\n\n1. e4 e5 2. Nf3 Nc6 *\n', "white"), chess.WHITE)
    flag = {"c": False}
    threading.Timer(1.0, lambda: flag.update(c=True)).start()
    t0 = time.monotonic()
    cache = AnalysisCache()
    rep = th.TheoryRunner(plan, engine, replace(DEFAULT_PROFILES["tiefe"], threads=1, hash_mb=32),
                          str(SF), cache=cache, should_cancel=lambda: flag["c"]).run()
    assert rep.state == th.STATE_CANCELLED
    assert time.monotonic() - t0 < 4.0                      # nicht erst nach der ganzen Tiefe-30-Suche
    assert not any("analysis" in e for e in cache.entries.values())   # Teilergebnis nie gespeichert
    assert rep.own == [] and rep.progress.done == 0
