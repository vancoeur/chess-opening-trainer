"""Beschädigter Stockfish-Zwischenspeicher wird gesichert (».defekt«) und beim Start gemeldet."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets, QtCore  # noqa: E402
_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from opening_trainer.analysis_cache import AnalysisCache  # noqa: E402


def test_damaged_cache_keeps_copy(tmp_path):
    p = tmp_path / "analysis_cache.json"
    p.write_text('{"format": 2, "entries": {"a": ')
    c = AnalysisCache.load(p)
    assert c.damaged is True
    assert (tmp_path / "analysis_cache.json.defekt").read_text() == '{"format": 2, "entries": {"a": '


def test_intact_cache_not_flagged(tmp_path):
    p = tmp_path / "analysis_cache.json"
    p.write_text('{"format": 2, "entries": {}}')
    assert AnalysisCache.looks_truncated(p) is False
    assert AnalysisCache.load(p).damaged is False


def test_startup_reports_truncated_cache(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"; data.mkdir()
    (data / "analysis_cache.json").write_text('{"format": 2, "entries": {"x": {"de')
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    monkeypatch.setattr(QtCore.QSettings, "setValue", lambda *a, **k: None)
    monkeypatch.setattr(mw.MainWindow, "_warn_damaged_files", lambda self: None)
    win = mw.MainWindow()
    assert "analysis_cache.json" in win._damaged_files
    assert (data / "analysis_cache.json.defekt").exists()
