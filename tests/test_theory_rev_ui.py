"""Auftrag 6 — Revisionsarbeitsplatz (Oberfläche) mit Ersatz-Engine und simulierter API."""
import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtWidgets  # noqa: E402

from opening_trainer import revision as rv  # noqa: E402
from opening_trainer import revision_changes as rc  # noqa: E402
from qt_app import theory_rev_ui as rui  # noqa: E402
from tests.test_engine_infra import MultiPVEngine  # noqa: E402
from tests.test_revision import EVALS, PGN  # noqa: E402
from tests.test_theory_db_ui import _query  # noqa: E402
from tests.test_theory_ui import _wait, _win  # noqa: E402


def _ready(tmp_path, monkeypatch):
    from opening_trainer import opening_db as odb
    from tests.test_opening_db import FakeTransport
    win, page, eng = _win(tmp_path, monkeypatch, text=PGN, name="Weiss.pgn", engine=MultiPVEngine(EVALS))
    infos = []
    for n in ("information", "warning"):
        monkeypatch.setattr(QtWidgets.QMessageBox, n,
                            staticmethod(lambda _p, _t, text, *a, **k: infos.append(text) or QtWidgets.QMessageBox.Ok))
    page.start()
    _wait(page)
    win._lichess_token = "lip_test"
    client = odb.ExplorerClient("lip_test", transport=FakeTransport(), min_interval_s=0, sleep=lambda s: None)
    _query(page, client)
    page.min_prio.setCurrentIndex(0)                  # Tests sehen alles (Standard der Seite: ab »Hoch«)
    page.view.setCurrentIndex(page.view.findData(rui.VIEW_REV))
    return win, page, client, infos


def _select(page, pred):
    for r, obj in page.result_rows():
        if obj is not None and pred(obj):
            page.table.selectRow(r)
            return obj
    raise AssertionError("Zeile nicht gefunden")


def _alapin(o):
    return getattr(o, "move_san", "") == "Nf3" and o.chapter == "Alapin"


def test_revision_view_lists_one_finding_per_position_with_filters(tmp_path, monkeypatch):
    win, page, client, _i = _ready(tmp_path, monkeypatch)
    assert len(page.result_rows()) == len(page.report.positions)
    page.rev_class.setCurrentIndex(page.rev_class.findData("A"))
    objs = [o for _r, o in page.result_rows()]
    assert len(objs) == 1 and _alapin(objs[0])
    page.rev_class.setCurrentIndex(0)
    page.rev_status.setCurrentIndex(page.rev_status.findData("beibehalten"))
    assert page.table.rowCount() == 0
    page.rev_status.setCurrentIndex(0)
    _select(page, _alapin)
    txt = page.detail.text()
    assert ("Revision" in txt) and "468 cp" in txt


def test_status_comment_and_end_mark_are_persisted_with_timestamp(tmp_path, monkeypatch):
    win, page, client, _i = _ready(tmp_path, monkeypatch)
    obj = _select(page, _alapin)
    page.edit_rev_status("in_untersuchung", "Gegenprobe nötig")
    page.add_rev_comment("4…Lg4? hängt einen Läufer")
    saved = json.loads(page.rev_state_path().read_text())
    e = saved["findings"][obj.position_key]
    assert e["status"] == "in_untersuchung" and e["history"][0]["reason"] == "Gegenprobe nötig" and e["history"][0]["at"]
    assert e["comments"][0]["text"].startswith("4…Lg4")
    assert "Gegenprobe nötig" in page.detail.text()
    end = _select(page, lambda o: o.__class__.__name__ == "EndpointResult")
    page.mark_end_dialog(rv.END_DELIBERATE, "Ende bewusst gesetzt")
    assert any(v["mark"] == rv.END_DELIBERATE for v in json.loads(page.rev_state_path().read_text())["end_marks"].values())


def test_candidate_comparison_from_the_page(tmp_path, monkeypatch):
    win, page, client, _i = _ready(tmp_path, monkeypatch)
    obj = _select(page, _alapin)
    page.compare_candidates_dialog(["g1f3", "d1g4"], engine_factory=lambda: MultiPVEngine(EVALS))
    _wait(page)
    c = page.rev_state.comparisons[-1]
    assert c["position_key"] == obj.position_key and c["multipv"] == 2 and c["profile"]["depth"] == 30
    assert "Kandidatenvergleich" in page.detail.text() or "Candidate comparison" in page.detail.text()


def test_proposal_confirmation_and_new_version_never_touch_the_source(tmp_path, monkeypatch):
    win, page, client, _i = _ready(tmp_path, monkeypatch)
    src = tmp_path / "Weiss.pgn"
    raw = src.read_bytes()
    trees = win.tree_store.to_dict()
    obj = _select(page, _alapin)
    p = page.propose_change("replace_move", {"old_uci": "g1f3", "new_uci": "d1g4", "keep_old": True},
                            "gewinnt eine Figur")
    assert p["file"] == "Weiss.pgn" and p["chapter_index"] == 0 and page.rev_state.status(obj.position_key) == \
        "aenderung_vorgeschlagen"
    assert "Keine bestätigten" in page.build_new_version(str(tmp_path)) or "No confirmed" in page.build_new_version(str(tmp_path))
    assert not list(tmp_path.glob("*_revidiert_*.pgn"))                     # unbestätigt -> keine Fassung
    rc.decide(p, rc.CONFIRMED, "ok")
    out = page.build_new_version(str(tmp_path))
    new = list(tmp_path.glob("Weiss_revidiert_*.pgn"))
    assert new and "Qxg4" in new[0].read_text() and src.read_bytes() == raw and "✓" in out
    assert win.tree_store.to_dict() == trees                                # Repertoire der App unverändert
    assert list(tmp_path.glob("*.unterschied.md"))


