"""Stockfish-Prüfung: Zwischenspeicher je Stellung, Matt-Erkennung, ehrlicher
Abbruch. Läuft mit einer Ersatz-Engine (kein echtes Stockfish nötig)."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import chess.engine  # noqa: E402

from opening_trainer.analysis_cache import AnalysisCache, MAX_ENTRIES  # noqa: E402
from opening_trainer.engine_review import MoveIssue, mate_issue  # noqa: E402
from qt_app.engine import review_line  # noqa: E402

DEPTH = chess.engine.Limit(depth=12)


class FakeEngine:
    """Bewertet nach einer Tabelle {epd_nach_zug: (cp, mate)} aus Weiß-Sicht.
    Bester Zug = der mit der besten Bewertung für die ziehende Seite."""

    def __init__(self, table=None, name="Stockfish Test"):
        self.table = table or {}
        self.calls = []
        self.id = {"name": name}

    def _white(self, board):
        cp, mate = self.table.get(board.epd(), (0, None))
        return chess.engine.PovScore(chess.engine.Mate(mate) if mate is not None
                                     else chess.engine.Cp(cp), chess.WHITE)

    def _after(self, board, move):
        b = board.copy()
        b.push(move)
        return self._white(b)

    def analyse(self, board, limit, root_moves=None, **_kw):
        self.calls.append((board.epd(), tuple(m.uci() for m in (root_moves or []))))
        moves = list(root_moves or board.legal_moves)
        side = board.turn
        best = max(moves, key=lambda m: (self._after(board, m).pov(side).score(mate_score=10000), m.uci()))
        return {"score": self._after(board, best), "pv": [best], "depth": limit.depth or 0}

    def quit(self):
        pass


def _epd(*uci):
    b = chess.Board()
    for u in uci:
        b.push_uci(u)
    return b.epd()


# --- reine Matt-Logik ----------------------------------------------------

def test_mate_issue_rules():
    assert mate_issue(1, None) == "matt_verpasst"          # Matt in 1 ausgelassen
    assert mate_issue(3, -2) == "matt_verpasst"
    assert mate_issue(3, 5) is None                        # langsameres Matt ist kein Fehler
    assert mate_issue(None, -2) == "ins_matt"              # läuft ins Matt
    assert mate_issue(-4, -2) is None                      # ohnehin verloren -> nicht anlasten
    assert mate_issue(None, None) is None


def test_moveissue_old_construction_still_works():
    it = MoveIssue(ply=0, move_number=1, san="e4", best_san="d4", loss_cp=10,
                   eval_after_cp=0, severity="ungenau")
    assert it.best_mate is None and it.missed_mate is False


# --- review_line ---------------------------------------------------------

def test_review_line_flags_blunder_and_skips_second_call_for_best_move():
    # 1.e4 e5 2.Dh5 Sc6 3.Dxf7+?  -> nach Dxf7+ steht Weiß -5
    bad = _epd("e2e4", "e7e5", "d1h5", "b8c6", "h5f7")
    good = _epd("e2e4", "e7e5", "d1h5", "b8c6", "f1c4")
    eng = FakeEngine({bad: (-500, None), good: (80, None), _epd("e2e4"): (300, None),
                      _epd("e2e4", "e7e5", "d1h5"): (200, None)})
    issues = review_line(eng, ["e2e4", "e7e5", "d1h5", "b8c6", "h5f7"], chess.WHITE, DEPTH)
    assert [(i.san, i.best_san, i.severity) for i in issues] == [("Qxf7+", "Bc4", "patzer")]
    assert issues[0].loss_cp == 580
    # e4 und Dh5 waren selbst die besten Züge -> je nur EIN Engine-Aufruf
    assert len(eng.calls) == 1 + 1 + 2


def test_missed_mate_is_flagged_even_if_still_winning():
    fen = "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"
    b = chess.Board(fen)
    mate_epd = (lambda x: (x.push_uci("d1d8"), x.epd())[1])(b.copy())
    played_epd = (lambda x: (x.push_uci("d1d7"), x.epd())[1])(b.copy())
    eng = FakeEngine({mate_epd: (0, 1), played_epd: (500, None)})
    issues = review_line(eng, ["d1d7"], chess.WHITE, DEPTH, start_fen=fen)
    assert len(issues) == 1
    it = issues[0]
    assert it.severity == "patzer" and it.missed_mate and it.best_mate == 1
    assert it.best_san == "Rd8#"


def test_walking_into_mate_is_flagged():
    eng = FakeEngine({_epd("f2f3"): (0, -2), _epd("e2e4"): (20, None)})
    issues = review_line(eng, ["f2f3"], chess.WHITE, DEPTH)
    assert len(issues) == 1 and issues[0].severity == "patzer"
    assert issues[0].eval_after_mate == -2 and not issues[0].missed_mate


def test_cache_shares_common_stem_across_variations():
    eng = FakeEngine()
    cache = AnalysisCache()
    stem = ["e2e4", "e7e5", "g1f3", "b8c6"]
    for tail in (["f1c4"], ["f1b5"], ["d2d4"]):
        review_line(eng, stem + tail, chess.WHITE, DEPTH, cache=cache)
    # jede eigene Stellung des Stamms wird nur EINMAL gerechnet (bester Zug und
    # gespielter Zug je ein Aufruf), egal wie viele Varianten durch sie laufen
    for epd in (chess.Board().epd(), _epd("e2e4", "e7e5")):
        best_calls = [c for c in eng.calls if c == (epd, ())]
        played_calls = [c for c in eng.calls if c[0] == epd and c[1]]
        assert len(best_calls) == 1 and len(played_calls) <= 1
    assert cache.hits > 0


def test_second_run_needs_no_engine_and_gives_same_result(tmp_path):
    bad = _epd("e2e4", "e7e5", "d1h5", "b8c6", "h5f7")
    eng = FakeEngine({bad: (-500, None)})
    line = ["e2e4", "e7e5", "d1h5", "b8c6", "h5f7"]
    cache = AnalysisCache()
    first = review_line(eng, line, chess.WHITE, DEPTH, cache=cache)
    path = tmp_path / "analysis_cache.json"
    cache.save(path)
    eng2 = FakeEngine({bad: (-500, None)})
    second = review_line(eng2, line, chess.WHITE, DEPTH, cache=AnalysisCache.load(path))
    assert eng2.calls == []                               # alles aus dem Speicher
    assert second == first


def test_transposition_reuses_the_same_position():
    # Gleiche Stellung INKL. 50-Züge-Zähler über zwei Zugfolgen -> nur einmal gerechnet.
    eng = FakeEngine()
    cache = AnalysisCache()
    review_line(eng, ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5"], chess.BLACK, DEPTH, cache=cache)
    n = len(eng.calls)
    review_line(eng, ["e2e4", "e7e5", "f1c4", "b8c6", "g1f3", "f8c5"], chess.BLACK, DEPTH, cache=cache)
    new = [epd for epd, _ in eng.calls[n:]]
    assert _epd("e2e4", "e7e5", "g1f3", "b8c6", "f1c4") not in new


def test_same_epd_with_different_fifty_move_counter_is_not_shared():
    # Cache-Fehler (Red-Team): früher reichte die EPD. Der 50-Züge-Zähler fließt bei
    # Stockfish aber in die Bewertung ein -> eigener Schlüssel.
    eng = FakeEngine()
    cache = AnalysisCache()
    review_line(eng, ["d2d4", "g8f6", "c2c4", "e7e6", "b1c3"], chess.WHITE, DEPTH, cache=cache)
    n = len(eng.calls)
    review_line(eng, ["c2c4", "e7e6", "d2d4", "g8f6", "b1c3"], chess.WHITE, DEPTH, cache=cache)
    new = [epd for epd, _ in eng.calls[n:]]
    assert _epd("d2d4", "g8f6", "c2c4", "e7e6") in new       # hmc 0 vs. 1 -> neu rechnen


def test_cache_key_includes_engine_and_depth():
    cache = AnalysisCache()
    line = ["e2e4", "e7e5", "g1f3"]
    review_line(FakeEngine(name="Stockfish 18"), line, chess.WHITE, DEPTH, cache=cache)
    other = FakeEngine(name="Stockfish 19")
    review_line(other, line, chess.WHITE, DEPTH, cache=cache)
    assert other.calls                                        # andere Engine -> neu rechnen
    deeper = FakeEngine(name="Stockfish 18")
    review_line(deeper, line, chess.WHITE, chess.engine.Limit(depth=16), cache=cache)
    assert deeper.calls                                       # andere Tiefe -> neu rechnen


def test_time_limited_search_is_not_cached():
    cache = AnalysisCache()
    review_line(FakeEngine(), ["e2e4", "e7e5", "g1f3"], chess.WHITE,
                chess.engine.Limit(time=0.1), cache=cache)
    assert cache.entries == {}


def test_stale_illegal_cached_best_move_is_recomputed():
    cache = AnalysisCache()
    from opening_trainer.engine_analysis import engine_fingerprint, position_key
    eng = FakeEngine()
    cache.put_best(engine_fingerprint(eng), 12, position_key(chess.Board()), "e7e5", {"cp": 0})  # illegal
    review_line(eng, ["e2e4"], chess.WHITE, DEPTH, cache=cache)
    assert eng.calls                                          # nicht blind übernommen


# --- Datei-Robustheit ----------------------------------------------------

def test_cache_load_survives_damage(tmp_path):
    f = tmp_path / "analysis_cache.json"
    for content in ("", "[]", "{", '{"entries": 5}', '{"entries": {"k": {"best": 3, "cp": "x"}}}'):
        f.write_text(content)
        assert AnalysisCache.load(f).entries == {}


def test_save_merges_with_concurrent_writer(tmp_path):
    f = tmp_path / "analysis_cache.json"
    a, b = AnalysisCache(), AnalysisCache()
    a.put_best("SF", 12, "epd-a", "e2e4", {"cp": 10})
    b.put_best("SF", 12, "epd-b", "d2d4", {"cp": 20})
    b.put_move("SF", 12, "epd-a", "g1f3", {"cp": 5})
    a.save(f)
    b.save(f)                                                  # darf a's Eintrag nicht verlieren
    loaded = AnalysisCache.load(f)
    assert loaded.best("SF", 12, "epd-a")[0] == "e2e4"
    assert loaded.move("SF", 12, "epd-a", "g1f3")["cp"] == 5
    assert loaded.best("SF", 12, "epd-b")[0] == "d2d4"
    assert json.loads(f.read_text())["version"] == 2


def test_cache_is_capped(monkeypatch):
    import opening_trainer.analysis_cache as ac
    monkeypatch.setattr(ac, "MAX_ENTRIES", 3)
    cache = AnalysisCache()
    for i in range(5):
        cache.put_best("SF", 12, f"epd-{i}", "e2e4", {"cp": 0})
    assert list(cache.entries) == [f"SF|12|epd-{i}" for i in (2, 3, 4)]
    assert MAX_ENTRIES == 50_000


# --- Repertoire-Prüfung in der Oberfläche --------------------------------

def _win_with_line(tmp_path, monkeypatch, pgn_text):
    from PySide6 import QtWidgets
    import qt_app.main_window as mw
    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    pgn = tmp_path / "W.pgn"
    pgn.write_text(pgn_text)
    win._add_pgn_source(str(pgn))
    win._assign_side_for_file(pgn.name, "white")
    return mw, win


def _run_worker(mw, monkeypatch, jobs, cache_path, engine, cancel=False):
    import qt_app.engine as qe
    monkeypatch.setattr(qe, "find_stockfish", lambda: "fake")
    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", staticmethod(lambda _p: engine))
    worker = mw._TuvWorker(jobs, cache_path)
    if cancel:
        worker.cancel()
    got, failed = [], []
    worker.finished.connect(lambda *a: got.append(a))
    worker.failed.connect(failed.append)
    worker.run()
    return got, failed


PGN = '[Event "Fehler"]\n\n1. e4 e5 2. Qh5 Nc6 3. Qxf7+ (3. Bc4 Nf6) *\n'


def test_cancelled_check_never_claims_clean(tmp_path, monkeypatch):
    mw, win = _win_with_line(tmp_path, monkeypatch, PGN)
    jobs = win._tuv_jobs()
    got, _ = _run_worker(mw, monkeypatch, jobs, win.analysis_cache_path, FakeEngine(), cancel=True)
    results, checked, total, _reused = got[0]
    assert (results, checked, total) == ([], 0, len(jobs))
    win._tuv_run_sig = win._repertoire_signature()
    win._on_tuv_finished(*got[0])
    text = win.tuv_status.text().lower()
    assert "clean" not in text and "sauber" not in text
    assert "0" in text and str(total) in text and ("cancel" in text or "abgebrochen" in text)


def test_full_check_reports_findings_and_resumes_from_cache(tmp_path, monkeypatch):
    bad = _epd("e2e4", "e7e5", "d1h5", "b8c6", "h5f7")
    mw, win = _win_with_line(tmp_path, monkeypatch, PGN)
    jobs = win._tuv_jobs()
    eng = FakeEngine({bad: (-500, None)})
    got, failed = _run_worker(mw, monkeypatch, jobs, win.analysis_cache_path, eng)
    assert not failed
    results, checked, total, _ = got[0]
    assert checked == total == len(jobs)
    assert win.analysis_cache_path.exists()                    # Fortschritt gesichert
    win._tuv_run_sig = win._repertoire_signature()
    win._on_tuv_finished(*got[0])
    assert "1" in win.tuv_status.text()
    # zweiter Lauf: alles aus dem Zwischenspeicher, gleiches Ergebnis
    eng2 = FakeEngine({bad: (-500, None)})
    got2, _ = _run_worker(mw, monkeypatch, jobs, win.analysis_cache_path, eng2)
    assert eng2.calls == []
    assert [[i.san for i in r["issues"]] for r in got2[0][0]] == [[i.san for i in r["issues"]] for r in results]
    assert got2[0][3] > 0                                      # Wiederverwendung gemeldet


def test_engine_crash_midway_reports_failure_instead_of_hanging(tmp_path, monkeypatch):
    mw, win = _win_with_line(tmp_path, monkeypatch, PGN)

    class Crashing(FakeEngine):
        def analyse(self, *a, **k):
            raise chess.engine.EngineTerminatedError("engine died")

    got, failed = _run_worker(mw, monkeypatch, win._tuv_jobs(), win.analysis_cache_path, Crashing())
    assert got == [] and failed and "engine died" in failed[0]


def test_missed_mate_shown_as_mate_in_ui(tmp_path, monkeypatch):
    mw, win = _win_with_line(tmp_path, monkeypatch, PGN)
    it = MoveIssue(ply=0, move_number=1, san="Rd7", best_san="Rd8#", loss_cp=9499,
                   eval_after_cp=500, severity="patzer", best_mate=1, eval_after_mate=None)
    mark, best, ev = win._issue_parts(it)
    assert ("mate" in mark.lower() or "matt" in mark.lower())
    assert "1" in best and ev == "+5.0"
    into = MoveIssue(ply=0, move_number=1, san="f3", best_san="e4", loss_cp=10000,
                     eval_after_cp=-9998, severity="patzer", best_mate=None, eval_after_mate=-2)
    assert "2" in win._issue_parts(into)[2] and "99" not in win._issue_parts(into)[2]
