"""Schritt 3: »Heute fällig«-Übersicht — Vorschau, Aufschlüsselung, gezieltes Üben."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

PGN_BLACK = """[Event "x"]
[ChapterName "Skandinavisch"]

1. e4 d5 2. exd5 Qxd5 3. Nc3 Qa5 *

[Event "x"]
[ChapterName "Caro-Kann"]

1. e4 c6 2. d4 d5 3. Nc3 dxe4 *
"""


def _win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    from qt_app import i18n
    i18n.set_language("en")                          # vor dem Fenster: dessen Knöpfe sind sonst deutsch
    return mw.MainWindow()


def _load_black(win, tmp_path):
    f = tmp_path / "Schwarz Repertoire.pgn"
    f.write_text(PGN_BLACK, encoding="utf-8")
    win._add_pgn_source(str(f))
    win._auto_fill_sides_by_filename()


def test_overview_lists_openings_and_forecast(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    _load_black(win, tmp_path)
    win._open_due_overview()
    assert win.stack.currentIndex() == 11
    ftext = win.due_overview_forecast.text()
    assert "today" in ftext and "next eight days" in ftext
    # zwei Eröffnungen als Zeilen (mit Knopf-Widgets)
    rows = [win.due_overview_list.item(i) for i in range(win.due_overview_list.count())]
    widgets = [win.due_overview_list.itemWidget(it) for it in rows]
    assert sum(1 for w in widgets if w is not None and w.findChild(QtWidgets.QPushButton)) == 2
    assert "Train today" in win.due_overview_all_btn.text()


def test_overview_train_one_opening_filters_session(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    _load_black(win, tmp_path)
    win._open_due_overview()
    # gezielt nur den Caro-Kann-Baum üben
    caro = next(t for t in win.tree_store.all() if "Caro" in t.name)
    win._start_due_session(only_tree=caro)
    assert win.stack.currentIndex() == 10
    assert win._due_total > 0
    # alle Items dieser Sitzung gehören zum Caro-Baum
    assert all(tr is caro for tr, _node, _color in win._due_queue)


def test_overview_empty_state(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)              # nichts geladen
    win._open_due_overview()
    assert win.stack.currentIndex() == 11
    assert not win.due_overview_all_btn.isEnabled()   # nichts zu üben


def test_due_rows_due_block_first_then_eco():
    from opening_trainer.tree_session import sort_due_rows
    rows = [{"name": "B90 · Najdorf", "due": 0}, {"name": "C42 · Petrov", "due": 4},
            {"name": "A34 · English", "due": 0}, {"name": "B01 · Scandi", "due": 1}]
    assert [r["name"][:3] for r in sort_due_rows(rows, lambda n: n)] == ["B01", "C42", "A34", "B90"]


def test_due_badge_only_for_due_openings(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    _load_black(win, tmp_path)
    tree = win.tree_store.all()[0]
    row = {"tree": tree, "name": tree.name, "due": 3, "new": 1, "recall": 0}
    due_row = win._due_overview_row(row)                       # Referenz halten (Qt räumt sonst ab)
    nums = due_row.findChildren(QtWidgets.QLabel, "duenum")
    assert [b.text() for b in nums] == ["3"]
    idle_row = win._due_overview_row({**row, "due": 0})
    assert not idle_row.findChildren(QtWidgets.QLabel, "duenum")


def test_line_labels_make_equal_titles_distinct():
    import chess
    from opening_trainer.catalog import line_labels

    def uci(sans):
        board, out = chess.Board(), []
        for san in sans.split():
            out.append(board.push_san(san).uci())
        return out

    stem = "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7 Re1 b5 Bb3 d6 c3 O-O h3"
    late = [(uci(stem + " Na5 Bc2"), None, "A"), (uci(stem + " Nb8 d4"), None, "B")]
    labels = line_labels(late)
    assert labels[0] != labels[1]
    assert labels[0].startswith("1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 … ") and "9.h3 Na5" in labels[0]
    short = [(uci("e4 d6 d4"), None, "Pirc kurz"), (uci("e4 d6 d4"), None, "Pirc kurz")]
    assert len(set(line_labels(short))) == 2


def test_row_buttons_share_the_daily_new_limit(tmp_path, monkeypatch):
    from datetime import date
    import chess
    from opening_trainer import position_schedule_store as pss
    from opening_trainer.scheduler import new_card, review
    monkeypatch.setattr(pss, "new_limit_for_backlog", lambda *a, **k: 2)
    win = _win(tmp_path, monkeypatch)
    _load_black(win, tmp_path)
    caro = next(t for t in win.tree_store.all() if "Caro" in t.name)
    skandi = next(t for t in win.tree_store.all() if "Skandi" in t.name)
    items = win._due_items(only_tree=caro)
    assert len(items) == 2
    for tree, nid, _side in items:                               # beide heute lernen
        board = chess.Board()
        for uci in tree.path_to(nid):
            board.push_uci(uci)
        win.position_schedule.set_card(board.epd(), review(new_card(), True, date.today()))
    assert win._new_allowance()["black"] == 0
    assert win._due_items(only_tree=skandi) == []                # Limit schon verbraucht


def test_row_and_big_button_numbers_match_what_is_asked(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    _load_black(win, tmp_path)
    win._open_due_overview()
    widgets = [win.due_overview_list.itemWidget(win.due_overview_list.item(i))
               for i in range(win.due_overview_list.count())]
    rows = [w for w in widgets if w is not None and w.findChild(QtWidgets.QPushButton)]
    expected = sorted(len(win._due_items(only_tree=t)) for t in win.tree_store.all())
    shown = []
    for row in rows:
        texts = [lbl.text() for lbl in row.findChildren(QtWidgets.QLabel)]
        shown += [int(x.split()[0]) for x in texts if x.endswith(" new")]
        assert not any(x.endswith(" due") for x in texts)        # nichts fällig -> keine »0 due«
    assert sorted(shown) == expected
    assert f"{len(win._due_items())} new" in win.due_overview_all_btn.toolTip()
    assert "at most" in win.due_overview_rules.text()


def test_shared_position_counts_and_is_asked_in_one_row_only(tmp_path, monkeypatch):
    from opening_trainer.scheduler import Card
    import chess
    win = _win(tmp_path, monkeypatch)
    _load_black(win, tmp_path)
    board = chess.Board()
    board.push_uci("e2e4")                                   # in beiden Kapiteln am Anfang
    for first in ("d7d5", "c7c6"):
        assert any(first in [c.move_uci for c in t.children_of(t.children_of(t.root_id)[0].id)]
                   for t in win.tree_store.all())
    win.position_schedule.set_card(board.epd(), Card(interval_days=1, ease=2.5, due="2020-01-01",
                                                     reps=1, last_reviewed="2020-01-01"))
    per_tree = [win._round_counts(only_tree=t)[0] for t in win.tree_store.all()]
    assert sorted(per_tree) == [0, 1]
    assert win._round_counts()[0] == sum(per_tree) == 1


def test_full_list_and_back_keep_the_window_width(tmp_path, monkeypatch):
    from PySide6 import QtWidgets
    import qt_app.main_window as mw
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    win._load_sample_lines()
    win.resize(1300, 800)
    win.show()
    win._open_due_overview()
    app.processEvents()
    width = win.width()
    win.home_all_btn.click()
    app.processEvents()
    assert win._due_full and win.width() == width
    win._go_home()
    win._open_due_overview()                    # wieder die Übersicht
    app.processEvents()
    assert not win._due_full and win.width() == width


def test_long_move_list_does_not_grow_the_practice_page(tmp_path, monkeypatch):
    """Sonst wächst beim Üben das Fenster und das Brett springt größer (Achim 2026-12-16)."""
    from PySide6 import QtWidgets
    import qt_app.main_window as mw
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    page = win.stack.widget(10)
    win.tree_drill_line.setText("1.e4 e5")
    app.processEvents()
    short = page.minimumSizeHint().height()
    win.tree_drill_line.setText(" ".join(f"{n}.Nf3 Nf6" for n in range(1, 41)))
    win.tree_drill_note.setText("Eine sehr lange Idee. " * 80)
    win.tree_drill_note.setVisible(True)
    app.processEvents()
    assert page.minimumSizeHint().height() <= max(short, 500)
