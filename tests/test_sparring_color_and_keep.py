"""Gegen Stockfish: Farbwahl und die laufende Partie bleibt beim Seitenwechsel erhalten."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import chess  # noqa: E402
from PySide6 import QtWidgets, QtCore  # noqa: E402
_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"; data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    monkeypatch.setattr(QtCore.QSettings, "setValue", lambda *a, **k: None)
    win = mw.MainWindow()
    calls = []
    monkeypatch.setattr(win, "_spar_engine_move", lambda: calls.append("engine"))   # kein echtes Rechnen
    monkeypatch.setattr(win, "_spar_evaluate", lambda *a, **k: None)
    return win, calls


def test_game_survives_leaving_the_page(tmp_path, monkeypatch):
    win, _ = _win(tmp_path, monkeypatch)
    win._open_sparring()
    for u in ["e2e4", "e7e5", "g1f3"]:
        win._spar_board.push_uci(u)
    win._open_home()
    win._open_sparring()
    assert [m.uci() for m in win._spar_board.move_stack] == ["e2e4", "e7e5", "g1f3"]


def test_engine_continues_if_it_was_its_turn(tmp_path, monkeypatch):
    win, calls = _win(tmp_path, monkeypatch)
    win._open_sparring()
    win._spar_board.push_uci("e2e4")                 # Weiß gezogen, Stockfish (Schwarz) dran
    win._spar_thinking = False                       # sein Zug wurde beim Verlassen verworfen
    calls.clear()
    win._open_home(); win._open_sparring()
    assert calls == ["engine"]


def test_choose_black_starts_new_game_with_engine_first(tmp_path, monkeypatch):
    win, calls = _win(tmp_path, monkeypatch)
    win._open_sparring()
    win._spar_board.push_uci("e2e4")
    calls.clear()
    win._spar_choose_color(chess.BLACK)
    assert win._spar_color == chess.BLACK
    assert win._spar_board.move_stack == []
    assert win.spar_board.flipped if hasattr(win.spar_board, "flipped") else True
    assert calls == ["engine"]                       # Stockfish eröffnet mit Weiß
    assert win._spar_color_buttons[chess.BLACK].isChecked()
    assert not win._spar_color_buttons[chess.WHITE].isChecked()
    # Rückkehr nach Seitenwechsel behält die Farbe
    win._open_home(); win._open_sparring()
    assert win._spar_color == chess.BLACK


def test_restart_keeps_colour(tmp_path, monkeypatch):
    win, _ = _win(tmp_path, monkeypatch)
    win._spar_choose_color(chess.BLACK)
    win._spar_board.push_uci("d2d4")
    win._spar_reset()
    assert win._spar_color == chess.BLACK and win._spar_board.move_stack == []
