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
    for r in range(page.table.rowCount()):
        obj = page.table.item(r, 0).data(QtCore.Qt.UserRole)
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
    assert page.table.rowCount() == 0
    page.criterion.setCurrentIndex(page.criterion.findData(tp.CRIT_ABS))
    assert page.table.rowCount() >= 1
    # Eigene Züge: Nf3 (Alapin) ist relativ dringend, absolut unauffällig (-0.17)
    page.view.setCurrentIndex(page.view.findData(tp.VIEW_OWN))
    page.criterion.setCurrentIndex(page.criterion.findData(tp.CRIT_REL))
    rel = {(o.chapter, o.move_san) for o in _objs(page)}
    page.criterion.setCurrentIndex(page.criterion.findData(tp.CRIT_ABS))
    ab = {(o.chapter, o.move_san) for o in _objs(page)}
    assert ("Alapin", "Nf3") in rel and ("Alapin", "Nf3") not in ab
    page.criterion.setCurrentIndex(page.criterion.findData(tp.CRIT_MAX))
    assert rel | ab <= {(o.chapter, o.move_san) for o in _objs(page)}
    heads = [page.table.horizontalHeaderItem(i).text() for i in range(2)]
    assert heads == [tp.t("Zugqualität", "Move quality"), tp.t("Stellungsqualität", "Position quality")]


def _objs(page):
    return [page.table.item(r, 0).data(QtCore.Qt.UserRole) for r in range(page.table.rowCount())]


def test_detail_shows_absolute_quality_separately(tmp_path, monkeypatch):
    win, page, _e, _i = _ran(tmp_path, monkeypatch)
    page.view.setCurrentIndex(0)
    _select(page, lambda o: o.move_san == "Bb5")
    assert "1.30" in page.detail.text() and tp.t("Stellungsqualität", "Position quality") in page.detail.text()


def test_chapter_summary_view(tmp_path, monkeypatch):
    win, page, _e, _i = _ran(tmp_path, monkeypatch)
    page.view.setCurrentIndex(page.view.findData(tp.VIEW_SUM))
    names = {page.table.item(r, 0).text() for r in range(page.table.rowCount())}
    assert names == {"Italienisch", "Alapin"}
    page.table.selectRow(0)                                   # keine Einzelstellung -> kein Absturz
    assert not page.ref_btn.isEnabled() or page.shown_obj is not None


def test_export_creates_all_formats_and_keeps_source(tmp_path, monkeypatch):
    win, page, _e, infos = _ran(tmp_path, monkeypatch)
    src = tmp_path / "Weiss.pgn"
    before = src.read_bytes()
    out = tmp_path / "exporte"
    out.mkdir()
    res = page.export_report(str(out))
    assert res["json"].exists() and len(res["csv"]) == 5 and len(res["pgn"]) == 1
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
