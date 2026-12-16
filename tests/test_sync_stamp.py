"""Abgleich PGN → Bäume wird nur übersprungen, wenn wirklich nichts anders ist."""
import os

from PySide6 import QtWidgets

from opening_trainer import sync_stamp
from opening_trainer.pgn_errors import PgnIssue
from qt_app import main_window as mw

PGN = '[Event "A"]\n\n1. e4 c5 2. Nf3 *\n'


def test_signature_reacts_to_file_sides_and_state(tmp_path):
    pgn, trees = tmp_path / "a.pgn", tmp_path / "t.json"
    pgn.write_text(PGN)
    trees.write_text("{}")
    base = sync_stamp.signature([str(pgn)], {}, [trees])
    assert sync_stamp.signature([str(pgn)], {}, [trees]) == base
    assert sync_stamp.signature([str(pgn)], {"x": "white"}, [trees]) != base
    trees.write_text('{"a": 1}')
    assert sync_stamp.signature([str(pgn)], {}, [trees]) != base
    base = sync_stamp.signature([str(tmp_path)], {}, [trees])
    (tmp_path / "b.pgn").write_text(PGN)                       # neue Datei im Ordner
    assert sync_stamp.signature([str(tmp_path)], {}, [trees]) != base


def test_stamp_roundtrip_keeps_issues(tmp_path):
    path = tmp_path / "s.json"
    issues = [PgnIssue(file="a.pgn", chapter="K", kind="x", detail="d", move_number=3)]
    assert sync_stamp.load(path, "1") is None
    sync_stamp.save(path, "1", issues)
    assert sync_stamp.load(path, "1") == issues
    assert sync_stamp.load(path, "2") is None
    path.write_text("kaputt")
    assert sync_stamp.load(path, "1") is None


def test_second_start_skips_sync_changed_file_syncs_again(tmp_path, monkeypatch):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    data, pgn = tmp_path / "data", tmp_path / "Weiss.pgn"
    data.mkdir()
    pgn.write_text(PGN)
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    first = mw.MainWindow()
    first.settings_store.update(pgn_sources=(str(pgn),))
    first.settings_store.save(first.settings_path)
    mw.MainWindow()                                            # gleicht ab (neue Quelle)
    calls = []
    real = mw.sync_auto_trees
    monkeypatch.setattr(mw, "sync_auto_trees", lambda *a: calls.append(1) or real(*a))
    win = mw.MainWindow()
    assert not calls and len(win.tree_store.all()) == 1
    pgn.write_text(PGN.replace("2. Nf3", "2. Nc3 Nc6 3. f4"))
    os.utime(pgn, ns=(1, 1))
    win = mw.MainWindow()
    assert calls and len(win.tree_store.all()[0].nodes) >= 5


def test_unreadable_file_is_retried_on_next_start(tmp_path, monkeypatch):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    data, pgn = tmp_path / "data", tmp_path / "Weiss.pgn"
    data.mkdir()
    pgn.write_text(PGN)
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    first = mw.MainWindow()
    first.settings_store.update(pgn_sources=(str(pgn),))
    first.settings_store.save(first.settings_path)
    pgn.chmod(0)                                               # kurz nicht lesbar
    try:
        assert not mw.MainWindow().tree_store.all()
    finally:
        pgn.chmod(0o644)                                       # Größe und Datum unverändert
    assert len(mw.MainWindow().tree_store.all()) == 1
