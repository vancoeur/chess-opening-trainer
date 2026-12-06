"""Entfernen einer Quelle löscht nur DEREN Seiten-Zuordnungen — auch wenn ein
anderer Repertoire-Ordner gerade nicht erreichbar ist (Datenverlust-Schutz)."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets, QtCore  # noqa: E402
_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

PGN = '[Event "K"]\n\n1. e4 c6 *\n'


def test_missing_folder_keeps_its_sides(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"; data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    monkeypatch.setattr(QtCore.QSettings, "setValue", lambda *a, **k: None)
    win = mw.MainWindow()
    folder = tmp_path / "Rep"; folder.mkdir()
    (folder / "Schwarz - Caro.pgn").write_text(PGN)
    other = tmp_path / "carlsen.pgn"; other.write_text(PGN)
    win.opening_sides.sides = {"Schwarz - Caro.pgn\tK": "black", "carlsen.pgn\tK": "white"}
    folder.rename(tmp_path / "Rep_weg")          # Ordner kurz nicht erreichbar
    win._prune_sides_of_removed(str(other), [str(folder)])
    assert win.opening_sides.sides == {"Schwarz - Caro.pgn\tK": "black"}
