"""Auftrag 5 — Eröffnungsdatenbank mit SIMULIERTEN API-Antworten (kein Netz):
Profile/Parameter, Statistik, Fehler/Rate Limit/Zeitüberschreitung, Cache,
Lauf über einen Bericht, Vergleich Repertoire ⇔ Meisterpraxis ⇔ Engine,
fehlende Gegnerzüge, ergänzende Analyse, Export/Wiederherstellung, Widersprüche."""
import csv
import json
import os
from datetime import date, datetime, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import pytest  # noqa: E402

from opening_trainer import export_schema as es  # noqa: E402
from opening_trainer import opening_db as odb  # noqa: E402
from opening_trainer import theory as th  # noqa: E402
from opening_trainer import theory_db as tdb  # noqa: E402
from opening_trainer import theory_export as tx  # noqa: E402
from opening_trainer.engine_config import DEFAULT_PROFILES  # noqa: E402
from opening_trainer.pgn_tree_import import import_pgn_text  # noqa: E402
from tests.test_analysis_cache import _epd  # noqa: E402
from tests.test_engine_infra import MultiPVEngine  # noqa: E402

START = chess.STARTING_FEN
PGN = '[Event "Italienisch"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 *\n\n[Event "Zug"]\n\n1. e4 e5 2. Bc4 Nc6 3. Nf3 *\n'


def _fen(*uci):
    b = chess.Board()
    for u in uci:
        b.push_uci(u)
    return b.fen()


def _resp(w, d, b, moves=(), games=()):
    return {"white": w, "draws": d, "black": b, "opening": {"eco": "C50", "name": "Italian Game"},
            "moves": [{"uci": u, "san": s, "white": mw, "draws": md, "black": mb, "averageRating": 2600,
                       "game": None, "opening": None} for u, s, mw, md, mb in moves],
            "topGames": list(games)}


GAME = {"uci": "e7e5", "id": "abc123XY", "winner": "white", "white": {"name": "Carlsen, M.", "rating": 2850},
        "black": {"name": "Caruana, F.", "rating": 2800, "title": "GM"}, "year": 2019, "month": "2019-06"}
DB = {  # nach Stellung (FEN ohne Zähler)
    " ".join(_fen("e2e4").split()[:4]): _resp(500, 300, 200, [("e7e5", "e5", 200, 150, 100), ("c7c5", "c5", 250, 100, 60),
                                                             ("e7e6", "e6", 40, 40, 30), ("a7a6", "a6", 2, 3, 1)], [GAME]),
    " ".join(_fen("e2e4", "e7e5", "g1f3").split()[:4]): _resp(300, 200, 100, [("b8c6", "Nc6", 200, 150, 60),
                                                                             ("g8f6", "Nf6", 90, 40, 30),
                                                                             ("d7d6", "d6", 5, 5, 5)]),
    " ".join(_fen("e2e4", "e7e5").split()[:4]): _resp(400, 300, 300, [("g1f3", "Nf3", 330, 250, 220),
                                                                     ("f1c4", "Bc4", 40, 30, 30),
                                                                     ("b1c3", "Nc3", 30, 20, 50)]),
}


class FakeTransport:
    def __init__(self, data=DB, fail=None):
        self.data, self.fail, self.calls = data, dict(fail or {}), []

    def __call__(self, url, headers, timeout):
        import urllib.parse
        self.calls.append((url, dict(headers)))
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
        key = " ".join(q.get("fen", "").split()[:4])
        f = self.fail.get(key)
        if f is not None:
            if callable(f):
                return f()
            if isinstance(f, list):
                return f.pop(0) if len(f) > 1 else f[0]
            return f
        body = self.data.get(key, _resp(0, 0, 0))
        return 200, "application/json", json.dumps(body).encode()


def _client(**kw):
    return odb.ExplorerClient("lip_test", transport=kw.pop("transport", FakeTransport()), min_interval_s=0,
                              sleep=lambda s: None, **kw)


MASTERS = odb.DbSettings().profiles(date(2026, 11, 29))["historisch"]


