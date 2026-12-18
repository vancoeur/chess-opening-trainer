"""Halbzug-Grenze der Theorieanalyse: Plan, Einstellungen, Bericht."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402

from opening_trainer import theory as th  # noqa: E402
from opening_trainer import theory_export as tx  # noqa: E402
from opening_trainer.pgn_tree_import import import_pgn_text  # noqa: E402

# 8 Halbzüge Hauptlinie, Nebenvariante ab Zug 2, kurze Linie die bei 4 Halbzügen endet
TEXT = ('[Event "A"]\n\n1. e4 e5 2. Nf3 (2. Bc4 Nf6) 2... Nc6 3. Bb5 a6 4. Ba4 Nf6 *\n\n'
        '[Event "B"]\n\n1. d4 d5 2. c4 e6 *\n')


def _plan(limit, text=TEXT, history=False):
    return th.build_plan(import_pgn_text(text, "white"), chess.WHITE, history, max_plies=limit)


def test_no_limit_equals_old_behaviour():
    assert _plan(None).total == th.build_plan(import_pgn_text(TEXT, "white"), chess.WHITE).total
    assert _plan(None).max_plies is None


def test_positions_before_limit_only():
    full = _plan(None)
    lim = _plan(4)
    depths = {len(t.moves_uci) for t in lim.tasks}
    assert max(depths) == 3                       # Stellung vor dem 4. Halbzug ist die letzte
    assert lim.max_plies == 4 and 0 < lim.total < full.total
    # jede begrenzte Aufgabe ist auch im vollen Plan
    assert {t.key for t in lim.tasks} <= {t.key for t in full.tasks}


def test_limit_cut_is_not_reported_as_line_end():
    lim = _plan(4)
    for t in lim.tasks:
        if len(t.moves_uci) == 3:
            assert th.KIND_END not in t.kinds     # hat Zug 4 im Repertoire, nur abgeschnitten
            assert t.repertoire_moves             # der Zug 4 selbst wird noch geprüft


def test_real_end_before_limit_stays_end():
    lim = _plan(20)
    ends = [t for t in lim.tasks if th.KIND_END in t.kinds]
    assert ends and all(len(t.moves_uci) < 20 for t in ends)
    assert _plan(20).total == _plan(None).total   # nichts abgeschnitten


def test_limit_zero_or_one():
    assert _plan(1).total == 1                    # nur die Grundstellung


def test_transposition_deeper_occurrence_ignored():
    text = ('[Event "A"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 *\n\n'
            '[Event "B"]\n\n1. Nf3 Nc6 2. e4 e5 3. Bc4 Bc5 *\n')
    full = _plan(None, text)
    lim = _plan(5, text)
    assert lim.occurrences < full.occurrences
    for t in lim.tasks:
        assert all(len(o.history_uci) < 5 for o in t.occurrences)


def test_settings_roundtrip_and_defaults(tmp_path):
    assert th.ThresholdSettings().max_plies == th.DEFAULT_MAX_PLIES == 20
    s = th.ThresholdSettings(max_plies=35)
    s.save(tmp_path / "s.json")
    assert th.ThresholdSettings.load(tmp_path / "s.json").max_plies == 35
    u = th.ThresholdSettings(max_plies=None)
    u.save(tmp_path / "u.json")
    assert th.ThresholdSettings.load(tmp_path / "u.json").max_plies is None
    assert th.ThresholdSettings.from_dict({"relative": {}}).max_plies == 20   # Altdatei
    assert th.ThresholdSettings.from_dict({"max_plies": -3}).max_plies == 20
    assert th.ThresholdSettings.from_dict({"max_plies": "x"}).max_plies == 20


def test_report_carries_limit_through_export(tmp_path):
    plan = _plan(6)
    report = th.TheoryReport(state=th.STATE_DONE, progress=th.Progress(total=plan.total),
                             max_plies=plan.max_plies, chapters=plan.chapters)
    doc = tx.build_export(report, "x", commit="c", exported_at="t")
    assert doc["metadata"]["max_plies"] == 6
    back = tx.report_from_export(doc) if hasattr(tx, "report_from_export") else None
    if back is not None:
        assert back.max_plies == 6
    old = tx.build_export(th.TheoryReport(state=th.STATE_DONE, progress=th.Progress(total=1)),
                          "x", commit="c", exported_at="t")
    assert old["metadata"]["max_plies"] is None


def test_preview_counts_with_and_without_limit_and_cache():
    from opening_trainer.analysis_cache import AnalysisCache
    trees = import_pgn_text(TEXT, "white")
    full = th.build_plan(trees, chess.WHITE)
    lim = th.build_plan(trees, chess.WHITE, max_plies=4)
    cache = AnalysisCache()
    cache.put_analysis("eng", 12, lim.tasks[0].key, {"complete": True})
    cache.put_analysis("eng", 12, lim.tasks[1].key, {"complete": True})
    cache.put_analysis("eng", 99, lim.tasks[2].key, {"complete": True})   # tiefer: zählt auch
    cache.put_analysis("eng", 11, lim.tasks[3].key, {"complete": True})   # flacher: zählt nicht
    pv = th.plan_preview(trees, chess.WHITE, False, 4, cache=cache, depth=12)
    assert (pv.total_unlimited, pv.total_limited, pv.cached_limited) == (full.total, lim.total, 3)
    assert th.plan_preview(trees, chess.WHITE, False, None).total_limited == full.total


def test_time_estimate_only_from_earlier_run():
    p = th.Progress(total=100, done=100, from_cache=20, elapsed_s=800.0)
    assert th.seconds_per_position(p) == 10.0
    assert th.seconds_per_position(th.Progress(total=5, done=5, from_cache=5, elapsed_s=1.0)) is None
    assert th.seconds_per_position(None) is None
