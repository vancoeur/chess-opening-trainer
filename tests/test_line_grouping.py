"""Fällige Stellungen werden zu Linien gebündelt (Achim 2026-12-09)."""
import chess

from opening_trainer.repertoire_tree import RepertoireTree
from opening_trainer.tree_session import group_into_lines


def _tree(lines, side="black"):
    t = RepertoireTree.new("x", side)
    ends = []
    for ucis in lines:
        p = t.root_id
        ids = []
        for u in ucis:
            p = t.add_child(p, u).id
            ids.append(p)
        ends.append(ids)
    return t, ends


NAJ = ["e2e4", "c7c5", "g1f3", "d7d6", "d2d4", "c5d4", "f3d4", "g8f6", "b1c3", "a7a6"]


def test_positions_on_one_path_become_one_run():
    t, (ids,) = _tree([NAJ])
    B = chess.BLACK
    # Schwarz am Zug nach 1.e4 (ids[0]) und nach 2.Nf3 (ids[2]) und nach 5.Nc3 (ids[8])
    items = [(t, ids[2], B), (t, ids[0], B), (t, ids[8], B)]
    runs = group_into_lines(items)
    assert len(runs) == 1
    tree, end, color, graded = runs[0]
    assert end == ids[8] and graded == {ids[0], ids[2], ids[8]}


def test_branches_stay_separate_and_shared_prefix_counts_once():
    t, (a, b) = _tree([NAJ, NAJ[:8] + ["c1g5", "a7a6"]])
    B = chess.BLACK
    assert a[8] != b[8] and a[0] == b[0]
    items = [(t, a[8], B), (t, b[8], B), (t, a[0], B)]
    runs = group_into_lines(items)
    assert len(runs) == 2
    graded = [r[3] for r in runs]
    assert sum(1 for g in graded if a[0] in g) == 1          # gemeinsamer Anfang nur einmal benotet
    assert {a[8], b[8]} == {r[1] for r in runs}


def test_order_and_sides_are_kept():
    tb, (ib,) = _tree([NAJ], "black")
    tw, (iw,) = _tree([["d2d4", "d7d5", "c2c4", "e7e6"]], "white")
    W, B = chess.WHITE, chess.BLACK
    items = [(tw, iw[1], W), (tb, ib[0], B), (tw, iw[3], W), (tb, ib[8], B)]
    runs = group_into_lines(items)
    assert [r[2] for r in runs] == [W, B]
    assert runs[0][1] == iw[3] and runs[1][1] == ib[8]


def test_different_chapters_never_merge():
    t1, (i1,) = _tree([NAJ])
    t2, (i2,) = _tree([NAJ])
    B = chess.BLACK
    runs = group_into_lines([(t1, i1[0], B), (t2, i2[8], B)])
    assert len(runs) == 2
