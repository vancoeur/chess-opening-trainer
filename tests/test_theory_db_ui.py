"""Auftrag 5 — Datenbankansicht der Theorieanalyse-Seite mit SIMULIERTER API und
Ersatz-Engine, Wegwerf-Datenordner."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtWidgets  # noqa: E402

from opening_trainer import export_schema as es  # noqa: E402
from opening_trainer import opening_db as odb  # noqa: E402
from qt_app import theory_db_ui as dui  # noqa: E402
from tests.test_engine_infra import MultiPVEngine  # noqa: E402
from tests.test_opening_db import FakeTransport, _fen  # noqa: E402
from tests.test_theory_ui import _wait, _win  # noqa: E402

PGN = ('[Event "Italienisch"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 *\n\n'
       '[Event "Zug"]\n\n1. e4 e5 2. Bc4 Nc6 3. Nf3 *\n')


def _ready(tmp_path, monkeypatch, transport=None):
    win, page, eng = _win(tmp_path, monkeypatch, text=PGN, name="Weiss.pgn", engine=MultiPVEngine({}))
    infos, warns = [], []
    monkeypatch.setattr(QtWidgets.QMessageBox, "information",
                        staticmethod(lambda _p, _t, text, *a, **k: infos.append(text) or QtWidgets.QMessageBox.Ok))
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning",
                        staticmethod(lambda _p, _t, text, *a, **k: warns.append(text) or QtWidgets.QMessageBox.Ok))
    page.start()
    _wait(page)
    win._lichess_token = "lip_test"
    t = transport or FakeTransport()
    client = odb.ExplorerClient("lip_test", transport=t, min_interval_s=0, sleep=lambda s: None)
    page.min_prio.setCurrentIndex(0)                  # Tests sehen alles (Standard der Seite: ab »Hoch«)
    return win, page, client, t, infos, warns


def _query(page, client):
    page.start_db(client=client, sleep=lambda s: None)
    _wait(page)


def _select(page, pred):
    for r, obj in page.result_rows():
        if obj is not None and pred(obj):
            page.table.selectRow(r)
            return obj
    raise AssertionError("Zeile nicht gefunden")


def test_database_query_fills_view_without_touching_engine_results(tmp_path, monkeypatch):
    win, page, client, t, _i, _w = _ready(tmp_path, monkeypatch)
    own_before = list(page.report.own)
    trees_before = win.tree_store.to_dict()
    _query(page, client)
    db = page.report.database
    assert db is not None and db.state == "complete" and page.view.currentData() == dui.VIEW_DB
    assert page.report.own == own_before and win.tree_store.to_dict() == trees_before
    st = page.status.text()
    assert len(page.result_rows()) == len(db.results) and ("Datenbank" in st or "Database" in st)
    assert len(t.calls) == len(db.results)                       # Zugumstellung nur einmal abgefragt
    assert (tmp_path / "data" / "opening_db_cache.json").exists()
    _query(page, client)                                            # zweiter Lauf: alles aus dem Cache
    assert len(t.calls) == len(db.results) and page.report.database.counts()["from_cache"] == len(db.results)


def test_detail_shows_statistics_repertoire_and_note(tmp_path, monkeypatch):
    win, page, client, _t, _i, _w = _ready(tmp_path, monkeypatch)
    _query(page, client)
    _select(page, lambda o: getattr(o, "move_san", "") == "Nf3" and o.chapter == "Italienisch")
    txt = page.detail.text()
    assert "1.000" in txt and "★" in txt and ("Erfolgsquote" in txt or "score" in txt)
    assert "nicht die objektive" in txt or "not objective" in txt


def test_failed_query_says_no_statement(tmp_path, monkeypatch):
    key = " ".join(_fen("e2e4", "e7e5").split()[:4])
    win, page, client, _t, _i, _w = _ready(tmp_path, monkeypatch, FakeTransport(fail={key: (500, "", b"x")}))
    _query(page, client)
    assert page.report.database.state == "incomplete"
    _select(page, lambda o: getattr(o, "move_san", "") == "Nf3" and o.chapter == "Italienisch")
    assert "keine Aussage" in page.detail.text() or "no statement" in page.detail.text()


def test_missing_token_blocks_query(tmp_path, monkeypatch):
    win, page, client, t, infos, _w = _ready(tmp_path, monkeypatch)
    win._lichess_token = ""
    page.start_db()
    assert page._thread is None and infos and "token" in infos[-1].lower()


def test_reference_games_dialog_and_pgn(tmp_path, monkeypatch):
    win, page, client, _t, _i, _w = _ready(tmp_path, monkeypatch)
    _query(page, client)
    _select(page, lambda o: o.path == "1.e4")
    assert page.db_games_btn.isEnabled()
    page.show_reference_games(fetch=lambda gid: ('[Event "Testturnier"]\n\n1. e4 e5 *\n', None))
    dlg, lst, box, load, save = page._games_dialog
    assert lst.count() == 1 and "Carlsen" in lst.item(0).text() and "abc123XY" in lst.item(0).text()
    load.click()
    assert "Testturnier" in box.toPlainText() and save.isEnabled()
    page.show_reference_games(fetch=lambda gid: (None, odb.DbError("http", "Partie nicht gefunden (HTTP 404)", 404)))
    dlg, lst, box, load, save = page._games_dialog
    load.click()
    assert "404" in box.toPlainText() and not save.isEnabled()


def test_supplemental_analysis_from_the_page(tmp_path, monkeypatch):
    win, page, client, _t, _i, _w = _ready(tmp_path, monkeypatch)
    _query(page, client)
    own_before = list(page.report.own)
    page.shown_obj = None
    page.start_supplemental(engine_factory=lambda: MultiPVEngine({}))
    _wait(page)
    assert page.report.database.supplemental and page.report.own == own_before
    assert all(s.basis == "db_supplemental_root_moves" for s in page.report.database.supplemental)


def test_db_settings_dialog_validates_and_saves(tmp_path, monkeypatch):
    win, page, client, _t, _i, warns = _ready(tmp_path, monkeypatch)
    page.edit_db_settings()
    dlg, w, rat, spd = page._db_dialog
    rat.setText("1500")
    dlg.findChild(QtWidgets.QDialogButtonBox).accepted.emit()
    assert warns and page.db_settings == odb.DbSettings()
    page.edit_db_settings()
    dlg, w, rat, spd = page._db_dialog
    w["modern_since"].setValue(2010)
    dlg.findChild(QtWidgets.QDialogButtonBox).accepted.emit()
    assert page.db_settings.modern_since == 2010
    assert json.loads(page.db_settings_path().read_text())["modern_since"] == 2010
    assert "2010" in page.db_profile.itemText(page.db_profile.findData("modern"))


def test_export_save_open_with_database(tmp_path, monkeypatch):
    win, page, client, _t, _i, _w = _ready(tmp_path, monkeypatch)
    _query(page, client)
    out = tmp_path / "exp"
    out.mkdir()
    res = page.export_report(str(out))
    assert res["validation"] == []
    names = {p.name for p in res["csv"]}
    assert "db_moves.csv" in names and "db_missing.csv" in names
    doc = json.loads(res["json"].read_text(encoding="utf-8"))
    assert doc["schema_version"] == 3 and doc["database"]["source"] == "masters"
    assert es.check_export(doc) == []
    p = page.save_report(str(tmp_path / "b.json"))
    page.report = None
    page.open_report(str(p))
    assert page.report.database is not None and len(page.report.database.results) == len(doc["database"]["positions"])


def test_db_view_rank_marks_frequent_missing_moves(tmp_path, monkeypatch):
    win, page, client, _t, _i, _w = _ready(tmp_path, monkeypatch)
    _query(page, client)
    page.view.setCurrentIndex(page.view.findData(dui.VIEW_DB))
    texts = []
    for r, _o in page.result_rows():                          # »fehlende Kandidaten« steht in den Details
        page.table.selectRow(r)
        texts.append(page.detail.text())
    assert any("häufig" in x or "frequent" in x for x in texts)
