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
