"""Achim 2026-12-19: Ein Benutzer kann nicht wissen, welche Einstellung wichtig ist. Das Ergebnis der
Theorieanalyse darf deshalb nicht davon abhängen, ob jemand Werte verstellt oder nie angesehen hat."""
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import pytest  # noqa: E402
from PySide6 import QtCore, QtGui, QtWidgets  # noqa: E402

from opening_trainer import engine_config as ec  # noqa: E402
from opening_trainer import theory as th  # noqa: E402
from opening_trainer.analysis_cache import AnalysisCache, cached_position_keys  # noqa: E402
from tests.test_proposals_ui import _flow, _own, _win  # noqa: E402


def test_stored_profiles_are_lifted_to_what_the_analysis_needs():
    low = {k: {"depth": 16, "multipv": 1, "threads": 2, "hash_mb": 64} for k in ec.PROFILE_ORDER}
    s = ec.EngineSettings.from_dict({"profiles": low})
    for k in ec.PROFILE_ORDER:
        assert (s.profile(k).depth, s.profile(k).multipv, s.profile(k).threads) == (ec.MIN_DEPTH, ec.MIN_MULTIPV, 2)
    cut = ec.for_theory(ec.AnalysisProfile("tiefe", 30, 5, 4, 256, time_limit_s=0.1))
    assert (cut.depth, cut.time_limit_s) == (ec.MIN_DEPTH, None)                       # schneidet nichts ab
    high = {"theorie": {"depth": 28, "multipv": 5, "threads": 2, "hash_mb": 64}}
    assert ec.EngineSettings.from_dict({"profiles": high}).profile("theorie").depth == 28
    assert all(ec.sound(p) == p for p in ec.DEFAULT_PROFILES.values())                # ab Werk richtig


def test_deeper_analysis_is_reused_shallower_never():
    c = AnalysisCache()
    c.put_analysis("e", 16, "p", {"complete": True, "depth": 16, "multipv": 3})
    assert c.analysis("e", 22, "p") is None and cached_position_keys(c, 22) == set()
    c.put_analysis("e", 30, "p", {"complete": True, "depth": 30, "multipv": 3})
    assert c.analysis("e", 22, "p")["depth"] == 30 and c.analysis("e", 16, "p")["depth"] == 16
    assert c.analysis("andere Engine", 22, "p") is None
    assert cached_position_keys(c, 22, 3, False) == {"p"} and cached_position_keys(c, 22, 5) == set()


def test_extra_searches_use_the_depth_of_the_reused_analysis(monkeypatch):
    from opening_trainer.engine_analysis import PositionAnalysis
    task = SimpleNamespace(key="p", board=chess.Board)
    c = AnalysisCache()
    plan = SimpleNamespace(history=False)
    run = next(x for x in vars(th).values() if isinstance(x, type) and hasattr(x, "_use_depth"))(
        plan, None, ec.DEFAULT_PROFILES["theorie"], cache=c)
    run.engine_id = "e"
    pa = PositionAnalysis(fen=chess.STARTING_FEN, engine_id="e", depth_requested=30, multipv_requested=3, complete=True,
                          terminal=None, candidates=(), history=False, hash_cleared=False)
    c.put_analysis("e", 30, "p", pa.to_dict())
    assert run._analysis(task)[1] and run._depth() == 30 and run.limit.depth == 30
    seen = []
    monkeypatch.setattr(th, "analyse_position", lambda e, b, limit, *a, **k: seen.append(limit.depth) or pa)
    run._analysis(SimpleNamespace(key="q", board=chess.Board))
    assert seen == [22] and run._depth() == 22                       # die nächste Stellung wieder normal


def test_thresholds_never_hide_a_finding(tmp_path, monkeypatch):
    a, b = _own("a", "Pirc A6a", 45), _own("b", "Pirc A6a", 20)
    win, flow, ck = _flow(tmp_path, monkeypatch, [a, b])
    a.priority = b.priority = th.PRIO_NONE                           # so stuft eine verstellte Schwelle ein
    assert flow._collect() == [a]


