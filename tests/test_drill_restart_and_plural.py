"""»Neu« startet dieselbe Übung neu; Überschrift passt zur Übung; Einzahl/Mehrzahl.

Regression (Red-Team 2026-12-05): »Neu« in einer gezielten Übung (Kapitel/Fehler)
sprang in »Heute fällig«; Schwächen- und Variantendrill trugen die Überschrift
»Heute fällig«; Texte wie »1 Linien … 1 Verzweigungen«.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import pytest  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

from opening_trainer.repertoire_tree import RepertoireTree  # noqa: E402
from qt_app import i18n  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    w = mw.MainWindow()
    prev = i18n.language()
    i18n.set_language("de")
    yield w
    i18n.set_language(prev)
    w._stop_all_threads()
    w.deleteLater()


def _tree(name):
    tr = RepertoireTree.new(name, side="white")
    n = tr.root_id
    for u in ["e2e4", "e7e5", "g1f3", "b8c6", "f1b5"]:
        n = tr.add_child(n, u).id
    return tr


def test_restart_repeats_the_same_targeted_drill(win):
    a, b = _tree("A"), _tree("B")
    win.tree_store.add(a)
    win.tree_store.add(b)
    node = a.nodes[a.root_id].children_ids[0]
    node = a.nodes[node].children_ids[0]           # nach 1…e5, Weiß am Zug
    win._drill_learn_new = False
    win._run_position_session([(a, node, chess.WHITE)], "STELLUNG ÜBEN", kind="targeted")
    assert "Übung — Stellung 1 von 1" in win.tree_drill_status.text()
    called = []
    win._start_due_session = lambda *a, **k: called.append("due")
    win._tree_drill_restart()
    assert called == []                            # NICHT in »Heute fällig« springen
    assert win._due_total == 1 and win._due_queue[0][0] is a
    assert win.drill_eyebrow.text() == "STELLUNG ÜBEN"


def test_restart_in_due_session_starts_due_again(win):
    called = []
    win._session_replay = ([], "HEUTE FÄLLIG", "due")
    win._due_session = True
    win._start_due_session = lambda *a, **k: called.append("due")
    win._tree_drill_restart()
    assert called == ["due"]


def test_plural_helper():
    i18n.set_language("de")
    assert i18n.n_(1, "Linie", "Linien", "line", "lines") == "1 Linie"
    assert i18n.n_(0, "Linie", "Linien", "line", "lines") == "0 Linien"
    i18n.set_language("en")
    assert i18n.n_(1, "Linie", "Linien", "line", "lines") == "1 line"
    i18n.set_language("de")


def test_keys_L_and_enter_on_drill_page(win):
    a = _tree("A")
    win.tree_store.add(a)
    node = a.nodes[a.nodes[a.root_id].children_ids[0]].children_ids[0]
    win._drill_learn_new = True                     # neue Stellung -> »Verstanden«-Knopf
    win.show()
    win._run_position_session([(a, node, chess.WHITE)], "ÜBUNG", kind="targeted")
    _app.processEvents()
    assert win.drill_learned_btn.isVisible()
    from PySide6 import QtCore
    from PySide6.QtTest import QTest
    win.activateWindow()
    win.tree_drill_board.setFocus()
    _app.processEvents()
    QTest.keyClick(win.tree_drill_board, QtCore.Qt.Key_Return)
    _app.processEvents()
    assert win._due_passed + win._due_learned + win._due_wobbled == 1 or not win._due_queue
    win._drill_learn_new = False
    win._run_position_session([(a, node, chess.WHITE)], "ÜBUNG", kind="targeted")
    win.tree_drill_board.setFocus()
    _app.processEvents()
    QTest.keyClick(win.tree_drill_board, QtCore.Qt.Key_L)
    _app.processEvents()
    assert win.tree_drill_status.text().startswith("Lösung:")
