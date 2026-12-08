"""Achim 2026-12-08 (Redteam): nach einem richtigen Zug MIT Idee bleibt die Stellung
samt Idee stehen, bis man »Weiter« drückt (Knopf/Leertaste). Vorher stand die Idee
schon unter der nächsten, fremden Stellung. Ohne Idee geht es wie bisher gleich weiter."""
import os
from datetime import date, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

from opening_trainer.repertoire_tree import RepertoireTree  # noqa: E402
from opening_trainer.scheduler import Card  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    from qt_app import i18n
    monkeypatch.setattr(i18n, "_LANG", "en")
    caro = RepertoireTree.new("Caro", "black")
    n1 = caro.add_child(caro.root_id, "e2e4").id
    n2 = caro.add_child(n1, "c7c6", comment="Solide: erst c6, dann d5.").id
    n3 = caro.add_child(n2, "d2d4").id
    caro.add_child(n3, "d7d5")                          # ohne Kommentar
    win.tree_store.add(caro)
    y = (date.today() - timedelta(days=1)).isoformat()
    from opening_trainer.tree_session import build_user_position_index
    for epd in build_user_position_index([caro], chess.BLACK):
        win.position_schedule.set_card(epd, Card(interval_days=3, ease=2.5, due=y, reps=2, last_reviewed=y))
    win._drill_learn_new = False
    return win, caro


def test_idea_waits_for_continue_then_next_position_is_clean(tmp_path, monkeypatch):
    win, caro = _win(tmp_path, monkeypatch)
    win._run_position_session(
        [(caro, nid, chess.BLACK) for nid, n in caro.nodes.items() if n.move_uci in ("e2e4", "d2d4")],
        "TEST", kind="due")
    assert win._tree_trainer.board.fullmove_number == 1        # nach 1.e4
    win._tree_drill_on_move(chess.C7, chess.C6)                 # richtig, MIT Idee
    assert not win.drill_next_btn.isHidden()                    # »Weiter« steht bereit
    assert "Solide" in win.tree_drill_note.text()               # Idee bei DIESER Stellung
    assert "1…c6" in win.tree_drill_note.text()
    line = win.tree_drill_line.text()
    assert line.rstrip().endswith("c6") and "d4" not in line    # Zeile = Brett, kein 2.d4
    assert win.tree_drill_board.correct_squares is not None     # grün bleibt stehen
    assert len(win._due_queue) == 1                             # nächste wartet
    before = win._tree_trainer
    win._tree_drill_on_move(chess.D7, chess.D5)                 # Züge sind gesperrt
    assert win._tree_trainer is before
    win._drill_continue()                                       # »Weiter«
    assert win.drill_next_btn.isHidden()
    assert win.tree_drill_note.text() == ""                     # keine Idee unter fremder Stellung
    assert win._tree_trainer.board.fullmove_number == 2         # nach 2.d4


def test_without_idea_it_continues_at_once(tmp_path, monkeypatch):
    win, caro = _win(tmp_path, monkeypatch)
    win._run_position_session(
        [(caro, nid, chess.BLACK) for nid, n in caro.nodes.items() if n.move_uci == "d2d4"],
        "TEST", kind="due")
    win._tree_drill_on_move(chess.D7, chess.D5)                 # richtig, OHNE Idee
    assert win.drill_next_btn.isHidden()
    assert win.drill_summary.isVisibleTo(win)                   # Runde gleich zu Ende


def test_blitz_never_waits(tmp_path, monkeypatch):
    win, caro = _win(tmp_path, monkeypatch)
    win._drill_idea = "💡 Idee: x"
    win._blitz = True
    win._drill_show_right(chess.Board(), chess.Move.from_uci("e2e4"), lambda: None)
    assert win.drill_next_btn.isHidden()
    win._blitz = False
