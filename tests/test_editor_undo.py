"""Editor: »Zug löschen« fragt nach und lässt sich rückgängig machen (⌘Z).

Regression (Red-Team 2026-12-05): ein Klick auf »Zug löschen« entfernte den Zug
samt allen Varianten dahinter — ohne Rückfrage, ohne Rückgängig. Außerdem machte
schon das bloße Anklicken eines VORHANDENEN Zuges das Kapitel still zur »eigenen
Fassung« (vom PGN gelöst).
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import pytest  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

from opening_trainer.editor_history import EditHistory  # noqa: E402
from opening_trainer.repertoire_tree import RepertoireTree  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _tree():
    tr = RepertoireTree.new("Test", side="white")
    a = tr.add_child(tr.root_id, "e2e4")
    b = tr.add_child(a.id, "e7e5")
    tr.add_child(b.id, "g1f3")
    tr.add_child(a.id, "c7c5")
    return tr, a, b


def test_history_restores_snapshot_and_is_limited():
    tr, a, b = _tree()
    h = EditHistory(limit=2)
    h.push(tr, b.id, "eins")
    tr.delete_subtree(b.id)
    assert b.id not in tr.nodes
    snap = h.pop()
    back = RepertoireTree.from_dict(snap.tree_data)
    assert b.id in back.nodes and snap.label == "eins" and snap.node_id == b.id
    for i in range(5):
        h.push(tr, None, str(i))
    assert h.last_label() == "4" and len(h._steps) == 2
    h.forget_tree(tr.id)
    assert not h.can_undo()


def test_subtree_size():
    tr, a, b = _tree()
    assert tr.subtree_size(a.id) == 4 and tr.subtree_size(b.id) == 2


@pytest.fixture
def win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    from qt_app import i18n
    w = mw.MainWindow()
    prev = i18n.language()
    i18n.set_language("de")                        # Texte unten sind deutsch (CI läuft ggf. englisch)
    tr, a, b = _tree()
    tr.headers["_auto"] = "1"
    w.tree_store.add(tr)
    w.editor_tree = tr
    w._editor_refresh_combo()
    yield w, tr, a, b
    i18n.set_language(prev)
    w._stop_all_threads()
    w.deleteLater()


def _answer(monkeypatch, which):
    """Rückfrage automatisch beantworten: »Löschen« oder »Abbrechen«; merkt den Text."""
    seen = {}

    def fake_exec(box):
        seen["text"] = box.text()
        seen["default"] = box.defaultButton().text()
        for btn in box.buttons():
            if btn.text() == which:
                btn.click()
        return 0
    monkeypatch.setattr(QtWidgets.QMessageBox, "exec", fake_exec)
    return seen


def test_delete_asks_and_cancel_keeps_everything(win, monkeypatch):
    w, tr, a, b = win
    w._editor_goto_node(b.id)
    seen = _answer(monkeypatch, "Abbrechen")
    w._editor_delete()
    assert b.id in tr.nodes
    assert "1…e5" in seen["text"] and "1 Zug dahinter" in seen["text"]
    assert seen["default"] == "Abbrechen"
    assert tr.headers.get("_auto") == "1"          # nichts verändert -> bleibt PGN-Kapitel


def test_delete_then_undo_brings_variation_back(win, monkeypatch):
    w, tr, a, b = win
    w._editor_goto_node(b.id)
    _answer(monkeypatch, "Löschen")
    w._editor_delete()
    assert b.id not in w.editor_tree.nodes
    assert w.editor_undo_btn.isEnabled()
    saved = w.tree_store.get(tr.id)
    assert b.id not in saved.nodes
    w._editor_undo()
    restored = w.tree_store.get(tr.id)
    assert b.id in restored.nodes and len(restored.nodes) == 5
    assert w.editor_node == b.id
    assert restored.headers.get("_auto") == "1"    # auch die PGN-Herkunft kommt zurück
    assert not w.editor_undo_btn.isEnabled()


def test_clicking_an_existing_move_changes_nothing(win):
    w, tr, a, b = win
    w._editor_goto_node(a.id)
    w._editor_on_move(chess.E7, chess.E5)          # 1…e5 steht schon im Kapitel
    assert w.editor_node == b.id
    assert tr.headers.get("_auto") == "1"          # NICHT still zur eigenen Fassung
    assert not w._editor_history.can_undo()


def test_new_move_is_undoable(win):
    w, tr, a, b = win
    w._editor_goto_node(a.id)
    w._editor_on_move(chess.D7, chess.D5)
    assert len(tr.nodes) == 6 and w._editor_history.can_undo()
    w._editor_undo()
    assert len(w.tree_store.get(tr.id).nodes) == 5
