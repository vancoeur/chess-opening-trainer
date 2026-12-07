"""Abnahme-Liste (Achim, freigegeben 2026-12-07) — Prüfungen für die 🤖-Sätze,
die noch keine eigene Prüfung hatten. Die übrigen Sätze sind in
``docs/ABNAHME_LISTE.md`` ihren vorhandenen Tests zugeordnet.

Die Prüfung mit den ECHTEN Dateien (Satz 1/2) arbeitet nur mit KOPIEN von
``~/Schach-Repertoire`` und ``opening_sides.json``; ohne diese (z. B. auf GitHub)
wird sie übersprungen."""
import os
import shutil
from datetime import date, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import chess.pgn  # noqa: E402
import pytest  # noqa: E402
from PySide6 import QtCore, QtWidgets  # noqa: E402

from opening_trainer import pgn_errors as pe  # noqa: E402
from opening_trainer.opening_sides import OpeningSides  # noqa: E402
from opening_trainer.position_schedule_store import PositionScheduleStore  # noqa: E402
from opening_trainer.repertoire_tree_store import RepertoireTreeStore  # noqa: E402
from opening_trainer.schedule_store import ScheduleStore  # noqa: E402
from opening_trainer.scheduler import Card  # noqa: E402
from opening_trainer.tree_sync import sync_auto_trees, tree_move_paths  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

REAL_REP = Path.home() / "Schach-Repertoire"
REAL_SIDES = Path.home() / "Library/Application Support/Opening Trainer/opening_sides.json"


def _sync(sources, sides=None, ps=None):
    store = RepertoireTreeStore()
    report = sync_auto_trees([str(s) for s in sources], sides or OpeningSides(), ScheduleStore(),
                             store, ps or PositionScheduleStore())
    return store, report


# --- Satz 1 + 2: echtes Repertoire, jede Eröffnung genau einmal, richtige Seite ----------

@pytest.mark.skipif(not (REAL_REP.is_dir() and REAL_SIDES.is_file()),
                    reason="nur auf Achims Mac (echtes ~/Schach-Repertoire)")
def test_s1_s2_real_repertoire_each_chapter_once_on_its_side(tmp_path):
    rep = tmp_path / "Schach-Repertoire"
    shutil.copytree(REAL_REP, rep)                       # nur KOPIEN — Originale bleiben unberührt
    sides_file = tmp_path / "opening_sides.json"
    shutil.copy2(REAL_SIDES, sides_file)
    sides = OpeningSides.load(sides_file)
    store, report = _sync([rep], sides)

    chapters = 0
    for f in sorted(rep.glob("*.pgn")):
        with f.open(encoding="utf-8-sig") as fh:
            while (g := chess.pgn.read_game(fh)) is not None:
                if g.variations:
                    chapters += 1
    trees = store.all()
    assert len(trees) == chapters                        # jedes Kapitel kommt an …
    keys = [(t.headers.get("_source"), t.name, frozenset(tree_move_paths(t))) for t in trees]
    assert len(set(keys)) == len(keys)                   # … und genau einmal
    files = {p.name for p in rep.glob("*.pgn")}
    assert {t.headers.get("_source") for t in trees} <= files   # nichts aus anderen Quellen
    for t in trees:                                      # Satz 2: Seite passt zum Dateinamen
        src = t.headers.get("_source", "")
        if src.startswith("Weiss"):
            assert t.side == "white", (src, t.name)
        elif src.startswith("Schwarz"):
            assert t.side == "black", (src, t.name)
    assert not [i for i in report.issues if i.skipped], "ein Kapitel wurde nicht gelesen"


# --- Satz 3: kaputte Stelle → Rest geladen, Datei + Kapitel genannt -----------------------

def test_s3_broken_spot_loads_the_rest_and_names_file_and_chapter(tmp_path):
    good = tmp_path / "Schwarz - Caro.pgn"
    good.write_text('[Event "Caro"]\n\n1. e4 c6 2. d4 d5 *\n\n[Event "Skandi"]\n\n1. e4 d5 *\n',
                    encoding="utf-8")
    bad = tmp_path / "Weiss - London.pgn"
    bad.write_text('[Event "London"]\n\n1. d4 d5 2. Bf4 *\n\n'
                   '[Event "Kaputt"]\n\n1. d4 Nf6 2. Bf4 (2. Ke3) e6 *\n', encoding="utf-8")
    store, report = _sync([good, bad])
    names = sorted(t.name for t in store.all())
    assert names == ["Caro", "Kaputt", "London", "Skandi"]     # alles andere vollständig da
    iss = [i for i in report.issues if i.kind == pe.ILLEGAL_MOVE]
    assert len(iss) == 1
    assert iss[0].file == "Weiss - London.pgn" and iss[0].chapter == "Kaputt"
    assert "Ke3" in pe.format_issue_de(iss[0])                   # die Meldung nennt die Stelle
    kaputt = next(t for t in store.all() if t.name == "Kaputt")
    assert ("d2d4", "g8f6", "c1f4", "e7e6") in tree_move_paths(kaputt)   # Hauptlinie ist da


# --- Satz 4: Datei von außen geändert → neue Fassung, Lernstand der übrigen bleibt --------

