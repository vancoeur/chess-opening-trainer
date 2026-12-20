"""Ergänzende Red-Team-Prüfung zu Auftrag 6 — Regressionstests.

1. Eindeutige Kapitelidentifikation (gleichnamige Kapitel, veränderte Quelldatei)
2. Zusammenführung redundanter Varianten (Zugübergänge, Kommentare/NAGs, Abdeckung)
3. Befundklassifikation (gravierender Verlust ⇔ taktisch belegt; J verdeckt nichts)
4. Abschlussstatus (vier getrennte Stufen)
"""
import os
from pathlib import Path
from dataclasses import replace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import pytest  # noqa: E402

from opening_trainer import revision as rv  # noqa: E402
from opening_trainer import revision_changes as rc  # noqa: E402
from opening_trainer import theory as th  # noqa: E402
from opening_trainer.engine_analysis import Candidate  # noqa: E402
from opening_trainer.engine_eval import Evaluation  # noqa: E402
from tests.test_revision import ALAPIN, _rep  # noqa: E402


def _confirmed(text, kind, chapter_index, chapter, path, params=None, with_fp=True):
    games = rc.read_games(text)
    fp = rc.chapter_fingerprint(text.encode("utf-8"), games, chapter_index) if with_fp else None
    p = rc.new_proposal(kind, "rep.pgn", chapter_index, chapter, list(path), params or {}, "Test", None, fp)
    rc.decide(p, rc.CONFIRMED, "ok")
    return p


def _edges(text):
    return set(rc.edges_of(rc.read_games(text)))


# =====================================================================================================
# 1. Eindeutige Kapitelidentifikation
# =====================================================================================================
SAME = ('[Event "S"]\n[ChapterName "Italienisch"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 *\n\n'
        '[Event "S"]\n[ChapterName "Italienisch"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6 *\n')
PATH = ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"]


def test_same_named_chapters_get_the_app_names_and_resolve_exactly():
    games = rc.read_games(SAME)
    base, shown = rc.chapter_names(games)
    assert base == ["Italienisch", "Italienisch"] and shown == ["Italienisch", "Italienisch (2)"]
    assert rc.locate_chapters(games, "Italienisch", PATH) == [0]
    assert rc.locate_chapters(games, "Italienisch (2)", PATH) == [1]        # NICHT das erste passende


def test_proposal_for_second_same_named_chapter_changes_only_that_chapter():
    p = _confirmed(SAME, "add_comment", 1, "Italienisch (2)", PATH, {"text": "Zwei Springer"})
    r = rc.apply_confirmed(SAME, [p], chess.WHITE)
    assert r["ok"]
    out = rc.read_games(r["text"])
    assert "Zwei Springer" not in str(out[0]) and "Zwei Springer" in str(out[1])


def test_index_and_name_must_agree_when_source_unchanged():
    p = _confirmed(SAME, "add_comment", 1, "Italienisch (2)", PATH, {"text": "x"})
    p["chapter_index"] = 0                                                   # manipuliert: falsches Kapitel
    r = rc.apply_confirmed(SAME, [p], chess.WHITE)
    assert not r["ok"] and "passt nicht" in r["errors"][0]["error"]


def test_moved_chapter_is_found_by_its_fingerprint_after_source_change():
    p = _confirmed(SAME, "add_comment", 1, "Italienisch (2)", PATH, {"text": "Hinweis"})
    changed = '[Event "Neu"]\n[ChapterName "Skandinavisch"]\n\n1. e4 d5 *\n\n' + SAME   # Kapitel davor eingefügt
    r = rc.apply_confirmed(changed, [p], chess.WHITE)
    assert r["ok"] and "Hinweis" in str(rc.read_games(r["text"])[2])
    assert r["assignment_notes"] and "verschoben" in r["assignment_notes"][0]["note"]


def test_new_same_named_chapter_inserted_before_makes_changed_chapter_ambiguous():
    p = _confirmed(SAME, "add_comment", 0, "Italienisch", PATH, {"text": "x"})
    # Kapitel selbst geändert (Fingerabdruck greift nicht) UND ein weiteres »Italienisch« davor
    changed = ('[Event "S"]\n[ChapterName "Italienisch"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 h6 *\n\n'
               + SAME.replace("Bc5 *", "Bc5 4. c3 *", 1))
    r = rc.apply_confirmed(changed, [p], chess.WHITE)
    assert not r["ok"] and "nicht eindeutig" in r["errors"][0]["error"] and r["text"] is None


