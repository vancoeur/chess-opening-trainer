"""Zugfolgen als Strecken (Buch-Notation) — reine Logik, ohne Qt."""
import chess

from opening_trainer.repertoire_tree import RepertoireTree
from opening_trainer.tree_session import _outline_nodes, book_move_text, outline_segments


def _tree(side, lines):
    t = RepertoireTree.new("x", side)
    for line in lines:
        p = t.root_id
        for u in line:
            kid = next((c for c in t.children_of(p) if c.move_uci == u), None)
            p = kid.id if kid else t.add_child(p, u).id
    return t


def _texts(segs):
    return [" ".join(book_move_text(m, i == 0) for i, m in enumerate(s["moves"])) for s in segs]


def test_straight_line_is_one_segment():
    t = _tree("white", [["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5"]])
    segs = outline_segments(_outline_nodes(t, chess.WHITE)[0])
    assert _texts(segs) == ["1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5"] and segs[0]["branches"] == []


def test_branch_starts_indented_segments_with_black_move_number():
    t = _tree("white", [["e2e4", "e7e5", "g1f3", "b8c6"], ["e2e4", "e7e5", "g1f3", "d7d6"]])
    segs = outline_segments(_outline_nodes(t, chess.WHITE)[0])
    assert _texts(segs) == ["1.e4 e5 2.Nf3"]
    assert _texts(segs[0]["branches"]) == ["2…Nc6", "2…d6"]


def test_several_first_moves_give_several_top_segments():
    t = _tree("black", [["e2e4", "c7c6"], ["d2d4", "d7d5"]])
    segs = outline_segments(_outline_nodes(t, chess.BLACK)[0])
    assert _texts(segs) == ["1.e4 c6", "1.d4 d5"]


def test_chapter_name_on_leaf_is_not_a_comment():
    t = _tree("white", [["e2e4", "e7e5"]])
    leaf = [n for n in t.nodes.values() if n.move_uci == "e7e5"][0]
    leaf.comment = "Italienisch"
    nodes, _l, _g = _outline_nodes(t, chess.WHITE, {"Italienisch"})
    assert nodes[0]["children"][0]["comment"] == ""
    leaf.comment = "Plan: d4"
    nodes, _l, _g = _outline_nodes(t, chess.WHITE, {"Italienisch"})
    assert nodes[0]["children"][0]["comment"] == "Plan: d4"
