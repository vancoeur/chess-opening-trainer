"""»Frei durchspielen«: die Kapitel-Auswahl ist aufsteigend nach ECO-Code sortiert
(Achim 2026-12-09); Kapitel ohne Code stehen am Ende."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

from opening_trainer.opening_id import eco_sort_key  # noqa: E402
from opening_trainer.repertoire_tree import RepertoireTree  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_eco_sort_key_orders_codes_then_names():
    titles = ["E05 · Catalan", "B13 · Caro-Kann Exchange", "Mein Kapitel", "A50 · Indian",
              "B10 · Caro-Kann Two Knights", "B10 · Caro-Kann Breyer", "D56 · QGD Lasker"]
    assert sorted(titles, key=eco_sort_key) == [
        "A50 · Indian", "B10 · Caro-Kann Breyer", "B10 · Caro-Kann Two Knights",
        "B13 · Caro-Kann Exchange", "D56 · QGD Lasker", "E05 · Catalan", "Mein Kapitel"]


def _tree(name, ucis, side):
    t = RepertoireTree.new(name, side)
    p = t.root_id
    for u in ucis:
        p = t.add_child(p, u).id
    return t


def test_drill_combo_is_sorted_by_eco(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    # absichtlich in falscher Reihenfolge anlegen
    win.tree_store.add(_tree("Katalanisch", ["d2d4", "g8f6", "c2c4", "e7e6", "g2g3"], "white"))
    win.tree_store.add(_tree("Caro Vorstoss", ["e2e4", "c7c6", "d2d4", "d7d5", "e4e5", "c8f5"], "black"))
    win.tree_store.add(_tree("Russisch", ["e2e4", "e7e5", "g1f3", "g8f6"], "black"))
    win._drill_refresh_combo()
    labels = [win.tree_drill_combo.itemText(i) for i in range(win.tree_drill_combo.count())]
    codes = [lab.split(" · ")[0] for lab in labels]
    assert codes == sorted(codes), labels
    assert codes == ["A50", "B12", "C42"], labels