def test_deleted_chapter_blocks_the_proposal():
    p = _confirmed(SAME, "add_comment", 1, "Italienisch (2)", PATH, {"text": "x"})
    only_first = SAME.split("\n\n[Event")[0] + "\n"
    r = rc.apply_confirmed(only_first, [p], chess.WHITE)
    assert not r["ok"] and r["errors"]


def test_changed_content_of_unique_chapter_needs_explicit_reconfirmation():
    """Restabnahme: ein eindeutiger Kapitelname allein genügt NICHT, wenn das Zielkapitel inhaltlich
    verändert wurde — erst nach ausdrücklicher Bestätigung für genau diesen Inhalt."""
    text = '[Event "A"]\n\n1. e4 e5 2. Nf3 Nc6 *\n\n[Event "B"]\n\n1. e4 c5 2. c3 *\n'
    p = _confirmed(text, "add_comment", 1, "B", ["e2e4", "c7c5"], {"text": "Alapin"})
    changed = text.replace("2. c3 *", "2. c3 d5 *")                          # Kapitel B verändert, Name eindeutig
    r = rc.apply_confirmed(changed, [p], chess.WHITE)
    assert not r["ok"] and r["text"] is None
    e = r["errors"][0]
    assert e["needs_reconfirmation"] and e["chapter_index"] == 1 and "erneute ausdrückliche Bestätigung" in e["error"]
    rc.reconfirm_chapter(p, e["chapter_sha256"], e["chapter"], "2026-11-30T12:00:00")
    r = rc.apply_confirmed(changed, [p], chess.WHITE)
    assert r["ok"] and "ausdrücklich erneut bestätigt" in r["assignment_notes"][0]["note"]
    assert "Alapin" in str(rc.read_games(r["text"])[1])
    # Kapitel ändert sich NACH der Bestätigung erneut -> wieder blockiert
    again = changed.replace("2. c3 d5 *", "2. c3 d5 3. exd5 *")
    r = rc.apply_confirmed(again, [p], chess.WHITE)
    assert not r["ok"] and r["errors"][0]["needs_reconfirmation"]


def test_moved_but_unchanged_chapter_still_needs_no_reconfirmation():
    text = '[Event "A"]\n\n1. e4 e5 2. Nf3 Nc6 *\n\n[Event "B"]\n\n1. e4 c5 2. c3 *\n'
    p = _confirmed(text, "add_comment", 1, "B", ["e2e4", "c7c5"], {"text": "Alapin"})
    moved = '[Event "B"]\n\n1. e4 c5 2. c3 *\n\n[Event "A"]\n\n1. e4 e5 2. Nf3 Nc6 *\n'   # nur umsortiert
    r = rc.apply_confirmed(moved, [p], chess.WHITE)
    assert r["ok"] and "verschoben" in r["assignment_notes"][0]["note"]
    assert "Alapin" in str(rc.read_games(r["text"])[0])


def test_legacy_proposal_without_fingerprint_needs_reconfirmation_even_with_unique_name():
    text = '[Event "A"]\n\n1. e4 e5 2. Nf3 Nc6 *\n\n[Event "B"]\n\n1. e4 c5 2. c3 *\n'
    p = _confirmed(text, "add_comment", 1, "B", ["e2e4", "c7c5"], {"text": "x"}, with_fp=False)
    r = rc.apply_confirmed(text, [p], chess.WHITE)
    assert not r["ok"] and r["errors"][0]["needs_reconfirmation"]


