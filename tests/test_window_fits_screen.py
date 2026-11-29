"""Rückmeldung Abnahme Auftrag 5: »das Gesamtfenster ist viel zu groß«. Keine Seite darf
das Fenster breiter machen als ein MacBook-Bildschirm (1440 × 900 pt)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtWidgets  # noqa: E402

import qt_app.main_window as mw  # noqa: E402

MACBOOK = (1440, 900)


def _win(tmp_path, monkeypatch):
    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    d = tmp_path / "data"
    d.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: d)
    return mw.MainWindow()


def test_minimum_window_size_fits_a_macbook(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    hint = win.minimumSizeHint()
    assert hint.width() <= MACBOOK[0] - 40 and hint.height() <= MACBOOK[1] - 60
    assert win.stack.widget(14).minimumSizeHint().width() < 900          # Theorieanalyse scrollt


def test_oversized_saved_geometry_is_clamped(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win.resize(5000, 4000)
    win.move(-3000, -3000)
    win._fit_to_screen()
    avail = win.screen().availableGeometry()
    assert win.width() <= avail.width() and win.height() <= avail.height()
    assert avail.contains(QtCore.QPoint(win.x(), win.y()))
