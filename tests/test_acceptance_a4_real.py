"""Abschnitt 1 von Auftrag 4: praktische Abnahme der Theorieanalyse (Auftrag 3) mit
ECHTEM Stockfish 18 an einem überschaubaren Testrepertoire und getrenntem Datenordner.
Geprüft: vollständiger Lauf, Sofort-Abbruch, Wiederaufnahme, Fortschritt,
Sperre fehlerhafter PGN, Gleichheit frische Analyse ⇔ Cache."""
import os
import threading
import time
from dataclasses import replace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import chess.engine  # noqa: E402
import pytest  # noqa: E402

from opening_trainer import pgn_errors  # noqa: E402
from opening_trainer import theory as th  # noqa: E402
from opening_trainer.analysis_cache import AnalysisCache  # noqa: E402
from opening_trainer.engine_config import DEFAULT_PROFILES  # noqa: E402
from opening_trainer.pgn_tree_import import import_pgn_text  # noqa: E402
from qt_app.paths import bundled_stockfish  # noqa: E402

SF = bundled_stockfish()
pytestmark = pytest.mark.skipif(SF is None, reason="keine mitgelieferte Stockfish-Datei")
PROF = replace(DEFAULT_PROFILES["theorie"], depth=12, multipv=3, threads=1, hash_mb=32)

# Kleines Testrepertoire: verschachtelte Varianten, Zugumstellung, Matt, Figureneinsteller.
REP = ('[Event "Italienisch"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 (3. Bb5 a6 4. Ba4) 3... Bc5 '
       '(3... Nf6 4. Ng5 d5 5. exd5 Na5) 4. c3 Nf6 5. d4 *\n\n'
       '[Event "Zugumstellung"]\n\n1. e4 e5 2. Bc4 Nc6 3. Nf3 Bc5 4. c3 *\n\n'
       '[Event "Alapin"]\n\n1. e4 c5 2. c3 d5 3. exd5 Qxd5 4. d4 Bg4 5. Nf3 *\n\n'
       '[Event "Schäfermatt"]\n\n1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7# *\n')


@pytest.fixture
def engine():
    eng = chess.engine.SimpleEngine.popen_uci(str(SF))
    yield eng
    eng.quit()


def _plan():
    return th.build_plan(import_pgn_text(REP, "white"), chess.WHITE)


def _comparable(rep):
    """Bericht ohne Lauf-Kenngrößen (Zeit, Cache-Zähler, IDs) — nur Ergebnisse."""
    d = th.report_to_dict(rep)
    for k in ("progress", "analysis_id", "started_at", "finished_at"):
        d.pop(k, None)
    for pos in d.get("positions", []):
        pos.pop("from_cache", None)                     # Herkunft darf sich unterscheiden, Ergebnis nicht
    return d


def test_full_run_then_cache_gives_identical_results(engine, tmp_path):
    plan = _plan()
    cache_file = tmp_path / "analysis_cache.json"
    cache = AnalysisCache()
    seen = []
    rep1 = th.TheoryRunner(plan, engine, PROF, str(SF), cache=cache,
                           on_progress=lambda p: seen.append((p.done, p.incomplete, p.remaining))).run()
    assert rep1.state == th.STATE_DONE and rep1.progress.done == plan.total
    assert rep1.progress.from_cache == 0 and rep1.progress.remaining == 0
    # Fortschritt: streng steigend, Summe stimmt immer
    assert [s[0] for s in seen] == list(range(1, plan.total + 1))
    assert all(d + i + r == plan.total for d, i, r in seen)
    cache.save(cache_file)
    # zweiter Lauf mit GELADENEM Cache (wie nach Neustart der App)
    rep2 = th.TheoryRunner(plan, engine, PROF, str(SF), cache=AnalysisCache.load(cache_file)).run()
    assert rep2.progress.from_cache == plan.total
    assert _comparable(rep1) == _comparable(rep2)


def test_cancel_is_immediate_and_resume_completes(engine, tmp_path):
    plan = _plan()
    cache = AnalysisCache()
    deep = replace(DEFAULT_PROFILES["tiefe"], threads=1, hash_mb=32)
    flag = {"c": False}
    threading.Timer(1.5, lambda: flag.update(c=True)).start()
    t0 = time.monotonic()
    rep = th.TheoryRunner(plan, engine, deep, str(SF), cache=cache, should_cancel=lambda: flag["c"]).run()
    took = time.monotonic() - t0
    assert rep.state == th.STATE_CANCELLED and took < 4.0
    assert rep.progress.remaining > 0
    done_before = rep.progress.done
    # Wiederaufnahme mit dem flachen Profil: alles fertig, nichts doppelt gezählt
    rep2 = th.TheoryRunner(plan, engine, PROF, str(SF), cache=cache).run()
    assert rep2.state == th.STATE_DONE and rep2.progress.done == plan.total
    assert done_before < plan.total


def test_resume_after_cancel_reuses_finished_positions(engine):
    plan = _plan()
    cache = AnalysisCache()
    state = {"n": 0}
    rep = th.TheoryRunner(plan, engine, PROF, str(SF), cache=cache,
                          on_progress=lambda p: state.update(n=p.done),
                          should_cancel=lambda: state["n"] >= 5).run()
    assert rep.state == th.STATE_CANCELLED and rep.progress.done == 5
    rep2 = th.TheoryRunner(plan, engine, PROF, str(SF), cache=cache).run()
    assert rep2.state == th.STATE_DONE and rep2.progress.from_cache >= 5


def test_faulty_pgn_is_blocked_strictly():
    issues = []
    bad = '[Event "Kaputt"]\n\n1. e4 e5 (1... c5 2. Ke3) 2. Nf3 *\n'
    import_pgn_text(bad, "white", source_name="kaputt.pgn", issues=issues)
    status = pgn_errors.theory_release(issues, ["kaputt.pgn"], strict=True)
    assert status and not status[0].released
