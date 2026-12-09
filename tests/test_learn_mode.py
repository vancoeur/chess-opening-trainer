"""Übe-Ansicht: Linien-Kontext + Learn-Modus (neue Stellungen erst zeigen).
Offscreen gegen die echte MainWindow.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

PGN_BLACK = """[Event "x"]
[ChapterName "Skandinavisch"]

1. e4 d5 2. exd5 Qxd5 3. Nc3 Qa5 *
"""


def _win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    # Sprache des Tests festlegen statt Achims echter Einstellung zu folgen
    from qt_app import i18n
    monkeypatch.setattr(i18n, "_LANG", "en")
    f = tmp_path / "Schwarz Skandi.pgn"
    f.write_text(PGN_BLACK, encoding="utf-8")
    win._add_pgn_source(str(f))
    win._auto_fill_sides_by_filename()
    return win


def test_line_context_shows_moves(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win._drill_learn_new = False
    win._start_due_session()
    # Linien-Kontext zeigt die Züge bis zur aktuellen Stellung
    txt = win.tree_drill_line.text()
    assert "e4" in txt and "?" in txt


def test_learn_mode_shows_move_blue_and_you_play_it(tmp_path, monkeypatch):
    """Achim 2026-12-07: eine neue Stellung wird gezeigt (blau) und muss NACHGESPIELT
    werden — kein »Verstanden«-Knopf mehr. Ein anderer Zug ist nur ein Hinweis (rot),
    kein Fehler. Nachspielen plant die Stellung ein, zählt aber NICHT als Treffer."""
    import chess
    from opening_trainer.scheduler import is_new
    win = _win(tmp_path, monkeypatch)
    win._drill_learn_new = True
    win._start_due_session()
    assert win._drill_learn_active is True
    assert not hasattr(win, "drill_learned_btn")
    assert "now play it" in win.tree_drill_status.text().lower()
    board = win.tree_drill_board
    tr = win._tree_trainer
    sol = chess.Move.from_uci(tr.expected_solution().uci)
    assert board.solution_squares == (sol.from_square, sol.to_square)   # gezeigt = blau
    assert board.correct_squares is None                                 # nicht grün
    epd = tr.board.epd()
    events_before = len(win.stats_store.events)
    other = next(m for m in tr.board.legal_moves if m != sol)
    win._tree_drill_on_move(other.from_square, other.to_square)          # anderer Zug
    assert win._drill_learn_active is True                               # bleibt beim Lernen
    assert board.wrong_square == other.to_square                         # kurz rot
    assert is_new(win.position_schedule.card_for(epd))                   # nichts eingeplant
    assert len(win.stats_store.events) == events_before                  # kein Fehler gezählt
    win._tree_drill_on_move(sol.from_square, sol.to_square)              # nachgespielt
    assert not is_new(win.position_schedule.card_for(epd))               # eingeplant
    assert len(win.stats_store.events) == events_before                  # KEIN Treffer
    assert win._due_learned == 1
    assert "learned" in win.tree_drill_feedback.text().lower()


def test_learned_position_is_asked_again_at_the_end_of_the_round(tmp_path, monkeypatch):
    """Nach dem Nachspielen kommt die Stellung am Rundenende noch einmal — jetzt als
    echte Abfrage ohne Zeigen; erst diese Antwort geht in die Trefferquote."""
    import chess
    win = _win(tmp_path, monkeypatch)
    win._drill_learn_new = True
    win._start_due_session()
    n_runs = win._due_total                                              # eine Linie
    learned = []
    while win._drill_learn_active:                                       # alle neuen nachspielen
        tr = win._tree_trainer
        learned.append(tr.board.epd())
        m = chess.Move.from_uci(tr.expected_solution().uci)
        win._tree_drill_on_move(m.from_square, m.to_square)
    n_new = len(learned)
    assert n_runs == 1 and n_new == 3
    assert win._due_total == n_runs + 1                                  # EINE Nachfrage-Linie
    asked = []
    while win._due_queue:                                                # Nachfrage-Runde
        tr = win._tree_trainer
        assert not win._drill_learn_active                               # jetzt wird abgefragt
        assert win.tree_drill_board.solution_squares is None             # nichts vorgezeigt
        assert "once more" in win.tree_drill_status.text().lower()
        asked.append(tr.board.epd())
        m = chess.Move.from_uci(tr.expected_solution().uci)
        win._tree_drill_on_move(m.from_square, m.to_square)
    assert asked == learned
    assert len([e for e in win.stats_store.events if e.correct]) == n_new   # nur die Abfragen
    assert win._due_passed == 0 and win._due_learned == n_new             # nicht doppelt gezählt
    assert not win.drill_summary.isHidden()


def test_learn_toggle_off_quizzes_new(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win._drill_learn_new = True
    win._start_due_session()
    assert win._drill_learn_active is True
    win.drill_learn_check.setChecked(False)        # Learn aus -> abfragen
    assert win._drill_learn_active is False
    assert win.tree_drill_board.solution_squares is None


def _sided_tree(win):
    return [t for t in win.tree_store.all() if t.side in ("white", "black")][0]


def test_learn_mode_does_not_freeze_a_later_tree_drill(tmp_path, monkeypatch):
    """S1-Regression: im Learn-Modus einer Tagessitzung stehen bleiben und dann zu
    einem freien Baum-Drill wechseln darf das Brett NICHT taub machen."""
    win = _win(tmp_path, monkeypatch)
    win._drill_learn_new = True
    win._start_due_session()
    assert win._drill_learn_active is True          # steckt im Learn-Modus
    # ohne »Verstanden« zu klicken in einen freien Baum-Drill wechseln
    win._start_tree_drill(_sided_tree(win))
    assert win._drill_learn_active is False          # Lern-Flag zurückgesetzt -> Brett nimmt Züge an
    assert win._tree_trainer is not None


def test_manual_checkbox_stays_in_sync_after_due_session(tmp_path, monkeypatch):
    """S2-Regression: das »Gegnerzüge selbst spielen«-Häkchen und das tatsächliche
    Verhalten dürfen nach einer Tagessitzung nicht auseinanderlaufen."""
    win = _win(tmp_path, monkeypatch)
    win._start_tree_drill(_sided_tree(win))
    win.drill_manual_check.setChecked(True)          # Nutzer will Gegnerzüge selbst spielen
    assert win._drill_manual is True
    win._start_due_session()                         # Tagessitzung setzt _drill_manual intern auf False
    win._start_tree_drill(_sided_tree(win))          # zurück in den Baum-Drill
    assert win._drill_manual == win.drill_manual_check.isChecked()   # Häkchen ist maßgeblich, kein Widerspruch


def test_line_context_reads_like_a_book(tmp_path, monkeypatch):
    """Zugfolge beim Üben »wie im Buch«: 1.e4 e5 2.Nf3 — nicht »1.e4 1…e5 2.Nf3«."""
    import re
    win = _win(tmp_path, monkeypatch)
    win._drill_learn_new = False
    win._start_due_session()
    tr = win._tree_trainer
    while len(tr.board.move_stack) < 2 and not tr.is_finished():   # mind. ein Zugpaar
        sol = tr.expected_solution()
        tr.play_user_move_uci(sol.uci)
    win._drill_update_context()
    txt = win.tree_drill_line.text()
    assert re.search(r"\d…", txt) is None or txt.startswith("1…"), txt
    assert "  " not in txt.replace("  …?", ""), txt
