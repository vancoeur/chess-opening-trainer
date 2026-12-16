"""B6 (Achim 2026-12-06): die PGN-Datei hat Vorrang — der Editor schreibt ein
geändertes Datei-Kapitel in seine Datei zurück (mit Sicherung). Geht das nicht
sicher, bleibt die Änderung wie früher nur in der App (abgekoppelt)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
from PySide6 import QtCore, QtWidgets  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

PGN = """[Event "Skandinavisch"]

1. e4 d5 2. exd5 Qxd5 *

[Event "Caro-Kann"]

1. e4 c6 2. d4 d5 { Grundidee } *
"""


def _win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    monkeypatch.setattr(QtCore.QSettings, "setValue", lambda *a, **k: None)
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    pgn = tmp_path / "Schwarz.pgn"
    pgn.write_text(PGN, encoding="utf-8")
    win = mw.MainWindow()
    win.settings_store.update(pgn_sources=(str(pgn),))
    win.opening_sides.set_side("Schwarz.pgn", "Skandinavisch", "black")
    win.opening_sides.set_side("Schwarz.pgn", "Caro-Kann", "black")
    win._sync_auto_trees()
    caro = next(t for t in win.tree_store.all() if t.name == "Caro-Kann")
    win.editor_tree = caro
    return win, pgn, data, caro


def _play(win, uci):
    mv = chess.Move.from_uci(uci)
    win._editor_on_move(mv.from_square, mv.to_square)


def _node(tree, *ucis):
    node = tree.root
    for u in ucis:
        node = next(tree.nodes[c] for c in node.children_ids if tree.nodes[c].move_uci == u)
    return node


def test_new_move_is_written_to_the_file_with_backup(tmp_path, monkeypatch):
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    win._editor_goto_node(_node(caro, "e2e4", "c7c6", "d2d4", "d7d5").id)
    _play(win, "e4e5")                                    # 3.e5 anhängen
    text = pgn.read_text(encoding="utf-8")
    assert "3. e5" in text
    assert text.startswith('[Event "Skandinavisch"]\n\n1. e4 d5 2. exd5 Qxd5 *')   # anderes Kapitel unverändert
    assert "Grundidee" in text
    assert caro.headers.get("_auto") == "1"               # bleibt mit der Datei verbunden
    backups = list((data / "PGN-Sicherungen").glob("Schwarz_*.pgn"))
    assert len(backups) == 1 and backups[0].read_text(encoding="utf-8") == PGN
    assert "✓" in win.editor_file_note.text() and not win.editor_file_note.isHidden()

    # zweite Änderung: Datei wieder aktualisiert, aber KEINE zweite Sicherung
    win._editor_goto_node(_node(caro, "e2e4", "c7c6", "d2d4", "d7d5").id)
    _play(win, "b1c3")
    assert "3. Nc3" in pgn.read_text(encoding="utf-8")
    assert len(list((data / "PGN-Sicherungen").glob("*.pgn"))) == 1

    # Rückgängig schreibt ebenfalls zurück
    win._editor_undo()
    assert "Nc3" not in pgn.read_text(encoding="utf-8")

    # Nach Neustart/Abgleich: Kapitel kommt aus der Datei, mit der Änderung, kein Doppel
    win._sync_auto_trees()
    caros = [t for t in win.tree_store.all() if t.name == "Caro-Kann"]
    assert len(caros) == 1 and ("e2e4", "c7c6", "d2d4", "d7d5", "e4e5") in \
        __import__("opening_trainer.tree_sync", fromlist=["x"]).tree_move_paths(caros[0])


def test_side_change_goes_to_side_store_not_file(tmp_path, monkeypatch):
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    win._editor_goto_node(caro.root_id)
    i = win.editor_side_combo.findData("white")
    win.editor_side_combo.setCurrentIndex(i)
    assert win.opening_sides.side_of("Schwarz.pgn", "Caro-Kann") == "white"
    assert pgn.read_text(encoding="utf-8") == PGN          # Datei unberührt
    assert caro.headers.get("_auto") == "1"


def test_file_changed_outside_falls_back_to_app_only(tmp_path, monkeypatch):
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    changed = PGN.replace("2. d4 d5", "2. Nc3 d5")
    pgn.write_text(changed, encoding="utf-8")             # Datei inzwischen anders
    win._editor_goto_node(_node(caro, "e2e4", "c7c6", "d2d4", "d7d5").id)
    _play(win, "e4e5")
    assert pgn.read_text(encoding="utf-8") == changed      # nichts überschrieben
    assert caro.headers.get("_auto") is None and caro.headers.get("_edited") == "1"
    assert caro.headers.get("_from_source") == "Schwarz.pgn"
    assert "⚠" in win.editor_file_note.text()
    assert not (data / "PGN-Sicherungen").exists()


def test_sample_file_in_the_program_is_never_written(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    win, pgn, data, caro = _win(tmp_path, monkeypatch)
    monkeypatch.setattr(mw, "sample_pgn_path", lambda: pgn)
    win._editor_goto_node(_node(caro, "e2e4", "c7c6", "d2d4", "d7d5").id)
    _play(win, "e4e5")
    assert pgn.read_text(encoding="utf-8") == PGN
    assert "⚠" in win.editor_file_note.text()
