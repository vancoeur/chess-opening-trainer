"""Vollständiges Prüfpaket des Alapin-Beispiels (Restabnahme Auftrag 6, Punkt 4) mit ECHTEM Stockfish 18
und ECHTER Lichess-Meisterdatenbank — derselbe Ablauf wie in der App (Revisionsarbeitsplatz):
Befund -> Status -> Kandidatenvergleich (Referenz) -> Vorschlag (mit Fingerabdruck) -> Bestätigung ->
neue Fassung (+ Nachweis) -> erneute Analyse -> Fassungsvergleich (+ Nachweis) -> Export mit Abschlussstufen
-> Wiederherstellung nach "Neustart" (Bearbeitungsstand neu laden, Bericht neu öffnen).
Token nur an explorer.lichess.org; nie ausgegeben. Aufruf: python3 make_alapin_package.py <Zielordner>"""
import json, shutil, sys
from pathlib import Path
import chess, chess.engine
ROOT = Path("/Users/achim/Documents/OpeningTrainer/.claude/worktrees/loving-wilson-dec808")
sys.path.insert(0, str(ROOT))
from PySide6 import QtCore
from opening_trainer import opening_db as odb, theory as th, theory_db as tdb, theory_export as tx
from opening_trainer import revision as rv, revision_changes as rc, revision_compare as rcmp
from opening_trainer.engine_config import DEFAULT_PROFILES
from opening_trainer.export_schema import check_export
from opening_trainer.pgn_tree_import import import_pgn_text
SF = ROOT / "dist/Opening Trainer.app/Contents/Frameworks/assets/engine/stockfish"
VERSION = sys.argv[2] if len(sys.argv) > 2 else "1.6.3 (Restabnahme, Arbeitsstand)"
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=False)
orig = ROOT / "docs/beispiel_revision_auftrag6/Testrepertoire_Weiss.pgn"
src = out / "Testrepertoire_Weiss.pgn"
shutil.copyfile(orig, src)
raw0 = src.read_bytes()
token = QtCore.QSettings("OpeningTrainer", "OpeningTrainer").value("lichess_token", "", type=str)
assert token, "kein Lichess-Token"
client = odb.ExplorerClient(token, min_interval_s=1.2)
settings = odb.DbSettings()
dbprof = settings.profiles()["historisch"]
dbcache = odb.DbCache.load(out / "_opening_db_cache.json")
log = []
def say(*a):
    s = " ".join(str(x) for x in a); print(s, flush=True); log.append(s)

def analyse(path: Path):
    plan = th.build_plan(import_pgn_text(path.read_text(encoding="utf-8"), "white"), chess.WHITE)
    eng = chess.engine.SimpleEngine.popen_uci(str(SF))
    try:
        rep = th.TheoryRunner(plan, eng, DEFAULT_PROFILES["theorie"], str(SF), cache=None).run()
    finally:
        eng.quit()
    rep.database = tdb.DbRunner(rep, client, dbprof, settings, cache=dbcache).run()
    rep.sources = tx.source_entries([path])
    say(f"Analyse {path.name}: {plan.total} Stellungen, Zustand {rep.state}, Datenbank {rep.database.state} {rep.database.counts()}")
    return rep

# 1. Analyse der Ausgangsfassung
rep = analyse(src)
state = rv.RevisionState()
rep.revision = state
fs = rv.build_findings(rep, state)
al = next(r for r in rep.own if r.move_san == "Nf3" and r.path.rstrip().endswith("Bg4"))
f = next(x for x in fs if x.id == al.position_key)
say("Befund:", f.priority, "Klassen", "".join(f.classes))
for r in f.rules:
    say("  -", r.cls, r.priority, r.text)
# 2. Status
state.set_status(f.id, "in_untersuchung", "Alapin 5.Sf3 prüfen")
# 3. Kandidatenvergleich unter Referenzbedingungen
pos = next(p for p in rep.positions if p["position_key"] == al.position_key)
board = th.board_for(pos, al.fen)
cands = ["g1f3", "d1g4"] + [c.move_uci for c in al.candidates if c.move_uci not in ("g1f3", "d1g4")][:1]
eng = chess.engine.SimpleEngine.popen_uci(str(SF))
try:
    cmp_ = rv.compare_candidates(eng, board, cands, rv.reference_profile(), str(SF), position_key=al.position_key)
finally:
    eng.quit()
state.comparisons.append(rv.comparison_to_json(cmp_))
say("Kandidatenvergleich (Tiefe 30, MultiPV", cmp_["multipv"], "vollständig", cmp_["complete"], "):",
    ", ".join(f"{x['san']} {x['eval'].white.score(mate_score=100000) / 100:+.2f} (T{x['depth']})" for x in cmp_["results"]))
