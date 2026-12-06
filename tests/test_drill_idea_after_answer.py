"""»💡 Idee« erscheint erst NACH der Antwort (verrät sonst den Zug), ohne
Arbeitsnotizen; im Repertoire-Baum keine rohen [%csl]-Codes."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import chess  # noqa: E402
from PySide6 import QtWidgets, QtCore  # noqa: E402
_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from opening_trainer.comments import idea_text  # noqa: E402


def _win(tmp_path, monkeypatch, comment):
    import qt_app.main_window as mw
    from opening_trainer.repertoire_tree import RepertoireTree
    data = tmp_path / "data"; data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    monkeypatch.setattr(QtCore.QSettings, "setValue", lambda *a, **k: None)
    win = mw.MainWindow()
    tr = RepertoireTree.new("Caro", "black")
    n1 = tr.add_child(tr.root_id, "e2e4").id
    n2 = tr.add_child(n1, "c7c6", comment=comment).id
    n3 = tr.add_child(n2, "d2d4").id
    tr.add_child(n3, "d7d5")
    win.tree_store.add(tr)
    win._start_tree_drill(tr)
    return win


def test_idea_hidden_before_and_shown_after_move(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch, "Solide: c6 und dann d5.")
    assert win.tree_drill_note.text() == ""                 # vor dem Zug: nichts verraten
    win._tree_drill_on_move(chess.C7, chess.C6)
    txt = win.tree_drill_note.text()
    assert "1…c6" in txt and "Solide" in txt


def test_idea_after_solution(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch, "Solide.")
    win._tree_drill_solution()
    assert "Solide" in win.tree_drill_note.text()


def test_work_note_never_shown(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch, "Lücke geschlossen 2026-12-04 (bester Stockfish-Zug)")
    win._tree_drill_on_move(chess.C7, chess.C6)
    assert win.tree_drill_note.text() == ""


def test_idea_text_strips_work_note_keeps_rest():
    assert idea_text("Lücke geschlossen 2026-12-04 (Meisterpartien: 83 %)") == ""
    assert idea_text("[%csl Ga5] Plan: a5 nebst Nd7-c5") == "Plan: a5 nebst Nd7-c5"


def test_move_text_hides_markup():
    from opening_trainer.repertoire_tree import RepertoireTree
    from qt_app.move_text import MoveTextView
    tr = RepertoireTree.new("Caro", "black")
    n1 = tr.add_child(tr.root_id, "e2e4").id
    tr.add_child(n1, "c7c6", comment="[%csl Ga5][%cal Gc6a5] Gute Idee")
    from opening_trainer.tree_session import _outline_nodes
    nodes, leaves, gaps = _outline_nodes(tr, chess.BLACK)
    v = MoveTextView()
    v.set_groups([{"name": tr.name, "nodes": nodes, "lines": leaves, "gaps": gaps}])
    v.expand_all()
    html = v.toHtml()
    assert "[%" not in html and "Gute Idee" in html


def test_correction_note_is_not_shown_as_idea():
    from opening_trainer.comments import idea_text
    c = "Der Bauer b4 ist ungedeckt. Korrektur 2026-12-06 (Stockfish Tiefe 22, statt 10…Ne7)."
    assert idea_text(c) == "Der Bauer b4 ist ungedeckt."
