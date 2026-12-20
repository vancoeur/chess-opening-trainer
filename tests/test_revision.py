"""Auftrag 6 — integrierte Revision (simuliert: Ersatz-Engine, simulierte API).
Befundklassen A–K, Prioritäten mit Begründung, Lückenarten, Bearbeitungsstand,
Kandidatenvergleich, Änderungsvorschläge, neue Fassung, Fassungsvergleich,
Zeitraumvergleich, Export Version 3 + Rückwärtskompatibilität."""
import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import pytest  # noqa: E402

from opening_trainer import export_schema as es  # noqa: E402
from opening_trainer import opening_db as odb  # noqa: E402
from opening_trainer import revision as rv  # noqa: E402
from opening_trainer import revision_changes as rc  # noqa: E402
from opening_trainer import revision_compare as rcmp  # noqa: E402
from opening_trainer import theory as th  # noqa: E402
from opening_trainer import theory_db as tdb  # noqa: E402
from opening_trainer import theory_export as tx  # noqa: E402
from tests.test_analysis_cache import _epd  # noqa: E402
from tests.test_engine_infra import MultiPVEngine  # noqa: E402
from tests.test_opening_db import MASTERS, FakeTransport, _client, _db_run, _fen, _report, _resp  # noqa: E402

ALAPIN = ("e2e4", "c7c5", "c2c3", "d7d5", "e4d5", "d8d5", "d2d4", "c8g4")
PGN = ('[Event "Alapin"]\n\n1. e4 c5 2. c3 d5 3. exd5 Qxd5 4. d4 Bg4 5. Nf3 *\n\n'
       '[Event "Ita"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 (3. Bb5 a6) *\n\n'
       '[Event "Zug"]\n\n1. e4 e5 2. Bc4 Nc6 3. Nf3 *\n')
