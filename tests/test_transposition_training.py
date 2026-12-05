"""Zugumstellung: ein Zug, der in DIESER Stellung in einem anderen Kapitel steht,
ist richtig — nicht »Falscher Zug«.

Regression (Red-Team 2026-12-05): Kapitel A »1.d4 Nf6 2.c4 e6 3.Nc3«, Kapitel B
»1.c4 e6 2.d4 Nf6 3.Nf3«. »Heute fällig« fragte die gemeinsame Stellung nur im
Zusammenhang von A ab; 3.Nf3 galt als Fehler, die Karte wurde zurückgesetzt.
"""
import chess

from opening_trainer.position_book import build_position_book
from opening_trainer.position_training import PositionTrainer
from opening_trainer.repertoire_tree import RepertoireTree


def _line(name, ucis):
    tr = RepertoireTree.new(name, side="white")
    n = tr.root_id
    for u in ucis:
        n = tr.add_child(n, u).id
    return tr


def _setup():
    a = _line("A", ["d2d4", "g8f6", "c2c4", "e7e6", "b1c3", "f8b4"])
    b = _line("B", ["c2c4", "e7e6", "d2d4", "g8f6", "g1f3", "b7b6", "g2g3"])
    trees = [a, b]
    alt = {"alt_book": build_position_book(trees, chess.WHITE),
           "alt_trees": {nid: t for t in trees for nid in t.nodes}}
    node = a.root_id
    for _ in range(4):                       # bis zur Stellung nach 2…e6 (Weiß am Zug)
        node = a.nodes[node].children_ids[0]
    return a, b, alt, node


def test_move_from_other_chapter_is_correct_and_continues_there():
    a, b, alt, node = _setup()
    tr = PositionTrainer(a, chess.WHITE, start_node_id=node, **alt)
    res = tr.play_user_move_uci("g1f3")
    assert res.kind == "correct"
    assert tr.switched_chapter == "B" and tr.tree is b
    assert res.auto_reply_san == "b6"        # Gegner antwortet wie im Kapitel B
    assert tr.play_user_move_uci("g2g3").kind == "correct"


def test_own_chapter_move_still_correct_without_switch():
    a, b, alt, node = _setup()
    tr = PositionTrainer(a, chess.WHITE, start_node_id=node, **alt)
    res = tr.play_user_move_uci("b1c3")
    assert res.kind == "correct" and tr.switched_chapter is None and tr.tree is a


def test_move_in_no_chapter_is_still_wrong():
    a, b, alt, node = _setup()
    tr = PositionTrainer(a, chess.WHITE, start_node_id=node, **alt)
    assert tr.play_user_move_uci("c1g5").kind == "wrong"


def test_without_book_behaviour_is_unchanged():
    a, b, alt, node = _setup()
    tr = PositionTrainer(a, chess.WHITE, start_node_id=node)
    assert tr.play_user_move_uci("g1f3").kind == "wrong"
