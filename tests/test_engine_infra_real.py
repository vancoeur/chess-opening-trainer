"""Phase B: Integrationstests mit der ECHTEN mitgelieferten Stockfish-Engine.
Übersprungen, wenn ``assets/engine/stockfish`` fehlt. Kleine Tiefen -> schnell."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import chess.engine  # noqa: E402
import pytest  # noqa: E402

from opening_trainer import engine_eval as ee  # noqa: E402
from opening_trainer.analysis_cache import AnalysisCache  # noqa: E402
from opening_trainer.engine_analysis import (analyse_position, engine_fingerprint,  # noqa: E402
                                             evaluate_repertoire_move)
from opening_trainer.engine_config import DEFAULT_PROFILES, probe_engine, validate_profile  # noqa: E402
from qt_app.engine import review_line  # noqa: E402
from qt_app.paths import bundled_stockfish  # noqa: E402

SF = bundled_stockfish()
pytestmark = pytest.mark.skipif(SF is None, reason="keine mitgelieferte Stockfish-Datei")


@pytest.fixture
def engine():
    eng = chess.engine.SimpleEngine.popen_uci(str(SF))
    yield eng
    eng.quit()


def test_probe_reports_identity_network_and_real_bounds():
    caps = probe_engine(SF)
    assert caps.name.startswith("Stockfish") and caps.version
    assert caps.network.endswith(".nnue") or ".nnue " in caps.network
    b = caps.bounds()
    assert b["multipv"][0] == 1 and b["multipv"][1] >= 5
    assert b["threads"][1] >= 4 and b["hash_mb"][1] >= 512
    for p in DEFAULT_PROFILES.values():               # Standardprofile passen zur Engine
        assert [x for x in validate_profile(p, caps, cpu_count=64) if x.hard] == []


def test_profile_options_are_applied_and_change_the_fingerprint(engine):
    before = engine_fingerprint(engine, str(SF))
    engine.configure(DEFAULT_PROFILES["schnell"].engine_options())
    assert engine.protocol.config["Threads"] == 2 and engine.protocol.config["Hash"] == 128
    assert engine_fingerprint(engine, str(SF)) != before


def test_multipv_returns_distinct_candidates_with_full_pv(engine):
    pa = analyse_position(engine, chess.Board(), chess.engine.Limit(depth=10), multipv=3)
    assert pa.complete and len(pa.candidates) == 3
    assert len({c.move_uci for c in pa.candidates}) == 3
    assert all(len(c.pv_uci) >= 2 and len(c.pv_san) == len(c.pv_uci) for c in pa.candidates)
    assert all(c.depth >= 10 for c in pa.candidates)


def test_time_limit_marks_analysis_incomplete(engine):
    pa = analyse_position(engine, chess.Board(), chess.engine.Limit(depth=60, time=0.05), multipv=2)
    assert pa.complete is False


def test_repertoire_move_outside_multipv_gets_root_moves_analysis(engine):
    # 1.a4 ist bei Stockfish nie unter den besten 2 Zügen der Grundstellung.
    me = evaluate_repertoire_move(engine, chess.Board(), chess.Move.from_uci("a2a4"),
                                  chess.engine.Limit(depth=10), multipv=2)
    assert me.from_multipv is False and me.played.move_uci == "a2a4"
    assert me.verdict.loss_cp is not None and me.verdict.loss_cp > 0
    assert me.complete


def test_loss_is_from_the_movers_view_for_black(engine):
    b = chess.Board()
    b.push_san("e4")
    me = evaluate_repertoire_move(engine, b, b.parse_san("f6"), chess.engine.Limit(depth=10))
    assert me.verdict.loss_cp is not None and me.verdict.loss_cp > 0   # für Schwarz schlechter
    assert me.played.eval.cp_for(chess.WHITE) > 0                       # Weiß-Sicht: Weiß steht besser


def test_missed_mate_verdict_has_no_centipawn_loss(engine):
    b = chess.Board("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1")
    me = evaluate_repertoire_move(engine, b, b.parse_san("Rd7"), chess.engine.Limit(depth=10), multipv=2)
    assert me.verdict.kind == ee.MISSED_MATE and me.verdict.loss_cp is None
    assert me.analysis.best.eval.mate_for(chess.WHITE) == 1


def test_cached_review_matches_fresh_review(engine, tmp_path):
    line = ["e2e4", "e7e5", "d1h5", "b8c6", "h5f7"]
    lim = chess.engine.Limit(depth=10)
    fresh = review_line(engine, line, chess.WHITE, lim)
    cache = AnalysisCache()
    key = engine_fingerprint(engine, str(SF))
    first = review_line(engine, line, chess.WHITE, lim, cache=cache, engine_key=key)
    cache.save(tmp_path / "c.json")
    again = review_line(engine, line, chess.WHITE, lim,
                        cache=AnalysisCache.load(tmp_path / "c.json"), engine_key=key)
    assert [(i.san, i.severity) for i in fresh] == [(i.san, i.severity) for i in first] \
        == [(i.san, i.severity) for i in again] == [("Qxf7+", "patzer")]


# --- Auftrag 3, Abschnitt 2: Red-Team mit echter Engine -------------------

def test_real_multipv_with_mate_is_complete_at_full_depth(engine):
    from opening_trainer import engine_analysis as ea
    b = chess.Board("r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4")
    pa = ea.analyse_position(engine, b, chess.engine.Limit(depth=14), multipv=3)
    assert pa.complete and len(pa.candidates) == 3
    assert pa.best.eval.mate_for(chess.WHITE) == 1 and pa.best.san == "Qxf7#"
    assert all(c.depth >= 14 for c in pa.candidates)


def test_real_terminal_position(engine):
    from opening_trainer import engine_analysis as ea
    b = chess.Board("r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4")
    b.push_san("Qxf7#")
    pa = ea.analyse_position(engine, b, chess.engine.Limit(depth=10), multipv=3)
    assert pa.complete and pa.terminal == ea.CHECKMATE


def test_real_clear_hash_and_sha_fingerprint(engine):
    from opening_trainer import engine_analysis as ea
    pa = ea.analyse_position(engine, chess.Board(), chess.engine.Limit(depth=8), clear_hash_first=True)
    assert pa.complete and pa.hash_cleared
    fp = ea.engine_fingerprint(engine, str(SF))
    assert fp.startswith("Stockfish 18#")
    assert ea.network_files(engine, str(SF))["EvalFile"].startswith("embedded:nn-")