# --- Profile / Parameter -----------------------------------------------------------------------
def test_profiles_use_only_documented_parameters():
    p = odb.DbSettings().profiles(date(2026, 11, 29))
    assert p["modern"].since == "2015" and p["aktuell"].since == "2022"           # 5 Kalenderjahre inkl. 2026
    assert set(p["historisch"].params(START)) == {"fen", "moves", "topGames"}
    assert set(p["praxis"].params(START)) == {"fen", "moves", "topGames", "variant", "recentGames", "speeds", "ratings"}
    assert p["praxis"].source == "lichess" and p["praxis"].top_games <= 4
    assert all(not x.validate() for x in p.values())
    bad = odb.DbProfile("x", "masters", since="15", speeds=("blitz",), top_games=20)
    assert len(bad.validate()) == 3


def test_settings_roundtrip_and_reject_nonsense(tmp_path):
    s = odb.DbSettings(modern_since=2010, recent_years=3, freq_threshold_pct=10, min_games=50)
    s.save(tmp_path / "db.json")
    assert odb.DbSettings.load(tmp_path / "db.json") == s
    assert odb.DbSettings.from_dict({"recent_years": 0}) == odb.DbSettings()
    assert odb.DbSettings.from_dict({"practice_ratings": [1500]}) == odb.DbSettings()


def test_request_has_token_user_agent_and_host():
    t = FakeTransport()
    _client(transport=t).query(MASTERS, _fen("e2e4"))
    url, h = t.calls[0]
    assert url.startswith("https://explorer.lichess.org/masters?") and h["Authorization"] == "Bearer lip_test"
    assert "OpeningTrainer" in h["User-Agent"]


# --- Statistik --------------------------------------------------------------------------------
def test_score_formula_and_difference_total_vs_returned():
    r = _client().query(MASTERS, _fen("e2e4"))
    assert r.status == odb.ST_OK and r.total == 1000
    assert r.moves_total == 976 and len(r.moves) == 4 and not r.truncated and r.uncovered_games == 24
    assert odb.score(500, 300, 200, chess.WHITE) == pytest.approx(0.65)
    assert odb.score(500, 300, 200, chess.BLACK) == pytest.approx(0.35)
    assert odb.score(0, 0, 0, chess.WHITE) is None
    one = odb.DbProfile("eins", "masters", moves=1)
    limited = _client(transport=FakeTransport({" ".join(_fen("e2e4").split()[:4]):
                                               _resp(1000, 0, 0, [("e7e5", "e5", 600, 0, 0)])})).query(one, _fen("e2e4"))
    assert limited.moves_total == 600 and limited.total == 1000 and limited.truncated


# --- Fehler: nie »keine Meisterpraxis« ----------------------------------------------------------
@pytest.mark.parametrize("fail,kind", [
    ((429, "text/plain", b""), odb.ERR_RATE), ((500, "text/plain", b"boom"), odb.ERR_HTTP),
    ((401, "text/plain", b""), odb.ERR_AUTH), ((200, "application/json", b"{kaputt"), odb.ERR_INVALID),
    ((200, "application/json", b'{"foo": 1}'), odb.ERR_INVALID)])
def test_errors_are_failed_not_empty(fail, kind):
    key = " ".join(_fen("e2e4").split()[:4])
    r = _client(transport=FakeTransport(fail={key: fail})).query(MASTERS, _fen("e2e4"))
    assert r.status == odb.ST_FAILED and r.error.kind == kind and r.total == 0


@pytest.mark.parametrize("exc,kind", [(TimeoutError("timed out"), odb.ERR_TIMEOUT),
                                      (OSError("Network is unreachable"), odb.ERR_NETWORK)])
def test_network_errors(exc, kind):
    def boom():
        raise exc
    key = " ".join(_fen("e2e4").split()[:4])
    r = _client(transport=FakeTransport(fail={key: boom})).query(MASTERS, _fen("e2e4"))
    assert r.status == odb.ST_FAILED and r.error.kind == kind


def test_empty_result_is_its_own_state():
    r = _client().query(MASTERS, _fen("a2a3", "h7h6", "h2h3", "a7a6"))
    assert r.status == odb.ST_EMPTY and r.total == 0 and r.error is None


def test_pacing_one_request_at_a_time():
    slept = []
    clock = iter(range(0, 1000)).__next__
    c = odb.ExplorerClient("", transport=FakeTransport(), min_interval_s=1.5, sleep=slept.append, clock=lambda: 0)
    c.query(MASTERS, _fen("e2e4"))
    c.query(MASTERS, _fen("e2e4"))
    assert slept and slept[0] == pytest.approx(1.5)
    assert clock


