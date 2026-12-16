"""Theorieanalyse-Seite, Auftrag 4: Kriterium relativ/absolut, Kapitelübersicht,
Export (JSON/CSV/PGN), Speichern/Öffnen ohne Überschreiben, Prüfschwellen,
Referenzanalyse — Ersatz-Engine, Wegwerf-Datenordner."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
from PySide6 import QtCore, QtWidgets  # noqa: E402

from opening_trainer import theory as th  # noqa: E402
from qt_app import theory_page as tp  # noqa: E402
from tests.test_analysis_cache import _epd  # noqa: E402
from tests.test_theory_ui import _wait, _win  # noqa: E402

ALAPIN = ("e2e4", "c7c5", "c2c3", "d7d5", "e4d5", "d8d5", "d2d4", "c8g4")
PGN = ('[Event "Italienisch"]\n\n1. e4 {Zentrum} e5 2. Nf3 Nc6 3. Bc4 (3. Bb5 a6) 3... Bc5 $1 4. c3 *\n\n'
       '[Event "Alapin"]\n\n1. e4 c5 2. c3 d5 3. exd5 Qxd5 4. d4 Bg4 5. Nf3 *\n')
EVALS = {_epd(*ALAPIN, "d1g4"): (451, None), _epd(*ALAPIN, "g1f3"): (-17, None),
         _epd("e2e4", "e7e5", "g1f3", "b8c6", "f1b5"): (-130, None),
         _epd("e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5", "c2c3", "g8f6"): (-200, None)}


def _ran(tmp_path, monkeypatch):
    from tests.test_engine_infra import MultiPVEngine
    win, page, eng = _win(tmp_path, monkeypatch, text=PGN, name="Weiss.pgn", engine=MultiPVEngine(EVALS))
    infos = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "information",
                        staticmethod(lambda _p, _t, text, *a, **k: infos.append(text) or QtWidgets.QMessageBox.Ok))
    page.start()
    _wait(page)
    return win, page, eng, infos


def _select(page, pred):
    for r, obj in page.result_rows():
        if obj is not None and pred(obj):
            page.table.selectRow(r)
            return obj
    raise AssertionError("Zeile nicht gefunden")


def test_metadata_sources_recorded_at_start(tmp_path, monkeypatch):
    win, page, _e, _i = _ran(tmp_path, monkeypatch)
    src = page.report.sources
    assert src and src[0]["file"] == "Weiss.pgn" and len(src[0]["sha256"]) == 64
    assert page.report.pgn_validation["released"] is True


def test_criterion_switches_between_relative_and_absolute(tmp_path, monkeypatch):
    win, page, _e, _i = _ran(tmp_path, monkeypatch)
    urgent = th.PRIO_RANK[th.PRIO_URGENT]
    # Variantenenden haben nur die absolute Priorität (Schwarz' bestes ...Nf6 = -2.00 für Weiß)
    page.view.setCurrentIndex(page.view.findData(tp.VIEW_END))
    page.min_prio.setCurrentIndex(page.min_prio.findData(urgent))
    page.criterion.setCurrentIndex(page.criterion.findData(tp.CRIT_REL))
    assert page.result_rows() == []
    page.criterion.setCurrentIndex(page.criterion.findData(tp.CRIT_ABS))
    assert len(page.result_rows()) >= 1
    # Eigene Züge: Nf3 (Alapin) ist relativ dringend, absolut unauffällig (-0.17)
    page.view.setCurrentIndex(page.view.findData(tp.VIEW_OWN))
    page.criterion.setCurrentIndex(page.criterion.findData(tp.CRIT_REL))
    rel = {(o.chapter, o.move_san) for o in _objs(page)}
    page.criterion.setCurrentIndex(page.criterion.findData(tp.CRIT_ABS))
    ab = {(o.chapter, o.move_san) for o in _objs(page)}
    assert ("Alapin", "Nf3") in rel and ("Alapin", "Nf3") not in ab
    page.criterion.setCurrentIndex(page.criterion.findData(tp.CRIT_MAX))
    assert rel | ab <= {(o.chapter, o.move_san) for o in _objs(page)}
    # die Spalte »Wichtigkeit« folgt dem gewählten Maßstab; beide Qualitäten stehen in den Details
    page.criterion.setCurrentIndex(page.criterion.findData(tp.CRIT_REL))
    r, o = next((r, o) for r, o in page.result_rows() if (o.chapter, o.move_san) == ("Alapin", "Nf3"))
    assert page.table.item(r, 0).text() == tp.prio_text(o.priority)
    page.criterion.setCurrentIndex(page.criterion.findData(tp.CRIT_ABS))
    page.min_prio.setCurrentIndex(0)
    r, o = next((r, o) for r, o in page.result_rows() if (o.chapter, o.move_san) == ("Alapin", "Nf3"))
    assert page.table.item(r, 0).text() == tp.prio_text(o.abs_priority)
    page.table.selectRow(r)
    det = page.detail.text()
    assert tp.t("Zugqualität", "Move quality") in det and tp.t("Stellungsqualität", "Position quality") in det


def _objs(page):
    return [o for _r, o in page.result_rows()]


def test_detail_shows_absolute_quality_separately(tmp_path, monkeypatch):
    win, page, _e, _i = _ran(tmp_path, monkeypatch)
    page.view.setCurrentIndex(0)
    _select(page, lambda o: o.move_san == "Bb5")
    assert "1.30" in page.detail.text() and tp.t("Stellungsqualität", "Position quality") in page.detail.text()


def test_chapter_summary_view(tmp_path, monkeypatch):
    win, page, _e, _i = _ran(tmp_path, monkeypatch)
    page.view.setCurrentIndex(page.view.findData(tp.VIEW_SUM))
    names = {page.table.item(r, 0).text() for r in range(page.table.rowCount())}
    # keine Zwischenzeilen: jede Zeile IST ein Kapitel — angezeigt mit ECO-Code + Name wie überall
    assert names == {"C53 · Italian Game: Classical Variation",
                     "B22 · Sicilian Defense: Alapin Variation, Barmen Defense"}
    page.table.selectRow(0)                                   # keine Einzelstellung -> kein Absturz
    assert page.shown_obj is None and not page.ref_btn.isEnabled()
    assert tp.t("Fundstellen", "Occurrences") in page.detail.text()   # ausgelagerte Spalten rechts


def test_export_creates_all_formats_and_keeps_source(tmp_path, monkeypatch):
    win, page, _e, infos = _ran(tmp_path, monkeypatch)
    src = tmp_path / "Weiss.pgn"
    before = src.read_bytes()
    out = tmp_path / "exporte"
    out.mkdir()
    res = page.export_report(str(out))
    assert res["json"].exists() and len(res["csv"]) >= 5 and len(res["pgn"]) == 1
    assert res["pgn_checks"][0]["identical"] and src.read_bytes() == before
    assert "identisch" in infos[-1] or "identical" in infos[-1]
    res2 = page.export_report(str(out))
    assert res2["folder"] != res["folder"]                     # nie überschreiben
    doc = json.loads(res["json"].read_text(encoding="utf-8"))
    assert doc["metadata"]["program"]["version"] == page.program_version()


def test_export_skips_pgn_changed_since_analysis(tmp_path, monkeypatch):
    win, page, _e, infos = _ran(tmp_path, monkeypatch)
    (tmp_path / "Weiss.pgn").write_text(PGN + "\n", encoding="utf-8")
    res = page.export_report(str(tmp_path))
    assert res["pgn"] == [] and ("geändert" in infos[-1] or "changed" in infos[-1])


def test_save_and_open_report_never_overwrites(tmp_path, monkeypatch):
    win, page, _e, _i = _ran(tmp_path, monkeypatch)
    p1 = page.save_report(str(tmp_path / "b.json"))
    p2 = page.save_report(str(tmp_path / "b.json"))
    assert p1 != p2 and p1.exists() and p2.exists()
    n_own = len(page.report.own)
    page.report = None
    rep = page.open_report(str(p1))
    assert rep is not None and len(page.report.own) == n_own and page.table.rowCount() > 0


def test_open_rejects_foreign_json(tmp_path, monkeypatch):
    win, page, _e, _i = _ran(tmp_path, monkeypatch)
    warned = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", staticmethod(lambda *a, **k: warned.append(a)))
    bad = tmp_path / "x.json"
    bad.write_text('{"foo": 1}')
    assert page.open_report(str(bad)) is None and warned and page.report is not None


def test_thresholds_dialog_saves_into_data_folder(tmp_path, monkeypatch):
    win, page, _e, _i = _ran(tmp_path, monkeypatch)
    page.edit_thresholds()
    page._thr_spins[("absolute", "investigate")].setValue(20)
    page._thr_dialog.findChild(QtWidgets.QDialogButtonBox).accepted.emit()
    assert page.thresholds.absolute.investigate == 20
    saved = json.loads(page.settings_path().read_text())
    assert saved["absolute"]["investigate"] == 20
    assert page.settings_path().parent == tmp_path / "data"
    # falsche Reihenfolge wird abgelehnt
    warned = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", staticmethod(lambda *a, **k: warned.append(a)))
    page.edit_thresholds()
    page._thr_spins[("relative", "high")].setValue(5000)
    page._thr_dialog.findChild(QtWidgets.QDialogButtonBox).accepted.emit()
    assert warned and page.thresholds.relative.high != 5000


def test_reference_analysis_from_the_page(tmp_path, monkeypatch):
    win, page, eng, _i = _ran(tmp_path, monkeypatch)
    trees_before = win.tree_store.to_dict()
    page.view.setCurrentIndex(0)
    nf3 = _select(page, lambda o: o.move_san == "Nf3" and o.chapter == "Alapin")
    assert page.ref_btn.isEnabled()
    page.start_reference()
    _wait(page)
    assert len(page.report.reference) == 1
    ref = page.report.reference[0]
    assert ref.previous["loss_cp"] == nf3.loss_cp == 468 and ref.profile["clear_hash"] is True
    assert "Referenzanalyse" in page.detail.text() or "Reference analysis" in page.detail.text()
    page.start_reference()                                   # zweite Nachanalyse: angehängt, nicht ersetzt
    _wait(page)
    assert len(page.report.reference) == 2
    assert win.tree_store.to_dict() == trees_before


def test_table_fits_without_sideways_scrolling_and_groups_by_chapter(tmp_path, monkeypatch):
    """Jede Ansicht passt in die sichtbare Breite; Kapitel stehen als Zwischenzeilen
    (nicht anwählbar); was nicht in der Tabelle steht, zeigen die Details."""
    win, page, _e, _i = _ran(tmp_path, monkeypatch)
    win.show()
    win.resize(1440, 900)
    page.tabs.setCurrentIndex(1)                       # Tabelle liegt im Reiter »Befunde«
    QtWidgets.QApplication.processEvents()
    for i in range(page.view.count()):
        page.view.setCurrentIndex(i)
        QtWidgets.QApplication.processEvents()
        page._fit_columns()
        tb = page.table
        assert tb.columnCount() <= 5
        used = sum(tb.columnWidth(c) for c in range(tb.columnCount()))
        assert used <= tb.viewport().width(), page.view.itemText(i)
    page.view.setCurrentIndex(page.view.findData(tp.VIEW_OWN))
    heads = [r for r in range(page.table.rowCount()) if page.table.item(r, 0).data(tp._HEADER_ROLE)]
    assert heads and page.table.item(heads[0], 0).text().startswith(page._ch(page.result_rows()[0][1].chapter))   # Überschrift mit ECO-Titel
    assert not page.table.item(heads[0], 0).flags() & QtCore.Qt.ItemIsSelectable
    r, o = page.result_rows()[0]
    page.table.selectRow(r)
    det = page.detail.text()
    assert det.startswith(tp.t("Eröffnung: ", "Opening: ") + page._ch(o.chapter))
    assert o.chapter in det                                   # Kapitelname der PGN-Datei steht dabei
    assert tp.t("Tiefe", "Depth") in det and det.rstrip().endswith(o.fen)
    # Zugfolge wie im Buch: keine »2…«-Nummern für Schwarz nach einem Weißzug
    texts = [page.table.item(r, 1).text() for r, _o in page.result_rows()]
    assert texts and not any("1…" in x or "2…" in x for x in texts)


def test_header_click_sorts_within_chapters(tmp_path, monkeypatch):
    win, page, _e, _i = _ran(tmp_path, monkeypatch)
    page.view.setCurrentIndex(page.view.findData(tp.VIEW_OWN))
    chapters_before = [page.table.item(r, 0).text() for r in range(page.table.rowCount())
                       if page.table.item(r, 0).data(tp._HEADER_ROLE)]
    page._header_clicked(3)                                   # Verlust: erster Klick aufsteigend
    assert page._sort == (3, False)
    page._header_clicked(3)
    assert page._sort == (3, True)
    chapters_after = [page.table.item(r, 0).text() for r in range(page.table.rowCount())
                      if page.table.item(r, 0).data(tp._HEADER_ROLE)]
    assert chapters_after == chapters_before                  # Kapitelreihenfolge bleibt
    # innerhalb jedes Kapitels absteigend nach Verlust
    cur, groups = None, {}
    for r in range(page.table.rowCount()):
        it = page.table.item(r, 0)
        if it.data(tp._HEADER_ROLE):
            cur = it.text()
            continue
        o = it.data(QtCore.Qt.UserRole)
        groups.setdefault(cur, []).append(-1 if o.loss_cp is None else o.loss_cp)
    assert all(v == sorted(v, reverse=True) for v in groups.values())
