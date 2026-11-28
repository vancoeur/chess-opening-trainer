"""Integrationstests mit der ECHTEN mitgelieferten Stockfish-Engine.

Werden übersprungen, wenn ``assets/engine/stockfish`` fehlt (z. B. auf einem
Rechner ohne gebautes Bundle). Suchtiefe bewusst klein -> schnell.
"""
import os
import signal

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import chess.engine  # noqa: E402
import pytest  # noqa: E402

from qt_app.engine import find_stockfish, review_line  # noqa: E402
from qt_app.paths import bundled_stockfish  # noqa: E402

pytestmark = pytest.mark.skipif(bundled_stockfish() is None,
                                reason="keine mitgelieferte Stockfish-Datei")

D12 = chess.engine.Limit(depth=12)


@pytest.fixture
def engine():
    eng = chess.engine.SimpleEngine.popen_uci(str(find_stockfish()))
    yield eng
    try:
        eng.quit()
    except chess.engine.EngineTerminatedError:
        pass


def test_bundled_engine_is_found_and_identifies_itself(engine):
    assert find_stockfish() == bundled_stockfish()
    assert engine.id["name"].startswith("Stockfish")


def test_real_engine_flags_queen_blunder(engine):
    issues = review_line(engine, ["e2e4", "e7e5", "d1h5", "b8c6", "h5f7"], chess.WHITE, D12)
    assert [(i.san, i.severity) for i in issues] == [("Qxf7+", "patzer")]
    assert issues[0].loss_cp is not None and issues[0].loss_cp > 300


def test_real_engine_flags_missed_mate(engine):
    fen = "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"
    issues = review_line(engine, ["d1d7"], chess.WHITE, D12, start_fen=fen)
    assert len(issues) == 1 and issues[0].missed_mate and issues[0].best_mate == 1


def test_real_engine_flags_walking_into_mate(engine):
    issues = review_line(engine, ["f2f3", "e7e5", "g2g4"], chess.WHITE, D12)
    assert [i.san for i in issues] == ["g4"]
    assert issues[0].eval_after_mate == -1 and issues[0].severity == "patzer"


def test_real_engine_clean_line_has_no_findings(engine):
    line = ["e2e4", "c7c6", "d2d4", "d7d5", "b1c3", "d5e4", "c3e4", "c8f5"]
    assert review_line(engine, line, chess.BLACK, D12) == []


# --- Repertoire-Prüfung (Auftrag 1) mit echter Engine -------------------

PGN = '[Event "Fehler"]\n\n1. e4 e5 2. Qh5 Nc6 3. Qxf7+ (3. Bc4 Nf6) *\n'


def _window(tmp_path, monkeypatch, pgn=PGN):
    from tests.test_analysis_cache import _win_with_line
    return _win_with_line(tmp_path, monkeypatch, pgn)


def _run(mw, win, on_progress=None):
    worker = mw._TuvWorker(win._tuv_jobs(), win.analysis_cache_path)
    win._tuv_worker = worker
    got, failed = [], []
    worker.finished.connect(lambda *a: got.append(a))
    worker.failed.connect(failed.append)
    if on_progress:
        worker.progress.connect(lambda i, t, n: on_progress(worker, i))
    worker.run()
    win._tuv_run_sig = win._repertoire_signature()
    if got:
        win._on_tuv_finished(*got[0])
    else:
        win._on_tuv_failed(failed[0])
    return win.tuv_status.text()


def test_real_check_complete(tmp_path, monkeypatch):
    mw, win = _window(tmp_path, monkeypatch)
    text = _run(mw, win)
    assert text.startswith("✓") and "2" in text
    assert win.tuv_list.count() == 1


def test_real_check_cancelled(tmp_path, monkeypatch):
    mw, win = _window(tmp_path, monkeypatch)
    text = _run(mw, win, lambda w, i: w.cancel() if i == 1 else None)
    assert text.startswith("⏹")
    assert ("1 von 2" in text or "1 of 2" in text)
    assert "sauber" not in text.lower() and "clean" not in text.lower()


def test_real_check_engine_killed_midway_is_failed(tmp_path, monkeypatch):
    # Zweite Variante mit einer NEUEN eigenen Stellung (4.Df3), damit sie die Engine
    # wirklich braucht — schon bekannte Stellungen kämen aus dem Zwischenspeicher.
    mw, win = _window(tmp_path, monkeypatch,
                      '[Event "F"]\n\n1. e4 e5 2. Qh5 Nc6 3. Qxf7+ (3. Bc4 Nf6 4. Qf3) *\n')
    real_popen = chess.engine.SimpleEngine.popen_uci
    engines = []

    def popen(path, *a, **k):
        eng = real_popen(path, *a, **k)
        engines.append(eng)
        return eng

    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", staticmethod(popen))

    def kill(_w, i):
        if i == 2:                                     # echte Engine mitten im Lauf abschießen
            os.kill(engines[0].transport.get_pid(), signal.SIGKILL)

    text = _run(mw, win, kill)
    assert text.startswith("✗")
    assert ("1 von 2" in text or "1 of 2" in text)
    assert win.tuv_list.count() == 0