# --- Cache ---------------------------------------------------------------------------------------
def test_cache_key_covers_all_parameters_and_sources():
    p = MASTERS.params(_fen("e2e4"))
    k = odb.cache_key("masters", p)
    assert k != odb.cache_key("lichess", p)
    assert k != odb.cache_key("masters", {**p, "since": "2015"})
    assert k != odb.cache_key("masters", {**p, "moves": 12})
    assert k != odb.cache_key("masters", {**p, "topGames": 0})
    # Zugzähler der FEN sind ohne Bedeutung für den Explorer
    p2 = {**p, "fen": p["fen"].rsplit(" ", 2)[0] + " 5 9"}
    assert k == odb.cache_key("masters", p2)


def test_cache_stores_only_success_and_marks_stale(tmp_path):
    c = odb.DbCache()
    ok = _client().query(MASTERS, _fen("e2e4"))
    assert c.put(ok)
    fail = odb.DbResult(odb.ST_FAILED, "masters", "historisch", ok.params, error=odb.DbError("http", "x", 500))
    assert not c.put(fail)
    c.save(tmp_path / "c.json")
    back = odb.DbCache.load(tmp_path / "c.json").get("masters", ok.params)
    assert back.from_cache and back.total == ok.total and back.moves == ok.moves
    old = (datetime.now().astimezone() - timedelta(days=200)).isoformat(timespec="seconds")
    from dataclasses import replace
    assert replace(back, fetched_at=old).is_stale(90) and not back.is_stale(90)


def test_damaged_cache_file_is_kept_and_ignored(tmp_path):
    (tmp_path / "c.json").write_text("{kaputt")
    assert odb.DbCache.load(tmp_path / "c.json").entries == {}
    assert any(p.name.startswith("c.json") and p.name != "c.json" for p in tmp_path.iterdir())


# --- Lauf über einen Bericht ------------------------------------------------------------------
def _report(color=chess.WHITE, text=PGN, evals=None):
    plan = th.build_plan(import_pgn_text(text, "white" if color == chess.WHITE else "black"), color)
    return th.TheoryRunner(plan, MultiPVEngine(evals or {}), DEFAULT_PROFILES["theorie"], "/sf").run()


def _db_run(rep, transport=None, cache=None, **kw):
    return tdb.DbRunner(rep, _client(transport=transport or FakeTransport()), MASTERS, odb.DbSettings(),
                        cache=cache, sleep=lambda s: None, **kw).run()


def test_runner_queries_each_unique_position_once_and_uses_cache():
    rep = _report()
    t = FakeTransport()
    cache = odb.DbCache()
    db = _db_run(rep, t, cache)
    n_pos = len(tdb.db_position_entries(rep))
    assert len(t.calls) == n_pos and db.state == tdb.DB_STATE_DONE           # Zugumstellung: 1 Abfrage
    t2 = FakeTransport()
    db2 = _db_run(rep, t2, cache)
    assert t2.calls == [] and db2.counts()["from_cache"] == n_pos
    t3 = FakeTransport()
    _db_run(rep, t3, cache, refresh="all")
    assert len(t3.calls) == n_pos


def test_runner_refreshes_only_stale_entries():
    from dataclasses import replace
    rep = _report()
    cache = odb.DbCache()
    _db_run(rep, FakeTransport(), cache)
    old = (datetime.now().astimezone() - timedelta(days=400)).isoformat(timespec="seconds")
    k0 = next(iter(cache.entries))
    cache.entries[k0]["fetched_at"] = old
    t = FakeTransport()
    _db_run(rep, t, cache, refresh="stale")
    assert len(t.calls) == 1
    assert replace(odb.result_from_dict(cache.entries[k0])).fetched_at != old


def test_rate_limit_waits_once_then_stops_and_marks_rest_not_queried():
    rep = _report()
    first = " ".join(rep.positions[1]["fen"].split()[:4])
    waits = []
    t = FakeTransport(fail={first: [(429, "text/plain", b"")]})
    db = tdb.DbRunner(rep, _client(transport=t), MASTERS, odb.DbSettings(), sleep=waits.append,
                      rate_wait_s=60).run()
    c = db.counts()
    assert waits == [60] and db.state == tdb.DB_STATE_STOPPED
    assert c[odb.ST_FAILED] == 1 and c[odb.ST_NOT_QUERIED] >= 1 and c[odb.ST_EMPTY] + c[odb.ST_OK] >= 1


