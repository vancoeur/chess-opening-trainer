"""Gemeinsame Test-Einstellungen."""
import pytest


@pytest.fixture(autouse=True)
def _drill_no_green_pause(monkeypatch):
    """Beim Üben bleibt ein richtiger Zug kurz grün stehen, bevor es weitergeht
    (DRILL_RIGHT_MS). In Tests sofort weiter — sonst müsste jeder Test warten.
    Wer die Pause selbst prüfen will, setzt den Wert im Test wieder hoch."""
    import qt_app.main_window as mw
    monkeypatch.setattr(mw, "DRILL_RIGHT_MS", 0)


@pytest.fixture(autouse=True)
def _isolated_qsettings(monkeypatch, tmp_path):
    """Tests dürfen Achims ECHTE App-Einstellungen (Sprache, Farben, Brett …) weder
    lesen noch schreiben (2026-12-08: die echte Sprache »en« ließ Blitz-Tests scheitern).
    Jede QSettings-Instanz zeigt deshalb auf eine Wegwerf-Datei je Test. Ohne gespeicherte
    Sprache gilt die Sprache, die der Test über ``i18n`` eingestellt hat."""
    from PySide6 import QtCore
    from qt_app import i18n
    ini = str(tmp_path / "qsettings-test.ini")
    real = QtCore.QSettings

    class _TestSettings(real):
        def __init__(self, *args, **kwargs):
            super().__init__(ini, real.IniFormat)

        def value(self, key, defaultValue=None, type=None):   # noqa: A002 (Qt-Name)
            if key == "language" and not self.contains(key):
                return i18n.language()
            if type is None:
                return super().value(key, defaultValue)
            return super().value(key, defaultValue, type=type)

    monkeypatch.setattr(QtCore, "QSettings", _TestSettings)


@pytest.fixture(autouse=True)
def _leave_nothing_behind():
    """Jeder Test räumt hinter sich auf (2026-12-20): viele Tests schließen ihr Fenster nicht.
    Lief darin noch eine Bewertung, brach Qt später mitten in einem fremden Test ab (»QThread:
    Destroyed while thread is still running«, nur wenn alle Tests in einem Stück laufen, also auf
    GitHub). Auch die Sprache und offene Dialoge wirkten in spätere Tests hinein."""
    from PySide6 import QtWidgets
    from qt_app import i18n
    from qt_app.board_panel import _LIVE_SERVICES
    language = i18n.language()
    yield
    for service in list(_LIVE_SERVICES):
        service.shutdown()
    for _ in range(20):
        dialog = QtWidgets.QApplication.activeModalWidget()
        if dialog is None:
            break
        dialog.hide()
    i18n.set_language(language)
