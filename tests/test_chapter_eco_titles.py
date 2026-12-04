"""Überall dieselbe Eröffnungs-Bezeichnung: ECO-Code + Name aus den Zügen des Kapitels
(wie in »Alle Eröffnungen«) — Fortschritt, Fehlerliste, Übe-Auswahl, Editor, Prüfung,
Theorieanalyse. Lernstand/Notizen hängen weiter am Kapitelnamen. Offscreen gegen die
echte ``MainWindow``."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

from opening_trainer.repertoire_tree import RepertoireTree  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

ADV = ["e2e4", "c7c6", "d2d4", "d7d5", "e4e5", "c8f5"]
EXCH = ["e2e4", "c7c6", "d2d4", "d7d5", "e4d5", "c6d5"]


def _win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    return mw.MainWindow()


def _tree(name, ucis, side="black"):
    t = RepertoireTree.new(name, side)
    p = t.root_id
    for u in ucis:
        p = t.add_child(p, u).id
    return t


def test_chapter_name_shows_eco_title(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win.tree_store.add(_tree("Caro – Vorstoß meine Fassung", ADV))
    assert win._tname("Caro – Vorstoß meine Fassung") == "B12 · Caro-Kann Defense: Advance Variation"
    assert win._chapter_moves_text("Caro – Vorstoß meine Fassung").startswith("1.e4 c6 2.d4 d5 3.e5")


def test_unknown_or_unnamed_falls_back_to_chapter_name(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    assert win._tname("Gibt es nicht") == "Gibt es nicht"
    win.tree_store.add(_tree("Leer", []))
    assert win._tname("Leer") == "Leer"


def test_same_title_gets_moves_in_choice_lists(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win.tree_store.add(_tree("A", ADV + ["g1f3", "e7e6", "f1e2", "c6c5"]))      # Short-Variante
    win.tree_store.add(_tree("B", ADV + ["g1f3", "e7e6", "f1e2", "b8d7"]))      # dieselbe, später anders
    win.tree_store.add(_tree("C", EXCH))
    a, b, c = (win._tname_unique(n) for n in "ABC")
    assert win._tname("A") == win._tname("B")           # gleicher ECO-Titel …
    assert a != b and " — 1.e4 c6" in a                 # … -> Zugfolge dran, unterscheidbar
    assert " — " not in c                               # eindeutig -> nur der Titel


def test_cache_follows_tree_changes(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    tr = _tree("X", ["e2e4", "c7c6"])
    win.tree_store.add(tr)
    before = win._tname("X")
    tip = [n for n in tr.iter_nodes() if not n.children_ids][0].id
    q = tr.add_child(tip, "d2d4").id
    q = tr.add_child(q, "d7d5").id
    tr.add_child(q, "e4e5")
    assert win._tname("X") != before and "Advance" in win._tname("X")


def test_editor_combo_and_progress_use_titles(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win.tree_store.add(_tree("Mein Caro", ADV))
    win._editor_refresh_combo()
    items = [win.editor_tree_combo.itemText(i) for i in range(win.editor_tree_combo.count())]
    assert any(i.startswith("B12 · Caro-Kann Defense") for i in items)
    assert "Mein Caro" not in items