EVALS = {_epd(*ALAPIN, "d1g4"): (451, None), _epd(*ALAPIN, "g1f3"): (-17, None),
         _epd("e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "a7a6"): (-170, None)}


def _rep(text=PGN, evals=EVALS, db=True, **kw):
    rep = _report(text=text, evals=evals, **kw)
    if db:
        rep.database = _db_run(rep)
    return rep


def _f(findings, pred):
    return next(f for f in findings if pred(f))


# --- Klassen und Prioritäten ------------------------------------------------------------------
def test_tactical_and_relative_classes_with_transparent_reasons():
    rep = _rep()
    fs = rv.build_findings(rep)
    al = _f(fs, lambda f: f.fen.startswith("rn2kbnr/pp2pppp"))
    assert {"A", "B"} <= set(al.classes) and al.priority == rv.P_URGENT
    assert any("468 cp" in r.text and r.source["move"] == "Nf3" for r in al.rules)
    assert len(fs) == len(rep.positions)                                    # je Stellung genau ein Befund


def test_mate_findings_are_their_own_priority():
    text = ('[Event "M"]\n[FEN "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4"]\n'
            '[SetUp "1"]\n\n1. d3 *\n')
    rep = _rep(text=text, evals={}, db=False)
    from tests.test_engine_infra import MultiPVEngine as E
    plan = th.build_plan(__import__("opening_trainer.pgn_tree_import", fromlist=["x"]).import_pgn_text(text, "white"),
                         chess.WHITE)
    rep = th.TheoryRunner(plan, E({}, mate_after={"h5f7"}) if "mate_after" in E.__init__.__code__.co_varnames
                          else E({}), __import__("opening_trainer.engine_config", fromlist=["x"]).DEFAULT_PROFILES["theorie"],
                          "/sf").run()
    from dataclasses import replace
    rep.own[0] = replace(rep.own[0], verdict="matt_verpasst", priority=th.PRIO_MATE, loss_cp=None)
    f = rv.build_findings(rep)[0]
    assert f.priority == rv.P_MATE and "A" in f.classes


def test_absolute_problem_with_good_relative_quality():
    """Red-Team: bester Zug (kein Verlust) in schlechter Stellung -> nur Klasse C, nicht B."""
    from dataclasses import replace
    rep = _rep()
    i = next(i for i, r in enumerate(rep.own) if r.move_san == "Bc4" and r.chapter == "Ita")
    rep.own[i] = replace(rep.own[i], loss_cp=0, verdict="ok", priority=th.PRIO_NONE,
                         abs_disadvantage_cp=160, abs_priority=th.PRIO_URGENT)
    for j, r in enumerate(rep.own):
        if r.position_key == rep.own[i].position_key and j != i:
            rep.own[j] = replace(r, loss_cp=0, verdict="ok", priority=th.PRIO_NONE)
    f = _f(rv.build_findings(rep), lambda f: f.id == rep.own[i].position_key)
    assert "C" in f.classes and "B" not in f.classes and f.priority == rv.P_URGENT


def _partial(text, n):
    from opening_trainer.engine_config import DEFAULT_PROFILES
    from opening_trainer.pgn_tree_import import import_pgn_text
    state = {"n": 0}
    plan = th.build_plan(import_pgn_text(text, "white"), chess.WHITE)
    return th.TheoryRunner(plan, MultiPVEngine(EVALS), DEFAULT_PROFILES["theorie"], "/sf",
                           on_progress=lambda p: state.update(n=p.done), should_cancel=lambda: state["n"] >= n).run()


def test_incomplete_analysis_is_never_no_finding():
    rep = _partial(PGN, 2)
    fs = rv.build_findings(rep)
    unchecked = [f for f in fs if any(r.cls == "J" for r in f.rules)]
    assert unchecked and all(f.priority != rv.P_NONE for f in unchecked)
    assert all(f.priority == rv.P_DATA or rv.PRIORITY_RANK[f.priority] >= rv.PRIORITY_RANK[rv.P_CHECK]
               for f in unchecked)


def test_failed_database_query_marks_J_and_small_sample_I():
    key = " ".join(_fen("e2e4", "e7e5").split()[:4])
    rep = _report(text=PGN, evals=EVALS)
    rep.database = _db_run(rep, FakeTransport(fail={key: (500, "", b"")}))
    f = _f(rv.build_findings(rep), lambda f: f.fen.split()[:4] == _fen("e2e4", "e7e5").split()[:4])
    assert "J" in f.classes and f.insufficient_data


def test_transposition_class_K():
    fs = rv.build_findings(_rep())
    f = _f(fs, lambda f: len({o["chapter"] for o in f.occurrences}) > 1)
    assert "K" in f.classes


def test_conflicts_become_class_F():
    from dataclasses import replace
    rep = _rep()
    i = next(i for i, r in enumerate(rep.own) if r.move_san == "Nf3" and r.chapter == "Alapin")
    rep.own[i] = replace(rep.own[i], compare_loss_cp=40, compare_verdict="ungenau")
    f = _f(rv.build_findings(rep), lambda f: f.id == rep.own[i].position_key)
    assert "F" in f.classes


# --- Lückenarten ------------------------------------------------------------------------------
def test_gap_kinds_and_transposition_with_continuation():
    rep = _rep()
    gaps = rv.repertoire_gaps(rep)
    kinds = {g["kind"] for g in gaps}
    assert "missing_in_variation" in kinds and "open_end" in kinds
    # 2.Bc4 nach 1…e5 ist nicht im Ita-Kapitel, aber im Kapitel »Zug« ausgearbeitet:
    t = [g for g in gaps if g["kind"] == "covered_by_transposition"]
    assert all(g["priority"] == rv.P_NONE for g in t)


def test_transposition_without_own_continuation_is_still_a_gap():
    text = ('[Event "A"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 *\n\n'
            '[Event "B"]\n\n1. e4 c5 2. Nf3 Nc6 *\n')          # B endet, wo Weiß am Zug wäre
    rep = _rep(text=text, evals={}, db=False)
    gaps = rv.repertoire_gaps(rep)
    assert all(g["kind"] != "covered_by_transposition" or g["target_key"] in {r.position_key for r in rep.own}
               for g in gaps)


def test_deliberate_end_is_no_gap_but_critical_stays_critical():
    from dataclasses import replace
    rep = _rep()
    st = rv.RevisionState()
    k = next(i for i, e in enumerate(rep.endpoints) if e.path.endswith("3…a6"))
    rep.endpoints[k] = replace(rep.endpoints[k], abs_priority=th.PRIO_HIGH, abs_disadvantage_cp=170)
    end = rep.endpoints[k]
    other = next(e for e in rep.endpoints if e.chapter == "Zug")
    st.mark_end(end.position_key, end.chapter, end.path, rv.END_DELIBERATE, "bewusst")
    st.mark_end(other.position_key, other.chapter, other.path, rv.END_DELIBERATE, "bewusst")
    g = {(x.get("chapter"), x.get("path")): x for x in rv.repertoire_gaps(rep, st) if "chapter" in x}
    assert g[(end.chapter, end.path)]["kind"] == "critical_end"            # -1.70: bleibt kritisch
    assert g[(other.chapter, other.path)]["kind"] == "deliberate_end"
    f = _f(rv.build_findings(rep, st), lambda f: f.id == end.position_key)
    assert "E" in f.classes and any("bewusst abgeschlossen" in r.text for r in f.rules)


# --- Bearbeitungsstand -----------------------------------------------------------------------
def test_state_status_comments_and_persistence(tmp_path):
    st = rv.RevisionState()
    e = st.set_status("k1", "in_untersuchung", "erst Referenzanalyse")
    assert e["from"] == "offen" and e["to"] == "in_untersuchung" and e["at"]
    st.set_status("k1", "beibehalten", "Engine-Unterschied in der Gegenprobe klein")
    st.add_comment("k1", "Theorie: 5…Lg4 ist laut Buch spielbar")
    with pytest.raises(ValueError):
        st.set_status("k1", "erfunden")
    with pytest.raises(ValueError):
        st.add_comment("k1", "  ")
    st.save(tmp_path / "rev.json")
    back = rv.RevisionState.load(tmp_path / "rev.json")
    assert back.status("k1") == "beibehalten" and len(back.findings["k1"]["history"]) == 2
    (tmp_path / "kaputt.json").write_text("{")
    assert rv.RevisionState.load(tmp_path / "kaputt.json").findings == {}


# --- Kandidatenvergleich ---------------------------------------------------------------------
def test_candidate_sources_and_joint_search_under_reference_conditions():
    rep = _rep()
    key = next(r.position_key for r in rep.own if r.move_san == "Nf3" and r.chapter == "Alapin")
    fen = next(p["fen"] for p in rep.positions if p["position_key"] == key)
    cands = rv.candidate_sources(rep, key, fen)
    by = {c["san"]: c for c in cands}
    assert "repertoire" in by["Nf3"]["sources"] and "engine_best" in by["Qxg4"]["sources"]
    eng = MultiPVEngine(EVALS)
    c = rv.compare_candidates(eng, chess.Board(fen), ["g1f3", "d1g4", "e1e8"], position_key=key,
                              sources={x["uci"]: x["sources"] for x in cands})
    assert c["multipv"] == 2 and c["rejected_moves"] == ["e1e8"] and c["complete"]
    assert c["profile"]["depth"] == 30 and c["profile"]["threads"] == 1 and c["profile"]["hash_mb"] == 512
    assert c["profile"]["clear_hash"] is True and c["profile"]["time_limit_s"] is None
    assert eng.calls[-1][1] == ("g1f3", "d1g4") or set(eng.calls[-1][1]) == {"g1f3", "d1g4"}
    assert {r["san"] for r in c["results"]} == {"Nf3", "Qxg4"} and "eingeschränkt" in c["comparability"]
    with pytest.raises(ValueError):
        rv.compare_candidates(eng, chess.Board(fen), ["a1a8"])


# --- Änderungsvorschläge -----------------------------------------------------------------------
CHAPTER_NAMES = {0: "Alapin", 1: "Ita", 2: "Zug", 3: "Doppelt"}


def _prop(kind, path, params, chapter=0, name=None, text=None):
    # wie die App seit 2b4b323: Vorschlag mit Fingerabdruck von Quelldatei und Kapitel
    text = PGN if text is None else text
    fp = rc.chapter_fingerprint(text.encode("utf-8"), rc.read_games(text), chapter)
    p = rc.new_proposal(kind, "rep.pgn", chapter, name or CHAPTER_NAMES[chapter], path, params, "Test", None, fp)
    rc.decide(p, rc.CONFIRMED, "bestätigt")
    return p


def test_replace_move_with_and_without_keeping_the_old_line():
    keep = rc.apply_confirmed(PGN, [_prop("replace_move", ALAPIN, {"old_uci": "g1f3", "new_uci": "d1g4",
                                                                   "keep_old": True})], chess.WHITE)
    assert keep["ok"] and not keep["removed_lines"] and "5. Qxg4 ( 5. Nf3 )" in keep["text"]
    drop = rc.apply_confirmed(PGN, [_prop("replace_move", ALAPIN, {"old_uci": "g1f3", "new_uci": "d1g4",
                                                                   "line_uci": ["b8c6"]})], chess.WHITE)
    # Achim 2026-12-17: der alte Zug wird nie mehr samt Fortsetzung gelöscht
    assert not drop["ok"] and drop["text"] is None
    assert "abgeschaltet" in drop["errors"][0]["error"]


def test_unconfirmed_or_rejected_proposals_change_nothing():
    p = rc.new_proposal("replace_move", "rep.pgn", 0, "Alapin", list(ALAPIN), {"old_uci": "g1f3", "new_uci": "d1g4"})
    r = rc.apply_confirmed(PGN, [p], chess.WHITE)
    assert not r["ok"] and r["text"] is None
    rc.decide(p, rc.REJECTED, "nein")
    assert not rc.apply_confirmed(PGN, [p], chess.WHITE)["ok"]


def test_illegal_or_wrong_side_proposals_are_refused_all_or_nothing():
    good = _prop("add_comment", ["e2e4"], {"text": "Hauptzug"})
    bad = _prop("add_opponent_move", ["e2e4"], {"move_uci": "e7e9"})
    r = rc.apply_confirmed(PGN, [good, bad], chess.WHITE)
    assert not r["ok"] and r["errors"] and r["text"] is None
    side = _prop("replace_move", ["e2e4"], {"old_uci": "c7c5", "new_uci": "e7e5"})
    assert "eigene Züge" in rc.apply_confirmed(PGN, [side], chess.WHITE)["errors"][0]["error"]


def test_add_opponent_move_extend_endpoint_and_comment():
    ps = [_prop("add_opponent_move", ["e2e4", "c7c5", "c2c3"], {"move_uci": "g8f6", "line_uci": ["e4e5"]}),
          _prop("extend_endpoint", list(ALAPIN) + ["g1f3"], {"line_uci": ["b8c6"]}),
          _prop("add_comment", ["e2e4", "c7c5"], {"text": "Alapin gegen Sizilianisch"})]
    r = rc.apply_confirmed(PGN, ps, chess.WHITE)
    assert r["ok"] and len(r["added_lines"]) == 2 and not r["removed_lines"] and not r["unintended_losses"]
    assert r["extended_lines"] and r["extended_lines"][0]["san"].endswith("Bg4 Nf3")
    assert "Alapin gegen Sizilianisch" in r["text"]
    assert rc.apply_confirmed(PGN, [_prop("extend_endpoint", ["e2e4"], {"line_uci": ["e7e5"]})],
                              chess.WHITE)["errors"]


def test_merge_redundant_only_when_all_positions_exist_elsewhere():
    text = PGN + '\n[Event "Doppelt"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 *\n'
    ok = rc.apply_confirmed(text, [_prop("merge_redundant", ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"], {}, 3, text=text)],
                            chess.WHITE)
    assert ok["ok"] and ok["removed_lines"]
    refused = rc.apply_confirmed(PGN, [_prop("merge_redundant", list(ALAPIN), {}, 0)], chess.WHITE)
    assert not refused["ok"] and "nicht redundant" in refused["errors"][0]["error"]


def test_reorder_moves_continuations_to_new_move_order():
    text = '[Event "R"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. c3 *\n'
    p = _prop("reorder", ["e2e4", "e7e5"], {"old_segment_uci": ["g1f3", "b8c6", "f1c4"],
                                            "new_segment_uci": ["f1c4", "b8c6", "g1f3"]}, name="R", text=text)
    r = rc.apply_confirmed(text, [p], chess.WHITE)
    assert r["ok"] and "2. Bc4 Nc6 3. Nf3 Bc5 4. c3" in r["text"] and not r["unintended_losses"]
    wrong = _prop("reorder", ["e2e4", "e7e5"], {"old_segment_uci": ["g1f3"], "new_segment_uci": ["f1c4"]}, name="R", text=text)
    assert "dieselbe Stellung" in rc.apply_confirmed(text, [wrong], chess.WHITE)["errors"][0]["error"]


def test_changes_report_effects_on_other_chapters():
    p = _prop("add_opponent_move", ["e2e4", "e7e5"], {"move_uci": "f1c4"}, 1)       # Ita: 2.Bc4 wie Kapitel »Zug«
    p["params"] = {"move_uci": "f1c4"}
    r = rc.apply_confirmed(PGN, [_prop("extend_endpoint", ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"],
                                       {"line_uci": ["f8c5"]}, 1)], chess.WHITE)
    assert r["ok"]
    text = '[Event "A"]\n\n1. e4 e5 2. Nf3 *\n\n[Event "B"]\n\n1. e4 e5 2. Bc4 Nc6 3. Nf3 *\n'
    r2 = rc.apply_confirmed(text, [_prop("extend_endpoint", ["e2e4", "e7e5", "g1f3"], {"line_uci": ["b8c6", "f1c4"]}, 0, name="A", text=text)],
                            chess.WHITE)
    assert r2["ok"] and r2["new_transpositions"] and r2["other_chapter_effects"]


def test_write_revised_version_never_touches_the_source(tmp_path):
    src = tmp_path / "rep.pgn"
    src.write_text(PGN, encoding="utf-8")
    raw = src.read_bytes()
    p = _prop("replace_move", list(ALAPIN), {"old_uci": "g1f3", "new_uci": "d1g4", "keep_old": True})
    r1 = rc.write_revised_version(src, [p], color=chess.WHITE)
    r2 = rc.write_revised_version(src, [p], color=chess.WHITE)
    assert r1["source_unchanged"] and src.read_bytes() == raw
    assert Path(r1["output"]).exists() and r1["output"] != r2["output"]
    assert "Hinzugefügte Varianten" in rc.diff_markdown(r1)


def test_revised_version_is_never_written_into_a_loaded_source_folder(tmp_path):
    src = tmp_path / "rep.pgn"
    src.write_text(PGN, encoding="utf-8")
    p = _prop("replace_move", list(ALAPIN), {"old_uci": "g1f3", "new_uci": "d1g4", "keep_old": True})
    with pytest.raises(rc.ChangeError, match="doppelt"):
        rc.write_revised_version(src, [p], tmp_path, chess.WHITE, forbidden_dirs=[tmp_path])
    sub = tmp_path / "unter"
    sub.mkdir()
    with pytest.raises(rc.ChangeError):
        rc.write_revised_version(src, [p], sub, chess.WHITE, forbidden_dirs=[tmp_path])
    other = tmp_path.parent / (tmp_path.name + "_andere")
    other.mkdir()
    assert rc.write_revised_version(src, [p], other, chess.WHITE, forbidden_dirs=[tmp_path])["ok"]
    assert not list(tmp_path.glob("*_revidiert_*"))


# --- Fassungsvergleich ---------------------------------------------------------------------
def test_compare_versions_resolved_open_and_examination_status():
    old = _rep()
    # von Hand geänderte neue Fassung (Ersetzen samt Löschen macht das Programm nicht mehr selbst)
    games = rc.read_games(PGN)
    node = rc.find_node(games[0], list(ALAPIN))
    node.variations.remove(next(v for v in node.variations if v.move.uci() == "g1f3"))
    node.add_variation(chess.Move.from_uci("d1g4"))
    new_text = "\n\n".join(str(g) for g in games) + "\n"
    new = _rep(text=new_text)
    c = rcmp.compare_versions(old, new)
    assert any(x["position_key"].startswith("rn2kbnr/pp2pppp") for x in c["findings_resolved"])
    assert c["changed_repertoire_moves"] and c["removed_variations"] and c["added_variations"]
    assert c["fully_examined"] and "vollständig untersucht" in c["verdict"]
    nodb = _rep(text=new_text, db=False)
    c2 = rcmp.compare_versions(old, nodb)
    assert not c2["fully_examined"] and "NICHT abschließend" in c2["verdict"]
    partial = _partial(new_text, 3)
    partial.database = _db_run(partial)
    assert not rcmp.compare_versions(old, partial)["fully_examined"]


# --- Zeiträume / Nachabfrage ----------------------------------------------------------------
def test_period_profiles_are_disjoint_and_overlap_is_flagged():
    ps = tdb.period_profiles([2000, 2010])
    assert [(p.since, p.until) for p in ps] == [(None, "1999"), ("2000", "2009"), ("2010", None)]
    prof = [{"since": p.since, "until": p.until} for p in ps]
    assert not any(tdb.periods_overlap(prof[i], prof[j]) for i in range(3) for j in range(i + 1, 3))
    assert tdb.periods_overlap({"since": None, "until": None}, prof[1])


def test_compare_runs_new_continuation_and_popularity():
    rep = _rep()
    key = next(p["position_key"] for p in rep.positions if p["fen"] == _fen("e2e4"))
    k4 = " ".join(_fen("e2e4").split()[:4])
    old = {k4: _resp(400, 300, 300, [("e7e5", "e5", 400, 300, 200), ("e7e6", "e6", 30, 30, 40)])}
    new = {k4: _resp(400, 300, 300, [("e7e5", "e5", 150, 100, 100), ("c7c5", "c5", 250, 200, 200)])}
    p_old, p_new = tdb.period_profiles([2010], odb.DbSettings())
    r1 = tdb.DbRunner(rep, _client(transport=FakeTransport(old)), p_old, odb.DbSettings(), keys=[key],
                      purpose="period_comparison", sleep=lambda s: None).run()
    r2 = tdb.DbRunner(rep, _client(transport=FakeTransport(new)), p_new, odb.DbSettings(), keys=[key],
                      purpose="period_comparison", sleep=lambda s: None).run()
    assert r1.scope == [key] and len(r1.results) == 1
    c = tdb.compare_runs([r1, r2], key)
    m = {x["san"]: x for x in c["moves"]}
    assert any(ch["kind"] == "new_continuation" for ch in m["c5"]["changes"])
    assert any(ch["kind"] == "popularity_down" for ch in m["e5"]["changes"])
    assert c["overlapping_periods"] == [] and "Untersuchungsanl" in c["note"]
    rep.db_runs = [r1, r2]
    f = _f(rv.build_findings(rep), lambda f: f.id == key)
    assert "H" in f.classes


def test_requery_with_higher_limit_keeps_earlier_result():
    rep = _rep()
    first = rep.database
    key = next(iter(first.results))
    rq = tdb.DbRunner(rep, _client(), tdb.requery_profile(MASTERS, 100), odb.DbSettings(), keys=[key],
                      purpose="requery_limit", sleep=lambda s: None).run()
    rep.db_runs.append(rq)
    assert rq.results[key].params["moves"] == 100 and rep.database is first and first.results[key].params["moves"] == 30


# --- Export Version 3 ---------------------------------------------------------------------------
def test_export_v3_with_revision_validates_restores_and_markdown(tmp_path):
    rep = _rep()
    st = rv.RevisionState()
    al = next(r for r in rep.own if r.move_san == "Nf3" and r.chapter == "Alapin")
    st.set_status(al.position_key, "aenderung_vorgeschlagen", "Qxg4 gewinnt eine Figur")
    st.add_comment(al.position_key, "4…Lg4? hängt einen Läufer")
    fen = next(p["fen"] for p in rep.positions if p["position_key"] == al.position_key)
    st.comparisons.append(rv.comparison_to_json(rv.compare_candidates(MultiPVEngine(EVALS), chess.Board(fen),
                                                                      ["g1f3", "d1g4"], position_key=al.position_key)))
    p = rc.new_proposal("replace_move", "rep.pgn", 0, "Alapin", list(ALAPIN), {"old_uci": "g1f3", "new_uci": "d1g4"},
                        "Figurengewinn", al.position_key)
    rc.decide(p, rc.CONFIRMED, "geprüft")
    st.proposals.append(p)
    e = rep.endpoints[0]
    st.mark_end(e.position_key, e.chapter, e.path, rv.END_DELIBERATE, "Ende bewusst")
    rep.revision = st
    rep.db_runs.append(tdb.DbRunner(rep, _client(), tdb.requery_profile(MASTERS), odb.DbSettings(),
                                    keys=[al.position_key], purpose="requery_limit", sleep=lambda s: None).run())
    doc = json.loads(tx.dumps(tx.build_export(rep, "1.6.3", commit="x")))
    assert doc["schema_version"] == 3 and es.check_export(doc) == []
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.Draft202012Validator(es.load_schema(3)).validate(doc)
    r = doc["revision"]
    fa = next(f for f in r["findings"] if f["id"] == al.position_key)
    assert fa["status"] == "aenderung_vorgeschlagen" and fa["decisions"][0]["reason"] == "Qxg4 gewinnt eine Figur"
    assert r["confirmed_changes"][0]["id"] == p["id"] and r["candidate_comparisons"][0]["multipv"] == 2
    back = tx.report_from_export(doc)
    assert back.revision.status(al.position_key) == "aenderung_vorgeschlagen" and len(back.db_runs) == 1
    assert tx.build_export(back, "1.6.3", commit="x", exported_at=doc["metadata"]["exported_at"]) == doc
    res = tx.export_folder(rep, tmp_path, "1.6.3")
    names = {x.name for x in res["csv"]}
    assert {"rev_findings.csv", "rev_reasons.csv", "rev_gaps.csv", "rev_log.csv", "rev_proposals.csv",
            "rev_candidate_comparisons.csv"} <= names and res["validation"] == []
    md = res["markdown"].read_text(encoding="utf-8")
    assert "Revisionsbericht" in md and "Dringende Revision" in md and "Qxg4 gewinnt eine Figur" in md


def test_export_detects_untraceable_priority():
    doc = json.loads(tx.dumps(tx.build_export(_rep(), commit="x")))
    f = next(f for f in doc["revision"]["findings"] if f["priority"] == "dringend")
    f["priority"] = "keine"
    assert any("nachvollziehbar" in x for x in es.revision_problems(doc))


def test_version_2_report_still_opens(tmp_path):
    src = Path(__file__).parent.parent / "docs" / "beispiel_export_auftrag5" / "Theorieanalyse_Meisterpraxis_Beispiel" / "bericht.json"
    raw = src.read_bytes()
    doc = json.loads(raw)
    assert doc["schema_version"] == 2 and es.check_export(doc) == []
    rep = tx.report_from_export(doc)
    assert rep.database is not None and rep.db_runs == [] and rep.revision is None
    new = json.loads(tx.dumps(tx.build_export(rep, commit="x")))
    assert new["schema_version"] == 3 and es.check_export(new) == []
    assert src.read_bytes() == raw


def test_no_master_games_is_class_I_but_does_not_override_engine_priority():
    rep = _rep()                                   # simulierte Datenbank kennt die Alapin-Stellung nicht (leer)
    f = _f(rv.build_findings(rep), lambda f: f.fen.startswith("rn2kbnr/pp2pppp"))
    assert "I" in f.classes and f.insufficient_data and f.priority == rv.P_URGENT
    quiet = [g for g in rv.build_findings(rep) if g.classes == ["I"]]
    assert all(g.priority == rv.P_NONE for g in quiet)          # nur Hinweis, keine künstliche Stufe


def test_popularity_changes_only_between_disjoint_consecutive_periods():
    rep = _rep()
    key = next(p["position_key"] for p in rep.positions if p["fen"] == _fen("e2e4"))
    k4 = " ".join(_fen("e2e4").split()[:4])
    data = {"early": {k4: _resp(500, 300, 200, [("e7e5", "e5", 450, 250, 150), ("c7c5", "c5", 50, 50, 50)])},
            "late": {k4: _resp(500, 300, 200, [("e7e5", "e5", 150, 100, 100), ("c7c5", "c5", 350, 200, 100)])}}
    early, late = tdb.period_profiles([2010])
    runs = [tdb.DbRunner(rep, _client(transport=FakeTransport(data[n])), p, odb.DbSettings(), keys=[key],
                         sleep=lambda s: None).run() for n, p in (("late", late), ("early", early))]
    whole = tdb.DbRunner(rep, _client(transport=FakeTransport(data["late"])), MASTERS, odb.DbSettings(), keys=[key],
                         sleep=lambda s: None).run()
    c = tdb.compare_runs([whole] + runs, key)
    assert c["overlapping_periods"]                                               # gesamt überlappt beide
    c5 = next(m for m in c["moves"] if m["san"] == "c5")
    kinds = [(ch["kind"], ch["from"], ch["to"]) for ch in c5["changes"]]
    assert kinds == [("popularity_up", runs[1].run_id, runs[0].run_id)]          # nur früh -> spät


def test_proposals_are_described_in_plain_language():
    p = rc.new_proposal("replace_move", "rep.pgn", 0, "Alapin", list(ALAPIN), {"old_uci": "g1f3", "new_uci": "d1g4"})
    assert rc.describe(p) == "nach 3…Qxd5 4.d4 4…Bg4: 5.Nf3 → 5.Qxg4 (alter Zug wird entfernt)"
    q = rc.new_proposal("add_opponent_move", "rep.pgn", 0, "Alapin", ["e2e4", "c7c5", "c2c3"],
                        {"move_uci": "g8f6", "line_uci": ["e4e5"]})
    assert rc.describe(q).endswith("Gegnerzug ergänzen 2…Nf6 3.e5")
