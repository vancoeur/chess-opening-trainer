"""Rendert die Screenshots fürs Bedienungshandbuch nach docs/handbuch/.

Lädt ein kleines Beispiel-Repertoire (Caro-Kann, deutsch), seedet etwas
Trainingshistorie und fotografiert jede wichtige Seite offscreen.

Aufruf:  QT_QPA_PLATFORM=offscreen PYTHONPATH=. python3 tools/render_manual_shots.py
"""
import os, tempfile, pathlib, chess
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtWidgets

# NIE Achims echte Einstellungen (Sprache/Erscheinungsbild/Brett) überschreiben.
QtCore.QSettings.setValue = lambda *a, **k: None

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "docs/handbuch"
OUT.mkdir(parents=True, exist_ok=True)

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import qt_app.main_window as mw
# Kein Hinweisfenster darf das Skript anhalten; der Blitz zeigt hier auch ungelernte Stellungen.
for _n in ("information", "warning"):
    setattr(QtWidgets.QMessageBox, _n, staticmethod(lambda *a, **k: QtWidgets.QMessageBox.Ok))
import opening_trainer.tree_session as ts
_pool = ts.blitz_pool
ts.blitz_pool = lambda white, black, schedule=None: _pool(white, black)
tmp = pathlib.Path(tempfile.mkdtemp()); data = tmp / "data"; data.mkdir()
mw.data_dir = lambda: data
win = mw.MainWindow(); win._set_language("de")
win._set_ui_theme("light")          # Handbuch zeigt den hellen Standard-Look
win.resize(1120, 720)
win.show()

# Erst-Einstieg (noch KEIN Repertoire geladen) — Willkommens-Karte.
win._go_home()
for _ in range(5):
    app.processEvents()
win.grab().save(str(OUT / "00_willkommen.png")); print("shot: 00_willkommen")

pgn = '''[Event "x"]
[ChapterName "B18 · Caro-Kann: Klassisch"]

1. e4 c6 2. d4 d5 3. Nc3 dxe4 4. Nxe4 Bf5 5. Ng3 Bg6 *

[Event "x"]
[ChapterName "B12 · Caro-Kann: Vorstoss"]

1. e4 c6 2. d4 d5 3. e5 Bf5 4. Nf3 e6 *

[Event "x"]
[ChapterName "B10 · Caro-Kann: Zwei Springer"]

1. e4 c6 2. Nc3 d5 3. Nf3 *

[Event "x"]
[ChapterName "B01 · Skandinavisch"]

1. e4 d5 2. exd5 Qxd5 3. Nc3 Qa5 *
'''
f = tmp / "Schwarz Caro.pgn"; f.write_text(pgn, encoding="utf-8")
win._add_pgn_source(str(f)); win._auto_fill_sides_by_filename()


def fen(ucis):
    b = chess.Board()
    for u in ucis:
        b.push(chess.Move.from_uci(u))
    return b.fen()


def ev(ucis, exp, pl, ok):
    win.stats_store.add_event(source_name="s", line_name="l", fen_before=fen(ucis),
                              expected_san=exp, played_san=pl, correct=ok)


for _ in range(3):
    ev(["e2e4", "c7c6", "d2d4", "d7d5", "b1c3"], "dxe4", "dxe4", True)
ev(["e2e4", "c7c6", "d2d4", "d7d5", "b1c3"], "dxe4", "Nf6", False)
ev(["e2e4", "d7d5", "e4d5"], "Qxd5", "Qxd5", True)

win.resize(1120, 720)


def _wait_for_eval(timeout_s=8.0):
    """Bewertungsbalken rechnen im Hintergrund — warten, bis Stockfish fertig ist,
    sonst zeigt das Bild nur den grauen Platzhalter."""
    import time
    svc = win.eval_service
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        app.processEvents()
        pending = any(p._timer.isActive() for p in svc._panels if hasattr(p, "_timer"))
        if not pending and not svc._busy and svc._wanted is None:
            break
        time.sleep(0.05)


def shot(name):
    for _ in range(5):                  # Fenster erst fertig aufbauen lassen, dann fotografieren
        app.processEvents()
    _wait_for_eval()
    for _ in range(3):
        app.processEvents()
    from qt_app.ui_audit import text_overflows
    for p in text_overflows(win):
        print("  ÜBERLAUF:", p)
    win.grab().save(str(OUT / f"{name}.png")); print("shot:", name)


win._go_home(); shot("01_start")
win._open_due_overview(); shot("02_heute_faellig")
win.drill_learn_check.setChecked(True); win._start_due_session(); shot("03_uebe_learn")
win.drill_learn_check.setChecked(False); win._start_due_session(); shot("04_uebe_abfrage")
win._open_repertoire_tree(); win.reptree_tree.activate_group(0); shot("05_repertoire_baum")
win._open_editor(); shot("06_editor")
win._open_tuv(); shot("07_pruefung")
# Partien: zwei ERFUNDENE Beispielpartien (nie Achims echte Partien-Datei lesen).
games = tmp / "Beispielpartien.pgn"
games.write_text('''[White "Gegner1"]
[Black "Achim"]
[Result "0-1"]

1. e4 c6 2. d4 d5 3. Nc3 dxe4 4. Nxe4 Bf5 5. Ng3 Bg6 6. h4 h6 0-1

[White "Gegner2"]
[Black "Achim"]
[Result "1-0"]

1. e4 c6 2. d4 d5 3. Nc3 Nf6 4. e5 Nfd7 5. e6 fxe6 1-0
''', encoding="utf-8")
_real_value = win._eval_settings.value
win._eval_settings.value = lambda k, d=None, **kw: "" if k == "games_pgn_path" else _real_value(k, d, **kw)
win._player_name = "Achim"; win._load_games_from_path(str(games), interactive=False)
win._open_game_review(); shot("08_partien")
win._open_progress(); shot("09_fortschritt")
win._open_stats(); shot("10_trefferquote")
win._open_library(); shot("11_bibliothek")
win._go_home()
win._start_blitz_session()              # Blitz-Sprint zeigen …
win._blitz_score = 7; win._blitz_remaining = 42; win._blitz_update_labels()
shot("12_blitz")
win._blitz_stop()

# README-Titelbilder: Repertoire-Baum, erste Variante aufgeklappt, Deutsch + Englisch.
from qt_app import i18n
for lang in ("de", "en"):
    i18n.set_language(lang)
    win._apply_language_live()
    win.resize(1400, 720)
    win._open_repertoire_tree(); win.reptree_tree.activate_group(0)
    shot("../screen-" + lang)           # -> docs/screen-de.png / docs/screen-en.png
print("Fertig ->", OUT)