def test_ui_asks_before_applying_to_a_changed_chapter_and_default_is_blocked(tmp_path, monkeypatch):
    from tests.test_theory_rev_ui import PGN, _alapin, _ready, _select
    win, page, _client, _i = _ready(tmp_path, monkeypatch)
    src = Path(page.report.sources[0]["path"])
    games = rc.read_games(src.read_text(encoding="utf-8"))
    idx = next(i for i, g in enumerate(games) if rc.locate_chapters(games, rc.chapter_names(games)[1][i],
                                                                    ["e2e4", "c7c5"]) == [i])
    name = rc.chapter_names(games)[1][idx]
    fp = rc.chapter_fingerprint(src.read_bytes(), games, idx)
    p = rc.new_proposal("add_comment", src.name, idx, name, ["e2e4", "c7c5"], {"text": "Prüfnotiz"}, "Test", None, fp)
    rc.decide(p, rc.CONFIRMED, "ok")
    page.rev_state.proposals.append(p)
    end = games[idx].end()                                                   # NUR dieses Kapitel ändern
    b = end.board()
    end.add_main_variation(next(iter(b.legal_moves)))
    src.write_text("\n\n".join(str(g) for g in games) + "\n", encoding="utf-8")
    assert rc.chapter_sha256(rc.read_games(src.read_text(encoding="utf-8"))[idx]) != fp["chapter_sha256"]
    asked = []
    monkeypatch.setattr(page, "_confirm_changed_chapter", lambda q, e: asked.append(e) or False)
    out = tmp_path / "out1"
    out.mkdir()
    txt = page.build_new_version(str(out))
    assert asked and txt.startswith("✗") and not list(out.glob("*.pgn"))
    assert "chapter_reconfirmed_sha256" not in p
    monkeypatch.setattr(page, "_confirm_changed_chapter", lambda q, e: True)
    txt = page.build_new_version(str(out))
    assert txt.startswith("✓") and list(out.glob("*.pgn")) and p["chapter_reconfirmed_sha256"]
    # Bestätigung wird mit dem Bearbeitungsstand gespeichert (übersteht Neustart)
    from opening_trainer import revision as rv
    saved = rv.RevisionState.load(page.rev_state_path())
    assert next(q for q in saved.proposals if q["id"] == p["id"])["chapter_reconfirmed_sha256"] == p["chapter_reconfirmed_sha256"]


def test_legacy_proposal_without_fingerprint_is_blocked_when_names_are_ambiguous():
    p = _confirmed(SAME, "add_comment", 0, "Italienisch", PATH, {"text": "x"}, with_fp=False)
    r = rc.apply_confirmed(SAME, [p], chess.WHITE)
    assert not r["ok"] and "nicht eindeutig" in r["errors"][0]["error"]


def test_ui_asks_explicitly_when_several_files_match_and_never_picks_the_first(tmp_path, monkeypatch):
    from tests.test_theory_rev_ui import PGN, _alapin, _ready, _select
    win, page, _client, _i = _ready(tmp_path, monkeypatch)
    second = tmp_path / "Kopie.pgn"
    second.write_text(PGN, encoding="utf-8")                                 # gleiches Kapitel in 2. Datei
    page.report.sources = list(page.report.sources) + [{"file": second.name, "path": str(second), "sha256": ""}]
    _select(page, _alapin)
    asked = []
    monkeypatch.setattr(page, "_choose_chapter", lambda ch, cands: asked.append(cands) or None)
    with pytest.raises(rc.ChangeError):
        page.propose_change("add_comment", {"text": "x"})                    # Abbruch -> kein Vorschlag
    assert len(asked) == 1 and len(asked[0]) == 2 and not page.rev_state.proposals
    monkeypatch.setattr(page, "_choose_chapter", lambda ch, cands: cands[1])
    p = page.propose_change("add_comment", {"text": "x"})
    assert p["file"] == "Kopie.pgn" and p["source_sha256"] and p["chapter_sha256"]


# =====================================================================================================
# 2. Zusammenführung redundanter Varianten
# =====================================================================================================
def _merge(text, idx, name, path):
    return rc.apply_confirmed(text, [_confirmed(text, "merge_redundant", idx, name, path)], chess.WHITE)


def test_identical_positions_but_different_continuations_are_not_redundant():
    text = ('[Event "A"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 *\n\n'
            '[Event "B"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bb5 *\n')
    r = _merge(text, 1, "B", ["e2e4", "e7e5", "g1f3"])
    assert not r["ok"] and "nicht redundant" in r["errors"][0]["error"]


def test_identical_position_sets_but_different_move_transitions_are_not_redundant():
    """1.e4 Sc6 2.Sf3 e5 erreicht nur Stellungen, die es in A auch gibt — der ÜBERGANG
    (Stellung nach 2.Sf3, Zug …e5) existiert aber nur hier. Früher: zusammengeführt = Abdeckungsverlust."""
    text = ('[Event "A"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 *\n\n'
            '[Event "B"]\n\n1. e4 Nc6 2. Nf3 e5 3. Bc4 *\n')
    path = ["e2e4", "b8c6", "g1f3", "e7e5"]
    games = rc.read_games(text)
    sub = rc.positions_of([rc._subgame(rc.find_node(games[1], path))])
    assert all(rc.positions_of([games[0]]).get(e) for e in sub)             # alte Stellungsprüfung: »redundant«
    r = _merge(text, 1, "B", path)
    assert not r["ok"] and "Zugübergang" in r["errors"][0]["error"]


