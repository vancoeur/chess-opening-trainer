"""Blitz-Ablauf nach dem Red-Team 2026-12-05 (Achims Vorgaben):
»Los« startet die Uhr; richtig = GRÜN, falsch = ROT + richtiger Zug grün, Fehler zählen,
danach weiter (kein Festhängen); nur gelernte Stellungen ohne Lehrmaterial; keine
»Idee«; Farbe steht oben; Uhr rot in den letzten 10 s; Seite verlassen = Runde sauber
beendet (nichts landet im Lernplan)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from _learned import learn_all  # noqa: E402

import chess  # noqa: E402
import pytest  # noqa: E402
from PySide6 import QtCore, QtWidgets  # noqa: E402

from opening_trainer.repertoire_tree import RepertoireTree  # noqa: E402
from qt_app import i18n  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    prev = i18n.language()
    i18n.set_language("de")
    w = mw.MainWindow()
    yield w
    i18n.set_language(prev)
    w._blitz_stop()
    w._stop_all_threads()
    w.deleteLater()


def _caro(win, name="Caro", comment=""):
    tr = RepertoireTree.new(name, "black")
    p = tr.root_id
    for u in ["e2e4", "c7c6", "d2d4", "d7d5"]:
        p = tr.add_child(p, u, comment=comment if u in ("c7c6", "d7d5") else "").id
    win.tree_store.add(tr)
    return tr


def _start(win):
    learn_all(win)
    win._start_blitz_session()


def _sol(win):
    return chess.Move.from_uci(win._tree_trainer.expected_solution().uci)


def _wrong_move(win):
    b = win._tree_trainer.board
    sol = _sol(win)
    return next(m for m in b.legal_moves if m != sol)


def test_clock_waits_for_go_and_moves_are_blocked(win):
    _caro(win)
    _start(win)
    assert win._blitz_waiting and not win._blitz_timer.isActive()
    assert win.blitz_go_btn.isVisibleTo(win)
    m = _sol(win)
    win._tree_drill_on_move(m.from_square, m.to_square)
    assert win._blitz_score == 0                         # vor »Los« zählt nichts
    win._drill_enter_key()                               # Enter = Los
    assert not win._blitz_waiting and win._blitz_timer.isActive()
    assert not win.blitz_go_btn.isVisibleTo(win)


def test_correct_move_turns_green_then_next(win):
    _caro(win)
    _start(win)
    win._blitz_go()
    m = _sol(win)
    win._tree_drill_on_move(m.from_square, m.to_square)
    assert win._blitz_score == 1
    assert win.tree_drill_board.correct_squares == (m.from_square, m.to_square)
    assert win.tree_drill_status.property("tone") == "ok"
    assert win._blitz_busy                               # kurze Pause, Brett gesperrt
    win._tree_drill_on_move(m.from_square, m.to_square)
    assert win._blitz_score == 1
    win._blitz_after_pause(win._blitz_round)
    assert not win._blitz_busy and win.tree_drill_board.correct_squares is None
    assert win.tree_drill_status.property("tone") == ""


def test_wrong_move_red_shows_answer_counts_and_moves_on(win):
    _caro(win)
    _start(win)
    win._blitz_go()
    sol, bad = _sol(win), _wrong_move(win)
    win._tree_drill_on_move(bad.from_square, bad.to_square)
    assert win._blitz_wrong == 1 and win._blitz_score == 0
    assert win.tree_drill_board.wrong_square == bad.to_square
    assert win.tree_drill_board.solution_squares == (sol.from_square, sol.to_square)
    assert win.tree_drill_status.property("tone") == "bad"
    assert "Falsch" in win.tree_drill_status.text()
    assert "✗ 1" in win.blitz_score_label.text()
    win._tree_drill_on_move(sol.from_square, sol.to_square)   # nachträglich richtig: kein Punkt
    assert win._blitz_score == 0
    win._blitz_after_pause(win._blitz_round)
    assert win._tree_trainer is not None and not win._blitz_busy


def test_stale_pause_timer_is_ignored_after_restart(win):
    _caro(win)
    _start(win)
    win._blitz_go()
    old = win._blitz_round
    m = _sol(win)
    win._tree_drill_on_move(m.from_square, m.to_square)
    win._tree_drill_restart()                            # »Neu« mitten in der Pause
    queue_before = list(win._due_queue)
    win._blitz_after_pause(old)                          # verspäteter Timer der alten Runde
    assert win._due_queue == queue_before and win._blitz_waiting


def test_only_learned_positions_and_no_lessons(win, monkeypatch):
    _caro(win)
    _caro(win, name="Instructive Game #4")
    learn_all(win)
    win._start_blitz_session()
    names = {tr.name for tr, _, _ in win._blitz_pool}
    assert names == {"Caro"}
    shown = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "information", lambda *a, **k: shown.append(a[2]))
    win._blitz_stop()
    win.position_schedule.cards.clear()                 # nichts gelernt
    win._start_blitz_session()
    assert shown and "schon gelernt" in shown[-1] and not win._blitz


def test_header_names_colour_and_no_idea_note(win):
    _caro(win, comment="Hier spielt man natürlich c6 und d5")
    _start(win)
    assert win.tree_drill_name.text().startswith("Du spielst Schwarz · ")
    assert not win.tree_drill_note.isVisibleTo(win)


def test_clock_turns_red_in_last_ten_seconds(win):
    _caro(win)
    _start(win)
    win._blitz_go()
    win._blitz_remaining = 12
    win._blitz_tick()
    assert (win.blitz_clock.property("tone") or "") == ""
    win._blitz_tick()
    assert win.blitz_clock.property("tone") == "bad"
    win._blitz_remaining = 1
    win._blitz_tick()                                    # Ablauf: nicht mehr rot, Endstand
    assert (win.blitz_clock.property("tone") or "") == ""
    assert "0 richtig · 0 falsch" in win.tree_drill_status.text()


def test_solution_after_time_up_keeps_final_score(win):
    _caro(win)
    _start(win)
    win._blitz_go()
    win._blitz_remaining = 1
    win._blitz_tick()
    final = win.tree_drill_status.text()
    win._tree_drill_solution()
    assert win.tree_drill_status.text() == final
    assert win.tree_drill_feedback.text().startswith("Lösung:")


def test_leaving_mid_round_never_writes_schedule(win):
    """Red-Team H1: nach Seitenwechsel + »Zurück« stand ein scheinbares Blitz-Brett da,
    dessen Züge Lernplan und Statistik veränderten."""
    import qt_app.main_window as mw
    _caro(win)
    _start(win)
    win._blitz_go()
    cards = dict(win.position_schedule.cards)
    win._open_library()
    win._go_back()
    _app.processEvents()
    assert win.stack.currentIndex() == 10
    assert win._tree_trainer is None and not win._blitz
    assert "Blitz-Runde beendet" in win.tree_drill_status.text()
    for sq_from, sq_to in ((chess.C7, chess.C6), (chess.D7, chess.D5)):
        win._tree_drill_on_move(sq_from, sq_to)
    assert dict(win.position_schedule.cards) == cards and win.stats_store.events == []
    assert win._nav_active_for(10) == mw.NAV_BLITZ
    win._tree_drill_restart()                            # »Neu« = neue Blitz-Runde
    assert win._blitz and win._blitz_waiting
