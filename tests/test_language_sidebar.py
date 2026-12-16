"""Sprache ist IMMER sichtbar umschaltbar: »Deutsch | English« unten in der
Seitenleiste, in beiden Oberflächen gleich beschriftet (Achim 2026-12-08)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    monkeypatch.setattr(win._eval_settings, "setValue", lambda *a, **k: None)
    return win


def test_sidebar_switches_language_both_ways(tmp_path, monkeypatch):
    from qt_app import i18n
    win = _win(tmp_path, monkeypatch)
    win._set_language("de")
    btns = win._lang_buttons
    assert btns["de"].text() == "Deutsch" and btns["en"].text() == "English"
    assert btns["de"].isChecked()                               # aktive Sprache markiert

    btns["en"].click()
    assert i18n.language() == "en"
    assert win.lib_title.text() == "All openings"
    # nach dem Neuaufbau: gleiche Beschriftung, jetzt English markiert
    btns = win._lang_buttons
    assert btns["de"].text() == "Deutsch"
    assert btns["en"].isChecked()

    btns["de"].click()                                     # Rückweg mit einem Klick
    assert i18n.language() == "de"
    assert win.lib_title.text() == "Alle Eröffnungen"


def test_language_buttons_live_on_the_settings_page(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win.resize(1400, 900)
    win.show()
    win._open_settings()
    _app.processEvents()
    assert win.stack.currentIndex() == 15
    assert win._lang_buttons["de"].isVisibleTo(win) and win._lang_buttons["en"].isVisibleTo(win)
