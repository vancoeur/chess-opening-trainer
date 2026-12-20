"""Fünf kleine Mängel, gefunden beim Zusammenführen am 2026-12-20."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6 import QtCore, QtWidgets  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

TWO = """[Event "x"]
[ChapterName "Skandinavisch"]

1. e4 d5 2. exd5 Qxd5 3. Nc3 Qa5 *

[Event "x"]
[ChapterName "Caro-Kann"]

1. e4 c6 2. d4 d5 3. Nc3 dxe4 *
"""
ONE = """[Event "x"]
[ChapterName "Caro-Kann"]

1. e4 c6 *
"""


@pytest.fixture
def make_win(tmp_path, monkeypatch):
    from qt_app import i18n
    import qt_app.main_window as mw
    before = i18n.language()
    wins = []

    def make(pgn, lang):
        data = tmp_path / "data"
        data.mkdir()
        monkeypatch.setattr(mw, "data_dir", lambda: data)
        i18n.set_language(lang)
        win = mw.MainWindow()
        wins.append(win)
        f = tmp_path / "Schwarz Repertoire.pgn"
        f.write_text(pgn, encoding="utf-8")
        win._add_pgn_source(str(f))
        win._auto_fill_sides_by_filename()
        return win

    yield make
    for win in wins:
        win.close()
    i18n.set_language(before)


def _row_buttons(win):
    buttons = win._due_page.findChildren(QtWidgets.QPushButton)
    return [b for b in buttons if b.text() in ("Üben", "Train") and b.isVisible()]


def test_return_on_a_focused_row_starts_only_that_opening(make_win, monkeypatch):
    win = make_win(TWO, "en")
    win.resize(1440, 860)
    win.show()
    win._open_due_overview()
    QTest.qWait(50)
    calls = []
    monkeypatch.setattr(win, "_start_due_session",
                        lambda only_tree=None, only_side=None: calls.append(only_tree))
    row = _row_buttons(win)[1]                       # zweite Zeile, nicht zufällig die erste
    win.activateWindow()
    row.setFocus()
    assert QtWidgets.QApplication.focusWidget() is row
    QTest.keyClick(row, QtCore.Qt.Key_Return)
    assert [tree.id for tree in calls] == [win._home_due_rows[1]["tree"].id]


def test_return_without_a_focused_button_starts_the_whole_round(make_win, monkeypatch):
    win = make_win(TWO, "en")
    win.show()
    win._open_due_overview()
    QTest.qWait(50)
    started = []
    win.due_overview_all_btn.clicked.connect(lambda: started.append("all"))
    win.activateWindow()
    win.due_overview_list.setFocus()
    QTest.keyClick(win, QtCore.Qt.Key_Return)
    assert started == ["all"]
    assert win.stack.currentIndex() == 10


def test_home_button_starts_the_round(make_win):
    win = make_win(TWO, "en")
    win._open_home()
    win._refresh_home()
    win.home_start_btn.click()
    assert win.stack.currentIndex() == 10
    assert win._due_session and win._due_kind == "due" and win._line_mode


@pytest.mark.parametrize("lang, text", [("de", "Heute üben — 1 Stellung"), ("en", "Train today — 1 position")])
def test_home_button_singular(make_win, lang, text):
    win = make_win(ONE, lang)
    win._refresh_home()
    assert win.home_start_btn.text() == text


@pytest.mark.parametrize("lang, word", [("de", "startet"), ("en", "starts")])
def test_shortcut_hint_says_that_cmd_d_starts_the_round(make_win, lang, word):
    win = make_win(ONE, lang)
    tip = win._nav_buttons[11].toolTip()
    assert "⌘D" in tip and word in tip


@pytest.mark.parametrize("lang, many, one", [("de", "Noch 2 Zugfolgen", "Noch 1 Zugfolge<"),
                                             ("en", "2 lines left", "1 line left")])
def test_round_header_counts_lines_not_due_positions(make_win, lang, many, one):
    win = make_win(TWO, lang)
    win._start_due_session()
    assert len(win._due_queue) == 2
    assert many in win.drill_progress_lbl.text()
    assert "fällig" not in win.drill_progress_lbl.text() and "due" not in win.drill_progress_lbl.text()
    win._due_queue.pop()
    win._drill_update_progress()
    assert one in win.drill_progress_lbl.text()


@pytest.mark.parametrize("lang, name", [("de", "Offene Vorschläge"), ("en", "Open proposals")])
def test_proposals_page_has_a_title_and_marks_theory_analysis(make_win, lang, name):
    win = make_win(ONE, lang)
    win._open_proposals_page()
    assert win.windowTitle() == f"Opening Trainer — {name}"
    assert win._nav_buttons[14].objectName() == "navon"