state.add_comment(f.id, "Referenzvergleich: 5.Dxg4 gewinnt den ungedeckten Läufer g4.")
# 4. Vorschlag mit Fingerabdruck (wie die App) + Bestätigung
games = rc.read_games(src.read_text(encoding="utf-8"))
occ = next(o for o in pos["occurrences"] if o["kind"] == "own")
idx = next(i for i, n in enumerate(rc.chapter_names(games)[1]) if n == occ["chapter"])
fp = rc.chapter_fingerprint(src.read_bytes(), games, idx)
prop = rc.new_proposal("replace_move", src.name, idx, occ["chapter"], occ["history_uci"],
                       {"old_uci": "g1f3", "new_uci": "d1g4"}, "Referenzvergleich: 5.Dxg4 gewinnt eine Figur", f.id, fp)
state.proposals.append(prop)
state.set_status(f.id, "aenderung_vorgeschlagen", "5.Sf3 -> 5.Dxg4")
rc.decide(prop, rc.CONFIRMED, "Referenzvergleich eindeutig")
state.set_status(f.id, "aenderung_bestaetigt", "5.Dxg4 übernommen")
say("Vorschlag:", rc.describe(prop), "| Status", prop["status"])
# 5. Neue Fassung + Nachweis (gleiche Angaben wie die App)
res = rc.write_revised_version(src, [prop], out, chess.WHITE)
assert res["ok"], res["errors"]
state.record_validation(rv.VAL_NEW_VERSION, ok=True, file=src.name, output=Path(res["output"]).name,
                        proposal_ids=list(res["applied"]), unintended_losses=len(res["unintended_losses"]),
                        coverage_losses=len(res.get("coverage_losses", [])))
(out / "Unterschied_zur_Ausgangsfassung.md").write_text(rc.diff_markdown(res), encoding="utf-8")
say("Neue Fassung:", Path(res["output"]).name, "| Original byte-gleich:", src.read_bytes() == raw0 and res["source_unchanged"])
newsrc = Path(res["output"])
# 6. Erneute Analyse der neuen Fassung
rep2 = analyse(newsrc)
rep2.revision = rv.RevisionState()
exp_new = tx.export_folder(rep2, out, VERSION, {newsrc.name: newsrc}, name="Theorieanalyse_NeueFassung")
# 7. Fassungsvergleich + Nachweis
c = rcmp.compare_versions(rep, rep2, state)
state.record_validation(rv.VAL_COMPARISON, old_analysis=rep.analysis_id, new_analysis=rep2.analysis_id,
                        fully_examined=c["fully_examined"], reasons=list(c["examination_reasons"]),
                        open_keys=[x["position_key"] for x in c["findings_open"]],
                        new_critical_keys=[x["position_key"] for x in c["new_critical_positions"]])
(out / "Fassungsvergleich.json").write_text(json.dumps(c, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
say("Fassungsvergleich:", c["verdict"], "| behoben", len(c["findings_resolved"]), "| offen", len(c["findings_open"]),
    "| neue kritische", len(c["new_critical_positions"]))
# 8. Export der Ausgangsfassung MIT Bearbeitungsstand, bestätigter Änderung und Nachweisen
exp_old = tx.export_folder(rep, out, VERSION, {src.name: src}, name="Theorieanalyse_Ausgangsfassung_mit_Revision")
doc = json.loads(exp_old["json"].read_text(encoding="utf-8"))
say("Export Ausgangsfassung: Prüfung", exp_old["validation"] or "ok", "| Schema", doc["schema_version"])
fstat = doc["revision"]["final_status"]
for k in ("analysis_complete", "findings_processed", "changes_validated", "finally_revised"):
    say(f"  Stufe {k}: {fstat[k]['state']}", "; ".join(fstat[k].get("reasons", [])))
say("  bestätigte Änderungen:", len(doc["revision"]["confirmed_changes"]), "| Nachweise:",
    [v["kind"] for v in doc["revision"]["validations"]])
shutil.copyfile(ROOT / "opening_trainer/data/theory-export-v3.schema.json", out / "theory-export-v3.schema.json")
state_path = out / "revision_state.json"
state.save(state_path)
# 9. Wiederherstellung nach Neustart: Bearbeitungsstand aus Datei, Bericht aus JSON
st2 = rv.RevisionState.load(state_path)
rep_b = tx.load_report(exp_old["json"])
same_state = json.dumps(st2.to_dict(), sort_keys=True) == json.dumps(state.to_dict(), sort_keys=True)
same_fs = rv.final_status(rep_b, st2) == rv.final_status(rep, state)
rep_b.revision = st2
re_doc = json.loads(tx.dumps(tx.build_export(rep_b, VERSION)))
say("Wiederherstellung: Bearbeitungsstand identisch", same_state, "| Abschlussstufen identisch", same_fs,
    "| Neu-Export gültig", check_export(re_doc) == [],
    "| Revision identisch", re_doc["revision"]["final_status"] == doc["revision"]["final_status"]
    and re_doc["revision"]["validations"] == doc["revision"]["validations"]
    and re_doc["revision"]["confirmed_changes"] == doc["revision"]["confirmed_changes"])
(out / "_cache_hinweis.txt").unlink(missing_ok=True)
Path(out / "_opening_db_cache.json").unlink(missing_ok=True)
(out / "Protokoll.txt").write_text("\n".join(log) + "\n", encoding="utf-8")
print("Netzanfragen:", client.requests)
