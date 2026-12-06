"""»Baum löschen« bei einem Kapitel aus einer PGN-Datei löscht nicht scheinbar,
sondern erklärt, wo es herkommt (Entscheidung 2026-12-06)."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets, QtCore  # noqa: E402
_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_file_chapter_is_not_deleted_but_explained(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    from opening_trainer.repertoire_tree import RepertoireTree
    data = tmp_path / "data"; data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    monkeypatch.setattr(QtCore.QSettings, "setValue", lambda *a, **k: None)
    shown = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "information", lambda *a, **k: shown.append(a[2]))
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: (_ for _ in ()).throw(AssertionError("nicht fragen")))
    win = mw.MainWindow()
    tr = RepertoireTree.new("Caro", "black")
    tr.headers.update({"_auto": "1", "_source": "Schwarz - Caro.pgn"})
    win.tree_store.add(tr)
    win.editor_tree = tr
    win._editor_delete_tree()
    assert tr.id in win.tree_store.trees
    assert shown and "Schwarz - Caro.pgn" in shown[0]
