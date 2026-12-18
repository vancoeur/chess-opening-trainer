"""Sicherheitsprüfung vor einem Vorschlag (Achim 2026-12-18) — Ersatz-Engine, Ersatz-Meisterdaten."""
import chess
import pytest

from opening_trainer import finding_check as fc
from opening_trainer import opening_db as odb
from opening_trainer.proposal_analysis import Stopped
from opening_trainer.proposals import board_after, settled

LION = ["e2e4", "d7d6", "d2d4", "g8f6", "f2f3", "g7g6", "c1e3", "f8g7", "d1d2", "e8g8", "b1c3"]
S = fc.Settings()


def _d(old, evals, games, losing=()):
    return fc.decide(old, {u: e if isinstance(e, tuple) else (e, e) for u, e in evals.items()}, games, S, losing)


G = {"c7c6": 93, "c7c5": 3, "e7e5": 141}


def test_the_case_that_started_it_stays_information():
    # gemessen am 18.12. (Schwarzsicht): 6…c6 −1,26, 6…e5 −0,97, 6…c5 −0,51
    ev = {"c7c6": (-117, -126), "e7e5": (-101, -97), "c7c5": (-57, -51)}
    assert _d("c7c6", ev, G, {"c7c5"}) == (fc.INFO, "e7e5", fc.R_TOO_LITTLE)


@pytest.mark.parametrize("gain,want", [(0, fc.R_TOO_LITTLE), (99, fc.K_TESTED), (100, fc.K_TESTED), (130, fc.K_TESTED)])
def test_a_tested_move_always_comes_first(gain, want):
    ev = {"c7c6": -110, "c7c5": -110 + gain, "e7e5": -30 if want == fc.K_TESTED else -70}
    assert _d("c7c6", ev, G, {"c7c5"}) == (fc.PASS if want == fc.K_TESTED else fc.INFO, "e7e5", want)


def test_limits_need_two_measurements_and_a_margin():
    few = dict(G, c7c6=2)
    assert _d("c7c6", {"c7c6": 0, "e7e5": 75}, G)[0] == fc.PASS
    assert _d("c7c6", {"c7c6": 0, "e7e5": 74}, G) == (fc.INFO, "e7e5", fc.R_CLOSE)
    assert _d("c7c6", {"c7c6": 0, "e7e5": (55, 90)}, G) == (fc.INFO, "e7e5", fc.R_CLOSE)      # erste Messung zu klein
    assert _d("c7c6", {"c7c6": 0, "e7e5": 44}, G) == (fc.INFO, "e7e5", fc.R_TOO_LITTLE)
    assert _d("c7c6", {"c7c6": 0, "e7e5": 45}, few) == (fc.PASS, "e7e5", fc.K_TESTED)           # dein Zug kaum erprobt
    assert _d("c7c6", {"c7c6": 0, "e7e5": 10}, G) == (fc.INFO, "e7e5", fc.R_SMALL)


def test_untested_moves_need_more():
    few = dict(G, c7c6=2)
    assert _d("c7c6", {"c7c6": 0, "c7c5": 80}, G) == (fc.INFO, "c7c5", fc.R_UNTESTED)
    assert _d("c7c6", {"c7c6": 0, "c7c5": 80}, few) == (fc.PASS, "c7c5", fc.K_ENGINE)
    assert _d("c7c6", {"c7c6": 0, "c7c5": 80}, few, {"c7c5"}) == (fc.INFO, "c7c5", fc.R_MATERIAL)
    # ohne Meisterpartien entscheidet Stockfish allein, mit derselben strengen Grenze wie bei kaum erprobten Zügen
    assert _d("c7c6", {"c7c6": 0, "c7c5": 80}, None) == (fc.PASS, "c7c5", fc.K_ENGINE)
    assert _d("c7c6", {"c7c6": 0, "c7c5": 50}, None) == (fc.INFO, "c7c5", fc.R_NODATA)
    assert _d("c7c6", {"c7c6": 0, "c7c5": 5}, None) == (fc.INFO, "c7c5", fc.R_SMALL)


