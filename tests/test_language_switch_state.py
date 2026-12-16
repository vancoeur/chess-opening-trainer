"""Red-Team 2026-12-01: Ein Sprachwechsel baut die Oberfläche neu auf. Er darf
* laufende Arbeit nicht stillschweigend abbrechen (Rückfrage, Standard Nein),
* auf keiner Seite angezeigten Zustand verlieren (Theorieseite, Gegen Stockfish, Explorer,
  Partien auswerten, Partie-Ansicht, Editor, Repertoire-Prüfung),
* keine echten QSettings beschreiben."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
from PySide6 import QtCore, QtWidgets  # noqa: E402

from qt_app import i18n  # noqa: E402
from qt_app import theory_page as tp  # noqa: E402
from tests.test_engine_infra import MultiPVEngine  # noqa: E402
from tests.test_revision import EVALS, PGN  # noqa: E402
from tests.test_theory_ui import _wait, _win  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _setup(tmp_path, monkeypatch, engine=None):
    win, page, eng = _win(tmp_path, monkeypatch, text=PGN, name="Weiss.pgn", engine=engine or MultiPVEngine(EVALS))
    monkeypatch.setattr(win._eval_settings, "setValue", lambda *a, **k: None)   # echte QSettings schonen
    old = i18n.language()
    monkeypatch.setattr(i18n, "_LANG", old)                                     # nach dem Test zurück
    return win, page


def _other():
    return "de" if i18n.language() != "de" else "en"


def _pump(ms=300):
    loop = QtCore.QEventLoop()
    t = QtCore.QElapsedTimer()
    t.start()
    while t.elapsed() < ms:
        loop.processEvents(QtCore.QEventLoop.AllEvents, 20)


class _SlowEngine(MultiPVEngine):
    def analyse(self, *a, **k):
        import time
        time.sleep(0.2)
        return super().analyse(*a, **k)


# --- Theorieseite ---------------------------------------------------------------------------------
def test_theory_selection_report_and_filters_survive_language_switch(tmp_path, monkeypatch):
    win, page = _setup(tmp_path, monkeypatch)
    page.scope.setCurrentIndex(page.scope.findData(tp.SCOPE_FILE))
    page.file.setCurrentIndex(page.file.findData("Weiss.pgn"))
    page.start()
    _wait(page)
    rep = page.report
    page.view.setCurrentIndex(page.view.findData(tp.VIEW_OPP))
    page.text_filter.setText("Alapin")
    rows = page.table.rowCount()
    win._set_language(_other())
    new = win.theory_page
    assert new is not page and win.stack.currentWidget() is new
    assert new.scope.currentData() == tp.SCOPE_FILE and new.file.currentData() == "Weiss.pgn"
    assert new.color.currentData() == chess.WHITE
    assert new.report is rep and new.view.currentData() == tp.VIEW_OPP
    assert new.text_filter.text() == "Alapin" and new.table.rowCount() == rows
    assert "0 incomplete" in new.status.text() or "0 unvollständig" in new.status.text()


def test_running_analysis_is_not_cancelled_without_asking(tmp_path, monkeypatch):
    win, page = _setup(tmp_path, monkeypatch, engine=_SlowEngine(EVALS))
    asked = []
    monkeypatch.setattr(win, "_confirm_language_switch", lambda busy: asked.append(busy) or False)
    lang = i18n.language()
    page.start()
    _pump(300)
    assert page._thread is not None
    win._set_language(_other())                          # abgelehnt
    assert asked and asked[0] == [i18n.t("Theorieanalyse", "Theory analysis")]
    assert i18n.language() == lang and win.theory_page is page and page._thread is not None
    assert win._lang_actions[lang].isChecked()           # Menü-Häkchen bleibt auf der alten Sprache
    _wait(page)
    assert page.report is not None and page.report.state == "abgeschlossen"


def test_confirmed_switch_cancels_honestly_and_keeps_selection(tmp_path, monkeypatch):
    win, page = _setup(tmp_path, monkeypatch, engine=_SlowEngine(EVALS))
    monkeypatch.setattr(win, "_confirm_language_switch", lambda busy: True)
    page.scope.setCurrentIndex(page.scope.findData(tp.SCOPE_FILE))
    page.file.setCurrentIndex(page.file.findData("Weiss.pgn"))
    page.start()
    _pump(300)
    win._set_language(_other())
    new = win.theory_page
    assert new._thread is None and new.scope.currentData() == tp.SCOPE_FILE
    assert ("Sprachwechsel abgebrochen" in new.status.text()) or ("cancelled by the language change" in new.status.text())


def test_file_field_only_appears_when_a_file_must_be_chosen(tmp_path, monkeypatch):
    win, page = _setup(tmp_path, monkeypatch)
    page.scope.setCurrentIndex(page.scope.findData(tp.SCOPE_ALL))
    assert page.file.isHidden() and page.file_lbl.isHidden()          # ganzes Repertoire: keine Datei zu wählen
    page.scope.setCurrentIndex(page.scope.findData(tp.SCOPE_FILE))
    assert not page.file.isHidden() and page.file.isEnabled()
    assert page.file.currentData() is None                              # nichts vorbelegt


# --- übrige Seiten ----------------------------------------------------------------------------------
def test_sparring_board_shows_the_running_game_after_switch(tmp_path, monkeypatch):
    win, page = _setup(tmp_path, monkeypatch)
    monkeypatch.setattr(win, "_spar_evaluate", lambda: None)
    monkeypatch.setattr(win, "_spar_engine_move", lambda: None)
    win._spar_new_game(chess.WHITE, from_opening=False)
    for u in ("e2e4", "e7e5", "g1f3"):
        win._spar_board.push_uci(u)
    win._set_language(_other())
    assert win.stack.currentIndex() == 4
    assert win.spar_board.board.fen() == win._spar_board.fen()


def test_explorer_keeps_its_position(tmp_path, monkeypatch):
    win, page = _setup(tmp_path, monkeypatch)
    monkeypatch.setattr(win, "_explorer_fetch", lambda fen: None)
    win._open_explorer()
    win._explorer_board.push_uci("d2d4")
    win._set_language(_other())
    assert win.stack.currentIndex() == 6 and win.explorer_board.board.fen() == win._explorer_board.fen()


def test_game_viewer_keeps_game_position_and_title(tmp_path, monkeypatch):
    win, page = _setup(tmp_path, monkeypatch)
    win._open_game_viewer({"moves": ["e2e4", "e7e5", "g1f3"], "color": chess.WHITE, "opp": "Bob", "result": "1-0"})
    win._viewer_next()
    win._viewer_next()
    fen = win.viewer_board.board.fen()
    win._set_language(_other())
    assert win.stack.currentIndex() == 8 and win.viewer_board.board.fen() == fen
    assert "Bob" in win.viewer_title.text() and win._viewer_pos == 2


def test_game_review_list_is_shown_again(tmp_path, monkeypatch):
    win, page = _setup(tmp_path, monkeypatch)
    shown = []
    real = win._render_game_reviews
    win._game_review_results = [{"status": "unknown"}]
    monkeypatch.setattr(type(win), "_render_game_reviews",
                        lambda self, results: shown.append(results) or None)
    win._set_language(_other())
    assert shown == [[{"status": "unknown"}]]
    assert real is not None


def test_editor_keeps_tree_and_node(tmp_path, monkeypatch):
    win, page = _setup(tmp_path, monkeypatch)
    win._open_editor()
    tree = win.editor_tree
    node = tree.nodes[tree.root_id].children_ids[0]
    win._editor_goto_node(node)
    win._set_language(_other())
    assert win.stack.currentIndex() == 9 and win.editor_tree is tree and win.editor_node == node
    assert win.editor_tree_combo.currentData() == tree.id


def test_repertoire_check_result_is_shown_again_and_cancel_is_honest(tmp_path, monkeypatch):
    win, page = _setup(tmp_path, monkeypatch)
    win._open_tuv()
    win._tuv_run_sig = win._repertoire_signature()
    win._on_tuv_finished([], checked=4, total=4, reused=0)
    text = win.tuv_status.text()
    win._set_language(_other())
    assert win.stack.currentIndex() == 3 and win._tuv_shown_sig is not None   # Ergebnis gilt weiter
    assert ("Vollständig geprüft" in win.tuv_status.text()) or ("Fully checked" in win.tuv_status.text())
    assert win.tuv_status.text() != text                  # gleiche Aussage, jetzt in der anderen Sprache
    # laufende Prüfung + bestätigter Wechsel -> ehrlicher Abbruch-Hinweis
    monkeypatch.setattr(win, "_confirm_language_switch", lambda busy: True)
    win._tuv_thread = QtCore.QThread()                    # »läuft«
    win._set_language(_other())
    assert ("Sprachwechsel abgebrochen" in win.tuv_status.text()) or ("cancelled by the language change" in win.tuv_status.text())
