"""Bildschirmfotos für das Handbuchkapitel »Theorieanalyse« nach docs/handbuch/.

Nutzt die ECHTEN Ergebnisse des Beispiel-Revisionsvorgangs (docs/beispiel_revision_auftrag6:
Stockfish 18 + Lichess-Meisterdaten). Schreibt NICHTS in die App-Einstellungen: Sprache
Deutsch nur im Speicher, Wegwerf-Datenordner, kein Netz, keine Engine.

Aufruf:  QT_QPA_PLATFORM=offscreen PYTHONPATH=. python3 tools/render_theory_shots.py
"""
import os
import pathlib
import shutil
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtWidgets  # noqa: E402

QtCore.QSettings.setValue = lambda *a, **k: None    # nie echte Einstellungen überschreiben

from qt_app import i18n  # noqa: E402

_orig = i18n.set_language
i18n.set_language = lambda _l: _orig("de")          # Deutsch, ohne die Einstellung zu speichern

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "docs/handbuch"
EX = ROOT / "docs/beispiel_revision_auftrag6"
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

import qt_app.main_window as mw  # noqa: E402
import qt_app.engine as qe  # noqa: E402
from qt_app import theory_db_ui as dui  # noqa: E402
from qt_app import theory_rev_ui as rui  # noqa: E402

tmp = pathlib.Path(tempfile.mkdtemp())
data = tmp / "data"
data.mkdir()
# echter Bearbeitungsstand; die damals frei eingetippten Begründungen auf englische Notation
# (Achims Entscheidung 2026-12-01: N, B, R, Q überall) — nur in der Wegwerf-Kopie
_st = (EX / "revision_state.json").read_text(encoding="utf-8")
for _de, _en in (("5.Dxg4", "5.Qxg4"), ("5.Sf3", "5.Nf3"), ("Lg4", "Bg4")):
    _st = _st.replace(_de, _en)
(data / "revision_state.json").write_text(_st, encoding="utf-8")
mw.data_dir = lambda: data
qe._custom_stockfish = None
for n in ("information", "warning"):
    setattr(QtWidgets.QMessageBox, n, staticmethod(lambda *a, **k: QtWidgets.QMessageBox.Ok))

win = mw.MainWindow()
win._set_ui_theme("light")                              # Handbuch zeigt den hellen Standard-Look
src = tmp / "Testrepertoire_Weiss.pgn"
shutil.copy(EX / "Testrepertoire_Weiss.pgn", src)
win._add_pgn_source(str(src))
win._assign_side_for_file(src.name, "white")
win._lichess_token = "x"                                                  # nur damit Knöpfe aktiv sind
win._open_theory()
page = win.theory_page
page.refresh_selection()
page.open_report(str(EX / "Theorieanalyse_Revision_Ausgangsfassung" / "bericht.json"))
win.show()
win.resize(1440, 900)
side_scroll = next(s for s in page.findChildren(QtWidgets.QScrollArea) if s is not page._page_scroll)


def settle():
    for _ in range(5):
        app.processEvents()
    # Bewertungsbalken rechnen im Hintergrund — warten, bis Stockfish fertig ist (max. 8 s).
    import time
    svc = win.eval_service
    end = time.monotonic() + 8.0
    while time.monotonic() < end:
        app.processEvents()
        pending = any(p._timer.isActive() for p in svc._panels if hasattr(p, "_timer"))
        if not pending and not svc._busy and svc._wanted is None:
            break
        time.sleep(0.05)
    for _ in range(3):
        app.processEvents()


def shot(name, widget=None):
    settle()
    from qt_app.ui_audit import text_overflows
    for prob in text_overflows(widget or win):
        print("  ÜBERLAUF:", prob)
    (widget or win).grab().save(str(OUT / f"{name}.png"))
    print("shot:", name)


def table():                                       # Reiter »Befunde«: Tabelle mit Brett
    page.tabs.setCurrentIndex(1)
    settle()


def select(pred):
    for r, obj in page.result_rows():
        if obj is not None and pred(obj):
            page.table.selectRow(r)
            page.table.scrollToItem(page.table.item(r, 0))
            return obj
    raise SystemExit("Zeile nicht gefunden")


def scroll_page(px):
    settle()
    page._page_scroll.verticalScrollBar().setValue(px)


