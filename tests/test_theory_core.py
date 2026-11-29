"""Theorieanalyse-Kern (Auftrag 3): Plan, Lauf, Ergebnisse, Prioritäten,
Abbruch/Wiederaufnahme, Cache — mit Ersatz-Engine."""
import os
from dataclasses import replace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import chess.engine  # noqa: E402
import pytest  # noqa: E402

from opening_trainer import theory as th  # noqa: E402
from opening_trainer.analysis_cache import AnalysisCache  # noqa: E402
from opening_trainer.engine_config import DEFAULT_PROFILES  # noqa: E402
from opening_trainer.pgn_tree_import import import_pgn_text  # noqa: E402
from opening_trainer.repertoire_tree import RepertoireTree  # noqa: E402
from tests.test_analysis_cache import _epd  # noqa: E402
from tests.test_engine_infra import MultiPVEngine  # noqa: E402

PROF = replace(DEFAULT_PROFILES["theorie"], depth=12)          # MultiPV 3
NESTED = ('[Event "Italienisch"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 (3. Bb5 a6 (3... Nf6 4. O-O '
          '(4. d3 Bc5))) 3... Bc5 4. c3 *\n\n[Event "Caro"]\n\n1. e4 c6 2. d4 d5 *\n')


def _plan(text=NESTED, color=chess.WHITE, history=False):
    return th.build_plan(import_pgn_text(text, "white"), color, history)


# --- Plan --------------------------------------------------------------------

def test_plan_covers_all_variations_both_colors_and_endpoints():
    plan = _plan()
    kinds = [sorted(t.kinds) for t in plan.tasks]
    assert plan.chapters == ["Italienisch", "Caro"]
    assert kinds.count(["own"]) == 6 and kinds.count(["opp"]) == 6 and kinds.count(["end"]) == 5
    start = plan.tasks[0]
    assert start.path == "" and len(start.occurrences) == 2       # Grundstellung in beiden Kapiteln
    assert set(start.repertoire_moves) == {"e2e4"}
    after_e4 = plan.tasks[1]
    assert set(after_e4.repertoire_moves) == {"e7e5", "c7c6"}     # beide Antworten vereint
    deepest = [t for t in plan.tasks if t.path.endswith("4.d3 4…Bc5")]
    assert deepest and deepest[0].kinds == {"end"}


def test_transpositions_merge_in_position_mode_but_not_in_history_mode():
    text = ('[Event "A"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 *\n\n'
            '[Event "B"]\n\n1. e4 e5 2. Bc4 Nc6 3. Nf3 Bc5 *\n')
    pos = th.build_plan(import_pgn_text(text, "white"), chess.WHITE, history=False)
    hist = th.build_plan(import_pgn_text(text, "white"), chess.WHITE, history=True)
    shared = [t for t in pos.tasks if len(t.occurrences) == 2 and t.path.endswith("3.Bc4")]
    assert shared, "Zugumstellung muss zu EINER Aufgabe verschmelzen"
    assert hist.total > pos.total
    from opening_trainer.engine_analysis import analysis_key
    for t in hist.tasks:                       # Schlüssel = kompletter Verlauf, nachprüfbar
        assert t.key == analysis_key(t.board(), history=True)
    for t in pos.tasks:
        assert t.key == analysis_key(t.board(), history=False)


def test_repetition_positions_are_handled():
    text = '[Event "R"]\n\n1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 Nf6 4. d4 *\n'
    pos = th.build_plan(import_pgn_text(text, "white"), chess.WHITE, history=False)
    hist = th.build_plan(import_pgn_text(text, "white"), chess.WHITE, history=True)
    # stellungsbezogen: Grundstellung (hmc 0) vs. Wiederholung (hmc 4) bleiben verschieden,
    # historienbezogen ebenso — und keine Endlosschleife.
    assert pos.occurrences == hist.occurrences == 8
    assert hist.total == 8


def test_very_long_line_needs_no_recursion():
    tree = RepertoireTree.new("lang", "white")
    node, b = tree.root, chess.Board()
    seq = ["g1f3", "g8f6", "f3g1", "f6g8"]
    for i in range(1600):
        mv = chess.Move.from_uci(seq[i % 4])
        node = tree.add_child(node.id, mv.uci())
        b.push(mv)
    plan = th.build_plan([tree], chess.WHITE)
    assert plan.occurrences == 1601


def test_empty_chapter_is_skipped():
    plan = th.build_plan([RepertoireTree.new("leer", "white")], chess.WHITE)
    assert plan.total == 0 and plan.chapters == []


# --- Prioritäten ---------------------------------------------------------------

@pytest.mark.parametrize("loss,prio", [(None, "keine"), (-20, "keine"), (29, "keine"),
                                       (30, "untersuchen"), (59, "untersuchen"), (60, "hoch"),
                                       (99, "hoch"), (100, "dringend"), (900, "dringend")])
def test_thresholds(loss, prio):
    assert th.Thresholds().priority(loss) == prio


def test_mate_has_its_own_priority_and_thresholds_are_configurable():
    assert th.Thresholds().priority(None, mate_flag=True) == th.PRIO_MATE
    assert th.Thresholds(investigate=10, high=20, urgent=40).priority(25) == th.PRIO_HIGH


