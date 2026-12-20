"""»Alle Eröffnungen«: 11 Mängel (Auftrag 20.12.2026). Datenordner per monkeypatch, keine echten Daten."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtWidgets  # noqa: E402

from opening_trainer.catalog import matches_moves  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

WHITE = """[Event "W1"]
[ChapterName "Alpha"]

1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 *

[Event "W2"]
[ChapterName "Beta"]

1. e4 c5 2. Nf3 d6 3. d4 cxd4 *

[Event "W3"]
[ChapterName "Gamma"]

1. d4 d5 2. c4 e6 *
"""
BLACK = """[Event "B1"]
[ChapterName "Caro"]

1. e4 c6 2. d4 d5 *
"""
NEUTRAL = """[Event "N1"]
[ChapterName "Offen"]

1. e4 e5 2. Nf3 *
"""


def _win(tmp_path, monkeypatch, files=(("Weiss A.pgn", WHITE),)):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    for name, text in files:
        f = tmp_path / name
        f.write_text(text, encoding="utf-8")
        win._add_pgn_source(str(f))
    win._auto_fill_sides_by_filename()
    win._side_filter = None
    win.search_query = ""
    win._refresh_library()
    return win


def _rows(win):
    return [win.library_list.item(i) for i in range(win.library_list.count())
            if win.library_list.item(i).data(QtCore.Qt.UserRole) is not None]


def _select(win, name):
    it = next(r for r in _rows(win) if r.data(QtCore.Qt.UserRole).name == name)
    win.library_list.setCurrentItem(it)
    return it.data(QtCore.Qt.UserRole)


def _no(monkeypatch, answer=QtWidgets.QMessageBox.No):
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", staticmethod(lambda *a, **k: answer))


# 1 Notiz ----------------------------------------------------------------
def test_1_note_saved_for_old_opening_when_selection_changes(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    a = _select(win, "Alpha")
    win.lib_note.setPlainText("Merktext")
    assert win._lib_note_timer.isActive()
    b = _select(win, "Beta")
    assert win.line_notes.note_of(a.source_name, a.name) == "Merktext"
    assert not win.line_notes.note_of(b.source_name, b.name)


def test_1_note_flush_without_widgets_does_not_crash(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    _select(win, "Alpha")
    win.lib_note.setPlainText("x")
    del win.lib_note
    win._lib_note_flush()          # darf nicht abstürzen


def test_1_note_mark_updates_row_immediately(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    _select(win, "Alpha")
    win.lib_note.setPlainText("Merktext")
    win._lib_note_flush()
    it = next(r for r in _rows(win) if r.data(QtCore.Qt.UserRole).name == "Alpha")
    labels = [w.text() for w in win.library_list.itemWidget(it).findChildren(QtWidgets.QLabel)]
    assert any("📝" in s for s in labels) or win.library_list.itemWidget(it).findChild(QtWidgets.QWidget).toolTip()
    assert win.library_list.currentItem() is it


# 2 Farbe ----------------------------------------------------------------
def test_2_side_falls_back_to_tree_and_none_wins(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    line = win._catalog()[0]
    win.opening_sides.sides.pop(win.opening_sides._key(line.source_name, line.name), None)
    line.tree.side = "black"
    assert win._side_of_line(line) == "black"          # kein Eintrag: Farbe des Baums
    win.opening_sides.set_side(line.source_name, line.name, "none")
    assert win._side_of_line(line) is None             # ausdrücklich »none«
    win.opening_sides.set_side(line.source_name, line.name, "white")
    assert win._side_of_line(line) == "white"


def test_2_sync_applies_explicit_none(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    line = win._catalog()[0]
    win.opening_sides.set_side(line.source_name, line.name, "none")
    win._sync_auto_trees()
    tr = next(c.tree for c in win._catalog() if c.name == line.name)
    assert tr.side == "none"


def test_2_none_asks_and_no_changes_nothing(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    line = _select(win, "Alpha")
    assert win._side_of_line(line) == "white"
    _no(monkeypatch)
    win._assign_selected("none")
    assert win._side_of_line(line) == "white"
    assert win.lib_belongs.currentIndex() == 0


def test_2_none_yes_unassigns(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    line = _select(win, "Alpha")
    _no(monkeypatch, QtWidgets.QMessageBox.Yes)
    win._assign_selected("none")
    assert win.opening_sides.side_of(line.source_name, line.name) == "none"


# 3 Sprung in den Baum ---------------------------------------------------
def test_3_jump_selects_group_containing_the_moves(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    line = _select(win, "Beta")
    win._open_selected_in_tree()
    assert win.stack.currentIndex() == 13
    sel = win.reptree_tree.view_state()["selected"]
    assert sel is not None
    group = next(g for g in win.reptree_tree.groups() if g["name"] == sel[0])
    node = group["tree"].root_id
    for u in line.moves_uci:
        child = group["tree"].child_with_move(node, u)
        assert child is not None
        node = child.id
    assert win.reptree_tree.is_expanded(win.reptree_tree.groups().index(group))


def test_3_no_color_stays_on_page_with_hint(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch, files=(("Repertoire.pgn", NEUTRAL),))
    win.stack.setCurrentIndex(1)
    line = _select(win, "Offen")
    assert win._side_of_line(line) is None
    win._open_selected_in_tree()
    assert win.stack.currentIndex() == 1
    assert win.lib_hint.text() != ""


# 4 Zugsuche -------------------------------------------------------------
def test_4_matches_moves():
    m = ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "c8f5"]
    assert matches_moves(m, "1. e4")
    assert matches_moves(m, "1.e4 e5 2.Nf3")
    assert matches_moves(m, "nf3 nc6")
    assert matches_moves(m, "3...Bf5") and matches_moves(m, "3…Bf5")
    assert not matches_moves(m, "3.Bf5")               # Punkt = Weiß am Zug, Bf5 ist Schwarz
    assert not matches_moves(m, "2...Bf5")
    assert matches_moves(m, "3.Bc4 Bf5")
    assert not matches_moves(m, "2.e4")                # falsche Nummer
    assert not matches_moves(m, "e4 Nf3")              # nicht zusammenhängend
    assert not matches_moves(m, "e")                   # kein Teilwort
    assert not matches_moves(m, "")


def test_4_search_uses_moves(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win._on_search("1.e4 c5 2.Nf3")
    names = {r.data(QtCore.Qt.UserRole).name for r in _rows(win)}
    assert names == {"Beta"}


# 5 gleiche Zeilen -------------------------------------------------------
def test_5_same_title_rows_get_distinguishing_labels(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    monkeypatch.setattr(win, "_library_title", lambda line: "Gleicher Titel")
    win._refresh_library()
    subs = [r.data(QtCore.Qt.UserRole + 1) for r in _rows(win)]
    assert all(subs) and len(set(subs)) == len(subs)


# 6 Farbwechsel ----------------------------------------------------------
def test_6_assign_rebuilds_once_with_hint_and_normal_cursor(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    _select(win, "Alpha")
    calls = []
    orig = win._refresh_library
    monkeypatch.setattr(win, "_refresh_library", lambda *a, **k: (calls.append(1), orig(*a, **k))[1])
    win.stack.setCurrentIndex(1)
    calls.clear()
    win._assign_selected("black")
    assert len(calls) == 1
    assert QtWidgets.QApplication.overrideCursor() is None
    assert "Schwarz" in win.lib_hint.text() or "Black" in win.lib_hint.text()
    win._set_side_filter(None)                         # Filterwechsel leert den Hinweis
    assert win.lib_hint.text() == ""


def test_6_tree_not_rebuilt_when_page_hidden(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    _select(win, "Alpha")
    win.stack.setCurrentIndex(1)
    called = []
    monkeypatch.setattr(win, "_refresh_repertoire_tree", lambda: called.append(1))
    win._assign_selected("black")
    assert called == []


def test_6_dropped_row_selects_neighbour(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win._set_side_filter("white")
    _select(win, "Beta")
    win._assign_selected("black")                      # fällt aus dem Weiß-Filter
    cur = win.library_list.currentItem().data(QtCore.Qt.UserRole)
    assert cur.name in ("Gamma", "Alpha") and cur.name != "Beta"


# 7 Auswahl und Rollposition --------------------------------------------
def test_7_selection_kept_on_refresh(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    _select(win, "Gamma")
    win._refresh_library()
    assert win.library_list.currentItem().data(QtCore.Qt.UserRole).name == "Gamma"


def test_7_first_selected_when_gone(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    _select(win, "Gamma")
    win._on_search("Alpha")
    assert win.library_list.currentItem().data(QtCore.Qt.UserRole).name == "Alpha"


# 8 Reihenfolge ----------------------------------------------------------
def test_8_sorted_by_eco_before_name(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    titles = {"Alpha": "C50 · Zzz", "Beta": "B20 · Aaa"}
    monkeypatch.setattr(win, "_library_title", lambda l: titles.get(l.name, l.name))
    cat = [l for l in win._catalog() if l.name in titles]
    assert [l.name for l in sorted(cat, key=win._category_sort_key)] == ["Beta", "Alpha"]


# 9 Brett ----------------------------------------------------------------
def test_9_panel_min_height_and_note_range(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    assert win.lib_panel.minimumHeight() >= win.lib_panel.sizeHint().height() > 0
    assert (win.lib_note.minimumHeight(), win.lib_note.maximumHeight()) == (44, 76)


# 10 Drehung -------------------------------------------------------------
def test_10_black_opening_shown_from_black_side(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch, files=(("Weiss A.pgn", WHITE), ("Schwarz B.pgn", BLACK)))
    seen = []
    orig = win.lib_board.set_flipped
    monkeypatch.setattr(win.lib_board, "set_flipped", lambda v: (seen.append(v), orig(v))[1])
    _select(win, "Caro")
    assert seen[-1] is True
    _select(win, "Alpha")
    assert seen[-1] is False


# 11 leerer Filter -------------------------------------------------------
def test_11_empty_filter_shows_hint_row(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win._set_side_filter("none")
    assert win.library_list.count() == 1
    w = win.library_list.itemWidget(win.library_list.item(0))
    assert "Keine Eröffnung ohne Zuordnung" in w.text() or "without an assignment" in w.text()
    win._set_side_filter("black")
    w = win.library_list.itemWidget(win.library_list.item(0))
    assert "Schwarz" in w.text() or "Black" in w.text()


# 2b/3b Nachträge aus der Nachmessung --------------------------------------
def test_mitgezogene_kapitel_werden_genannt(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    f = tmp_path / "Ohne Farbe.pgn"
    f.write_text("\n".join(f'[Event "x"]\n[ChapterName "K{i}"]\n\n1. {m} *\n'
                           for i, m in enumerate(("e4 e5", "d4 d5", "c4 c5"))), encoding="utf-8")
    win._add_pgn_source(str(f))
    win._open_library()
    _select(win, "K0")
    win._assign_selected("white")
    assert all(win._side_of_line(e) == "white" for e in win._catalog()
               if e.source_name == "Ohne Farbe.pgn")                     # ganze Datei folgt
    assert "2 " in win.lib_hint.text()                                   # … und das wird gesagt


def test_sprung_holt_variante_ins_bild():
    from qt_app.move_text import MoveTextView
    v = MoveTextView()
    v.resize(500, 200)
    v.show()
    v.set_groups([{"name": f"B{i:02d} · Variante {i}", "nodes": [], "lines": 1, "gaps": 0} for i in range(60)])
    v.activate_group(45)
    v.verticalScrollBar().setValue(0)
    _app.processEvents()
    v.scroll_to_selected_group()
    cur = v.document().find("Variante 45")
    assert 0 <= v.cursorRect(cur).top() < v.viewport().height()


def _datei(win, tmp_path, name, zuege):
    f = tmp_path / name
    f.write_text("\n".join(f'[Event "x"]\n[ChapterName "{k}"]\n\n{z} *\n' for k, z in zuege), encoding="utf-8")
    win._add_pgn_source(str(f))
    win._open_library()


def test_keinem_nennt_mitgezogene_vor_der_rueckfrage(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    _datei(win, tmp_path, "Ohne Farbe.pgn", [("K0", "1. e4 e5"), ("K1", "1. d4 d5"), ("K2", "1. c4 c5")])
    _select(win, "K0")
    win._assign_selected("white")
    fragen = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", staticmethod(
        lambda *a, **k: (fragen.append(a[2]), QtWidgets.QMessageBox.No)[1]))
    _select(win, "K0")
    win._assign_selected("none")
    assert fragen and "2 " in fragen[0]
    assert all(win._side_of_line(e) == "white" for e in win._catalog() if e.source_name == "Ohne Farbe.pgn")


def test_gleiche_farbe_baut_nichts_neu_auf(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win._open_library()
    line = _select(win, "Alpha")
    assert win._side_of_line(line) == "white"
    monkeypatch.setattr(win, "_sync_auto_trees", lambda: (_ for _ in ()).throw(AssertionError("Neuaufbau")))
    win._assign_selected("white")


def test_keinem_nimmt_aus_dem_training_und_baum_ist_aktuell(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    monkeypatch.setattr(QtWidgets.QMessageBox, "question",
                        staticmethod(lambda *a, **k: QtWidgets.QMessageBox.Yes))
    win._open_library()
    n = len(win.tree_store.by_side("white"))
    _select(win, "Alpha")
    win._assign_selected("none")
    assert all(tr.name != "Alpha" for tr in win.tree_store.by_side("white"))    # Quelle aller Übungen
    assert all(tr.name != "Alpha" for tr in win._trainable_trees("white"))
    win._open_repertoire_tree()
    win.reptree_side_combo.setCurrentIndex(0)
    trees, _c = win._reptree_selected_trees()
    assert len(trees) == n - 1
    win._open_library()
    _select(win, "Alpha")
    win._assign_selected("white")
    assert len(win.tree_store.by_side("white")) == n


def test_notiz_ueberlebt_schliessen_und_sprachwechsel(tmp_path, monkeypatch):
    from opening_trainer.line_notes import LineNotes
    from qt_app import i18n
    win = _win(tmp_path, monkeypatch)
    win._open_library()
    line = _select(win, "Alpha")
    win.lib_note.setPlainText("vor dem Sprachwechsel")
    win._set_language("en" if i18n.language() == "de" else "de")
    assert LineNotes.load(win.notes_path).note_of(line.source_name, line.name) == "vor dem Sprachwechsel"
    _select(win, "Alpha")
    win.lib_note.setPlainText("vor dem Schließen")
    win.close()
    assert LineNotes.load(win.notes_path).note_of(line.source_name, line.name) == "vor dem Schließen"