def test_period_comparison_and_requery_keep_earlier_runs(tmp_path, monkeypatch):
    win, page, client, _i = _ready(tmp_path, monkeypatch)
    _select(page, lambda o: o.path == "1.e4")
    first = page.report.database
    page.compare_periods_dialog([2010], client=client, sleep=lambda s: None)
    _wait(page)
    assert len(page.report.db_runs) == 2 and page.report.database is first
    page.requery_selected(client=client, sleep=lambda s: None)
    _wait(page)
    assert len(page.report.db_runs) == 3 and page.report.db_runs[-1].purpose == "requery_limit"
    assert "Datenbankläufe" in page.detail.text() or "Database runs" in page.detail.text()
    _query(page, client)                                                     # neuer Volllauf: alter bleibt
    assert first in page.report.db_runs


def test_export_contains_revision_and_restores(tmp_path, monkeypatch):
    win, page, client, infos = _ready(tmp_path, monkeypatch)
    obj = _select(page, _alapin)
    page.edit_rev_status("beibehalten", "bewusst")
    out = tmp_path / "exp"
    out.mkdir()
    res = page.export_report(str(out))
    assert res["validation"] == [] and res["markdown"].exists()
    doc = json.loads(res["json"].read_text(encoding="utf-8"))
    f = next(x for x in doc["revision"]["findings"] if x["id"] == obj.position_key)
    assert f["status"] == "beibehalten" and doc["schema_version"] == 3
    saved = page.save_report(str(tmp_path / "b.json"))
    page.report = None
    page.open_report(str(saved))
    assert page.report.revision.status(obj.position_key) == "beibehalten"


def test_compare_versions_dialog(tmp_path, monkeypatch):
    win, page, client, infos = _ready(tmp_path, monkeypatch)
    p1 = page.save_report(str(tmp_path / "alt.json"))
    p2 = page.save_report(str(tmp_path / "neu.json"))
    c = page.compare_versions_dialog(str(p1), str(p2))
    assert c is not None and c["fully_examined"] and infos and "vollständig untersucht" in infos[-1]


def test_revision_view_sorted_by_priority_and_button_label(tmp_path, monkeypatch):
    win, page, client, _i = _ready(tmp_path, monkeypatch)
    first = page.result_rows()[0][1]
    assert _alapin(first)                                     # »Dringende Revision« steht oben
    assert page.rev_props_btn.text().count("&") == 2         # »&&« = sichtbares »&« (kein Tastenkürzel)


def test_work_steps_are_colour_coded_in_order(tmp_path, monkeypatch):
    from opening_trainer import opening_db as odb
    from tests.test_opening_db import FakeTransport
    win, page, _e = _win(tmp_path, monkeypatch, text=PGN, name="Weiss.pgn", engine=MultiPVEngine(EVALS))
    assert page.step_states() == ["next", "later", "later"]                 # noch nichts gemacht
    assert page.start_btn.property("step_state") == "next"                  # ① ist dran (Akzentfarbe)
    assert page.start_btn.objectName() == "step"                            # Farben aus dem Theme
    page.start()
    _wait(page)
    assert page.step_states() == ["done", "later", "next"]                  # ② ist freiwillig
    assert page.start_btn.text().endswith("✓") and page.db_btn.property("step_state") == "later"
    assert page.rev_go_btn.property("step_state") == "next" and page.rev_go_btn.isEnabled()   # ③ geht sofort
    assert "reiwillig" in page.s2_sub.text() or "ptional" in page.s2_sub.text()
    assert page.db_btn.text() in ("Abfragen", "Query")                       # noch nie abgefragt
    css = win.styleSheet()                                                   # Zustandsfarben im Theme-Stylesheet
    assert 'QPushButton#step[step_state="next"]' in css and "QPushButton#step:disabled" in css
    win._lichess_token = "lip_test"
    _query(page, odb.ExplorerClient("lip_test", transport=FakeTransport(), min_interval_s=0, sleep=lambda s: None))
    assert page.step_states() == ["done", "done", "next"]
    page.go_to_findings()
    # Ansehen allein ist keine Bearbeitung (Red-Team-Prüfung): ③ bleibt »nächster Schritt«
    assert page.step_states() == ["done", "done", "next"] and not page.rev_go_btn.text().endswith("✓")
    from opening_trainer import revision as rv
    from qt_app.i18n import t as _t
    lbl = {k: _t(de, en) for k, de, en in rv.FINAL_STAGES}
    assert page.final_status()["findings_processed"]["state"] == rv.FS_OPEN
    assert "✗\u00a0" + lbl["findings_processed"] in page.final_lbl.text()
    for f in page.findings():
        if rv.PRIORITY_RANK[f.priority] >= rv.PRIORITY_RANK[rv.P_CHECK]:
            page.rev_state.set_status(f.id, "beibehalten", "geprüft")
    page.save_rev_state()
    assert page.step_states() == ["done", "done", "done"] and page.rev_go_btn.text().endswith("✓")
    assert "✓\u00a0" + lbl["findings_processed"] in page.final_lbl.text()
    assert "–\u00a0" + lbl["changes_validated"] in page.final_lbl.text()                     # keine Änderung bestätigt
    assert "✓\u00a0" + lbl["finally_revised"] in page.final_lbl.text()
