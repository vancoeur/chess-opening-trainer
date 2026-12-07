"""Gemeinsame Test-Einstellungen."""
import pytest


@pytest.fixture(autouse=True)
def _drill_no_green_pause(monkeypatch):
    """Beim Üben bleibt ein richtiger Zug kurz grün stehen, bevor es weitergeht
    (DRILL_RIGHT_MS). In Tests sofort weiter — sonst müsste jeder Test warten.
    Wer die Pause selbst prüfen will, setzt den Wert im Test wieder hoch."""
    import qt_app.main_window as mw
    monkeypatch.setattr(mw, "DRILL_RIGHT_MS", 0)
