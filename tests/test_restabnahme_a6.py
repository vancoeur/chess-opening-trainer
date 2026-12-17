"""Finale Restabnahme Auftrag 6: Klasse D getrennt ausgewiesen, erneute Bestätigung bei
inhaltlich verändertem Zielkapitel, Sichtweise der absoluten Bewertung (beide Repertoirefarben,
beide Seiten am Zug)."""
import json
import os
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess
import pytest

from opening_trainer import engine_eval as ee
from opening_trainer import revision as rv
from opening_trainer import theory as th

CP = ee.Evaluation.cp


def _report(color=chess.WHITE, db=True, min_games=20):
    database = SimpleNamespace(settings={"min_games": min_games, "freq_threshold_pct": 5.0}) if db else None
    return SimpleNamespace(color=color, thresholds=th.ThresholdSettings().to_dict(), database=database)


def _opp(prepared):
    return SimpleNamespace(existing=tuple(prepared))


def _miss(san, ev, diff, mate_flag=False):
    return th.MissingReply("a2a3", san, ev, (), diff, mate_flag,
                           th.Thresholds().priority(diff, mate_flag))


def _om(games, pos_games, status="ok"):
    item = {"uci": "a2a3", "san": "x", "games": games, "frequency": games / pos_games if pos_games else None,
            "engine_eval": None, "engine_basis": None, "engine_diff_cp_for_opponent": None}
    return item, {"db_status": status, "position_games": pos_games, "missing": [item]}


# --- 1. Klasse D: fünf getrennte Angaben ----------------------------------------------------------
def test_d_shows_relative_absolute_practice_and_both_levels_separately():
    # Philidor-Fall: 6…dxe5 110 cp besser für Schwarz als 6…Sxe5, Weiß bleibt aber +1,04
    item, om = _om(142, 148)
    a = rv.missing_move_assessment(_report(), _opp([("Nxe5", CP(219))]), "dxe5",
                                   _miss("dxe5", CP(104), 115), item, om)
    d = a["data"]
    assert d["relative_gain_cp_for_opponent"] == 115
    assert d["eval_after_for_repertoire_cp"] == 104 and d["eval_after_prepared_for_repertoire_cp"] == 219
    assert d["master_games"] == 142 and d["master_position_games"] == 148
    assert d["theoretical_risk"] == rv.P_HIGH            # relativ allein höchstens »hoch«
    assert d["practical_urgency"] == rv.P_URGENT         # sehr häufig
    assert a["priority"] == rv.P_URGENT
    for part in ("relativ: +115 cp für Schwarz gegenüber der vorbereiteten Antwort Nxe5",
                 "absolut nach dxe5: +1.04 aus Sicht von Weiß (nach Nxe5: +2.19)",
                 "Meisterpraxis: 142 von 148 Partien (95.9 %)",
                 "theoretische Gefährdung: hoch", "praktische Dringlichkeit: dringend (sehr häufig)"):
        assert part in a["text"]


def test_relative_gain_alone_is_never_urgent_when_position_stays_good():
    item, om = _om(3, 500)                               # selten gespielt
    a = rv.missing_move_assessment(_report(), _opp([("Na7", CP(212))]), "Ncxd4",
                                   _miss("Ncxd4", CP(0), 212), item, om)
    assert a["data"]["theoretical_risk"] == rv.P_HIGH
    assert a["data"]["practical_urgency"] == rv.P_NONE
    assert a["priority"] == rv.P_HIGH


def test_absolutely_bad_position_after_missing_move_is_urgent():
    item, om = _om(3, 500)
    a = rv.missing_move_assessment(_report(), _opp([("Nf6", CP(20))]), "c5",
                                   _miss("c5", CP(-170), 190), item, om)
    assert a["data"]["theoretical_risk"] == rv.P_URGENT and a["priority"] == rv.P_URGENT


