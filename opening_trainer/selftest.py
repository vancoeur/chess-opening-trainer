"""Selbsttest des GEBAUTEN Programms ohne Oberfläche (Auftrag 6, Abschnitt 1).

Aufruf:  "Opening Trainer.app/Contents/MacOS/Opening Trainer" --selftest <Ausgabeordner>

Prüft im echten App-Paket (gebündeltes Python, Zertifikate, Stockfish):
1. Netzwerk/TLS: Meisterdatenbank-Abfrage (1.e4),
2. Abruf einer vollständigen Referenzpartie (PGN),
3. kleine Theorieanalyse mit dem mitgelieferten Stockfish,
4. Datenbanklauf mit persistentem Cache; zweiter Lauf vollständig aus dem Cache,
5. Export (JSON/CSV/PGN) inkl. Schema- und Konsistenzprüfung, Wiederherstellung.
Schreibt NUR in den Ausgabeordner; Benutzerdaten und PGN-Quellen bleiben unberührt.
Der Lichess-Token wird aus den App-Einstellungen gelesen und nie ausgegeben.
"""
from __future__ import annotations

import json
import sys
import time
import traceback
from pathlib import Path

MINI_PGN = ('[Event "Selbsttest Alapin"]\n\n1. e4 c5 2. c3 d5 3. exd5 Qxd5 4. d4 Nf6 '
            '(4... Bg4 5. Nf3) 5. Nf3 e6 *\n')


def _token() -> str:
    try:
        from PySide6 import QtCore
        return QtCore.QSettings("OpeningTrainer", "OpeningTrainer").value("lichess_token", "", type=str) or ""
    except Exception:  # noqa: BLE001
        return ""