def test_cross_chapter_transposition_merge_keeps_full_coverage():
    text = ('[Event "Ita"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. c3 *\n\n'
            '[Event "Selten"]\n\n1. e4 Nc6 2. Nf3 e5 3. Bc4 Bc5 4. c3 *\n')
    before = _edges(text)
    r = _merge(text, 1, "Selten", ["e2e4", "b8c6", "g1f3", "e7e5", "f1c4"])   # ab 3.Lc4 doppelt
    assert r["ok"] and not r["coverage_losses"] and not r["unintended_losses"]
    assert _edges(r["text"]) == before                                       # jeder Übergang bleibt
    assert "2. Nf3 e5" in r["text"].split("Selten")[1]                       # Zugumstellungszug bleibt


def test_nested_sidelines_merge_only_when_every_branch_exists_elsewhere():
    a = '[Event "A"]\n\n1. e4 e5 2. Nf3 Nc6 (2... d6 3. d4) 3. Bc4 (3. Bb5 a6) *\n\n'
    dup = '[Event "B"]\n\n1. e4 e5 2. Nf3 Nc6 (2... d6 3. d4) 3. Bc4 (3. Bb5 a6) *\n'
    ok = _merge(a + dup, 1, "B", ["e2e4", "e7e5", "g1f3"])
    assert ok["ok"] and _edges(ok["text"]) == _edges(a + dup) and not ok["coverage_losses"]
    unique = dup.replace("(3. Bb5 a6)", "(3. Bb5 a6 (3... Nf6 4. O-O))")    # verschachtelt: 3…Sf6 nur hier
    bad = _merge(a + unique, 1, "B", ["e2e4", "e7e5", "g1f3"])
    assert not bad["ok"] and "nicht redundant" in bad["errors"][0]["error"]


@pytest.mark.parametrize("note", ["{Plan: d4 vorbereiten}", "$1", "$6 {Vorsicht}"])
def test_comments_and_nags_only_in_the_merged_variation_block_the_merge(note):
    a = '[Event "A"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 *\n\n'
    b = f'[Event "B"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 {note} *\n'
    r = _merge(a + b, 1, "B", ["e2e4", "e7e5", "g1f3"])
    assert not r["ok"] and "Kommentar" in r["errors"][0]["error"]
    same = a.replace("3. Bc4 *", f"3. Bc4 {note} *")                         # gleiche Anmerkung anderswo
    assert _merge(same + b, 1, "B", ["e2e4", "e7e5", "g1f3"])["ok"]


def test_deliberate_end_positions():
    # Variantenende hier, anderswo weitergeführt: zusammenführen verliert nichts
    a = '[Event "A"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 *\n\n'
    b = '[Event "B"]\n\n1. e4 e5 2. Nf3 Nc6 *\n'
    r = _merge(a + b, 1, "B", ["e2e4", "e7e5", "g1f3"])
    assert r["ok"] and _edges(r["text"]) == _edges(a + b)
    # Umgekehrt: anderswo BEWUSST beendet, hier weitergeführt -> nicht redundant
    a2 = '[Event "A"]\n\n1. e4 e5 2. Nf3 Nc6 *\n\n'
    b2 = '[Event "B"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 *\n'
    assert not _merge(a2 + b2, 1, "B", ["e2e4", "e7e5", "g1f3"])["ok"]


def test_merge_followed_by_removing_the_other_copy_is_a_coverage_loss():
    text = ('[Event "A"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 *\n\n'
            '[Event "B"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 *\n')
    merge = _confirmed(text, "merge_redundant", 1, "B", ["e2e4", "e7e5", "g1f3", "b8c6"])
    repl = _confirmed(text, "replace_move", 0, "A", ["e2e4", "e7e5", "g1f3", "b8c6"],
                      {"old_uci": "f1c4", "new_uci": "f1b5"})
    r = rc.apply_confirmed(text, [merge, repl], chess.WHITE)
    # seit 2026-12-17 wird ein eigener Zug nie mehr samt Fortsetzung gelöscht: schon das Ersetzen
    # wird abgelehnt — erst recht entsteht keine Fassung mit Abdeckungsverlust
    assert not r["ok"] and r["text"] is None
    assert any("abgeschaltet" in e["error"] for e in r["errors"])