def test_very_frequent_missing_move_is_urgent_even_with_favourable_position():
    item, om = _om(1438, 1577)
    a = rv.missing_move_assessment(_report(), _opp([("Bc5", CP(26))]), "d6",
                                   _miss("d6", CP(30), -4), item, om)
    assert a["data"]["theoretical_risk"] == rv.P_NONE
    assert a["data"]["practical_urgency"] == rv.P_URGENT and a["priority"] == rv.P_URGENT
    assert "theoretische Gefährdung: gering" in a["text"]


def test_frequency_levels_and_small_sample_cap():
    for games, pos, want in ((60, 100, rv.P_URGENT), (25, 100, rv.P_HIGH), (6, 100, rv.P_CHECK),
                             (2, 100, rv.P_NONE)):
        item, om = _om(games, pos)
        a = rv.missing_move_assessment(_report(), _opp([("e5", CP(30))]), "x", _miss("x", CP(30), 0), item, om)
        assert a["data"]["practical_urgency"] == want, (games, pos)
    item, om = _om(10, 12)                               # 83 %, aber nur 12 Partien
    a = rv.missing_move_assessment(_report(), _opp([("e5", CP(30))]), "x", _miss("x", CP(30), 0), item, om)
    assert a["data"]["practical_urgency"] == rv.P_CHECK and a["data"]["small_sample"]
    assert "Stichprobe zu klein" in a["text"]


def test_missing_comparison_basis_is_flagged_explicitly():
    # Datenbankzug ohne jede Engine-Bewertung
    item, om = _om(271, 534)
    a = rv.missing_move_assessment(_report(), _opp([("e6", CP(40))]), "b5", None, item, om)
    assert "relativ: keine belastbare Vergleichsbasis" in a["text"]
    assert "absolut: keine Engine-Bewertung" in a["text"]
    assert "keine Engine-Bewertung des fehlenden Zugs" in a["data"]["basis_missing"]
    # keine Meisterdatenbank abgefragt
    a = rv.missing_move_assessment(_report(db=False), _opp([("e6", CP(40))]), "c5", _miss("c5", CP(10), 30),
                                   None, None)
    assert "Meisterpraxis: keine Daten" in a["text"] and "Meisterpraxis nicht abgefragt" in a["data"]["basis_missing"]
    assert a["data"]["practical_urgency"] == rv.P_NONE
    # keine bewertete vorbereitete Antwort
    a = rv.missing_move_assessment(_report(db=False), _opp([]), "c5", _miss("c5", CP(10), None), None, None)
    assert any("kein relativer Vergleich" in n for n in a["data"]["basis_missing"])


def test_mate_for_opponent_is_mate_finding():
    item, om = _om(1, 500)
    a = rv.missing_move_assessment(_report(), _opp([("Nf6", CP(20))]), "Qh4",
                                   _miss("Qh4", ee.Evaluation.mate_in(-2), None, mate_flag=True), item, om)
    assert a["priority"] == rv.P_MATE and "Matt in 2 gegen Weiß" in a["text"]


def test_black_repertoire_perspective():
    # Schwarz-Repertoire: Weiß (Gegner) spielt den fehlenden Zug. Bewertungen sind Weiß-Sicht.
    item, om = _om(3, 500)
    a = rv.missing_move_assessment(_report(chess.BLACK), _opp([("Nc3", CP(10))]), "d4",
                                   _miss("d4", CP(180), 170), item, om)
    assert a["data"]["eval_after_for_repertoire_cp"] == -180
    assert a["data"]["theoretical_risk"] == rv.P_URGENT
    assert "relativ: +170 cp für Weiß" in a["text"] and "aus Sicht von Schwarz" in a["text"]


