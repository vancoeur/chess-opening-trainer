"""Seitenleiste markiert die laufende Übung (Fund 2026-12-01: bei »Heute fällig« und »Blitz«
war fälschlich »Frei durchspielen« markiert — alle drei nutzen dieselbe Drill-Seite)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from _learned import learn_all  # noqa: E402

from PySide6 import QtWidgets  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

PGN = """[Event "x"]
[ChapterName "B18 Caro-Kann"]

1. e4 c6 2. d4 d5 3. Nc3 dxe4 4. Nxe4 Bf5 *
"""


def _active(win):
    return [k for k, b in win._nav_buttons.items() if b.objectName() == "navon"]


def test_sidebar_marks_the_running_practice(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    monkeypatch.setattr(win._eval_settings, "setValue", lambda *a, **k: None)
    f = tmp_path / "Schwarz Caro.pgn"
    f.write_text(PGN)
    win._add_pgn_source(str(f))
    win._auto_fill_sides_by_filename()
    win.show()
    win._start_due_session()
    _app.processEvents()
    assert _active(win) == [11]                      # Heute fällig
    learn_all(win)
    win._start_blitz_session()
    _app.processEvents()
    assert _active(win) == [mw.NAV_BLITZ]            # Blitz
    win._open_tree_drill()
    _app.processEvents()
    assert _active(win) == [10]                      # Frei durchspielen
    win._open_home()
    _app.processEvents()
    assert _active(win) == [12]
