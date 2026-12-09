"""Zwischenspeicher für Tempo (Messung 2026-12-09) dürfen nie veraltete Werte liefern:
nach jeder Baum-Änderung bzw. jedem neuen Übungszug wird frisch gerechnet."""
import chess

from opening_trainer.repertoire_tree import RepertoireTree
from opening_trainer.stats_store import StatsStore
from opening_trainer.tree_session import _tree_user_epds, build_user_position_index


def _line(tree, ucis):
    p = tree.root_id
    for u in ucis:
        p = tree.add_child(p, u).id
    return p


def _epd(ucis):
    b = chess.Board()
    for u in ucis:
        b.push_uci(u)
    return b.epd()


def test_tree_cache_follows_every_edit():
    t = RepertoireTree.new("x", "white")
    _line(t, ["e2e4", "e7e5", "g1f3"])
    assert _tree_user_epds(t, chess.WHITE) == {_epd([]), _epd(["e2e4", "e7e5"])}
    # neuer Zweig -> neue eigene Stellung
    n = _line(t, ["e2e4", "c7c5", "g1f3"])
    assert _epd(["e2e4", "c7c5"]) in _tree_user_epds(t, chess.WHITE)
    # Zweig löschen -> Stellung wieder weg
    c5 = t.nodes[t.nodes[n].parent_id].id
    t.delete_subtree(c5)
    assert _epd(["e2e4", "c7c5"]) not in _tree_user_epds(t, chess.WHITE)


def test_tree_cache_follows_promote_order():
    # Zwei Bäume erreichen dieselbe Stellung; erste Fundstelle gewinnt — nach
    # »zur Hauptlinie machen« ändert sich die Reihenfolge innerhalb des Baums.
    t = RepertoireTree.new("x", "white")
    a = _line(t, ["d2d4", "d7d5", "c2c4"])
    b = _line(t, ["d2d4", "g8f6", "c2c4"])
    first = list(build_user_position_index([t], chess.WHITE))
    t.promote(t.nodes[b].parent_id)
    second = list(build_user_position_index([t], chess.WHITE))
    assert first != second and set(first) == set(second)
    assert a and b


def test_stats_index_sees_new_events():
    s = StatsStore()
    fen = chess.Board().fen()
    epd = chess.Board().epd()
    assert s.stats_for_position(epd).attempts == 0
    s.add_event(source_name="", line_name="x", fen_before=fen, expected_san="e4",
                played_san="d4", correct=False)
    assert s.stats_for_position(epd).attempts == 1
    assert len(s.error_positions_for_epd(epd)) == 1
    s.add_event(source_name="", line_name="x", fen_before=fen, expected_san="e4",
                played_san="e4", correct=True)
    assert s.stats_for_position(epd).attempts == 2