# --- 3. Absolute Bewertungslogik: beide Repertoirefarben, beide Seiten am Zug -----------------------
@pytest.mark.parametrize("rep_color", [chess.WHITE, chess.BLACK])
@pytest.mark.parametrize("white_cp", [-160, -60, 0, 60, 160])
def test_absolute_disadvantage_is_independent_of_side_to_move(rep_color, white_cp):
    """Bewertungen werden IMMER in Weiß-Sicht gespeichert (PovScore.white()); der Nachteil der
    Repertoirefarbe hängt daher nur von der Farbe ab, nicht davon, wer am Zug ist."""
    ab = th.AbsThresholds()
    for turn in (chess.WHITE, chess.BLACK):
        pov = chess.engine.PovScore(chess.engine.Cp(white_cp if turn == chess.WHITE else -white_cp), turn)
        ev = ee.Evaluation.from_pov(pov)
        assert ev.white.score() == white_cp
        want = -white_cp if rep_color == chess.WHITE else white_cp
        assert ab.disadvantage(ev, rep_color) == want
        prio = ab.priority(ev, rep_color)
        assert prio == (th.PRIO_URGENT if want >= 150 else th.PRIO_HIGH if want >= 100
                        else th.PRIO_CHECK if want >= 50 else th.PRIO_NONE)


def test_documented_relative_thresholds_match_the_program():
    t = th.Thresholds()
    assert (t.investigate, t.high, t.urgent) == (30, 60, 100)
    a = th.AbsThresholds()
    assert (a.investigate, a.high, a.urgent) == (50, 100, 150)


# --- 4. Wiederherstellung des Bearbeitungsstands nach Programmneustart ------------------------------
def test_revision_state_with_validation_survives_program_restart(tmp_path, monkeypatch):
    """Status, Kommentar, Kandidatenvergleich, bestätigter Vorschlag, neue Fassung, Fassungsvergleich
    (Nachweise) -> Fenster schließen -> NEUES Fenster mit demselben Datenordner öffnet den Bericht:
    Bearbeitungsstand, Nachweise und Abschlussstufen sind identisch."""
    import qt_app.main_window as mw
    from opening_trainer import revision_changes as rc
    from opening_trainer import theory_export as tx
    from tests.test_theory_rev_ui import _alapin, _ready, _select
    win, page, _client, _i = _ready(tmp_path, monkeypatch)
    al = _select(page, _alapin)
    fid = al.position_key
    page.rev_state.set_status(fid, "in_untersuchung", "Prüfung")
    page.rev_state.add_comment(fid, "5.Dxg4 gewinnt den Läufer")
    src = Path(page.report.sources[0]["path"])
    games = rc.read_games(src.read_text(encoding="utf-8"))
    idx = next(i for i, n in enumerate(rc.chapter_names(games)[1]) if n == al.chapter)
    occ = next(o for p in page.report.positions if p["position_key"] == fid for o in p["occurrences"]
               if o["kind"] == "own")
    fp = rc.chapter_fingerprint(src.read_bytes(), games, idx)
    prop = rc.new_proposal("replace_move", src.name, idx, al.chapter, occ["history_uci"],
                           {"old_uci": "g1f3", "new_uci": "d1g4", "keep_old": True}, "Referenzvergleich", fid, fp)
    rc.decide(prop, rc.CONFIRMED, "bestätigt")
    page.rev_state.proposals.append(prop)
    page.rev_state.set_status(fid, "aenderung_bestaetigt", "5.Dxg4")
    page.save_rev_state()
    out = tmp_path / "neu"
    out.mkdir()
    assert page.build_new_version(str(out)).startswith("✓")
    exp_old = tx.export_folder(page.report, tmp_path, "test", {src.name: src}, name="Ausgang")
    page.rev_state.record_validation(rv.VAL_COMPARISON, old_analysis=page.report.analysis_id, new_analysis="neu",
                                     fully_examined=True, reasons=[], open_keys=[], new_critical_keys=[])
    page.save_rev_state()
    before_state = json.loads(json.dumps(page.rev_state.to_dict()))
    before_fs = page.final_status()
    assert before_fs["changes_validated"]["state"] == rv.FS_DONE
    win.close()
    # --- Neustart: neues Fenster, gleicher Datenordner -----------------------------------------
    win2 = mw.MainWindow()
    win2._open_theory()
    page2 = win2.theory_page
    assert page2 is not page
    page2.open_report(str(exp_old["json"]))
    assert json.loads(json.dumps(page2.rev_state.to_dict())) == before_state
    assert page2.final_status() == before_fs
    assert page2.rev_state.status(fid) == "aenderung_bestaetigt"
    assert [v["kind"] for v in page2.rev_state.validations] == [rv.VAL_NEW_VERSION, rv.VAL_COMPARISON]
    assert page2.rev_state.proposals[0]["chapter_sha256"] == fp["chapter_sha256"]
    win2.close()


