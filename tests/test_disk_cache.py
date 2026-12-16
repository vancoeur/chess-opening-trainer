"""Gemerkte Rechenergebnisse müssen exakt dem frisch Gerechneten entsprechen."""
import chess

from opening_trainer import disk_cache, tree_session
from opening_trainer.repertoire_tree import RepertoireTree


def _tree():
    tr = RepertoireTree.new("X", "white")
    a = tr.add_child(tr.root_id, "e2e4")
    b = tr.add_child(a.id, "c7c5")
    tr.add_child(b.id, "g1f3")
    return tr


def test_positions_survive_restart_and_follow_changes(tmp_path):
    tr = _tree()
    fresh = tree_session._user_positions(tr, chess.WHITE)
    disk_cache.set_dir(tmp_path)
    try:
        tree_session._USER_POS_CACHE.clear()
        assert tree_session._user_positions(tr, chess.WHITE) == fresh
        tree_session.save_position_cache()
        tree_session._USER_POS_CACHE.clear()                 # »Neustart«
        tree_session._disk.update(dir=None)
        assert tree_session._user_positions(tr, chess.WHITE) == fresh
        node = tr.add_child(tr.root_id, "d2d4")              # Baum geändert -> neu rechnen
        reply = tr.add_child(node.id, "d7d5")
        tr.add_child(reply.id, "c2c4")
        tree_session._USER_POS_CACHE.clear()
        assert len(tree_session._user_positions(tr, chess.WHITE)) == len(fresh) + 1
    finally:
        disk_cache.set_dir(None)
        tree_session._USER_POS_CACHE.clear()


def test_wrong_key_or_broken_file_is_ignored(tmp_path):
    disk_cache.set_dir(tmp_path)
    try:
        disk_cache.save("a.json", "1", [1])
        assert disk_cache.load("a.json", "1") == [1]
        assert disk_cache.load("a.json", "2") is None
        (tmp_path / "a.json").write_text("{")
        assert disk_cache.load("a.json", "1") is None
    finally:
        disk_cache.set_dir(None)


def test_repertoire_tree_page_is_identical_from_cache(tmp_path, monkeypatch):
    from PySide6 import QtWidgets
    from qt_app import main_window as mw
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    monkeypatch.setattr(mw, "data_dir", lambda: tmp_path)
    first = mw.MainWindow()
    tr = _tree()
    tr.side = "white"
    first.tree_store.add(tr)
    first.tree_store.save(first.trees_path)

    def view(win):
        win._open_repertoire_tree()
        return win.reptree_hint.text(), win.reptree_tree.toPlainText(), win.reptree_train_btn.text()
    one = mw.MainWindow()
    shown = view(one)
    assert (tmp_path / "cache_tree_1.json").exists()
    import opening_trainer.tree_session as ts
    monkeypatch.setattr(ts, "variation_outline", lambda *a, **k: (_ for _ in ()).throw(AssertionError("neu gerechnet")))
    assert view(mw.MainWindow()) == shown
    disk_cache.set_dir(None)
    app.processEvents()
