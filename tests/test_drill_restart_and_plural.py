"""»Neu« startet dieselbe Übung neu; Überschrift passt zur Übung; Einzahl/Mehrzahl.

Regression (Red-Team 2026-12-05): »Neu« in einer gezielten Übung (Kapitel/Fehler)
sprang in »Heute fällig«; Schwächen- und Variantendrill trugen die Überschrift
»Heute fällig«; Texte wie »1 Linien … 1 Verzweigungen«.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from _learned import learn_all  # noqa: E402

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
    prev = i18n.language()
    i18n.set_language("de")                    # vor dem Aufbau: Tasten hängen an der Sprache
    w = mw.MainWindow()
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
    assert win.drill_eyebrow.property("mode") == "STELLUNG ÜBEN"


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


def test_key_L_on_drill_page(win):
    """Taste L = Lösung zeigen. (Enter hakte früher eine neue Stellung ab — das
    geht seit 2026-12-07 nur noch durch Nachspielen des gezeigten Zuges.)"""
    a = _tree("A")
    win.tree_store.add(a)
    node = a.nodes[a.nodes[a.root_id].children_ids[0]].children_ids[0]
    win.show()
    from PySide6 import QtCore
    from PySide6.QtTest import QTest
    win._drill_learn_new = True
    win._run_position_session([(a, node, chess.WHITE)], "ÜBUNG", kind="targeted")
    win.activateWindow()
    win.tree_drill_board.setFocus()
    _app.processEvents()
    QTest.keyClick(win.tree_drill_board, QtCore.Qt.Key_Return)   # Enter hakt nichts ab
    _app.processEvents()
    assert win._drill_learn_active and win._due_learned == 0
    win._drill_learn_new = False
    win._run_position_session([(a, node, chess.WHITE)], "ÜBUNG", kind="targeted")
    win.activateWindow()
    win.tree_drill_board.setFocus()
    _app.processEvents()
    QTest.keyClick(win.tree_drill_board, QtCore.Qt.Key_L)
    _app.processEvents()
    assert win.tree_drill_status.text().startswith("Lösung:")


def test_solution_key_follows_language(win):
    """Englische Oberfläche: »S« (Show solution) statt »L«; Wechsel zur Laufzeit."""
    from PySide6 import QtCore
    from PySide6.QtTest import QTest
    a = _tree("A")
    win.tree_store.add(a)
    node = a.nodes[a.nodes[a.root_id].children_ids[0]].children_ids[0]
    win._drill_learn_new = False
    i18n.set_language("en")                     # nur im Speicher, keine QSettings
    win._apply_language_live()
    assert win.drill_solution_key() == "S"
    win.show()
    win._run_position_session([(a, node, chess.WHITE)], "DRILL", kind="targeted")
    win.tree_drill_board.setFocus()
    _app.processEvents()
    QTest.keyClick(win.tree_drill_board, QtCore.Qt.Key_L)      # deutsche Taste: nichts
    _app.processEvents()
    assert not win.tree_drill_status.text().startswith("Solution:")
    QTest.keyClick(win.tree_drill_board, QtCore.Qt.Key_S)
    _app.processEvents()
    assert win.tree_drill_status.text().startswith("Solution:")
    tips = [b.toolTip() for b in win.findChildren(QtWidgets.QPushButton) if b.text() == "Show solution"]
    assert tips == ["Key S"]


def _mac_focus_rules(win):
    """Wie auf dem Mac: Knöpfe/Häkchen holen beim Klicken keinen Fokus."""
    from PySide6 import QtCore
    for b in win.findChildren(QtWidgets.QAbstractButton):
        b.setFocusPolicy(QtCore.Qt.TabFocus)


def test_drill_keys_work_while_focus_sits_in_sidebar(win):
    """Regression (Red-Team 2026-12-05): auf dem Mac bleibt der Fokus in der Seitenleiste —
    die seitengebundenen Tasten feuerten dort nie."""
    from PySide6 import QtCore
    from PySide6.QtTest import QTest
    a = _tree("A")
    win.tree_store.add(a)
    node = a.nodes[a.nodes[a.root_id].children_ids[0]].children_ids[0]
    win.show()
    _mac_focus_rules(win)
    win._drill_learn_new = False
    win._run_position_session([(a, node, chess.WHITE)], "ÜBUNG", kind="targeted")
    win.findChild(QtWidgets.QScrollArea, "sidebarscroll").setFocus()
    _app.processEvents()
    QTest.keyClick(QtWidgets.QApplication.focusWidget(), QtCore.Qt.Key_L)
    _app.processEvents()
    assert win.tree_drill_status.text().startswith("Lösung:")


def test_drill_key_inactive_on_other_pages_and_in_text_fields(win):
    from PySide6 import QtCore
    from PySide6.QtTest import QTest
    a = _tree("A")
    win.tree_store.add(a)
    node = a.nodes[a.nodes[a.root_id].children_ids[0]].children_ids[0]
    win.show()
    win._drill_learn_new = False
    win._run_position_session([(a, node, chess.WHITE)], "ÜBUNG", kind="targeted")
    _app.processEvents()
    field = QtWidgets.QLineEdit(win.stack.currentWidget())   # Textfeld auf der Übe-Seite
    field.show()
    field.setFocus()
    _app.processEvents()
    QTest.keyClick(field, QtCore.Qt.Key_L)
    _app.processEvents()
    assert field.text() == "l" and not win.tree_drill_status.text().startswith("Lösung:")
    field.deleteLater()
    win._open_home()
    _app.processEvents()
    QTest.keyClick(win, QtCore.Qt.Key_L)
    _app.processEvents()
    assert not win.tree_drill_status.text().startswith("Lösung:")


def test_blitz_never_reveals_the_solution(win):
    a = _tree("A")
    win.tree_store.add(a)
    win.show()
    learn_all(win)
    win._start_blitz_session()
    _app.processEvents()
    assert not win.drill_solution_btn.isVisible()
    win._tree_drill_solution()                  # auch per Taste: nichts
    assert not win.tree_drill_status.text().startswith("Lösung:")
    win._blitz_stop()
    assert not win.drill_solution_btn.isHidden()


def test_undo_button_survives_language_switch(win):
    a = _tree("A")
    win.tree_store.add(a)
    win._editor_history.push(a, a.root_id, "Test")
    win._editor_update_undo()
    assert win.editor_undo_btn.isEnabled()
    i18n.set_language("en")
    win._apply_language_live()
    assert win.editor_undo_btn.isEnabled()


def test_damaged_files_message_counts(win, monkeypatch):
    shown = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "open", lambda self: shown.append((self.windowTitle(), self.text())))
    win._damaged_files = ["stats.json", "position_schedule.json"]
    win._warn_damaged_files()
    assert "waren gespeicherte Dateien" in shown[-1][1]
    win._damaged_files = ["stats.json"]
    win._warn_damaged_files()
    assert "war eine gespeicherte Datei" in shown[-1][1]


def test_blitz_solution_allowed_after_time_is_up(win):
    a = _tree("A")
    win.tree_store.add(a)
    win.show()
    learn_all(win)
    win._start_blitz_session()
    win._blitz_remaining = 1
    win._blitz_tick()
    assert win.drill_solution_btn.isVisible()
    win._tree_drill_solution()
    assert win.tree_drill_board.solution_squares is not None
    win._blitz_stop()


def test_n_is_never_given_whole_sentences():
    """``n_`` setzt die Zahl SELBST davor. Ganze Sätze mit eigener Zahl gehören zu
    ``plural_`` — sonst entsteht »1 1 Partie als …« / »256 60 Sekunden …« (2026-12-05)."""
    import pathlib
    import re
    from qt_app.i18n import n_, plural_
    assert n_(1, "Partie", "Partien", "game", "games") == "1 Partie"
    assert plural_(2, "1 Partie", "2 Partien", "1 game", "2 games") == "2 Partien"
    root = pathlib.Path(__file__).resolve().parents[1] / "qt_app"
    bad = []
    for f in root.glob("*.py"):
        for m in re.finditer(r"(?<![\w.])n_\(\s*[^,]+,\s*f?(['\"])(.*?)\1", f.read_text(encoding="utf-8")):
            first = m.group(2)
            if "{" in first or re.match(r"[\s\d(○⚠✓]", first):
                bad.append(f"{f.name}: {first[:40]}")
    assert bad == []
