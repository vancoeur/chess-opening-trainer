"""Fehlzüge werden sofort gespeichert (auch ohne späteren richtigen Zug), genau
einmal je Stellung; »Lösung zeigen« wird als »Lösung angesehen« gespeichert."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import chess  # noqa: E402
from PySide6 import QtWidgets, QtCore  # noqa: E402
_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    from opening_trainer.repertoire_tree import RepertoireTree
    data = tmp_path / "data"; data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    monkeypatch.setattr(QtCore.QSettings, "setValue", lambda *a, **k: None)
    win = mw.MainWindow()
    tr = RepertoireTree.new("Caro", "black")
    p = tr.root_id
    for u in ["e2e4", "c7c6", "d2d4", "d7d5"]:
        p = tr.add_child(p, u).id
    win.tree_store.add(tr)
    return win, tr


def _start(win, tr):
    win._start_tree_drill(tr)


def _wrong(win):
    win._tree_drill_on_move(chess.E7, chess.E5)       # 1…e5 statt 1…c6


def _right(win):
    sol = win._tree_trainer.expected_solution()
    m = chess.Move.from_uci(sol.uci)
    win._tree_drill_on_move(m.from_square, m.to_square)


def test_wrong_then_leave_is_saved(tmp_path, monkeypatch):
    win, tr = _win(tmp_path, monkeypatch)
    _start(win, tr)
    _wrong(win)
    ev = [e for e in win.stats_store.events if not e.correct]
    assert len(ev) == 1 and ev[0].played_san == "e5" and ev[0].expected_san == "c6"


def test_wrong_twice_then_right_saves_one_miss(tmp_path, monkeypatch):
    win, tr = _win(tmp_path, monkeypatch)
    _start(win, tr)
    _wrong(win); _wrong(win); _right(win)
    evs = win.stats_store.events
    assert [(e.correct, e.played_san) for e in evs] == [(False, "e5")]


def test_solution_saved_as_looked_at(tmp_path, monkeypatch):
    win, tr = _win(tmp_path, monkeypatch)
    _start(win, tr)
    win._tree_drill_solution()
    _right(win)
    evs = win.stats_store.events
    assert [(e.correct, e.played_san) for e in evs] == [(False, None)]
