"""Auftrag 6 mit ECHTEM Stockfish 18: Kandidatenvergleich in einer gemeinsamen Suche
(root_moves, MultiPV = Kandidatenzahl), Bedingungen dokumentiert (flache Tiefe)."""
import os
from dataclasses import replace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import chess.engine  # noqa: E402
import pytest  # noqa: E402

from opening_trainer import revision as rv  # noqa: E402
from qt_app.paths import bundled_stockfish  # noqa: E402

SF = bundled_stockfish()
pytestmark = pytest.mark.skipif(SF is None, reason="keine mitgelieferte Stockfish-Datei")
FEN = "rn2kbnr/pp2pppp/8/2pq4/3P2b1/2P5/PP3PPP/RNBQKBNR w KQkq - 1 5"     # Alapin nach 4…Lg4


def test_real_candidate_comparison_documents_conditions():
    eng = chess.engine.SimpleEngine.popen_uci(str(SF))
    try:
        prof = replace(rv.reference_profile(), depth=14, hash_mb=32)
        c = rv.compare_candidates(eng, chess.Board(FEN), ["g1f3", "d1g4", "f2f3"], prof, str(SF),
                                  sources={"g1f3": ["repertoire"], "d1g4": ["engine_best"]})
    finally:
        eng.quit()
    assert c["complete"] and c["multipv"] == 3 and c["effective_options"]["Threads"] == 1
    by = {r["san"]: r for r in c["results"]}
    assert set(by) == {"Nf3", "Qxg4", "f3"} and all(r["depth"] >= 14 for r in c["results"])
    assert by["Qxg4"]["eval"].white.score() > by["Nf3"]["eval"].white.score() + 200
    assert by["Nf3"]["sources"] == ["repertoire"]