# =====================================================================================================
# 3. Befundklassifikation
# =====================================================================================================
def _cand(board, uci, cp, pv):
    b = board.copy()
    san = []
    for u in pv:
        mv = chess.Move.from_uci(u)
        san.append(b.san(mv))
        b.push(mv)
    return Candidate(0, uci, san[0], Evaluation.cp(cp), tuple(pv), tuple(san), 20)


def _own_row(fen, best_pv, move_pv, best_cp, move_cp):
    board = chess.Board(fen)
    best, mv = _cand(board, best_pv[0], best_cp, best_pv), _cand(board, move_pv[0], move_cp, move_pv)
    return th.OwnMoveResult("K", "", 1, fen, mv.move_uci, mv.san, best.move_uci, best.san, (best, mv),
                            mv.eval, best.eval, best_cp - move_cp, "patzer", 20, True, False, th.PRIO_URGENT)


def test_missed_material_win_counts_as_tactically_proven():
    b = chess.Board()
    for u in ALAPIN:
        b.push_uci(u)
    row = _own_row(b.fen(), ["d1g4", "g8f6", "g4f3"], ["g1f3", "g8f6", "f1e2"], 451, -17)
    tac = rv.tactical_evidence(row)
    assert tac and tac["kind"] == "missed_win" and tac["material_diff"] >= 3


def test_missed_win_is_proven_from_the_best_line_when_the_move_line_was_not_stored():
    b = chess.Board()
    for u in ALAPIN:
        b.push_uci(u)
    row = _own_row(b.fen(), ["d1g4", "b8c6", "g4f3", "g8f6"], ["g1f3"], 451, -17)
    row = replace(row, candidates=row.candidates[:1])                       # nur Kandidat des besten Zugs
    tac = rv.tactical_evidence(row)
    assert tac and tac["basis"] == "best_line_only" and tac["kind"] == "missed_win"


def test_exchange_in_progress_is_judged_at_the_last_quiet_point():
    b = chess.Board()
    for u in ALAPIN:
        b.push_uci(u)
    # bester Zug gewinnt die Figur; die Variante endet mitten in einem späteren Abtausch
    row = _own_row(b.fen(), ["d1g4", "b8c6", "g4f3", "d5f3", "g1f3"], ["g1f3", "g8f6", "f1e2"], 451, -17)
    assert rv.tactical_evidence(row)["kind"] == "missed_win"


def test_severe_loss_without_material_evidence_is_not_called_tactical():
    fen = chess.STARTING_FEN
    row = _own_row(fen, ["e2e4", "e7e5", "g1f3"], ["g2g4", "d7d5", "f1g2"], 40, -320)   # positionell schlecht
    assert rv.tactical_evidence(row) is None


def test_unquiet_pv_end_is_no_proof():
    b = chess.Board()
    for u in ALAPIN:
        b.push_uci(u)
    row = _own_row(b.fen(), ["d1g4"], ["g1f3"], 451, -17)                    # endet mit Schlagzug
    assert rv.tactical_evidence(row) is None


def test_class_a_reason_text_distinguishes_proof_and_severe_loss():
    rep = _rep()
    fs = rv.build_findings(rep)
    al = next(f for f in fs if f.fen.startswith("rn2kbnr/pp2pppp"))
    a = next(r for r in al.rules if r.cls == "A")
    assert "gravierender Bewertungsverlust" in a.text and "taktischer Fehler" not in a.text
    assert ("taktisch belegt" in a.text) == a.source["tactical"]
    assert rv.CLASSES["A"][0].startswith("Gravierender Bewertungsverlust")


def test_class_j_never_hides_urgent_or_mate_findings():
    rep = _rep()
    for i, r in enumerate(rep.own):                                         # alle eigenen Bewertungen unvollständig
        rep.own[i] = replace(r, complete=False)
    for p in rep.positions:
        p["status"] = "incomplete"
    fs = rv.build_findings(rep)
    al = next(f for f in fs if f.fen.startswith("rn2kbnr/pp2pppp"))
    assert "J" in al.classes and al.priority == rv.P_URGENT and not al.complete
    # Mattbefund bleibt »matt«, auch mit J
    from opening_trainer import engine_eval as ee
    i = next(k for k, r in enumerate(rep.own) if r.position_key == al.id)
    rep.own[i] = replace(rep.own[i], verdict=ee.MISSED_MATE)
    fm = next(f for f in rv.build_findings(rep) if f.id == al.id)
    assert "J" in fm.classes and fm.priority == rv.P_MATE


