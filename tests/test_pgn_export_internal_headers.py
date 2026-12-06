"""PGN-Export darf an internen Kennzeichen (_auto, _source, …) nicht scheitern
und behält den Kapitelnamen."""
import chess.pgn, io
from opening_trainer.repertoire_tree import RepertoireTree
from opening_trainer.pgn_tree_export import export_trees


def test_export_skips_internal_headers_and_keeps_name():
    t = RepertoireTree.new("Caro-Kann: Advance", "black")
    n = t.add_child(t.root_id, "e2e4").id
    t.add_child(n, "c7c6")
    t.headers.update({"_auto": "1", "_source": "x.pgn", "_edited": "1", "_from_source": "y"})
    text = export_trees([t])
    assert "_auto" not in text and "_source" not in text
    g = chess.pgn.read_game(io.StringIO(text))
    assert g.headers["Event"] == "Caro-Kann: Advance"
    assert [m.uci() for m in g.mainline_moves()] == ["e2e4", "c7c6"]
