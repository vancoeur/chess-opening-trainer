"""Vergleich über die Strecke (Achim 2026-12-17) — mit Ersatz-Engine und Ersatz-Meisterdaten."""
import chess
import pytest

from opening_trainer import opening_db as odb
from opening_trainer import proposal_analysis as pa
from opening_trainer import proposals as pr
from opening_trainer.pgn_tree_import import import_pgn_text

PATH = ["e2e4", "d7d6", "d2d4", "g8f6", "b1c3", "g7g6", "f1c4", "f8g7", "d1e2"]
PGN = ('[Event "Pirc A6a"]\n\n1. e4 d6 2. d4 Nf6 3. Nc3 g6 4. Bc4 Bg7 5. Qe2 O-O 6. e5 Nfd7 *\n\n'
       '[Event "Pirc A6b"]\n\n1. e4 d6 2. d4 Nf6 3. Nc3 g6 4. Bc4 Bg7 5. Qe2 O-O 6. Nf3 Nc6 7. h3 *\n\n'
       '[Event "Do\'s and Don\'ts - Musterpartie"]\n\n1. e4 d6 2. d4 Nf6 3. Nc3 g6 4. Bc4 Bg7 5. Qe2 O-O 6. g4 *\n')
SMALL = pa.Settings(root_depth=1, move_depth=1, leaf_depth=1, horizon=6, branch_opp=1, max_opp=2,
                    min_games=20, min_share=0.10, tol=30)


class FakeEngine:
    """Deterministisch: Züge nach UCI sortiert, Bewertung fällt mit dem Rang."""

    def __init__(self):
        self.calls = []

    def multipv(self, board, n, depth, root_moves=None):
        self.calls.append(("multipv", n, depth, tuple(m.uci() for m in root_moves or ())))
        moves = sorted(root_moves or board.legal_moves, key=lambda m: m.uci())
        return [(m, 50 - 10 * i) for i, m in enumerate(moves[:n])]

    def evaluate(self, board, depth):
        self.calls.append(("eval", depth))
        return len(board.move_stack)


def _item():
    return pr.new_item("Pirc.pgn", PATH, "e8g8", "b8c6", color="black")


def _depth(nodes):
    return 0 if not nodes else 1 + max(_depth(n["children"]) for n in nodes)


def test_his_continuation_is_merged_from_all_chapters_without_teaching_material():
    trees = [t for t in import_pgn_text(PGN, "black") if "Musterpartie" not in t.name]
    cont = pa.merged_continuation(trees, pr.board_after(PATH).epd(), "e8g8")
    assert [c["uci"] for c in cont] == ["e4e5", "g1f3"]
    assert cont[1]["children"][0]["uci"] == "b8c6"


def test_root_compares_both_moves_in_one_search_and_strands_reach_the_horizon():
    eng = FakeEngine()
    trees = [t for t in import_pgn_text(PGN, "black") if "Musterpartie" not in t.name]
    his = pa.merged_continuation(trees, pr.board_after(PATH).epd(), "e8g8")
    res = pa.analyse(_item(), eng, None, his, SMALL)
    first = eng.calls[0]
    assert first[0] == "multipv" and sorted(first[3]) == ["b8c6", "e8g8"]
    assert res["root"]["new_cp"] is not None and res["root"]["old_cp"] is not None
    assert res["state"] == pr.AN_DONE
    for key in ("new", "old"):
        st = res["strands"][key]
        assert _depth(st["tree"]) == SMALL.horizon
        assert st["worst_cp"] <= st["main_cp"]
    old_tree = res["strands"]["old"]["tree"][0]
    # bisher: deine beiden vorbereiteten Gegnerzüge (6.e5, 6.Nf3), danach deine Antworten
    assert [c["uci"] for c in old_tree["children"]] == ["e4e5", "g1f3"]
    assert old_tree["children"][0]["children"][0]["uci"] == "f6d7"
    assert old_tree["children"][0]["comment"] == "deine Datei"


def _db(moves):
    return odb.DbResult("ok", "masters", "historisch", {}, "t", 10, 10, 10,
                        tuple(odb.DbMove(u, u, w, 0, 0) for u, w in moves), ())


def test_master_moves_count_only_with_enough_games():
    eng = FakeEngine()
    few = lambda b: _db([("g1f3", 4), ("e4e5", 3)])            # zu wenige Partien -> Stockfish
    res = pa.analyse(_item(), eng, few, None, SMALL)
    assert "Meister" not in str(res["strands"]["new"]["tree"])
    assert res["masters"]["enough"] is False
    many = lambda b: _db([(m.uci(), 100 - i) for i, m in enumerate(sorted(b.legal_moves, key=lambda m: m.uci())[:3])])
    res2 = pa.analyse(_item(), FakeEngine(), many, None, SMALL)
    assert "Meister" in str(res2["strands"]["new"]["tree"])


def test_stop_request_aborts_cleanly():
    with pytest.raises(pa.Stopped):
        pa.analyse(_item(), FakeEngine(), None, None, SMALL, should_stop=lambda: True)


def test_every_prepared_reply_is_rated_after_both_moves():
    """Achim 2026-12-18: »mehrere Abspiele … hat Stockfish das vorab geprüft?«"""
    his = [{"uci": u, "children": []} for u in ("e4e5", "g1f3", "h2h4", "c1g5")]       # mehr als max_opp
    res = pa.analyse(_item(), FakeEngine(), None, his, SMALL)
    rep = res["replies"]
    assert {r["uci"] for r in rep["rows"]} == {"e4e5", "g1f3", "h2h4", "c1g5"}
    assert all(r["new_cp"] is not None and r["old_cp"] is not None and r["new_answer"] for r in rep["rows"])
    assert rep["best_new"]["uci"] and rep["best_old"]["uci"]


def test_reply_that_is_impossible_after_the_new_move_and_unanswered_lines():
    path = ["e2e4", "d7d5"]                                  # Weiß: 2.exd5 bisher, 2.e5 neu; 2…Qxd5 nur bisher
    item = pr.new_item("x.pgn", path, "e4d5", "e4e5", color="white")
    his = [{"uci": "d8d5", "children": []}, {"uci": "g8f6", "children": []}]
    rep = pa.replies(item, FakeEngine(), his, SMALL)
    by = {r["uci"]: r for r in rep["rows"]}
    assert by["d8d5"]["new_cp"] is None and by["d8d5"]["old_cp"] is not None
    assert rep["rows"][-1]["uci"] == "d8d5"
    item["analysis"] = {"replies": rep}
    assert [r["uci"] for r in pa.unanswered(item, {})] == ["g8f6"]
    assert pa.unanswered(item, {}, ["e4e5", "g8f6", "e5f6"]) == []           # kommt beim Aufnehmen dazu
    b = pr.board_after(path + ["e4e5", "g8f6"])
    assert pa.unanswered(item, {b.epd(): {"e5f6"}}) == []                    # schon beantwortet


def test_strongest_reply_never_contradicts_the_rows():
    class Moody(FakeEngine):                                 # vorher anders bewertet als nachher
        def multipv(self, board, n, depth, root_moves=None):
            res = super().multipv(board, n, depth, root_moves)
            return [(m, -300 if board.peek().uci() == "e4e5" else 10) for m, _cp in res]
    his = [{"uci": "e4e5", "children": []}, {"uci": "g1f3", "children": []}]
    rep = pa.replies(_item(), Moody(), his, SMALL)
    assert rep["best_new"] == {"uci": "e4e5", "cp": -300}
    assert rep["best_new"]["cp"] == min(r["new_cp"] for r in rep["rows"])