# --- Externe Abschlussprüfung: Hauptvariante 5.Sf3 im Alapin-Prüfpaket (zwei Rochaden) --------------
ALAPIN_FEN = "rn2kbnr/pp2pppp/8/2pq4/3P2b1/2P5/PP3PPP/RNBQKBNR w KQkq - 1 5"
NF3_PV_UCI = ("g1f3 g4f3 d1f3 d5f3 g2f3 c5d4 c3d4 b8c6 b1c3 e7e6 d4d5 e6d5 c3d5 e8c8 f1h3 c8b8 "
              "c1f4 f8d6 f4e3 d6h2 e1c1 h2d6 d5c3 d6c7 c3d5").split()


def test_castling_in_pv_is_converted_for_the_side_to_move():
    """Engine-Rohdaten (UCI e8c8 / e1c1) -> SAN: 11…O-O-O ist SCHWARZ, 15.O-O-O ist WEISS."""
    from opening_trainer.engine_analysis import _pv_san
    board = chess.Board(ALAPIN_FEN)
    san = _pv_san(board, [chess.Move.from_uci(u) for u in NF3_PV_UCI])
    assert len(san) == len(NF3_PV_UCI)                      # nichts abgeschnitten
    castles = [(i, s) for i, s in enumerate(san) if s.startswith("O-O")]
    assert castles == [(13, "O-O-O"), (20, "O-O-O")]
    b = board.copy()
    sides = []
    for i, u in enumerate(NF3_PV_UCI):
        if i in (13, 20):
            sides.append(b.turn)
        b.push_uci(u)
    assert sides == [chess.BLACK, chess.WHITE]
    assert chess.Board(ALAPIN_FEN).variation_san([chess.Move.from_uci(u) for u in NF3_PV_UCI]).count("O-O-O") == 2
    assert "11. Nxd5 O-O-O" in chess.Board(ALAPIN_FEN).variation_san([chess.Move.from_uci(u) for u in NF3_PV_UCI])
    assert "15. O-O-O" in chess.Board(ALAPIN_FEN).variation_san([chess.Move.from_uci(u) for u in NF3_PV_UCI])


def test_exported_candidate_pvs_of_the_alapin_package_replay_legally():
    """Jede exportierte Hauptvariante im Alapin-Prüfpaket ist ab der Ausgangs-FEN vollständig legal
    nachspielbar; Bearbeitungsstand und Export enthalten dieselben Zugfolgen."""
    root = Path(__file__).resolve().parents[1] / "docs/pruefpaket_alapin_restabnahme"
    doc = json.loads((root / "Theorieanalyse_Ausgangsfassung_mit_Revision/bericht.json").read_text(encoding="utf-8"))
    state = json.loads((root / "revision_state.json").read_text(encoding="utf-8"))
    cmp_ = doc["revision"]["candidate_comparisons"][0]
    assert cmp_["fen"] == ALAPIN_FEN
    for res, stored in zip(cmp_["results"], state["comparisons"][0]["results"]):
        assert res["pv_san"] == stored["pv_san"]
        b = chess.Board(cmp_["fen"])
        for s in res["pv_san"]:
            mv = b.parse_san(s)                              # ValueError bei illegalem Zug
            assert b.san(mv) == s
            b.push(mv)
        assert res["pv_san"][0] == res["san"]
    nf3 = next(r for r in cmp_["results"] if r["uci"] == "g1f3")
    replay = chess.Board(ALAPIN_FEN)
    ucis = []
    for s in nf3["pv_san"]:
        mv = replay.parse_san(s)
        ucis.append(mv.uci())
        replay.push(mv)
    assert ucis == NF3_PV_UCI
