"""Repertoire-Editor: Mängel-Korrekturen (Auftrag 20.12.2026) — Kommentar nie verlieren,
kein veraltetes Kapitel nach Neuaufbau, Stelle behalten, gesperrte Datei, Farbe mit Rückfrage,
Hauptlinie stufenweise, Umwandlung wählen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

PGN = """[Event "Skandinavisch"]

1. e4 d5 2. exd5 Qxd5 *

[Event "Caro-Kann"]

1. e4 c6 2. d4 d5 { Grundidee } *
"""

C6 = ("e2e4", "c7c6")
D5 = ("e2e4", "c7c6", "d2d4", "d7d5")


def _win(tmp_path, monkeypatch, own_sides=True):
    import qt_app.main_window as mw
    monkeypatch.setattr(QtCore.QSettings, "setValue", lambda *a, **k: None)
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    pgn = tmp_path / "Schwarz.pgn"
    pgn.write_text(PGN, encoding="utf-8")
    win = mw.MainWindow()
    win.settings_store.update(pgn_sources=(str(pgn),))
    if own_sides:
        win.opening_sides.set_side("Schwarz.pgn", "Skandinavisch", "black")
    win.opening_sides.set_side("Schwarz.pgn", "Caro-Kann", "black")
    win._sync_auto_trees()
    caro = next(t for t in win.tree_store.all() if t.name == "Caro-Kann")
    win.editor_tree = caro
    return win, pgn, data, caro


def _rebuild(win):
    """Neuaufbau erzwingen (sonst meldet der Abgleich »nichts geändert«)."""
    (win.trees_path.parent / "sync_stamp.json").unlink(missing_ok=True)
    win._sync_auto_trees()


def _play(win, uci):
    mv = chess.Move.from_uci(uci)
    win._editor_on_move(mv.from_square, mv.to_square)


def _node(tree, *ucis):
    node = tree.root
    for u in ucis:
        node = next(tree.nodes[c] for c in node.children_ids if tree.nodes[c].move_uci == u)
    return node


def _goto(win, tree, *ucis):
    win.editor_tree = tree
    win._editor_goto_node(_node(tree, *ucis).id)


# ---------------------------------------------------------------- Teil 1: reine Logik
def test_promotable_walks_up_to_the_first_non_main_step():
    from opening_trainer.repertoire_tree import RepertoireTree
    tr = RepertoireTree.new("T", "white")
    a = tr.add_child(tr.root_id, "e2e4")
    b = tr.add_child(a.id, "e7e5")
    c = tr.add_child(a.id, "c7c5")
    d = tr.add_child(c.id, "g1f3")
    e = tr.add_child(c.id, "b1c3")
    f = tr.add_child(e.id, "g8f6")
    assert tr.promotable(f.id) == e.id
    tr.promote(e.id)
    assert tr.promotable(f.id) == c.id
    tr.promote(c.id)
    assert tr.promotable(f.id) is None
    assert tr.promotable(b.id) is not None          # e5 steht jetzt hinter c5
    assert tr.promotable(tr.root_id) is None
    assert tr.promotable("gibt-es-nicht") is None
    assert d.id in tr.nodes


def test_pgn_safe_comment_replaces_braces():
    from opening_trainer.comments import pgn_safe_comment
    assert pgn_safe_comment("  a } b {c  ") == "a ) b (c"
    assert pgn_safe_comment("") == ""


def test_history_keeps_side_flag_and_trees():
    from opening_trainer.editor_history import EditHistory
    from opening_trainer.repertoire_tree import RepertoireTree
    h = EditHistory()
    t1, t2 = RepertoireTree.new("A", "white"), RepertoireTree.new("B", "black")
    h.push(t1, None, "x")
    h.push(t2, None, "Farbe", side_change=True)
    assert h.last_tree_id() == t2.id
    h.keep_trees({t1.id})
    assert h.last_tree_id() == t1.id
    snap = h.pop()
    assert snap.keeps_side is True
    assert h.last_tree_id() is None
    h.push(t2, None, "Farbe", side_change=True)
    assert h.pop().keeps_side is False


def test_sync_keeps_object_and_ids_when_content_is_unchanged(tmp_path, monkeypatch):
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    skand = next(t for t in win.tree_store.all() if t.name == "Skandinavisch")
    ids = {t.id for t in win.tree_store.all()}
    _rebuild(win)
    assert {t.id for t in win.tree_store.all()} == ids
    assert win.tree_store.get(caro.id) is caro and win.tree_store.get(skand.id) is skand
    # geänderter Inhalt: neues Objekt, neue Kennung
    pgn.write_text(PGN.replace("2. d4 d5", "2. Nc3 d5"), encoding="utf-8")
    _rebuild(win)
    assert win.tree_store.get(caro.id) is None
    assert win.tree_store.get(skand.id) is skand            # das andere Kapitel bleibt


# ---------------------------------------------------------------- M1 Kommentar
def _type_comment(win, text):
    win.editor_comment_edit.setPlainText(text)


def test_comment_is_saved_when_playing_a_move_on_the_board(tmp_path, monkeypatch):
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    _goto(win, caro, *C6)
    c6 = _node(caro, *C6)
    _type_comment(win, "Mein Plan")
    _play(win, "b1c3")
    assert c6.comment == "Mein Plan"
    assert "Mein Plan" in pgn.read_text(encoding="utf-8")


def test_comment_is_saved_with_arrows_start_chapter_switch_and_quit(tmp_path, monkeypatch):
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    c6 = _node(caro, *C6)
    _goto(win, caro, *C6)
    _type_comment(win, "per Pfeil")
    win._editor_step(1)                                    # ›
    assert c6.comment == "per Pfeil"
    win._editor_step(-1)                                   # ‹ zurück auf c6
    assert win.editor_node == c6.id
    _type_comment(win, "per Grundstellung")
    win._editor_goto_root()
    assert c6.comment == "per Grundstellung"
    _goto(win, caro, *C6)
    _type_comment(win, "per Kapitelwechsel")
    skand = next(t for t in win.tree_store.all() if t.name == "Skandinavisch")
    win._editor_refresh_combo()
    win.editor_tree_combo.setCurrentIndex(win.editor_tree_combo.findData(skand.id))
    assert win.editor_tree is skand
    assert c6.comment == "per Kapitelwechsel"
    assert "per Kapitelwechsel" in pgn.read_text(encoding="utf-8")
    _goto(win, caro, *C6)
    _type_comment(win, "beim Beenden")
    win.closeEvent(QtGui.QCloseEvent())
    assert c6.comment == "beim Beenden"
    assert "beim Beenden" in pgn.read_text(encoding="utf-8")


def test_undo_takes_back_only_the_text(tmp_path, monkeypatch):
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    _goto(win, caro, *C6)
    _type_comment(win, "Nur Text")
    win._editor_undo()                                     # sichert den Text erst, nimmt dann genau ihn zurück
    tree = win.tree_store.get(caro.id)
    assert _node(tree, *C6).comment == ""
    assert "Nur Text" not in pgn.read_text(encoding="utf-8")
    assert win.editor_comment_edit.toPlainText() == ""
    assert _node(tree, *D5).comment == "Grundidee"         # nichts anderes ging verloren


def test_braces_in_comment_keep_the_chapter_connected(tmp_path, monkeypatch):
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    _goto(win, caro, *C6)
    _type_comment(win, "a } b {c")
    win._editor_goto_root()
    assert _node(caro, *C6).comment == "a ) b (c"
    assert caro.headers.get("_auto") == "1"
    assert "a ) b (c" in pgn.read_text(encoding="utf-8")
    assert win.editor_comment_edit.toPlainText() == ""     # Wurzel: kein Zug gewählt


# ---------------------------------------------------------------- M2 Neuaufbau
def test_color_set_elsewhere_then_new_move_lands_in_file_and_store(tmp_path, monkeypatch):
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    _goto(win, caro, *D5)
    win.opening_sides.set_side("Schwarz.pgn", "Caro-Kann", "white")
    _rebuild(win)
    win._editor_revalidate()
    assert win.editor_side_combo.currentData() == "white"
    _play(win, "e4e5")
    assert "3. e5" in pgn.read_text(encoding="utf-8")
    cur = win.tree_store.get(win.editor_tree.id)
    assert cur is win.editor_tree and cur.headers.get("_auto") == "1"
    assert ("e2e4", "c7c6", "d2d4", "d7d5", "e4e5") in \
        __import__("opening_trainer.tree_sync", fromlist=["x"]).tree_move_paths(cur)


def test_stale_chapter_after_rebuild_is_replaced_by_the_new_one(tmp_path, monkeypatch):
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    _goto(win, caro, *D5)
    pgn.write_text(PGN.replace("2. d4 d5", "2. Nc3 d5"), encoding="utf-8")
    _rebuild(win)
    win._editor_revalidate()
    new = win.editor_tree
    assert new is not caro and new.name == "Caro-Kann" and win.tree_store.get(new.id) is new
    assert win.editor_node == new.root_id
    _play(win, "d2d4")                                     # an der Wurzel: Nebenvariante 1.d4
    assert "1. d4" in pgn.read_text(encoding="utf-8")
    assert len([t for t in win.tree_store.all() if t.name == "Caro-Kann"]) == 1


def test_undo_after_rebuild_restores_file_without_duplicates(tmp_path, monkeypatch):
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    _goto(win, caro, *D5)
    _play(win, "e4e5")
    assert "3. e5" in pgn.read_text(encoding="utf-8")
    count = len(win.tree_store.all())
    _rebuild(win)
    win._editor_revalidate()
    win._editor_undo()
    assert "e5" not in pgn.read_text(encoding="utf-8").split("Caro-Kann")[1]
    assert len(win.tree_store.all()) == count
    assert len([t for t in win.tree_store.all() if t.name == "Caro-Kann"]) == 1


def test_undo_of_a_move_does_not_change_a_color_set_elsewhere(tmp_path, monkeypatch):
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    _goto(win, caro, *D5)
    _play(win, "e4e5")
    win.opening_sides.set_side("Schwarz.pgn", "Caro-Kann", "white")
    win.opening_sides.save(win.sides_path)
    _rebuild(win)
    win._editor_undo()
    assert win.tree_store.get(caro.id).side == "white"
    assert win.opening_sides.side_of("Schwarz.pgn", "Caro-Kann") == "white"


# ---------------------------------------------------------------- M3 Stelle
def test_editor_keeps_its_place_after_leaving_the_page(tmp_path, monkeypatch):
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    _goto(win, caro, *D5)
    node = win.editor_node
    win.stack.setCurrentIndex(1)
    win._open_editor()
    assert win.editor_tree is caro and win.editor_node == node


# ---------------------------------------------------------------- M4 gesperrte Datei
def _lock_once(monkeypatch):
    import opening_trainer.pgn_writeback as wb
    real = wb.write_chapter_back
    calls = {"n": 0}

    def flaky(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("gesperrt")
        return real(*a, **k)
    monkeypatch.setattr(wb, "write_chapter_back", flaky)


def test_locked_file_is_written_with_the_next_change(tmp_path, monkeypatch):
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    _lock_once(monkeypatch)
    _goto(win, caro, *D5)
    _play(win, "e4e5")
    assert "e5" not in pgn.read_text(encoding="utf-8").split("Caro-Kann")[1]
    assert caro.headers.get("_auto") is None and "⚠" in win.editor_file_note.text()
    _goto(win, caro, *D5)
    _play(win, "b1c3")
    text = pgn.read_text(encoding="utf-8")
    assert "e5" in text and "Nc3" in text
    assert caro.headers.get("_auto") == "1" and caro.headers.get("_edited") is None


def test_locked_file_is_written_when_quitting(tmp_path, monkeypatch):
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    _lock_once(monkeypatch)
    _goto(win, caro, *D5)
    _play(win, "e4e5")
    win.closeEvent(QtGui.QCloseEvent())
    assert "3. e5" in pgn.read_text(encoding="utf-8")
    assert caro.headers.get("_auto") == "1"


# ---------------------------------------------------------------- M5 Farbe mit Rückfrage
def _answer(monkeypatch, button):
    asked = []

    def question(*a, **k):
        asked.append(a)
        return button
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", staticmethod(question))
    return asked


def test_color_change_no_changes_nothing(tmp_path, monkeypatch):
    win, pgn, data, caro = _win(tmp_path, monkeypatch, own_sides=False)
    asked = _answer(monkeypatch, QtWidgets.QMessageBox.No)
    win._editor_goto_node(caro.root_id)
    win.editor_side_combo.setCurrentIndex(win.editor_side_combo.findData("white"))
    assert asked
    assert caro.side == "black"
    assert win.opening_sides.side_of("Schwarz.pgn", "Caro-Kann") == "black"
    assert win.editor_side_combo.currentData() == "black"


def test_color_change_yes_moves_followers_immediately(tmp_path, monkeypatch):
    win, pgn, data, caro = _win(tmp_path, monkeypatch, own_sides=False)
    skand = next(t for t in win.tree_store.all() if t.name == "Skandinavisch")
    assert skand.side == "black"                           # folgt der Datei-Mehrheit
    _answer(monkeypatch, QtWidgets.QMessageBox.Yes)
    win._editor_goto_node(caro.root_id)
    win.editor_side_combo.setCurrentIndex(win.editor_side_combo.findData("white"))
    assert win.opening_sides.side_of("Schwarz.pgn", "Caro-Kann") == "white"
    skand2 = next(t for t in win.tree_store.all() if t.name == "Skandinavisch")
    assert skand2.side == "white"
    cur = win.tree_store.get(win.editor_tree.id)
    assert cur is win.editor_tree and cur.side == "white"
    assert win.editor_file_note.text().startswith("✓")


# ---------------------------------------------------------------- M6 Hauptlinie
def test_make_main_line_works_one_level_per_press(tmp_path, monkeypatch):
    from opening_trainer.repertoire_tree import RepertoireTree
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    tr = RepertoireTree.new("T", "white")
    a = tr.add_child(tr.root_id, "e2e4")
    tr.add_child(a.id, "e7e5")
    c = tr.add_child(a.id, "c7c5")
    tr.add_child(c.id, "g1f3")
    e = tr.add_child(c.id, "b1c3")
    f = tr.add_child(e.id, "g8f6")
    win.tree_store.add(tr)
    win.editor_tree = tr
    win._editor_goto_node(f.id)
    assert win.editor_promote_btn.isEnabled()
    win._editor_promote()
    assert tr.nodes[c.id].children_ids[0] == e.id and tr.nodes[a.id].children_ids[0] != c.id
    assert win.editor_promote_btn.isEnabled()
    win._editor_promote()
    assert tr.nodes[a.id].children_ids[0] == c.id
    assert not win.editor_promote_btn.isEnabled()
    n = win._editor_history._steps.__len__()
    win._editor_promote()                                  # nichts mehr zu tun: kein neuer Schritt
    assert win._editor_history._steps.__len__() == n


# ---------------------------------------------------------------- M7 Umwandlung
def _promo_tree(win):
    from opening_trainer.repertoire_tree import RepertoireTree
    tr = RepertoireTree.new("P", "white", start_fen="8/P6k/8/8/8/8/8/K7 w - - 0 1")
    win.tree_store.add(tr)
    win.editor_tree = tr
    win._editor_goto_node(tr.root_id)
    return tr


def test_promotion_asks_and_uses_the_chosen_piece(tmp_path, monkeypatch):
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    tr = _promo_tree(win)
    monkeypatch.setattr(QtWidgets.QInputDialog, "getItem",
                        staticmethod(lambda parent, title, label, items, *a, **k: (items[3], True)))   # Springer
    _play(win, "a7a8")
    assert [tr.nodes[c].move_uci for c in tr.root.children_ids] == ["a7a8n"]


def test_promotion_cancel_adds_no_move(tmp_path, monkeypatch):
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    tr = _promo_tree(win)
    monkeypatch.setattr(QtWidgets.QInputDialog, "getItem",
                        staticmethod(lambda *a, **k: ("", False)))
    _play(win, "a7a8")
    assert tr.root.children_ids == []


def test_language_change_keeps_existing_comment(tmp_path, monkeypatch):
    """Der Neuaufbau erzeugt ein leeres Feld — das darf den Kommentar nicht löschen."""
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    node = _node(caro, "e2e4", "c7c6", "d2d4", "d7d5")
    win._editor_open_at(caro, node.id)
    win._apply_language_live()
    win.stack.setCurrentIndex(1)
    win._open_editor()
    assert win.tree_store.get(caro.id).nodes[node.id].comment == "Grundidee"
    assert "Grundidee" in pgn.read_text(encoding="utf-8")
    assert win.editor_comment_edit.toPlainText() == "Grundidee"


def test_undo_after_locked_file_stays_linked(tmp_path, monkeypatch):
    import opening_trainer.pgn_writeback as wb
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    node = _node(caro, "e2e4", "c7c6", "d2d4", "d7d5")
    win._editor_open_at(caro, node.id)
    real = wb.write_chapter_back

    def locked(*a, **k):
        raise PermissionError("gesperrt")
    monkeypatch.setattr(wb, "write_chapter_back", locked)
    win.editor_comment_edit.setPlainText("EINS")
    win._editor_comment_commit()
    monkeypatch.setattr(wb, "write_chapter_back", real)
    win.editor_comment_edit.setPlainText("ZWEI")
    win._editor_comment_commit()
    assert "ZWEI" in pgn.read_text(encoding="utf-8")
    win._editor_undo()
    text = pgn.read_text(encoding="utf-8")
    assert "EINS" in text and "ZWEI" not in text
    assert win.editor_tree.headers.get("_auto") == "1"


def test_comment_changed_elsewhere_is_not_overwritten(tmp_path, monkeypatch):
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    node = _node(caro, "e2e4", "c7c6", "d2d4", "d7d5")
    win._editor_open_at(caro, node.id)
    node.comment = "anderswo geändert"
    win.stack.setCurrentIndex(1)
    assert node.comment == "anderswo geändert"
    win.stack.setCurrentIndex(9)
    assert win.editor_comment_edit.toPlainText() == "anderswo geändert"


def test_side_change_while_file_locked_still_asks(tmp_path, monkeypatch):
    import opening_trainer.pgn_writeback as wb
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    node = _node(caro, "e2e4", "c7c6", "d2d4", "d7d5")
    win._editor_open_at(caro, node.id)

    def locked(*a, **k):
        raise PermissionError("gesperrt")
    monkeypatch.setattr(wb, "write_chapter_back", locked)
    win.editor_comment_edit.setPlainText("EINS")
    win._editor_comment_commit()
    asked = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "question",
                        staticmethod(lambda *a, **k: (asked.append(1), QtWidgets.QMessageBox.No)[1]))
    win.editor_side_combo.setCurrentIndex(win.editor_side_combo.findData("none"))
    assert asked and win.editor_tree.side == "black"
    assert win.editor_tree.id in win._wb_retry           # wird weiterhin nachgeholt


def test_closing_finishes_even_if_writeback_crashes(tmp_path, monkeypatch):
    import opening_trainer.pgn_writeback as wb
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    win._editor_open_at(caro, _node(caro, "e2e4", "c7c6", "d2d4", "d7d5").id)
    monkeypatch.setattr(wb, "write_chapter_back", lambda *a, **k: 1 / 0)
    done = []
    monkeypatch.setattr(win, "_stop_all_threads", lambda: done.append(1))
    win.editor_comment_edit.setPlainText("EINS")
    win.close()
    assert done and "Skandinavisch" in pgn.read_text(encoding="utf-8")