def show_detail_from(text_start):
    """Rechten Detailbereich so scrollen, dass der Abschnitt mit ``text_start`` oben steht."""
    settle()
    lines = page.detail.text().split("\n")
    idx = next((i for i, ln in enumerate(lines) if ln.startswith(text_start)), 0)
    fm = page.detail.fontMetrics()
    y = page.detail.y() + idx * fm.lineSpacing()
    side_scroll.verticalScrollBar().setValue(max(0, y - 10))


def detail_image(name, start, stop=None, max_lines=34):
    """Ausschnitt des Detailtextes (genau der Text der App) in lesbarer Breite."""
    settle()
    lines = page.detail.text().split("\n")
    i = next((k for k, ln in enumerate(lines) if ln.startswith(start)), 0)
    j = next((k for k, ln in enumerate(lines[i + 1:], i + 1) if stop and ln.startswith(stop)), len(lines))
    lab = QtWidgets.QLabel("\n".join(lines[i:j][:max_lines]))
    lab.setWordWrap(True)
    lab.setFont(page.detail.font())
    lab.setStyleSheet("QLabel { background: white; color: #23241f; padding: 14px; border: 1px solid #cfd8dc; }")
    lab.setFixedWidth(820)
    lab.adjustSize()
    lab.resize(820, lab.heightForWidth(820))                 # keine halbe letzte Zeile
    lab.grab().save(str(OUT / f"{name}.png"))
    print("shot:", name)


alapin = lambda o: getattr(o, "move_san", "") == "Nf3" and "Bg4" in o.path   # noqa: E731

page.depth.setCurrentIndex(1)                              # der Beispielbericht prüfte ganze Linien

# 1. Überblick: die drei Schritte (① ② erledigt, ③ als Nächstes)
page.view.setCurrentIndex(page.view.findData("own"))
page.sel_box.setVisible(False)
page._sync_s1()
scroll_page(0)
shot("20_theorie_schritte")

# 2. Ergebnisse der Engine-Analyse: eigene Züge, Alapin-Fund gewählt
page.view.setCurrentIndex(page.view.findData("own"))
table()
page.sort_by(0, descending=True)
select(alapin)
settle()
shot("21_theorie_eigene_zuege")
detail_image("21b_detail_eigener_zug", "Kapitel:", "— Revision")

# 3. Meisterpraxis: Stellung nach 1.e4 c5 2.c3
page.view.setCurrentIndex(page.view.findData(dui.VIEW_DB))
page.min_prio.setCurrentIndex(page.min_prio.findData(-1))      # Meisterzeilen haben keine Priorität
page.fill_table()
select(lambda o: o.path == "1.e4 1…c5 2.c3")
settle()
show_detail_from("— Datenbank")
shot("22_theorie_meisterpraxis")
detail_image("22b_detail_meisterpraxis", "— Datenbank", "Referenzpartien:", 30)

page.min_prio.setCurrentIndex(page.min_prio.findData(2))       # zurück zur Voreinstellung

# »Befunde öffnen«: die geführte Durchsicht
page.open_flow()
shot("23a_theorie_durchgehen")

# 4. Revision: Befund, Begründungen, Status, Kandidatenvergleich
table()
page.view.setCurrentIndex(page.view.findData(rui.VIEW_REV))
select(alapin)
settle()
show_detail_from("— Revision")
shot("23_theorie_revision")
detail_image("23b_detail_revision", "— Revision", "— Datenbank", 30)

# 5. Menü »Gewählte Stellung …«
page.pos_menu.popup(QtCore.QPoint(0, 0))
shot("24_theorie_menue", page.pos_menu)
page.pos_menu.hide()

# 6. Kandidaten vergleichen (Auswahldialog)
page.compare_candidates_dialog()
dlg = page._cmp_dialog[0]
dlg.resize(640, 380)
shot("25_theorie_kandidaten", dlg)
dlg.reject()

# 7. Änderung vorschlagen (Dialog)
page.propose_change_dialog()
d = page._prop_dialog
d[2].setText("Qxg4")
d[7].setText("5.Qxg4 gewinnt den ungedeckten Läufer")
d[0].resize(620, 380)
shot("26_theorie_vorschlag", d[0])
d[0].reject()

# 8. Vorschläge & neue Fassung
page.proposals_dialog()
pd = page._props_dialog
pd[0].resize(860, 260)
pd[1].setCurrentRow(0)
shot("27_theorie_vorschlaege", pd[0])
pd[0].reject()
print("Fertig ->", OUT)
