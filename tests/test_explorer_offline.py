"""Explorer ohne Netz: es erscheint eine Fehlermeldung statt ewig »Lädt …«."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import chess  # noqa: E402
from PySide6 import QtWidgets, QtNetwork, QtCore  # noqa: E402
_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class _FakeReply:
    def __init__(self, fen):
        self._fen = fen
    def property(self, name): return self._fen
    def error(self): return QtNetwork.QNetworkReply.NetworkError.HostNotFoundError
    def errorString(self): return "Host not found"
    def attribute(self, a): return None
    def readAll(self): return QtCore.QByteArray(b"")
    def deleteLater(self): pass


def test_network_error_shows_message(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    monkeypatch.setattr(mw, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(QtCore.QSettings, "setValue", lambda *a, **k: None)
    win = mw.MainWindow()
    monkeypatch.setattr(win, "_explorer_fetch", lambda *a, **k: None)   # kein Netz
    win._explorer_board = chess.Board()
    win._on_explorer_reply(_FakeReply(chess.Board().fen()))
    txt = win.explorer_status.text()
    assert "Lichess" in txt and ("erreichbar" in txt or "reachable" in txt)