def test_rate_limit_recovers_after_wait():
    rep = _report()
    first = " ".join(rep.positions[1]["fen"].split()[:4])
    body = (200, "application/json", json.dumps(DB.get(first, _resp(0, 0, 0))).encode())
    t = FakeTransport(fail={first: [(429, "text/plain", b""), body]})
    db = _db_run(rep, t)
    assert db.state == tdb.DB_STATE_DONE


def test_failed_query_is_partial_never_complete_and_never_cached():
    rep = _report()
    key = " ".join(_fen("e2e4").split()[:4])
    cache = odb.DbCache()
    db = _db_run(rep, FakeTransport(fail={key: (503, "text/plain", b"")}), cache)
    assert db.state == tdb.DB_STATE_PARTIAL and db.counts()[odb.ST_FAILED] == 1
    assert len(cache.entries) == len(tdb.db_position_entries(rep)) - 1


def test_cancel_marks_rest_not_queried():
    rep = _report()
    n = {"i": 0}
    db = _db_run(rep, on_progress=lambda i, t, k: n.update(i=i), should_cancel=lambda: n["i"] >= 2)
    assert db.state == tdb.DB_STATE_CANCELLED and db.counts()[odb.ST_NOT_QUERIED] > 0


# --- Vergleich -------------------------------------------------------------------------------------
def test_own_comparison_frequency_score_sample_and_engine():
    rep = _report(evals={_epd("e2e4", "e7e5", "g1f3"): (30, None), _epd("e2e4", "e7e5", "f1c4"): (25, None)})
    db = _db_run(rep)
    row = next(r for r in rep.own if r.move_san == "Nf3" and r.chapter == "Italienisch")
    c = tdb.own_comparison(rep, db, row)
    assert c["position_games"] == 1000 and c["repertoire"]["games"] == 800
    assert c["repertoire"]["frequency"] == pytest.approx(0.8)
    assert c["repertoire"]["score_mover"] == pytest.approx((330 + 125) / 800)
    assert c["repertoire"]["engine_eval"] is not None
    nc3 = next(a for a in c["alternatives"] if a["san"] == "Nc3")
    assert nc3["games"] == 100 and nc3["small_sample"] is False
    assert "repertoire_move_is_most_played" in c["flags"]
    assert "Seltene" not in c["note"] or "nicht automatisch" in c["note"]


def test_rare_or_unknown_repertoire_move_is_not_condemned():
    rep = _report(text='[Event "A"]\n\n1. e4 e5 2. Nc3 *\n')
    db = _db_run(rep, FakeTransport({" ".join(_fen("e2e4", "e7e5").split()[:4]):
                                    _resp(100, 0, 0, [("g1f3", "Nf3", 95, 0, 0), ("b1c3", "Nc3", 5, 0, 0)])}))
    row = next(r for r in rep.own if r.move_san == "Nc3")
    c = tdb.own_comparison(rep, db, row)
    assert c["repertoire"]["small_sample"] and "repertoire_move_small_sample" in c["flags"]
    assert not any("bad" in f or "error" in f for f in c["flags"])


def test_failed_query_gives_no_statement():
    rep = _report()
    db = _db_run(rep, FakeTransport(fail={" ".join(_fen("e2e4", "e7e5").split()[:4]): (500, "", b"")}))
    row = next(r for r in rep.own if r.move_san == "Nf3" and r.chapter == "Italienisch")
    c = tdb.own_comparison(rep, db, row)
    assert c["db_status"] == odb.ST_FAILED and "keine Aussage" in c["note"] and "repertoire" not in c


