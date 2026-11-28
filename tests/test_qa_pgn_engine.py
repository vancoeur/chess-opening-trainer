"""Entwicklungsauftrag 1 (QS der PGN- und Engine-Prüfung):

- PGN-Fehlerprotokoll mit Datei, Kapitel, Variantenpfad, Zugnummer, Zug, Ursache
- keine still abgeschnittenen Varianten, keine still leeren/ungültigen Kapitel
- keine still übersprungenen Dateien beim automatischen Abgleich
- Repertoire-Prüfung: abgeschlossen / abgebrochen / fehlgeschlagen eindeutig
- weitere review_line-Tests mit Ersatz-Engine
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import chess.engine  # noqa: E402

from opening_trainer import pgn_errors as pe  # noqa: E402
from opening_trainer.pgn_tree_import import import_pgn_text  # noqa: E402
from opening_trainer.tree_sync import sync_auto_trees, tree_move_paths  # noqa: E402
from qt_app.engine import review_line  # noqa: E402
from tests.test_analysis_cache import FakeEngine, _epd, _run_worker, _win_with_line  # noqa: E402

DEPTH = chess.engine.Limit(depth=12)


def _imp(text, issues):
    return import_pgn_text(text, "white", "rep.pgn", issues)


# --- PGN-Fehlerprotokoll -------------------------------------------------

def test_illegal_move_in_side_variation_is_logged_with_full_location():
    issues = []
    trees = _imp('[Event "Italienisch"]\n\n1. e4 e5 (1... c5 2. Ke3 Nc6) 2. Nf3 Nc6 *', issues)
    assert len(trees) == 1                                  # gültiger Teil bleibt im Repertoire
    assert ("e2e4", "c7c5") in tree_move_paths(trees[0])
    assert len(issues) == 1                                 # kein Folgefehler für »*«
    it = issues[0]
    assert (it.file, it.chapter, it.kind) == ("rep.pgn", "Italienisch", pe.ILLEGAL_MOVE)
    assert (it.move_number, it.bad_move, it.variation_depth) == (2, "Ke3", 1)
    assert it.path == "1.e4 1…c5"
    assert not it.skipped
    line = pe.format_issue(it)
    for part in ("rep.pgn", "Italienisch", "Ke3", "Zug 2", "Nebenvariante Ebene 1", "1.e4 1…c5"):
        assert part in line


def test_illegal_move_in_main_line_is_logged_as_main_line():
    issues = []
    trees = _imp('[Event "X"]\n\n1. d4 d5 2. Ke3 Nf6 3. c4 *', issues)
    assert len(tree_move_paths(trees[0])) == 2              # 1.d4 d5 übernommen, Rest nicht
    assert issues[0].variation_depth == 0 and issues[0].path == "1.d4 1…d5"
    assert "Hauptlinie" in pe.format_issue(issues[0])
    assert "main line" in pe.format_issue(issues[0], en=True)


def test_nested_variation_depth_is_reported():
    issues = []
    trees = _imp('[Event "X"]\n\n1. e4 e5 2. Nf3 (2. Bc4 Nf6 (2... Bc5 3. Kd5)) 2... Nc6 *', issues)
    assert [(i.bad_move, i.variation_depth, i.path) for i in issues] == [
        ("Kd5", 2, "1.e4 1…e5 2.Bc4 2…Bc5")]
    # Regression (python-chess-Fehler-Erholung): die GÜLTIGE Hauptlinie 2…Sc6 bleibt erhalten
    assert ("e2e4", "e7e5", "g1f3", "b8c6") in tree_move_paths(trees[0])


def test_error_in_side_variation_does_not_cut_later_valid_lines():
    issues = []
    trees = _imp('[Event "X"]\n\n1. e4 e5 (1... c5 2. Ke3 Nc6 (2... d6 3. d4)) 2. Nf3 '
                 '(2. Bc4 (2. d4 exd4 3. Qxd4 Nc6 {Idee} $1)) 2... Nc6 3. Bb5 *', issues)
    paths = tree_move_paths(trees[0])
    assert ("e2e4", "e7e5", "g1f3", "b8c6", "f1b5") in paths       # Hauptlinie komplett
    assert ("e2e4", "e7e5", "d2d4", "e5d4", "d1d4", "b8c6") in paths  # spätere Variante komplett
    assert ("e2e4", "c7c5") in paths                               # gültiger Teil der Fehler-Variante
    assert not any(p[:3] == ("e2e4", "c7c5", "c2c3") for p in paths)
    assert [(i.bad_move, i.variation_depth) for i in issues] == [("Ke3", 1)]
    node = [n for n in trees[0].nodes.values() if n.comment == "Idee"]
    assert node and node[0].nags == [1]                            # Kommentar/NAG am richtigen Zug


def test_empty_and_comment_only_chapters_are_not_imported_but_logged():
    issues = []
    trees = _imp('[Event "Einführung"]\n\n{Nur Text} *\n\n[Event "Leer"]\n\n*\n\n'
                 '[Event "Echt"]\n\n1. e4 e5 *\n', issues)
    assert [t.name for t in trees] == ["Echt"]
    assert [(i.chapter, i.kind, i.skipped) for i in issues] == [
        ("Einführung", pe.EMPTY_CHAPTER, True), ("Leer", pe.EMPTY_CHAPTER, True)]


def test_garbage_text_imports_nothing_and_logs_it():
    issues = []
    assert _imp("asdf qwer\n", issues) == []
    assert [i.kind for i in issues] == [pe.EMPTY_CHAPTER]


def test_bad_fen_skips_only_that_chapter_not_the_whole_file():
    # Regression: früher stürzte der Import ab und der Abgleich verwarf die GANZE Datei still.
    issues = []
    trees = _imp('[Event "Kaputt"]\n[FEN "quatsch"]\n[SetUp "1"]\n\n1. e4 *\n\n'
                 '[Event "Gut"]\n\n1. d4 d5 *\n', issues)
    assert [t.name for t in trees] == ["Gut"]
    assert [(i.chapter, i.kind) for i in issues] == [("Kaputt", pe.BAD_START)]
    assert issues[0].skipped


def test_clean_pgn_produces_no_issues_and_unchanged_trees():
    issues = []
    text = ('[Event "Caro"]\n\n1. e4 c6 2. d4 d5 3. Nc3 (3. e5 Bf5) 3... dxe4 *\n\n'
            '[Event "Prom"]\n[FEN "8/4P1k1/8/8/8/8/1p6/4K3 w - - 0 1"]\n[SetUp "1"]\n\n'
            '1. e8=Q (1. e8=N+ Kh6) 1... b1=R+ *\n')
    trees = _imp(text, issues)
    assert issues == []
    assert [len(t.nodes) - 1 for t in trees] == [8, 4]
    assert import_pgn_text(text, "white") and True          # ohne Protokoll-Liste weiter nutzbar


def test_protocol_text_lists_every_issue():
    issues = []
    _imp('[Event "A"]\n\n1. e4 e5 2. Ke3 *\n\n[Event "B"]\n\n*\n', issues)
    txt = pe.protocol_text(issues, "2026-11-28 20:00")
    assert "2 Problem(e)" in txt and "»A«" in txt and "»B«" in txt
    assert "Keine Probleme" in pe.protocol_text([], "x")
    assert pe.summary_counts(issues) == (1, 1)


# --- automatischer Abgleich ----------------------------------------------

class _Sides:
    def __init__(self):
        self.sides = {}

    def side_of(self, *_a):
        return None


class _Sched:
    def card_for(self, *_a):
        from opening_trainer.scheduler import new_card
        return new_card()


def _sync(sources):
    from opening_trainer.position_schedule_store import PositionScheduleStore
    from opening_trainer.repertoire_tree_store import RepertoireTreeStore
    store = RepertoireTreeStore()
    report = sync_auto_trees(sources, _Sides(), _Sched(), store, PositionScheduleStore())
    return store, report


def test_sync_logs_unreadable_file_and_keeps_the_others(tmp_path):
    # Regression: eine nicht lesbare Datei wurde beim Abgleich kommentarlos übersprungen.
    good = tmp_path / "gut.pgn"
    good.write_text('[Event "Gut"]\n\n1. e4 e5 *\n')
    bad = tmp_path / "kaputt.pgn"
    bad.write_bytes(b'[Event "\xff\xfe"]\n\n1. e4 *\n')      # kein UTF-8
    store, report = _sync([str(tmp_path)])
    assert [t.name for t in store.all()] == ["Gut"]
    assert [(i.file, i.kind) for i in report.issues] == [("kaputt.pgn", pe.UNREADABLE_FILE)]
    assert "UTF-8" in report.issues[0].detail


def test_sync_logs_missing_source(tmp_path):
    store, report = _sync([str(tmp_path / "weg.pgn")])
    assert store.all() == []
    assert [(i.file, i.kind) for i in report.issues] == [("weg.pgn", pe.MISSING_SOURCE)]


def test_sync_collects_chapter_issues(tmp_path):
    f = tmp_path / "rep.pgn"
    f.write_text('[Event "A"]\n\n1. e4 e5 (1... c5 2. Ke3) *\n\n[Event "Leer"]\n\n*\n')
    store, report = _sync([str(f)])
    assert [t.name for t in store.all()] == ["A"]
    assert sorted(i.kind for i in report.issues) == sorted([pe.ILLEGAL_MOVE, pe.EMPTY_CHAPTER])


# --- Oberfläche: Protokoll sichtbar --------------------------------------

def test_ui_shows_and_saves_the_protocol(tmp_path, monkeypatch):
    mw, win = _win_with_line(tmp_path, monkeypatch,
                             '[Event "A"]\n\n1. e4 e5 (1... c5 2. Ke3) 2. Nf3 *\n\n[Event "Leer"]\n\n*\n')
    assert len(win._pgn_issues) == 2
    log = win.pgn_log_path.read_text()
    assert "Ke3" in log and "Leer" in log                    # Protokolldatei im Datenordner
    win._open_home()
    assert win.home_pgn_warn.isVisibleTo(win)                # Hinweis auf der Startseite
    assert "1" in win.home_pgn_warn_label.text()
    win._show_pgn_protocol()
    assert "Ke3" in win._pgn_protocol_text and "1.e4 1…c5" in win._pgn_protocol_text
    win._pgn_protocol_dialog.close()


def test_ui_has_no_warning_for_clean_files(tmp_path, monkeypatch):
    mw, win = _win_with_line(tmp_path, monkeypatch, '[Event "A"]\n\n1. e4 e5 2. Nf3 *\n')
    win._open_home()
    assert win._pgn_issues == [] and not win.home_pgn_warn.isVisibleTo(win)
    assert "Keine Probleme" in win.pgn_log_path.read_text() or "No problems" in win.pgn_log_path.read_text()


def test_existing_trees_and_training_unchanged_for_valid_chapters(tmp_path, monkeypatch):
    # Sicherheitsanforderung: gültige Kapitel werden genau wie vorher übernommen.
    text = '[Event "A"]\n\n1. e4 e5 2. Nf3 (2. Bc4 Nf6) 2... Nc6 *\n'
    mw, win = _win_with_line(tmp_path, monkeypatch, text)
    paths = [tree_move_paths(t) for t in win.tree_store.all()]
    assert paths == [tree_move_paths(import_pgn_text(text, "white")[0])]


# --- Repertoire-Prüfung: drei eindeutige Zustände ------------------------

PGN = '[Event "Fehler"]\n\n1. e4 e5 2. Qh5 Nc6 3. Qxf7+ (3. Bc4 Nf6) *\n'


def _status_after(win, got):
    win._tuv_run_sig = win._repertoire_signature()
    win._on_tuv_finished(*got[0])
    return win.tuv_status.text()


def test_complete_check_is_marked_complete(tmp_path, monkeypatch):
    mw, win = _win_with_line(tmp_path, monkeypatch, PGN)
    jobs = win._tuv_jobs()
    got, _ = _run_worker(mw, monkeypatch, jobs, win.analysis_cache_path, FakeEngine())
    text = _status_after(win, got)
    assert text.startswith("✓") and f"{len(jobs)}" in text


def test_cancelled_check_shows_checked_and_unchecked(tmp_path, monkeypatch):
    mw, win = _win_with_line(tmp_path, monkeypatch, PGN)
    jobs = win._tuv_jobs()
    assert len(jobs) == 2
    worker = mw._TuvWorker(jobs, win.analysis_cache_path)
    import qt_app.engine as qe
    monkeypatch.setattr(qe, "find_stockfish", lambda: "fake")
    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", staticmethod(lambda _p: FakeEngine()))
    worker.progress.connect(lambda i, _t, _n: worker.cancel() if i == 1 else None)
    got = []
    worker.finished.connect(lambda *a: got.append(a))
    worker.run()
    text = _status_after(win, got)
    assert text.startswith("⏹")
    low = text.lower()
    assert "sauber" not in low and "clean" not in low
    assert "1 von 2" in text or "1 of 2" in text             # geprüft
    assert "1 noch ungeprüft" in text or "1 still unchecked" in text


def test_cancelled_check_without_findings_is_never_clean(tmp_path, monkeypatch):
    mw, win = _win_with_line(tmp_path, monkeypatch, PGN)
    got, _ = _run_worker(mw, monkeypatch, win._tuv_jobs(), win.analysis_cache_path,
                         FakeEngine(), cancel=True)
    text = _status_after(win, got)
    assert text.startswith("⏹") and "✓" not in text


def test_failed_check_is_marked_failed_with_counts(tmp_path, monkeypatch):
    mw, win = _win_with_line(tmp_path, monkeypatch, PGN)

    class Crashing(FakeEngine):
        def analyse(self, *a, **k):
            raise chess.engine.EngineTerminatedError("engine died")

    import qt_app.engine as qe
    monkeypatch.setattr(qe, "find_stockfish", lambda: "fake")
    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", staticmethod(lambda _p: Crashing()))
    win._tuv_worker = mw._TuvWorker(win._tuv_jobs(), win.analysis_cache_path)
    failed = []
    win._tuv_worker.failed.connect(failed.append)
    win._tuv_worker.run()
    win._on_tuv_failed(failed[0])
    text = win.tuv_status.text()
    assert text.startswith("✗") and "engine died" in text
    assert "0 von 2" in text or "0 of 2" in text
    assert "sauber" not in text.lower() and "clean" not in text.lower()
    assert win._tuv_shown_sig is None and win.tuv_list.count() == 0


# --- weitere review_line-Tests (Ersatz-Engine) ----------------------------

def test_review_line_only_analyses_own_side():
    eng = FakeEngine()
    review_line(eng, ["e2e4", "e7e5", "g1f3", "b8c6"], chess.BLACK, DEPTH)
    analysed = {epd for epd, _ in eng.calls}
    assert analysed == {_epd("e2e4"), _epd("e2e4", "e7e5", "g1f3")}


def test_review_line_stops_at_illegal_move():
    eng = FakeEngine()
    issues = review_line(eng, ["e2e4", "e7e5", "e1e3", "b8c6", "g1f3"], chess.WHITE, DEPTH)
    assert issues == []
    assert {epd for epd, _ in eng.calls} <= {chess.Board().epd(), _epd("e2e4", "e7e5")}


def test_review_line_honours_start_fen():
    fen = "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"
    eng = FakeEngine()
    review_line(eng, ["e2e4"], chess.WHITE, DEPTH, start_fen=fen)
    assert eng.calls[0][0] == chess.Board(fen).epd()


def test_review_line_ignores_small_losses_and_good_moves():
    after_played = _epd("e2e4")
    after_best = _epd("d2d4")
    eng = FakeEngine({after_played: (20, None), after_best: (60, None)})
    assert review_line(eng, ["e2e4"], chess.WHITE, DEPTH) == []    # 40 cp: kein Fund


def test_review_line_skips_position_without_engine_move():
    class NoPv(FakeEngine):
        def analyse(self, board, limit, root_moves=None, **kw):
            self.calls.append((board.epd(), ()))
            return {"score": chess.engine.PovScore(chess.engine.Cp(0), chess.WHITE)}

    assert review_line(NoPv(), ["e2e4", "e7e5", "g1f3"], chess.WHITE, DEPTH) == []
