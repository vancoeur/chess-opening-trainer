"""Unterseiten »Geladene Dateien«, »Analyseprofile«, »Neue Fassung«: bleiben nach Sprachwechsel,
Leeren und Entscheidungen auf dem wirklichen Stand (Fund der Gutachter 2026-12-15)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

import qt_app.main_window as mw  # noqa: E402
from opening_trainer import revision_changes as rc  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _win(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    monkeypatch.setattr(win._eval_settings, "setValue", lambda *a, **k: None)
    return win


def test_sources_page_follows_refresh_all_views(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win._open_sources_page()
    assert win.stack.currentIndex() == 16
    win._refresh_all_views()                       # darf nicht fehlschlagen und zeigt den Leerzustand
    assert "Noch keine Datei" in win.sources_page.status.text() or "No file" in win.sources_page.status.text()


def test_sub_pages_are_refreshed_after_language_switch(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win._open_profiles_page()
    before = win.profiles_page.fields[("schnell", "depth")].value()
    assert before > 0
    win._refresh_subpage(17)
    assert win.profiles_page.fields[("schnell", "depth")].value() == before


def _prop(pid, status, fid="f1"):
    return {"id": pid, "kind": "replace_move", "file": "x.pgn", "chapter": "C" + pid, "path_uci": ["e2e4"],
            "params": {"old_uci": "e7e5", "new_uci": "c7c5"}, "status": status, "reason": "", "finding_id": fid}


def test_new_version_keeps_selection_and_resets_finding(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    page = win.theory_page
    page.rev_state.proposals[:] = [_prop("a", rc.PROPOSED, "fa"), _prop("b", rc.PROPOSED, "fb")]
    saved = []
    monkeypatch.setattr(page, "save_rev_state", lambda: saved.append(1))
    calls = []
    monkeypatch.setattr(page.rev_state, "set_status", lambda fid, st, why="": calls.append((fid, st)))
    win._open_new_version_page()
    np = win.new_version_page
    np._decide("b", rc.CONFIRMED)
    assert np.list.currentRow() == 1                       # Auswahl bleibt bei Vorschlag b
    assert calls[-1] == ("fb", "aenderung_bestaetigt")
    np._decide("b", rc.CONFIRMED)                          # zweiter Klick nimmt zurück
    assert calls[-1] == ("fb", "aenderung_vorgeschlagen")
    np._decide("b", rc.REJECTED)
    assert calls[-1] == ("fb", "aenderung_vorgeschlagen")


def test_editor_inline_comment_and_step(tmp_path, monkeypatch):
    from opening_trainer.repertoire_tree import RepertoireTree
    win = _win(tmp_path, monkeypatch)
    t = RepertoireTree.new("Test", "white")
    a = t.add_child(t.root_id, "e2e4")
    b = t.add_child(a.id, "e7e5")
    win.tree_store.add(t)
    win.editor_tree = t
    win._editor_goto_node(a.id)
    assert win.editor_move_title.text().startswith("1.")
    win._editor_step(1)
    assert win.editor_node == b.id and win.editor_move_title.text().startswith("1…")
    win.editor_comment_edit.setPlainText("Symmetrisch.")
    win._editor_comment_commit()
    assert t.nodes[b.id].comment == "Symmetrisch."
    win._editor_step(-1)
    assert win.editor_node == a.id
