"""Editor-Zugtext »wie im Buch« (seit 2026-12-02; vorher eine Liste mit einem Halbzug
pro Zeile). Regression: ein Zug weit unten bleibt markiert und im Bild — die Ansicht
springt nach dem Neuaufbau NICHT auf den Anfang zurück.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtWidgets  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

# B01 · Skandinavisch, 16 Halbzüge (wie im Fehlerbericht des Nutzers)
LINE = [
    "e2e4", "d7d5", "e4d5", "d8d5", "b1c3", "d5a5", "d2d4", "g8f6",
    "g1f3", "c7c6", "f1c4", "c8f5", "f3e5", "e7e6", "e1g1", "f8e7",
]


def _win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    return mw.MainWindow()


def _long_tree():
    from opening_trainer.repertoire_tree import RepertoireTree
    t = RepertoireTree.new("B01 · Scandinavian", "black")
    nid = t.root_id
    last = nid
    for u in LINE:
        last = t.add_child(last, u).id
    return t, last


def _visible(view):
    """Liegt der markierte Zug im sichtbaren Bereich?"""
    bar = view.verticalScrollBar()
    pos = bar.value()
    view.scrollToAnchor("sel")
    top = bar.value()
    bar.setValue(pos)
    return pos <= top <= pos + view.viewport().height()


def _small_view(win):
    win.editor_moves.setFixedSize(160, 70)       # eng, damit der Text scrollen muss
    win.show()
    win.stack.setCurrentIndex(9)                 # Editor-Seite sichtbar
    QtWidgets.QApplication.processEvents()


def test_late_move_stays_selected_and_in_view(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    tree, last_node = _long_tree()
    win.tree_store.add(tree)
    win.editor_tree = tree
    _small_view(win)
    win._editor_goto_node(last_node)            # auf den letzten (späten) Zug springen
    view = win.editor_moves
    assert view.selected_node_id() == last_node
    assert view.verticalScrollBar().maximum() > 0 and view.verticalScrollBar().value() > 0
    assert _visible(view)


def test_clicking_a_move_jumps_board_there(tmp_path, monkeypatch):
    """Klick auf einen Zug im Text (wie per Maus) setzt das Brett auf diese Stellung."""
    win = _win(tmp_path, monkeypatch)
    tree, last_node = _long_tree()
    win.tree_store.add(tree)
    win.editor_tree = tree
    _small_view(win)
    win._editor_goto_node(tree.root_id)         # erst an den Anfang
    assert win.editor_moves.selected_node_id() is None
    win.editor_moves.anchorClicked.emit(QtCore.QUrl(f"mv:0:{last_node}"))
    assert win.editor_node == last_node and win.editor_moves.selected_node_id() == last_node
    assert win._editor_pos.fullmove_number == 9 and _visible(win.editor_moves)


def test_move_text_is_book_style_with_side_lines_in_place(tmp_path, monkeypatch):
    from opening_trainer.repertoire_tree import RepertoireTree
    win = _win(tmp_path, monkeypatch)
    t = RepertoireTree.new("Caro", "black")
    a = t.add_child(t.root_id, "e2e4")
    b = t.add_child(a.id, "c7c6")
    c = t.add_child(b.id, "d2d4")
    d = t.add_child(c.id, "d7d5")
    e5 = t.add_child(d.id, "e4e5")
    t.add_child(e5.id, "c8f5")
    nc3 = t.add_child(d.id, "b1c3")                # Nebenvariante 3.Nc3 — ohne eigene Antwort
    win.tree_store.add(t)
    win.editor_tree = t
    win._editor_goto_node(nc3.id)
    txt = win.editor_moves.toPlainText()
    lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
    assert lines[0].startswith("1.e4 c6 2.d4 d5")           # eine Zeile, Schwarz ohne Nummer
    assert lines[1].endswith("3.e5 Bf5") and lines[2].startswith("⎇") and "3.Nc3" in lines[2]
    assert "Lücke" in lines[2] or "gap" in lines[2]          # Schwarz fehlt die Antwort auf 3.Nc3
    assert len(lines) == 3                                   # statt 7 Zeilen (je Halbzug eine)


def test_side_change_updates_own_moves_and_gaps(tmp_path, monkeypatch):
    from opening_trainer.repertoire_tree import RepertoireTree
    win = _win(tmp_path, monkeypatch)
    t = RepertoireTree.new("x", "black")
    a = t.add_child(t.root_id, "e2e4")
    win.tree_store.add(t)
    win.editor_tree = t
    win._editor_goto_node(a.id)
    assert "Lücke" in win.editor_moves.toPlainText() or "gap" in win.editor_moves.toPlainText()
    win.editor_side_combo.setCurrentIndex(win.editor_side_combo.findData("white"))
    assert "Lücke" not in win.editor_moves.toPlainText() and "gap" not in win.editor_moves.toPlainText()