# --- Lauf ----------------------------------------------------------------------

def _evals():
    return {
        _epd("e2e4"): (40, None), _epd("d2d4"): (35, None),
        _epd("e2e4", "e7e5", "g1f3", "b8c6", "f1b5"): (60, None),
        _epd("e2e4", "e7e5", "g1f3", "b8c6", "f1c4"): (-50, None),     # Lc4: 110 cp schlechter
        _epd("e2e4", "c7c5"): (60, None),                               # stärkere Antwort für Schwarz? nein: +60 für Weiß
        _epd("e2e4", "e7e6"): (-30, None),                              # für Schwarz besser als e5/c6
    }


def _run(plan, eng, cache=None, **kw):
    return th.TheoryRunner(plan, eng, PROF, cache=cache, **kw).run()


def test_own_move_result_fields_and_priority():
    rep = _run(_plan(), MultiPVEngine(_evals()))
    assert rep.state == th.STATE_DONE and rep.is_complete
    bc4 = next(r for r in rep.own if r.move_san == "Bc4")
    assert bc4.fen == chess.Board(
        "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3").fen()
    assert bc4.path == "1.e4 1…e5 2.Nf3 2…Nc6" and bc4.move_number == 3
    assert bc4.best_san == "Bb5" and bc4.loss_cp == 110 and bc4.priority == th.PRIO_URGENT
    assert len(bc4.candidates) == 3 and all(len(c.pv_uci) >= 1 for c in bc4.candidates)
    assert bc4.reached_depth == 12 and bc4.complete
    assert bc4.move_eval.to_dict() == {"cp": -50}


def test_move_outside_multipv_uses_root_moves_and_same_condition_comparison():
    evals = _evals()
    evals[_epd("e2e4", "e7e5", "g1f3", "b8c6", "f1c4")] = (-200, None)   # weit außerhalb der Top-3
    for u in ("d2d4", "b1c3", "f1e2", "d2d3", "c2c3", "h2h3", "a2a3", "b2b3", "f1d3", "f1e2"):
        evals[_epd("e2e4", "e7e5", "g1f3", "b8c6", u)] = (30, None)
    eng = MultiPVEngine(evals)
    rep = _run(_plan(), eng)
    bc4 = next(r for r in rep.own if r.move_san == "Bc4")
    assert bc4.same_search is False                                   # abweichende Suchbedingungen
    assert bc4.priority == th.PRIO_URGENT
    assert bc4.compare_loss_cp == 260                                 # Vergleich in EINER Suche
    assert any(rm == ("f1b5", "f1c4") or set(rm) == {"f1b5", "f1c4"} for _e, rm in eng.calls)


def test_opponent_existing_and_missing_replies():
    rep = _run(_plan(), MultiPVEngine(_evals()))
    after_e4 = next(r for r in rep.opponent if r.path == "1.e4")
    assert {s for s, _e in after_e4.existing} == {"e5", "c6"}
    missing = {m.san: m for m in after_e4.missing}
    assert "e5" not in missing and "c6" not in missing               # vorhandene sind nicht »fehlend«
    assert missing["e6"].diff_cp > 0                                  # besser für Schwarz als e5/c6
    assert after_e4.also_in and "Caro" in after_e4.also_in[0]


def test_endpoints_are_analysed():
    rep = _run(_plan(), MultiPVEngine(_evals()))
    assert len(rep.endpoints) == 5 and all(e.eval is not None and e.complete for e in rep.endpoints)


def test_missed_mate_gets_mate_priority():
    text = '[Event "M"]\n[FEN "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"]\n[SetUp "1"]\n\n1. Rd7 *\n'
    b = chess.Board("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1")
    mate = (lambda x: (x.push_uci("d1d8"), x.epd())[1])(b.copy())
    rep = _run(th.build_plan(import_pgn_text(text, "white"), chess.WHITE), MultiPVEngine({mate: (0, 1)}))
    r = rep.own[0]
    assert r.verdict == "matt_verpasst" and r.priority == th.PRIO_MATE and r.loss_cp is None


# --- Zustände, Abbruch, Wiederaufnahme, Cache ------------------------------------

def test_cancel_is_never_complete_and_resume_uses_cache():
    plan = _plan()
    cache = AnalysisCache()
    eng = MultiPVEngine(_evals())
    n = {"seen": 0}

    def progress(p):
        n["seen"] = p.done

    rep = _run(plan, eng, cache, on_progress=progress, should_cancel=lambda: n["seen"] >= 5)
    assert rep.state == th.STATE_CANCELLED and not rep.is_complete
    assert rep.progress.done == 5 and rep.progress.remaining == plan.total - 5
    eng2 = MultiPVEngine(_evals())
    rep2 = _run(plan, eng2, cache)
    assert rep2.state == th.STATE_DONE and rep2.progress.from_cache >= 5
    eng3 = MultiPVEngine(_evals())
    rep3 = _run(plan, eng3, cache)
    assert rep3.progress.from_cache == plan.total and eng3.calls == []      # vollständig aus dem Cache
    assert [(r.move_san, r.loss_cp) for r in rep3.own] == [(r.move_san, r.loss_cp) for r in rep2.own]


