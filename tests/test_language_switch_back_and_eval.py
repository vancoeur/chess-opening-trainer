"""Nach einem Sprachwechsel führt »‹ Zurück« zur vorigen Seite (nicht auf die
leere Seite 0), und der Bewertungsdienst hält keine gelöschten Bretter mehr."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets, QtCore  # noqa: E402
_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    from qt_app import i18n
    data = tmp_path / "data"; data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    monkeypatch.setattr(QtCore.QSettings, "setValue", lambda *a, **k: None)
    lang0 = i18n.current_language() if hasattr(i18n, "current_language") else None
    return mw.MainWindow(), lang0


def test_back_after_language_switch(tmp_path, monkeypatch):
    win, _ = _win(tmp_path, monkeypatch)
    win._open_home(); win.stack.setCurrentIndex(13); win.stack.setCurrentIndex(9)
    win._set_language("en")
    win._go_back()
    assert win.stack.currentIndex() == 13
    win._set_language("de")


def test_eval_service_forgets_deleted_boards():
    import shiboken6
    from qt_app.board_panel import EvalService, BoardPanel
    from qt_app.board_view import BoardView
    svc = EvalService(None, cache_path=None, enabled=False)
    keep = BoardPanel(BoardView(), svc)
    gone = BoardPanel(BoardView(), svc)
    n = len(svc._live_panels())
    shiboken6.delete(gone)                    # wie die Bretter der alten Oberfläche
    assert len(svc._live_panels()) == n - 1
    svc._deliver("x", 10, 0)                  # darf nicht an gelöschten Brettern scheitern
    assert keep in svc._panels