# =====================================================================================================
# 4. Abschlussstatus
# =====================================================================================================
def test_four_completion_stages_are_independent():
    rep = _rep()
    st = rv.RevisionState()
    fs = rv.final_status(rep, st)
    assert fs["analysis_complete"]["state"] == rv.FS_DONE
    assert fs["findings_processed"]["state"] == rv.FS_OPEN                   # nichts entschieden
    assert fs["changes_validated"]["state"] == rv.FS_NA
    assert fs["finally_revised"]["state"] == rv.FS_OPEN
    rel = [f for f in rv.build_findings(rep, st) if rv.PRIORITY_RANK[f.priority] >= rv.PRIORITY_RANK[rv.P_CHECK]]
    for f in rel:
        st.set_status(f.id, "aenderung_bestaetigt", "")
    p = rc.new_proposal("replace_move", "rep.pgn", 0, "Alapin", list(ALAPIN), {"old_uci": "g1f3", "new_uci": "d1g4"})
    st.proposals.append(p)
    fs = rv.final_status(rep, st)
    assert fs["findings_processed"]["state"] == rv.FS_OPEN                   # Vorschlag unentschieden
    rc.decide(p, rc.CONFIRMED)
    fs = rv.final_status(rep, st)
    assert fs["findings_processed"]["state"] == rv.FS_DONE
    assert fs["changes_validated"]["state"] == rv.FS_OPEN                    # bestätigt ≠ validiert
    assert fs["finally_revised"]["state"] == rv.FS_OPEN
    st.record_validation(rv.VAL_NEW_VERSION, ok=True, proposal_ids=[p["id"]])
    assert rv.final_status(rep, st)["changes_validated"]["state"] == rv.FS_OPEN   # Fassung nicht nachgeprüft
    st.record_validation(rv.VAL_COMPARISON, fully_examined=False, reasons=["Datenbank fehlt"], open_keys=[],
                         new_critical_keys=[])
    assert rv.final_status(rep, st)["changes_validated"]["state"] == rv.FS_OPEN
    st.record_validation(rv.VAL_COMPARISON, fully_examined=True, reasons=[], open_keys=[rel[0].id],
                         new_critical_keys=[])
    fs = rv.final_status(rep, st)
    assert fs["changes_validated"]["state"] == rv.FS_DONE
    assert fs["finally_revised"]["state"] == rv.FS_OPEN                      # ein Befund weiter offen
    st.set_status(rel[0].id, "beibehalten", "bewusst")
    assert rv.final_status(rep, st)["finally_revised"]["state"] == rv.FS_DONE


def test_incomplete_analysis_blocks_stage_one_and_four_only():
    rep = _rep(db=False)
    fs = rv.final_status(rep, rv.RevisionState())
    assert fs["analysis_complete"]["state"] == rv.FS_OPEN and "keine Datenbankabfrage" in fs["analysis_complete"]["reasons"]
    assert fs["finally_revised"]["state"] == rv.FS_OPEN


def test_final_status_is_exported_and_schema_valid():
    import json

    from opening_trainer import theory_export as tx
    from opening_trainer.export_schema import check_export
    rep = _rep()
    rep.revision = rv.RevisionState()
    doc = json.loads(tx.dumps(tx.build_export(rep, "test")))
    assert check_export(doc) == []
    fs = doc["revision"]["final_status"]
    assert [fs[k]["state"] for k in ("analysis_complete", "findings_processed", "changes_validated",
                                     "finally_revised")] == ["erfuellt", "offen", "entfaellt", "offen"]
    md = tx.revision_markdown(doc)
    assert "Abschlussstatus" in md and "Repertoire abschließend revidiert: **✗ offen**" in md



def test_reason_text_is_honest_when_own_line_was_not_computed():
    """Prüfung 2026-12-05 (Lasker-Falle): Ohne Variante des Repertoirezugs darf der
    Text nicht »keine taktische Ursache« behaupten, sondern »nicht geprüft«."""
    fen = chess.STARTING_FEN
    row = _own_row(fen, ["e2e4", "e7e5", "g1f3"], ["g2g4", "d7d5", "f1g2"], 40, -320)
    only_best = replace(row, candidates=row.candidates[:1])
    assert rv.tactical_evidence(only_best) is None
    assert "nicht geprüft" in rv.tactical_reason(only_best, None)
    # mit berechneter eigener Variante bleibt es bei »keine Ursache nachgewiesen«
    assert "keine taktische Ursache" in rv.tactical_reason(row, None)
