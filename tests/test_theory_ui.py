"""Theorieanalyse-Seite (Auftrag 3): Auswahl, Pflicht-Freigabe, Lauf im Thread,
Fortschritt, Zustände, Ergebnisliste (Filter/Sortierung), Brett — Ersatz-Engine."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import chess.engine  # noqa: E402
from PySide6 import QtCore, QtWidgets  # noqa: E402

from opening_trainer import theory as th  # noqa: E402
from qt_app import theory_page as tp  # noqa: E402
from tests.test_analysis_cache import _epd  # noqa: E402
from tests.test_engine_infra import MultiPVEngine  # noqa: E402

GOOD = ('[Event "Italienisch"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 (3. Bb5 a6) 3... Bc5 4. c3 *\n\n'
        '[Event "Schottisch"]\n\n1. e4 e5 2. Nf3 Nc6 3. d4 exd4 *\n')
EVALS = {_epd("e2e4", "e7e5", "g1f3", "b8c6", "f1b5"): (60, None),
         _epd("e2e4", "e7e5", "g1f3", "b8c6", "f1c4"): (-50, None),
         _epd("e2e4", "e7e6"): (-30, None)}


def _win(tmp_path, monkeypatch, text=GOOD, name="Weiss.pgn", engine=None):
    import qt_app.engine as qe
    import qt_app.main_window as mw
    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    monkeypatch.setattr(qe, "_custom_stockfish", None)
    for n in ("information", "warning", "critical", "question"):
        monkeypatch.setattr(QtWidgets.QMessageBox, n, staticmethod(lambda *a, **k: QtWidgets.QMessageBox.Ok))
    win = mw.MainWindow()
    pgn = tmp_path / name
    pgn.write_text(text)
    win._add_pgn_source(str(pgn))
    win._assign_side_for_file(name, "white")
    eng = engine or MultiPVEngine(EVALS)
    monkeypatch.setattr(qe, "find_stockfish", lambda: tmp_path / "fake-sf")
    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", staticmethod(lambda _p: eng))
    win._open_theory()
    return win, win.theory_page, eng


def _wait(page, timeout_ms=15000):
    loop = QtCore.QEventLoop()
    t = QtCore.QElapsedTimer()
    t.start()
    while page._thread is not None and t.elapsed() < timeout_ms:
        loop.processEvents(QtCore.QEventLoop.AllEvents, 50)
    assert page._thread is None, "Lauf nicht beendet"


def test_page_is_its_own_mode_in_the_sidebar(tmp_path, monkeypatch):
    win, page, _ = _win(tmp_path, monkeypatch)
    assert win.stack.currentIndex() == 14 and win._page_name(14) in ("Theorieanalyse", "Theory analysis")
    assert page.profile.count() == 4 and page.profile.currentData() == "theorie"


def test_scopes_select_the_right_chapters(tmp_path, monkeypatch):
    win, page, _ = _win(tmp_path, monkeypatch)
    page.scope.setCurrentIndex(0)
    assert {tr.name for tr in page.selected_trees()} == {"Italienisch", "Schottisch"}
    page.color.setCurrentIndex(1)                                   # Schwarz: keine Bäume
    assert page.selected_trees() == [] and not page.start_btn.isEnabled()
    page.color.setCurrentIndex(0)
    page.scope.setCurrentIndex(1)
    assert page.file.currentData() is None and page.selected_trees() == [] and not page.start_btn.isEnabled()
    page.file.setCurrentIndex(page.file.findData("Weiss.pgn"))
    assert len(page.selected_trees()) == 2
    page.scope.setCurrentIndex(2)
    assert page.chapters.count() == 2 and page.selected_trees() == []
    page.chapters.item(1).setCheckState(QtCore.Qt.Checked)
    assert [tr.name for tr in page.selected_trees()] == ["Schottisch"]
    assert page.start_btn.isEnabled()


def test_strict_release_is_mandatory(tmp_path, monkeypatch):
    bad = '[Event "Kaputt"]\n\n1. e4 e5 (1... c5 2. Ke3) 2. Nf3 *\n'
    win, page, eng = _win(tmp_path, monkeypatch, text=bad, name="Fehler.pgn")
    monkeypatch.setattr(win, "_strict_pgn", lambda: False)          # Menü-Schalter aus …
    page.refresh_selection()
    ok, text = page.release_status(page.selected_trees())
    assert ok is False and "Fehler.pgn" in text                     # … Theorie bleibt gesperrt
    assert not page.start_btn.isEnabled()
    page.start()                                                    # auch direkter Aufruf blockiert
    assert page._thread is None and eng.calls == []


def test_full_run_in_thread_and_results(tmp_path, monkeypatch):
    win, page, eng = _win(tmp_path, monkeypatch)
    trees_before = win.tree_store.to_dict()
    page.start()
    _wait(page)
    rep = page.report
    assert rep.state == th.STATE_DONE
    assert "✓" in page.status.text() and str(rep.progress.total) in page.status.text()
    assert win.tree_store.to_dict() == trees_before                  # Repertoire unverändert
    # Eigene Züge: sortierbar nach Priorität, dringend oben nach absteigender Sortierung
    page.view.setCurrentIndex(0)
    page.sort_by(0, descending=True)
    top = page.result_rows()[0][1]                    # wichtigstes Kapitel zuerst, darin der wichtigste Zug
    assert top.move_san == "Bc4" and top.priority == th.PRIO_URGENT
    heads = [page.table.horizontalHeaderItem(i).text() for i in range(page.table.columnCount())]
    assert len(heads) == 4                            # kompakt; alles Übrige steht in den Details
    # Filter (Kapitel-Zwischenzeile zählt nicht als Ergebnis)
    page.min_prio.setCurrentIndex(page.min_prio.findData(th.PRIO_RANK[th.PRIO_URGENT]))
    assert len(page.result_rows()) == 1
    page.min_prio.setCurrentIndex(0)
    page.text_filter.setText("Schottisch")
    assert page.result_rows() and all(o.chapter == "Schottisch" for _r, o in page.result_rows())
    page.text_filter.setText("")
    # Gegnerstellungen mit fehlenden Fortsetzungen
    page.view.setCurrentIndex(1)
    texts = [page.table.item(r, 2).text() for r, _o in page.result_rows()]
    assert any("e6" in x for x in texts)
    # Variantenenden
    page.view.setCurrentIndex(2)
    assert len(page.result_rows()) == 3
    # Stellung aufs Brett
    page.view.setCurrentIndex(0)
    r0, obj = page.result_rows()[0]
    page.table.selectRow(r0)
    assert page.shown_fen == obj.fen and "FEN:" in page.detail.text()


def test_cancel_and_resume(tmp_path, monkeypatch):
    win, page, eng = _win(tmp_path, monkeypatch)
    real = eng.analyse

    def slow(*a, **k):
        page._worker.cancel()                                       # Abbruch während der 1. Stellung
        return real(*a, **k)

    monkeypatch.setattr(eng, "analyse", slow)
    page.start()
    _wait(page)
    assert page.report.state == th.STATE_CANCELLED
    assert "⏹" in page.status.text() and "✓" not in page.status.text().split("\n")[0]
    monkeypatch.setattr(eng, "analyse", real)
    page.start()
    _wait(page)
    assert page.report.state == th.STATE_DONE and page.report.progress.from_cache >= 1


def test_failure_is_shown_as_failed(tmp_path, monkeypatch):
    class Boom(MultiPVEngine):
        def analyse(self, *a, **k):
            raise chess.engine.EngineTerminatedError("Engine weg")

    win, page, eng = _win(tmp_path, monkeypatch, engine=Boom())
    page.start()
    _wait(page)
    assert page.report.state == th.STATE_FAILED
    first = page.status.text().split("\n")[0]
    assert "✗" in first and "Engine weg" in page.status.text()


def test_progress_text_lists_every_figure(tmp_path, monkeypatch):
    win, page, _ = _win(tmp_path, monkeypatch)
    p = th.Progress(total=10, done=4, from_cache=3, incomplete=1, current_chapter="K",
                    current_path="1.e4", elapsed_s=75, state=th.STATE_RUNNING)
    text = page.progress_text(p)
    for part in ("10", "4", "3", "1", "5", "K", "1.e4", "0:01:15"):
        assert part in text


def test_engine_dialog_offers_reference_profile(tmp_path, monkeypatch):
    from opening_trainer.engine_config import EngineCapabilities, OptionSpec
    win, page, _ = _win(tmp_path, monkeypatch)
    caps = EngineCapabilities("Stockfish 18", "x", "/sf", {
        "Threads": OptionSpec("spin", 1, 1, 1024), "Hash": OptionSpec("spin", 16, 1, 99999),
        "MultiPV": OptionSpec("spin", 1, 1, 256)})
    monkeypatch.setattr(win, "_engine_probe", lambda _p: (caps, None))
    win._show_engine_settings()
    assert win._eng_fields[("referenz", "clear_hash")].isChecked()
    assert not win._eng_fields[("theorie", "clear_hash")].isChecked()
    win._eng_fields[("theorie", "clear_hash")].setChecked(True)
    win._eng_save()
    assert win.engine_settings.profile("theorie").clear_hash is True


def test_colour_defaults_to_the_side_that_has_a_repertoire(tmp_path, monkeypatch):
    win, page, _ = _win(tmp_path, monkeypatch)
    for tr in win.tree_store.all():
        tr.set_side("black")
    page.color.setCurrentIndex(0)
    page.scope.setCurrentIndex(0)
    page.refresh_selection()
    assert page.color.currentData() == chess.BLACK and len(page.selected_trees()) == 2


def test_headers_left_aligned_and_cross_check_shown_in_detail(tmp_path, monkeypatch):
    """Abnahme 29.11.: Überschrift »Variantenpfad« war mittig außerhalb des Sichtfelds;
    das Ergebnis der Gegenprobe unter gleichen Suchbedingungen fehlte im Detailtext."""
    from dataclasses import replace
    from opening_trainer import engine_eval as ee
    win, page, _ = _win(tmp_path, monkeypatch)
    page.start()
    _wait(page)
    page.view.setCurrentIndex(0)
    align = page.table.horizontalHeader().defaultAlignment()
    assert align & QtCore.Qt.AlignLeft
    r = page.report.own[0]
    obj = replace(r, same_search=False, compare_loss_cp=468, compare_verdict=ee.BLUNDER,
                  best_san="Qxg4", move_san=r.move_san)
    page.show_result(obj)
    text = page.detail.text()
    assert "468" in text and ("Gegenprobe" in text or "Cross-check" in text)
    assert "in Ordnung" not in text.split("\n")[3] and "fine" not in text.split("\n")[3]


def test_ply_limit_input_is_persisted_and_used(tmp_path, monkeypatch):
    win, page, _ = _win(tmp_path, monkeypatch)
    assert page.max_plies() == th.DEFAULT_MAX_PLIES and page.ply_spin.isEnabled()
    page.ply_spin.setValue(7)
    assert page.max_plies() == 7
    assert th.ThresholdSettings.load(page.settings_path()).max_plies == 7
    page.ply_unlimited.setChecked(True)
    assert page.max_plies() is None and not page.ply_spin.isEnabled()
    assert th.ThresholdSettings.load(page.settings_path()).max_plies is None
    page.ply_unlimited.setChecked(False)
    page.ply_spin.setValue(4)
    page.update_preview()
    pv = th.plan_preview(page.selected_trees(), chess.WHITE, False, 4)
    assert str(pv.total_limited) in page.preview.text() and str(pv.total_unlimited) in page.preview.text()
    page.start()
    _wait(page)
    assert page.report.max_plies == 4
    assert page.report.progress.total == pv.total_limited


def test_long_chapter_heading_does_not_widen_the_first_column(tmp_path, monkeypatch):
    """Achims Fund 2026-12-14: eine lange Zwischenzeile machte »Priorität« so breit, dass die
    Begründung kaum noch zu sehen war."""
    win, page, _ = _win(tmp_path, monkeypatch)
    page.start()
    _wait(page)
    win.resize(1280, 800)
    win.show()
    QtWidgets.QApplication.processEvents()
    page._fit_columns()
    before = page.table.columnWidth(0)
    head = next(page.table.item(r, 0) for r in range(page.table.rowCount())
                if page.table.item(r, 0).data(tp._HEADER_ROLE))
    text = head.text() + " — 1.d4 d5 2.c4 e6 3.Nf3 Nf6 4.g3 Nc6 5.Bg2 Bd6 6.O-O O-O 7.Nc3 dxc4" * 2
    head.setText(text)
    page._fit_columns()
    assert page.table.columnWidth(0) == before and head.text() == text


def test_results_of_another_ply_limit_are_marked_as_outdated(tmp_path, monkeypatch):
    """Achims Fund 2026-12-14: Grenze auf 10 gestellt, die Liste zeigte weiter den Lauf mit 11 —
    ohne jeden Hinweis."""
    win, page, _ = _win(tmp_path, monkeypatch)
    page.start()
    _wait(page)
    assert page.step_states()[0] == "done" and page.stale_lbl.isHidden()
    page.ply_spin.setValue(3)
    assert not page.stale_lbl.isHidden() and "20" in page.stale_lbl.text() and "3" in page.stale_lbl.text()
    assert page.step_states() == ["next", "later", "later"] and "✓" not in page.start_btn.text()
    page.ply_spin.setValue(20)
    assert page.stale_lbl.isHidden() and page.step_states()[0] == "done"
    page.ply_unlimited.setChecked(True)
    assert not page.stale_lbl.isHidden()


def test_progress_shows_the_variation_in_book_notation(tmp_path, monkeypatch):
    _w, page, _ = _win(tmp_path, monkeypatch)
    text = page.progress_text(th.Progress(total=1, current_chapter="K", current_path="1.c4 1…e6 2.g3 2…d5"))
    assert "1.c4 e6 2.g3 d5" in text and "1…e6" not in text


def test_findings_default_to_revision_list_from_high_priority(tmp_path, monkeypatch):
    """Achim: standardmäßig nur Revisionen und hohe Priorität — kein »Keine Beanstandung«."""
    _win_, page, _e = _win(tmp_path, monkeypatch)
    assert page.view.currentData() == tp.VIEW_REV
    assert page.min_prio.currentData() == th.PRIO_RANK[th.PRIO_HIGH]
    assert page.tabs.currentIndex() == 0 and page.tabs._btns[0].isChecked()
