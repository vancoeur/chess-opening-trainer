"""Aufräumen verwaister/eigener Bäume: »Repertoire leeren« entfernt jetzt ALLE
Bäume, und die Liste der »eigenen Bäume« zeigt die Nicht-Auto-Bäume. Offscreen.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

from opening_trainer.repertoire_tree import RepertoireTree, BLACK  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    return mw.MainWindow()


def _tree(name, auto, ucis=("e2e4", "c7c6")):
    t = RepertoireTree.new(name, BLACK)
    p = t.root_id
    for u in ucis:
        p = t.add_child(p, u).id
    if auto:
        t.headers["_auto"] = "1"
    return t


def test_custom_trees_lists_only_non_auto(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win.tree_store.add(_tree("auto", auto=True))
    win.tree_store.add(_tree("ghost", auto=False))
    customs = win._custom_trees()
    assert len(customs) == 1
    assert customs[0].name == "ghost"


def _click_role(role):
    """Rückfrage automatisch beantworten: den Knopf mit dieser Rolle drücken."""
    def fake_exec(box):
        for b in box.buttons():
            if box.buttonRole(b) == role:
                b.click()
        return 0
    return fake_exec


def test_clear_repertoire_removes_all_trees(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win.tree_store.add(_tree("auto", auto=True))
    win.tree_store.add(_tree("ghost", auto=False))
    # »Abbrechen« (vorausgewählt) lässt alles stehen
    monkeypatch.setattr(QtWidgets.QMessageBox, "exec",
                        _click_role(QtWidgets.QMessageBox.ButtonRole.RejectRole))
    win._reset_repertoire()
    assert len(win.tree_store.all()) == 2
    # »Alles leeren«
    win.tree_store.save(win.trees_path)
    monkeypatch.setattr(QtWidgets.QMessageBox, "exec",
                        _click_role(QtWidgets.QMessageBox.ButtonRole.DestructiveRole))
    win._reset_repertoire()
    assert win.tree_store.all() == []           # auch die Geister sind weg
    assert win._catalog() == []
    backups = list(win.trees_path.parent.glob("repertoire_trees.json.vor-leeren-*"))
    assert len(backups) == 1 and "ghost" in backups[0].read_text()   # selbst gebaute Bäume rettbar