def test_the_wheel_never_changes_a_setting(tmp_path, monkeypatch):
    win, _pgn, _d = _win(tmp_path, monkeypatch)
    tp = win.theory_page
    for w in (tp.ply_spin, tp.scope):
        before = w.value() if hasattr(w, "value") else w.currentIndex()
        ev = QtGui.QWheelEvent(QtCore.QPointF(5, 5), QtCore.QPointF(5, 5), QtCore.QPoint(0, -120),
                               QtCore.QPoint(0, -120), QtCore.Qt.NoButton, QtCore.Qt.NoModifier,
                               QtCore.Qt.NoScrollPhase, False)
        QtWidgets.QApplication.sendEvent(w, ev)
        assert (w.value() if hasattr(w, "value") else w.currentIndex()) == before


def test_page_says_what_is_missing_and_leads_there(tmp_path, monkeypatch):
    win, _pgn, _d = _win(tmp_path, monkeypatch)
    tp = win.theory_page
    win._lichess_token = ""
    assert "token" in tp.missing_text()
    win._lichess_token = "x"
    assert "token" not in tp.missing_text() and "colour" not in tp.missing_text()
    tr = win.tree_store.all()[0]
    tr.side = "none"
    tp.scope.setCurrentIndex(0)
    tp._update_release()
    assert "colour" in tp.missing_text() and not tp.missing_lbl.isHidden()
    tp._fix_missing("colour")
    assert win.stack.currentIndex() == 1 and win._side_filter == "none"


@pytest.mark.parametrize("token,had,again", [("", False, False), ("x", False, True), ("x", True, False)])
def test_findings_are_checked_again_once_master_games_are_available(tmp_path, monkeypatch, token, had, again):
    from dataclasses import asdict
    from opening_trainer import proposals as pr
    a = _own("a", "Pirc A6a", 90)
    win, flow, ck = _flow(tmp_path, monkeypatch, [a])
    ck.center.masters_override = None
    win._lichess_token = token
    ck.store.items[ck.key(a.fen, a.move_uci)] = {"games": None, "settings": asdict(ck.settings), "at": pr.now_iso(),
                                                 "had_token": had}
    assert (ck.result(a.fen, a.move_uci) is None) == again


def test_without_master_games_stockfish_alone_proposes_clear_improvements():
    from opening_trainer import finding_check as fc
    s = fc.Settings()
    assert fc.decide("a", {"a": (0, 0), "b": (80, 80)}, None, s) == (fc.PASS, "b", fc.K_ENGINE)
    assert fc.decide("a", {"a": (0, 0), "b": (80, 80)}, None, s, {"b"})[0] == fc.INFO          # kostet Material
    assert fc.decide("a", {"a": (0, 0), "b": (50, 50)}, None, s) == (fc.INFO, "b", fc.R_NODATA)


def test_a_file_decides_the_colour(tmp_path, monkeypatch):
    win, _pgn, _d = _win(tmp_path, monkeypatch)
    tp = win.theory_page
    trees = win.tree_store.all()
    for tr in trees:
        tr.side = "black"
    tp.color.setCurrentIndex(0)                                      # »Weiß« — passt nicht zur Datei
    tp.scope.setCurrentIndex(1)
    tp.file.setCurrentIndex(1)
    assert tp.color.currentData() == chess.BLACK and not tp.color.isEnabled() and tp.selected_trees()
    tp.scope.setCurrentIndex(0)
    assert tp.color.isEnabled()


def test_stored_verdicts_without_master_games_follow_the_rule_of_today(tmp_path):
    from dataclasses import asdict
    from opening_trainer import finding_check as fc
    st = fc.CheckStore({"k": {"state": fc.INFO, "new": "b", "why": fc.R_NODATA, "old": "a", "games": None, "material": {},
                              "evals": {"a": [0, 0], "b": [90, 90]}, "settings": asdict(fc.Settings())}})
    st.save(tmp_path / "x.json")
    assert fc.CheckStore.load(tmp_path / "x.json").items["k"]["state"] == fc.PASS