def run_selftest(out_dir) -> dict:
    import chess
    import chess.engine

    from opening_trainer import opening_db as odb
    from opening_trainer import theory as th
    from opening_trainer import theory_db as tdb
    from opening_trainer import theory_export as tx
    from opening_trainer.engine_config import DEFAULT_PROFILES
    from opening_trainer.export_schema import check_export
    from opening_trainer.pgn_tree_import import import_pgn_text

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    res: dict = {"frozen": bool(getattr(sys, "frozen", False)), "commit": tx.git_commit(),
                 "steps": [], "ok": False}

    def step(name, ok, **info):
        res["steps"].append({"step": name, "ok": bool(ok), **info})
        if not ok:
            raise RuntimeError(f"Schritt fehlgeschlagen: {name}")

    t0 = time.time()
    try:
        token = _token()
        step("token_vorhanden", True, present=bool(token))
        client = odb.ExplorerClient(token, min_interval_s=1.2)
        prof = odb.DbSettings().profiles()["historisch"]
        b = chess.Board()
        b.push_uci("e2e4")
        r = client.query(prof, b.fen())
        step("meisterabfrage_1e4", r.status == odb.ST_OK and r.total > 0, status=r.status, games=r.total,
             error=None if r.error is None else r.error.message)
        gid = r.top_games[0].id if r.top_games else None
        pgn, err = client.pgn(gid) if gid else (None, None)
        step("referenzpartie_pgn", bool(pgn and "[Event " in pgn), game_id=gid,
             event=next((ln for ln in (pgn or "").splitlines() if ln.startswith("[Event ")), None),
             error=None if err is None else err.message)

        from qt_app.paths import bundled_stockfish
        sf = bundled_stockfish()
        step("stockfish_gefunden", sf is not None, path=str(sf))
        eng = chess.engine.SimpleEngine.popen_uci(str(sf))
        try:
            from dataclasses import replace
            prof_e = replace(DEFAULT_PROFILES["theorie"], depth=10, threads=1, hash_mb=32)
            plan = th.build_plan(import_pgn_text(MINI_PGN, "white"), chess.WHITE)
            rep = th.TheoryRunner(plan, eng, prof_e, str(sf)).run()
            step("theorieanalyse", rep.state == th.STATE_DONE, positions=plan.total)
        finally:
            eng.quit()

        cache_path = out / "opening_db_cache.json"
        cache = odb.DbCache.load(cache_path)
        db1 = tdb.DbRunner(rep, client, prof, odb.DbSettings(), cache=cache,
                           on_save=lambda: cache.save(cache_path)).run()
        n1 = client.requests
        step("datenbanklauf", db1.state == tdb.DB_STATE_DONE, counts=db1.counts())
        cache2 = odb.DbCache.load(cache_path)
        db2 = tdb.DbRunner(rep, client, prof, odb.DbSettings(), cache=cache2).run()
        step("cache_zweiter_lauf", client.requests == n1 and db2.counts()["from_cache"] == len(db2.results),
             new_requests=client.requests - n1, from_cache=db2.counts()["from_cache"])
        rep.database = db1

        src = out / "Selbsttest.pgn"
        src.write_text(MINI_PGN, encoding="utf-8")
        rep.sources = tx.source_entries([src])
        exp = tx.export_folder(rep, out, "selftest", {src.name: src}, name="Export")
        step("export_pruefung", exp["validation"] == [], problems=exp["validation"][:5],
             pgn_identical=[c["identical"] for c in exp["pgn_checks"]])
        back = tx.load_report(exp["json"])
        doc2 = tx.build_export(back, "selftest")
        step("wiederherstellung", back.own == rep.own and back.database.results == rep.database.results
             and check_export(json.loads(tx.dumps(doc2))) == [])

        # Auftrag 6: Revision im gebauten Programm
        from opening_trainer import revision as rv
        from opening_trainer import revision_changes as rc
        from opening_trainer import revision_compare as rcmp
        state = rv.RevisionState()
        rep.revision = state
        fs = rv.build_findings(rep, state)
        al = next(r for r in rep.own if r.move_san == "Nf3" and "Bg4" in r.path)
        f = next(x for x in fs if x.id == al.position_key)
        step("revision_befund", "B" in f.classes and rv.PRIORITY_RANK[f.priority] >= rv.PRIORITY_RANK[rv.P_HIGH],
             classes="".join(f.classes), priority=f.priority)
        state.set_status(f.id, "in_untersuchung", "Selbsttest")
        eng = chess.engine.SimpleEngine.popen_uci(str(sf))
        try:
            pos = next(p for p in rep.positions if p["position_key"] == al.position_key)
            prof_c = replace(rv.reference_profile(), depth=12, hash_mb=32)
            cmp_ = rv.compare_candidates(eng, th.board_for(pos, al.fen), ["g1f3", "d1g4"], prof_c, str(sf),
                                         position_key=al.position_key)
        finally:
            eng.quit()
        state.comparisons.append(rv.comparison_to_json(cmp_))
        step("kandidatenvergleich", cmp_["complete"] and cmp_["multipv"] == 2,
             results={x["san"]: x["eval"].white.score(mate_score=100000) for x in cmp_["results"]})
        occ = next(o for o in pos["occurrences"] if o["kind"] == "own")
        # wie die App: Vorschlag mit Fingerabdruck von Quelldatei und Kapitel
        fp = rc.chapter_fingerprint(src.read_bytes(), rc.read_games(src.read_text(encoding="utf-8")), 0)
        raw = src.read_bytes()
        weg = rc.new_proposal("replace_move", src.name, 0, occ["chapter"], occ["history_uci"],
                              {"old_uci": "g1f3", "new_uci": "d1g4"}, "Selbsttest", f.id, fp)
        rc.decide(weg, rc.CONFIRMED)
        refused = rc.write_revised_version(src, [weg], out, chess.WHITE)
        step("loeschen_gesperrt", not refused["ok"] and src.read_bytes() == raw
             and "abgeschaltet" in json.dumps(refused, ensure_ascii=False, default=str))
        prop = rc.new_proposal("replace_move", src.name, 0, occ["chapter"], occ["history_uci"],
                               {"old_uci": "g1f3", "new_uci": "d1g4", "keep_old": True}, "Selbsttest", f.id, fp)
        rc.decide(prop, rc.CONFIRMED)
        state.proposals.append(prop)
        nv = rc.write_revised_version(src, [prop], out, chess.WHITE)
        step("neue_fassung", nv["ok"] and nv["source_unchanged"] and src.read_bytes() == raw
             and not nv["removed_lines"],
             output=nv.get("output"), removed=[x["san"] for x in nv["removed_lines"]])
        exp3 = tx.export_folder(rep, out, "selftest", {src.name: src}, name="Export_Revision")
        doc3 = json.loads(exp3["json"].read_text(encoding="utf-8"))
        step("export_v3", exp3["validation"] == [] and doc3["schema_version"] == 3
             and exp3["markdown"].exists(), problems=exp3["validation"][:5])
        eng = chess.engine.SimpleEngine.popen_uci(str(sf))
        try:
            newsrc = Path(nv["output"])
            plan2 = th.build_plan(import_pgn_text(newsrc.read_text(encoding="utf-8"), "white"), chess.WHITE)
            rep2 = th.TheoryRunner(plan2, eng, prof_e, str(sf)).run()
        finally:
            eng.quit()
        rep2.database = tdb.DbRunner(rep2, client, prof, odb.DbSettings(), cache=cache2).run()
        c = rcmp.compare_versions(rep, rep2, state)
        step("fassungsvergleich", c["fully_examined"], verdict=c["verdict"],
             resolved=[x["position_key"] for x in c["findings_resolved"]])
        res["ok"] = True
    except Exception as exc:  # noqa: BLE001
        res["error"] = f"{type(exc).__name__}: {exc}"
        res["trace"] = traceback.format_exc()[-2000:]
    res["seconds"] = round(time.time() - t0, 1)
    (out / "selftest.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


def main(argv) -> int:
    out = argv[argv.index("--selftest") + 1] if len(argv) > argv.index("--selftest") + 1 else "selftest_out"
    res = run_selftest(out)
    print(json.dumps({k: v for k, v in res.items() if k != "trace"}, ensure_ascii=False, indent=1))
    return 0 if res["ok"] else 1