def test_opponent_missing_classification_and_engine_candidates_never_hidden():
    rep = _report(evals={_epd("e2e4", "c7c5"): (-80, None)}, text='[Event "A"]\n\n1. e4 e5 2. Nf3 *\n')
    db = _db_run(rep)
    opp = next(o for o in rep.opponent if o.path == "1.e4")
    m = {x["san"]: x for x in tdb.opponent_missing(rep, db, opp)["missing"]}
    assert "e5" not in m                                                     # im Repertoire
    assert m["c5"]["classification"] == tdb.MISS_BOTH                       # häufig + Engine-kritisch
    assert m["e6"]["classification"] == tdb.MISS_FREQUENT
    assert m["a6"]["classification"] == tdb.MISS_THIN and m["a6"]["small_sample"]
    assert all(x["note"].startswith("Untersuchungskandidat") for x in m.values())
    # Engine-Kandidat, den die Datenbank NICHT liefert, bleibt sichtbar
    engine_only = [x for x in m.values() if not x["in_database_list"]]
    assert all(x["classification"] in (tdb.MISS_ENGINE, tdb.MISS_BOTH) for x in engine_only)


def test_black_repertoire_scores_from_black_view():
    rep = _report(color=chess.BLACK, text='[Event "B"]\n\n1. e4 e5 2. Nf3 Nc6 *\n')
    db = _db_run(rep)
    row = next(r for r in rep.own if r.move_san == "Nc6")
    c = tdb.own_comparison(rep, db, row)
    assert c["repertoire"]["score_mover"] == pytest.approx((60 + 75) / 410)    # Schwarz-Sicht


def test_transposition_position_queried_once_shared_by_chapters():
    rep = _report()
    db = _db_run(rep)
    key = next(p["position_key"] for p in rep.positions if len({o["chapter"] for o in p["occurrences"]}) > 1)
    assert key in db.results
    rows = [r for r in rep.own if r.position_key == key]
    assert len({r.chapter for r in rows}) == 2
    assert all(tdb.own_comparison(rep, db, r)["position_games"] == tdb.own_comparison(rep, db, rows[0])["position_games"]
               for r in rows)


# --- Ergänzende Analyse ------------------------------------------------------------------------------
def test_supplemental_analysis_uses_root_moves_for_db_moves_outside_multipv():
    rep = _report()
    db = _db_run(rep)
    eng = MultiPVEngine({})
    before = len(rep.own), [r.loss_cp for r in rep.own]
    new = tdb.supplemental_analysis(eng, rep, db, DEFAULT_PROFILES["schnell"], "/sf")
    assert new and all(s.basis == "db_supplemental_root_moves" for s in new)
    assert any(len(c[1]) == 1 for c in eng.calls)                              # root_moves = ein Zug
    assert (len(rep.own), [r.loss_cp for r in rep.own]) == before              # Theorie unverändert
    again = tdb.supplemental_analysis(eng, rep, db, DEFAULT_PROFILES["schnell"], "/sf")
    assert again == []                                                          # schon bewertet


# --- Export / Wiederherstellung / Schema ----------------------------------------------------------------
def test_export_with_database_validates_and_restores(tmp_path):
    rep = _report()
    rep.database = _db_run(rep)
    tdb.supplemental_analysis(MultiPVEngine({}), rep, rep.database, DEFAULT_PROFILES["schnell"], "/sf")
    doc = json.loads(tx.dumps(tx.build_export(rep, "1.6.3", commit="x")))
    assert doc["schema_version"] == 3 and doc["database"]["source"] == "masters"
    assert es.check_export(doc) == []
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.Draft202012Validator(es.load_schema(3)).validate(doc)
    back = tx.report_from_export(doc)
    assert back.database.results == rep.database.results
    assert back.database.supplemental == rep.database.supplemental
    assert tx.build_export(back, "1.6.3", commit="x", exported_at=doc["metadata"]["exported_at"]) == doc
    files = {p.name for p in tx.write_csv_tables(doc, tmp_path)}
    assert {"db_positions.csv", "db_moves.csv", "db_comparisons.csv", "db_missing.csv",
            "db_reference_games.csv", "db_supplemental.csv"} <= files
    g = list(csv.DictReader(open(tmp_path / "db_reference_games.csv", encoding="utf-8-sig")))[0]
    assert g["white_name"] == "Carlsen, M." and g["event"] == "nicht verfügbar" and g["page_url"] == "nicht verfügbar"
    assert g["pgn_url"].endswith("/masters/pgn/abc123XY")