def test_engine_failure_is_failed_not_complete():
    class Boom(MultiPVEngine):
        def analyse(self, *a, **k):
            if len(self.calls) > 3:
                raise chess.engine.EngineTerminatedError("weg")
            return super().analyse(*a, **k)

    rep = _run(_plan(), Boom(_evals()))
    assert rep.state == th.STATE_FAILED and "weg" in rep.message and not rep.is_complete


def test_incomplete_searches_are_reported_and_not_cached():
    cache = AnalysisCache()
    rep = _run(_plan(), MultiPVEngine(_evals(), depth_reached=6), cache)
    assert rep.state == th.STATE_DONE_PARTIAL and not rep.is_complete
    assert rep.progress.incomplete == _plan().total and rep.progress.done == 0
    assert not any("analysis" in e for e in cache.entries.values())


def test_save_callback_runs_and_progress_shows_location():
    seen, saves = [], []
    _run(_plan(), MultiPVEngine(_evals()), on_progress=lambda p: seen.append((p.current_chapter, p.current_path)),
         on_save=lambda: saves.append(1))
    assert seen[0] == ("Italienisch", "") and ("Caro", "1.e4 1…c6") in seen
    assert saves                                                       # mind. am Ende gesichert


def test_profile_options_and_clear_hash_are_applied():
    class Rec(MultiPVEngine):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.options = {"Clear Hash": object()}
            self.configured = []

        def configure(self, opts):
            self.configured.append(opts)

    eng = Rec(_evals())
    th.TheoryRunner(_plan(), eng, DEFAULT_PROFILES["referenz"]).run()
    assert eng.configured[0] == {"Threads": 1, "Hash": 512}
    assert eng.configured.count({"Clear Hash": None}) >= _plan().total


def test_report_is_export_ready():
    import json
    rep = _run(_plan(), MultiPVEngine(_evals()))
    d = th.report_to_dict(rep)
    back = json.loads(json.dumps(d))                                  # vollständig serialisierbar
    assert back["format"] == "opening-trainer-theory/1" and back["state"] == th.STATE_DONE
    own = back["own"][0]
    for key in ("fen", "path", "move_number", "move_san", "best_san", "candidates", "move_eval",
                "loss_cp", "reached_depth", "complete", "same_search", "priority"):
        assert key in own
    assert own["candidates"][0]["pv"] and "cp" in own["candidates"][0]["eval"] or "mate" in own["candidates"][0]["eval"]
    assert back["opponent"][0]["missing"] is not None and back["endpoints"]


# --- Abnahme 29.11.: Urteil und Priorität nach EINEM Maßstab ------------------
@pytest.mark.parametrize("loss,kind", [(0, "ok"), (29, "ok"), (30, "ungenau"), (99, "ungenau"),
                                       (100, "patzer"), (468, "patzer")])
def test_theory_verdict_follows_the_priority_scale(loss, kind):
    from opening_trainer import engine_eval as ee
    v = th.Thresholds().verdict(ee.Verdict(ee.OK, loss))
    assert v.kind == kind and v.loss_cp == loss


def test_theory_verdict_keeps_mate_verdicts():
    from opening_trainer import engine_eval as ee
    for k in (ee.MISSED_MATE, ee.INTO_MATE):
        assert th.Thresholds().verdict(ee.Verdict(k, None, 3, None)).kind == k
    assert th.Thresholds().verdict(ee.Verdict(ee.OK, None)).kind == ee.OK


def test_hanging_piece_is_not_called_fine():
    """Echter Fall aus Achims Lauf: Alapin 4...Lg4 5.Sf3 statt 5.Dxg4 (Figur gewonnen).
    Nach Sf3 steht Weiß ausgeglichen — das Trainings-Urteil sagte »in Ordnung«,
    obwohl 468 cp verloren gehen. In der Theorieanalyse muss das ein Fehler sein."""
    fen_moves = ("e2e4", "c7c5", "c2c3", "d7d5", "e4d5", "d8d5", "d2d4", "c8g4")
    good = _epd(*fen_moves, "d1g4")
    played = _epd(*fen_moves, "g1f3")
    eng = MultiPVEngine({good: (451, None), played: (-17, None)})
    text = ('[Event "Alapin"]\n\n1. e4 c5 2. c3 d5 3. exd5 Qxd5 4. d4 Bg4 5. Nf3 *\n')
    plan = th.build_plan(import_pgn_text(text, "white"), chess.WHITE)
    rep = th.TheoryRunner(plan, eng, DEFAULT_PROFILES["theorie"], "/sf").run()
    nf3 = next(r for r in rep.own if r.move_san == "Nf3")
    assert nf3.loss_cp == 468 and nf3.priority == th.PRIO_URGENT
    assert nf3.verdict == "patzer"
    for r in rep.own:                                   # nie »in Ordnung« bei hoher Priorität
        if th.PRIO_RANK[r.priority] >= th.PRIO_RANK[th.PRIO_HIGH] and r.loss_cp is not None:
            assert r.verdict != "ok"