def test_mistakes_and_mate_always_show():
    assert _d("c7c6", {"c7c6": 0, "c7c5": 120}, G) == (fc.PASS, "c7c5", fc.K_BLUNDER)
    assert _d("c7c6", {"c7c6": -9997, "c7c5": -600}, None) == (fc.PASS, "c7c5", fc.K_BLUNDER)
    assert _d("c7c6", {"c7c6": 600, "e7e5": 9995}, G) == (fc.PASS, "e7e5", fc.K_BLUNDER)
    assert _d("c7c6", {"c7c6": 0}, G) == (fc.INFO, None, fc.R_SMALL)


class Eng:
    def __init__(self, root, pv=None):
        self.root, self.pv, self.single_moves = root, pv or {}, []

    def multipv(self, board, n, depth, root_moves=None):
        ms = root_moves or sorted(board.legal_moves, key=lambda m: -self.root.get(m.uci(), -999))
        return [(m, self.root.get(m.uci(), -999)) for m in list(ms)[:n]]

    def single(self, board, move, nodes, tick=None):
        self.single_moves.append(move.uci())
        tick(nodes)
        cp = self.root.get(move.uci(), -999)
        pv = [move] + [chess.Move.from_uci(u) for u in self.pv.get(move.uci(), ())]
        return {"half": cp, "full": cp, "pv": pv, "depth": 25}


def _masters(games):
    return lambda b: odb.DbResult("ok", "masters", "historisch", {}, "t", 1, 1, 1,
                                  tuple(odb.DbMove(u, u, n, 0, 0) for u, n in games.items()), ())


def test_check_measures_each_move_alone_and_counts_material():
    fen = board_after(LION).fen()
    eng = Eng({"c7c6": -110, "c7c5": -20, "e7e5": -95}, {"c7c5": ["d4c5", "b8c6", "g1e2", "a7a6"]})
    seen = []
    res = fc.check(fen, "c7c6", ["c7c5"], eng, _masters(dict(G, c7c6=2)), S, progress=lambda n, _m: seen.append(n))
    assert eng.single_moves[0] == "c7c6" and set(eng.single_moves) >= {"c7c5", "e7e5"} and len(eng.single_moves) <= 4
    assert res["material"]["c7c5"] == -1 and (res["state"], res["why"]) == (fc.INFO, fc.R_MATERIAL) and seen[-1] > 0
    with pytest.raises(Stopped):
        fc.check(fen, "c7c6", ["c7c5"], eng, None, S, should_stop=lambda: True)


def test_castling_in_master_data_matches():
    path = ["e2e4", "e7e5", "g1f3", "g8f6", "f1c4", "f8c5"]
    res = fc.check(board_after(path).fen(), "a2a3", ["e1g1"], Eng({"e1g1": 100, "a2a3": 0}),
                   _masters({"e1g1": 500, "a2a3": 1}), S)
    assert (res["state"], res["new"]) == (fc.PASS, "e1g1")


def test_store_forgets_when_rules_change(tmp_path):
    from dataclasses import asdict

    from opening_trainer.proposals import now_iso
    st = fc.CheckStore()
    st.put("e", "c7c6", {"settings": asdict(S), "games": {}, "at": now_iso(), "state": fc.INFO, "new": None, "why": "",
                         "old": "c7c6", "evals": {}})
    st.items["kaputt"] = 7
    st.save(tmp_path / "x.json")
    st = fc.CheckStore.load(tmp_path / "x.json")
    assert list(st.items) == ["e|c7c6"]
    assert st.get("e", "c7c6", S)["state"] == fc.INFO and st.get("e", "c7c6", fc.Settings(nodes=5)) is None
    st.items["e|c7c6"].update(games=None, at="2020-01-01T00:00:00")          # damals ohne Meisterdaten
    assert st.get("e", "c7c6", S) is None
    (tmp_path / "x.json").write_text("kaputt", encoding="utf-8")
    assert fc.CheckStore.load(tmp_path / "x.json").items == {}


def test_settled_material():
    assert settled([0, 0, -1, -1]) == -1 and settled([0, 0, -1, 0]) == 0 and settled([0, 3, 0]) == 0


def test_recapturing_is_not_a_material_gain():
    b = chess.Board()
    for san in "e4 e5 Nf3 Nc6 d4 exd4".split():
        b.push_san(san)
    assert fc._material(b, chess.WHITE, [b.parse_san("Nxd4"), chess.Move.from_uci("g8f6")], 20) == 0
