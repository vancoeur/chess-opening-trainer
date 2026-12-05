"""»Heute fällig« übt keine Lehrkapitel (Musterpartien, Mittelspielpläne …).

Regression (Red-Team 2026-12-05): Die Baum-Übersicht sortierte Lehrmaterial schon
in eine eigene Gruppe, die Tagessitzung nahm es aber trotzdem mit (67 Stellungen).
Stellungen, die auch in einem echten Eröffnungskapitel stehen, bleiben fällig.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

from opening_trainer.repertoire_tree import RepertoireTree  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _line(name, ucis, side="black"):
    tr = RepertoireTree.new(name, side=side)
    n = tr.root_id
    for u in ucis:
        n = tr.add_child(n, u).id
    return tr


@pytest.fixture
def win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    w = mw.MainWindow()
    yield w
    w._stop_all_threads()
    w.deleteLater()


def test_instructional_chapter_not_in_daily_session(win):
    opening = _line("Caro-Kann: Classical", ["e2e4", "c7c6", "d2d4", "d7d5"])
    lesson = _line("Instructive Game #4 Mamedyarov - Topalov",
                   ["e2e4", "c7c6", "d2d4", "d7d5", "b1c3", "d5e4", "c3e4", "c8f5", "e4g3", "f5g6"])
    win.tree_store.add(opening)
    win.tree_store.add(lesson)
    items = win._due_items()
    trees = {tr.name for tr, _n, _c in items}
    assert trees == {"Caro-Kann: Classical"}
    # gemeinsame Stellungen (1…c6, 2…d5) bleiben fällig — über das Eröffnungskapitel
    assert len(items) == 2
    # gezielt gewählt (»nur dieses Kapitel«) darf man das Lehrkapitel weiter üben
    assert len(win._due_items(only_tree=lesson)) > 0
    fc = win._due_forecast_all()
    assert fc["new"] == 2