def test_export_detects_mixed_sources_and_wrong_scores():
    rep = _report()
    rep.database = _db_run(rep)
    doc = json.loads(tx.dumps(tx.build_export(rep, commit="x")))
    pos = next(p for p in doc["database"]["positions"] if p["reference_games"])
    pos["reference_games"][0]["source"] = "lichess"
    m = next(p for p in doc["database"]["positions"] if p["moves"])["moves"][0]
    m["score_white"] = 0.99
    probs = es.database_problems(doc)
    assert any("anderer Quelle" in p for p in probs) and any("Erfolgsquote" in p for p in probs)
    doc2 = json.loads(tx.dumps(tx.build_export(rep, commit="x")))
    doc2["database"]["profile"]["source"] = "lichess"
    assert any("Vermischung" in p for p in es.database_problems(doc2))


def test_failed_positions_export_without_numbers():
    rep = _report()
    rep.database = _db_run(rep, FakeTransport(fail={" ".join(_fen("e2e4").split()[:4]): (500, "", b"x")}))
    doc = json.loads(tx.dumps(tx.build_export(rep, commit="x")))
    f = next(p for p in doc["database"]["positions"] if p["status"] == "failed")
    assert f["games_total"] is None and f["moves"] == [] and f["error"]["http_status"] == 500
    assert doc["database"]["state"] == "incomplete" and es.check_export(doc) == []


# --- Widersprüchliche Engine-Ergebnisse (Punkt 0) ------------------------------------------------------
def test_conflicts_between_original_control_and_reference():
    rep = _report(evals={_epd("e2e4", "e7e5", "g1f3", "b8c6", "f1c4"): (-150, None)})
    row = next(r for r in rep.own if r.move_san == "Bc4" and r.chapter == "Italienisch")
    from dataclasses import replace
    row2 = replace(row, compare_loss_cp=40, compare_verdict="ungenau")
    conf = tdb.analysis_conflicts(row2, [])
    assert conf and conf[0]["kind"] == "priority_mismatch" and conf[0]["other"] == th.PRIO_CHECK
    ref = th.reference_analysis(MultiPVEngine({}), row2, DEFAULT_PROFILES["referenz"])
    conf2 = tdb.analysis_conflicts(row2, [ref])
    assert any("reference[0]" in c["between"] for c in conf2)
    assert row2.loss_cp == row.loss_cp                                          # nichts verändert


def test_small_samples_do_not_trigger_practice_engine_disagreement():
    big_rep = odb.score_stats(431551, 610338, 326236, chess.WHITE)        # 1.e4 in der Meisterdatenbank
    small = odb.score_stats(10, 5, 5, chess.WHITE)                          # 20 Partien, 62,5 %
    big = odb.score_stats(25000, 10000, 15000, chess.WHITE)
    assert abs(small["score"] - big_rep["score"]) < 2 * odb.diff_se(big_rep, small)
    assert abs(big["score"] - big_rep["score"]) > 2 * odb.diff_se(big_rep, big)


def test_score_variance_uses_results_one_half_zero():
    import math
    s = odb.score_stats(1, 0, 1, chess.WHITE)                               # 1 und 0
    assert s["score"] == 0.5 and s["variance"] == pytest.approx(0.25) and s["se"] == pytest.approx(math.sqrt(0.125))
    d = odb.score_stats(0, 10, 0, chess.WHITE)                              # nur Remis: keine Streuung
    assert d["score"] == 0.5 and d["variance"] == 0 and d["se"] == 0
    m = odb.score_stats(3, 2, 5, chess.BLACK)                               # Schwarz: 5 Siege, 2 Remis
    x = [1] * 5 + [0.5] * 2 + [0] * 3
    mean = sum(x) / 10
    assert m["score"] == pytest.approx(mean)
    assert m["variance"] == pytest.approx(sum((v - mean) ** 2 for v in x) / 10)
    assert m["ci95"][0] >= 0 and m["ci95"][1] <= 1
    assert odb.score_stats(0, 0, 0, chess.WHITE) is None


def test_coverage_and_unassigned_games():
    r = _client().query(MASTERS, _fen("e2e4"))
    assert r.coverage == pytest.approx(0.976) and r.uncovered_games == 24
    assert _client().query(MASTERS, _fen("a2a3", "h7h6", "h2h3", "a7a6")).coverage is None