def test_s4_file_changed_outside_shows_new_version_and_keeps_progress(tmp_path):
    f = tmp_path / "Schwarz - Caro.pgn"
    f.write_text('[Event "Caro"]\n\n1. e4 c6 2. d4 d5 3. e5 Bf5 *\n', encoding="utf-8")
    sides = OpeningSides(); sides.set_side(f.name, "Caro", "black")
    ps = PositionScheduleStore()
    store = RepertoireTreeStore()
    sync_auto_trees([str(f)], sides, ScheduleStore(), store, ps)
    b = chess.Board(); b.push_uci("e2e4")
    kept = b.epd()                                       # Stellung nach 1.e4 (unverändert)
    ps.set_card(kept, Card(due="2030-01-01", reps=6, interval_days=40))

    f.write_text('[Event "Caro"]\n\n1. e4 c6 2. d4 d5 3. e5 c5 *\n', encoding="utf-8")   # 3…c5 statt 3…Bf5
    sync_auto_trees([str(f)], sides, ScheduleStore(), store, ps)        # = ⌘Q + neu öffnen
    caros = [t for t in store.all() if t.name == "Caro"]
    assert len(caros) == 1
    paths = tree_move_paths(caros[0])
    assert ("e2e4", "c7c6", "d2d4", "d7d5", "e4e5", "c6c5") in paths
    assert ("e2e4", "c7c6", "d2d4", "d7d5", "e4e5", "c8f5") not in paths
    assert ps.card_for(kept).reps == 6 and ps.card_for(kept).interval_days == 40


# --- Satz 7: richtig = grün, falsch = rot + richtiger Zug, nie beide Farben ----------------

def _drill_win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    from opening_trainer.repertoire_tree import RepertoireTree
    data = tmp_path / "data"; data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    monkeypatch.setattr(QtCore.QSettings, "setValue", lambda *a, **k: None)
    win = mw.MainWindow()
    tr = RepertoireTree.new("Caro", "black")
    n1 = tr.add_child(tr.root_id, "e2e4").id
    n2 = tr.add_child(n1, "c7c6").id
    tr.add_child(tr.add_child(n2, "d2d4").id, "d7d5")
    win.tree_store.add(tr)
    win._start_tree_drill(tr)
    return win


def test_s7_wrong_is_red_with_answer_never_green_at_the_same_time(tmp_path, monkeypatch):
    win = _drill_win(tmp_path, monkeypatch)
    board = win.tree_drill_board
    win._tree_drill_on_move(chess.E7, chess.E5)          # falsch (Repertoire: 1…c6)
    assert win.tree_drill_status.property("tone") == "bad"
    assert "c6" in win.tree_drill_status.text()          # zeigt den richtigen Zug
    assert board.wrong_square == chess.E5 and board.wrong_from == chess.E7      # rot
    assert not board.correct_squares and not board.solution_squares            # kein Grün dazu
    win._tree_drill_on_move(chess.C7, chess.C6)          # jetzt richtig → weiter
    assert board.wrong_square is None and board.wrong_from is None             # kein Rot mehr
    assert win.tree_drill_feedback.text().startswith("✓")


def test_s7_right_move_is_green_on_board_and_line_then_continues(tmp_path, monkeypatch):
    """Achims Entscheidung 2026-12-07 (»Brett + Zeile grün«): ein selbst richtig gespielter
    Zug bleibt kurz GRÜN stehen (Brett und Statuszeile), dann geht es weiter. Während der
    grünen Pause nimmt das Brett keine Züge an."""
    import qt_app.main_window as mw
    monkeypatch.setattr(mw, "DRILL_RIGHT_MS", 300)
    win = _drill_win(tmp_path, monkeypatch)
    board = win.tree_drill_board
    win._tree_drill_on_move(chess.C7, chess.C6)          # richtig
    assert board.correct_squares == (chess.C7, chess.C6)  # Brett grün
    assert board.solution_squares is None and board.wrong_square is None
    assert win.tree_drill_status.property("tone") == "ok"  # Zeile grün
    assert win.tree_drill_status.text().startswith("✓")
    win._tree_drill_on_move(chess.D7, chess.D5)          # während der Pause: ignoriert
    assert len(win._tree_trainer.board.move_stack) == 3  # 1.e4 c6 2.d4 — nichts weiter
    win._drill_pause_go()                                # = Pause abgelaufen (ohne Warten)
    assert board.correct_squares is None                  # weiter zur nächsten Stellung
    assert (win.tree_drill_status.property("tone") or "") == ""
    win._tree_drill_on_move(chess.D7, chess.D5)
    assert board.correct_squares == (chess.D7, chess.D5)


def test_s7_shown_move_is_blue_never_green():
    """Grün heißt nur »du hast richtig gespielt«. Was die App ZEIGT (Lernen, »Lösung
    zeigen«, Blitz-Auflösung) ist blau — so sehen gezeigt und gewusst nie gleich aus."""
    from qt_app import board_view as bv
    assert bv.SOLUTION.rgb() != bv.CORRECT.rgb()
    assert bv.SOLUTION.blue() > bv.SOLUTION.green() > bv.SOLUTION.red()   # blau
    assert bv.CORRECT.green() > bv.CORRECT.red() and bv.CORRECT.green() > bv.CORRECT.blue()  # grün
