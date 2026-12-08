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
    assert btns["de"].objectName() == "navon"            # aktive Sprache markiert

    btns["en"].click()
    assert i18n.language() == "en"
    assert win.lib_title.text() == "Your openings"
    # nach dem Neuaufbau: gleiche Beschriftung, jetzt English markiert
    btns = win._lang_buttons
    assert btns["de"].text() == "Deutsch"
    assert btns["en"].objectName() == "navon"

    btns["de"].click()                                     # Rückweg mit einem Klick
    assert i18n.language() == "de"
    assert win.lib_title.text() == "Deine Eröffnungen"


def test_sidebar_language_buttons_visible_on_every_page(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win.resize(1400, 900)
    win.show()
    for idx in range(win.stack.count()):
        win.stack.setCurrentIndex(idx)
        _app.processEvents()
        assert not win._lang_buttons["de"].isHidden()
        assert win._lang_buttons["de"].isVisibleTo(win)
