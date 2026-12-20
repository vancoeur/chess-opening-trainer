"""Redteam 2026-12-19: sechs Stellen, an denen die Theorieanalyse ein falsches Ergebnis zeigte."""
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
import pytest  # noqa: E402
from PySide6 import QtCore, QtWidgets  # noqa: E402

from opening_trainer import engine_config as ec  # noqa: E402
from opening_trainer import finding_check as fc  # noqa: E402
from opening_trainer import theory as th  # noqa: E402
from opening_trainer.analysis_cache import AnalysisCache, cached_position_keys  # noqa: E402
from tests.test_engine_infra import MultiPVEngine  # noqa: E402
from tests.test_proposals_ui import _flow, _own  # noqa: E402
from tests.test_theory_ui import _wait, _win  # noqa: E402

BLACK = '[Event "Franzoesisch"]\n\n1. e4 e6 2. d4 d5 3. Nc3 Nf6 *\n'


@pytest.fixture(autouse=True)
def _english(monkeypatch):
    from qt_app import i18n
    monkeypatch.setattr(i18n, "_LANG", "en")


def _two_files(tmp_path, monkeypatch):
    win, page, eng = _win(tmp_path, monkeypatch)
    pgn = tmp_path / "Schwarz.pgn"
    pgn.write_text(BLACK)
    win._add_pgn_source(str(pgn))
    win._assign_side_for_file("Schwarz.pgn", "black")
    page.refresh_selection()
    return win, page, eng


# ---------- 1: der Haken gehört zur Auswahl ----------
def test_tick_disappears_when_something_else_is_selected(tmp_path, monkeypatch):
    win, page, _ = _two_files(tmp_path, monkeypatch)
    page.start()
    _wait(page)
    assert page.step_states()[0] == "done" and not page.stale_text()
    page.color.setCurrentIndex(1)                                       # Schwarz statt Weiß
    assert page.step_states()[0] == "next" and "✓" not in page.start_btn.text()
    assert "Weiss.pgn" in page.stale_lbl.text() and not page.stale_lbl.isHidden()
    assert page.stale_text() in page.s3_sub.text() and page.stale_text() in page.flow._progress_text()
    assert not page.box2.isHidden()                                     # Meisterpartien bleiben erreichbar
    page.color.setCurrentIndex(0)
    assert page.step_states()[0] == "done" and page.stale_lbl.isHidden()
    page.scope.setCurrentIndex(1)                                       # dieselben Kapitel, nur anders gewählt
    page.file.setCurrentIndex(page.file.findData("Weiss.pgn"))
    assert page.step_states()[0] == "done"
    page.file.setCurrentIndex(page.file.findData("Schwarz.pgn"))
    assert page.step_states()[0] == "next"
    page.scope.setCurrentIndex(2)
    page.file.setCurrentIndex(page.file.findData("Weiss.pgn"))
    page.chapters.item(1).setCheckState(QtCore.Qt.Checked)              # nur eins von zwei Kapiteln
    assert page.step_states()[0] == "next"


def test_tick_disappears_when_depth_or_history_changes_but_not_for_speed(tmp_path, monkeypatch):
    win, page, _ = _win(tmp_path, monkeypatch)
    page.start()
    _wait(page)
    page.profile.setCurrentIndex(page.profile.findData("schnell"))      # weniger Kerne, gleiche Tiefe
    assert page.step_states()[0] == "done"
    page.profile.setCurrentIndex(page.profile.findData("tiefe"))
    assert page.step_states()[0] == "next" and "22" in page.stale_lbl.text()
    page.profile.setCurrentIndex(page.profile.findData("theorie"))
    page.history.setChecked(True)
    assert page.step_states()[0] == "next"
    page.history.setChecked(False)
    assert page.step_states()[0] == "done"


# ---------- 2: keine Entwarnung nach einem Abbruch ----------
def test_no_all_clear_after_a_cancelled_run(tmp_path, monkeypatch):
    win, flow, _ck = _flow(tmp_path, monkeypatch, [])
    page = win.theory_page
    monkeypatch.setattr(page, "_color_steps", type(page)._color_steps.__get__(page))    # hier zählt die echte Anzeige
    page.report.state = th.STATE_CANCELLED
    page.report.progress = th.Progress(total=48357, done=3, state=th.STATE_CANCELLED)
    flow.refresh()
    flow._show(None)
    page._color_steps()
    for text in (flow.empty.text(), page.s3_sub.text(), flow.progress_lbl.text()):
        assert "48,354" in text.replace(" ", ",")
    assert "No own moves that" not in flow.empty.text() and "No own moves to review" not in page.s3_sub.text()
    page.report.state = th.STATE_DONE
    flow._show(None)
    assert not page.unchecked_text() and "No own moves that" in flow.empty.text()


# ---------- 3: ohne Farbe wird gefragt ----------
@pytest.mark.parametrize("answer", [None, 0, 1])
def test_chapters_without_colour_ask_before_the_start(tmp_path, monkeypatch, answer):
    win, page, _ = _win(tmp_path, monkeypatch)
    for tr in win.tree_store.all():
        tr.side = "none"
    page.scope.setCurrentIndex(1)
    page.file.setCurrentIndex(page.file.findData("Weiss.pgn"))
    assert "colour" in page.missing_text()
    page.start_btn.click()
    assert page._thread is None and page._colour_box.isVisible()        # nicht geraten
    if answer is None:
        page._colour_box.reject()
        assert page._thread is None and page.report is None
        return
    page._colour_btns[answer].click()
    _wait(page)
    assert page.report.color == (chess.WHITE, chess.BLACK)[answer]
    assert {chess.Board(r.fen).turn for r in page.report.own} == {page.report.color}


def test_chapters_with_colour_never_ask(tmp_path, monkeypatch):
    win, page, _ = _win(tmp_path, monkeypatch)
    page.start_btn.click()
    _wait(page)
    assert page.report is not None and not hasattr(page, "_colour_box")


# ---------- 4: verstellte Schwellen verstecken nichts ----------
def test_extreme_thresholds_keep_findings_and_control_search(tmp_path, monkeypatch):
    extreme = th.ThresholdSettings.from_dict({g: {"investigate": 5000, "high": 5000, "urgent": 5000}
                                              for g in ("relative", "absolute")})
    assert extreme.relative.priority(40) == th.PRIO_CHECK and extreme.relative.priority(20) == th.PRIO_NONE
    assert (extreme.relative.high, extreme.absolute.investigate) == (5000, 50)
    strict = {"relative": {"investigate": 10, "high": 20, "urgent": 30}, "absolute": th.AbsThresholds().to_dict()}
    assert th.ThresholdSettings.from_dict(strict).relative.investigate == 10        # genauer darf man immer
    win, page, _ = _win(tmp_path, monkeypatch)
    page.start()
    _wait(page)
    normal = [(r.move_uci, r.compare_loss_cp) for r in page.report.own]
    assert any(c is not None for _m, c in normal)
    page.thresholds = extreme
    page.start()
    _wait(page)
    assert [(r.move_uci, r.compare_loss_cp) for r in page.report.own] == normal
    from opening_trainer import revision as rv
    assert rv.final_status(page.report, None)["findings_processed"]["state"] == rv.FS_OPEN


# ---------- 5: ohne Meisterdaten keine erfundene Zahl ----------
def test_no_invented_game_count_without_master_data(tmp_path, monkeypatch):
    from dataclasses import asdict
    from opening_trainer import proposals as pr
    a = _own("a", "Pirc A6a", 90)
    win, flow, ck = _flow(tmp_path, monkeypatch, [a])
    item = {"state": fc.INFO, "new": a.best_uci, "why": fc.R_MATERIAL, "old": a.move_uci, "games": None,
            "material": {a.best_uci: -1}, "evals": {a.move_uci: [0, 0], a.best_uci: [90, 90]}, "depth": 30, "lines": {},
            "settings": asdict(ck.settings), "at": pr.now_iso(), "had_token": False}
    monkeypatch.setattr(ck, "result", lambda *k: item)
    flow.items = flow._collect()
    flow._show(flow._view(a))
    text = flow.headline.text() + flow.explain.text()
    assert "master games: 0" not in text and "can stay" not in text and "without master games" in text
    item["games"] = {a.move_uci: 900}                                   # mit Daten bleibt alles wie bisher
    flow._show(flow._view(a))
    assert "master games: 0" in flow.explain.text() and "can stay" in flow.headline.text()


# ---------- 6: Kerne und Speicher werfen keine Rechnung weg ----------
def _engine():
    eng = MultiPVEngine()
    cfg = {"Threads": 1, "Hash": 16, "EvalFile": "n"}
    eng.protocol = SimpleNamespace(config=cfg)
    eng.options = {}
    eng.configure = lambda o: cfg.update({k: v for k, v in o.items() if k in cfg})
    return eng


def test_other_cores_and_memory_reuse_every_result(tmp_path, monkeypatch):
    win, page, eng = _win(tmp_path, monkeypatch, engine=_engine())
    sf = tmp_path / "fake-sf"
    sf.write_bytes(b"x")
    plan = th.build_plan(page.selected_trees(), chess.WHITE, False)
    cache = AnalysisCache()

    def run(key, **kw):
        from dataclasses import replace
        prof = replace(ec.DEFAULT_PROFILES[key], **kw)
        ids = page._cache_ids(prof, False)
        shown = len(cached_position_keys(cache, prof.depth, prof.multipv, prof.clear_hash, ids)
                    & {x.key for x in plan.tasks})
        rep = th.TheoryRunner(plan, _engine(), prof, engine_path=str(sf), cache=cache).run()
        assert rep.state == th.STATE_DONE
        assert shown == rep.progress.from_cache                        # die Vorschau sagt, was der Lauf tut
        return rep
    first = run("theorie")
    assert first.progress.from_cache == 0
    again = run("schnell")
    assert again.progress.from_cache == plan.total and again.engine_id != first.engine_id      # ehrlich ausgewiesen
    assert run("theorie", threads=1, hash_mb=2048).progress.from_cache == plan.total
    assert run("theorie", multipv=5).progress.from_cache == 0                                  # andere Rechnung


def test_preview_ignores_results_of_another_stockfish():
    c = AnalysisCache()
    c.put_analysis("alt", 22, "p", {"complete": True, "depth": 22, "multipv": 3})
    assert cached_position_keys(c, 22, 3, False, {"neu"}) == set()
    assert cached_position_keys(c, 22, 3, False, {"alt", "neu"}) == cached_position_keys(c, 22, 3) == {"p"}


def test_existing_results_of_the_standard_profile_stay_valid():
    """Die 6.477 schon gerechneten Stellungen liegen unter der Kennung des Standardprofils."""
    from opening_trainer.engine_analysis import CACHE_SPEED, engine_fingerprint
    assert CACHE_SPEED == ec.DEFAULT_PROFILES["theorie"].engine_options()
    eng = _engine()
    eng.configure({"Threads": 4, "Hash": 256})
    assert engine_fingerprint(eng, multipv=3) == engine_fingerprint(_engine(), multipv=3, speed=CACHE_SPEED)


# ---------- Nachprüfung durch das Redteam am selben Tag ----------
def test_tick_survives_leaving_and_coming_back(tmp_path, monkeypatch):
    win, page, _ = _win(tmp_path, monkeypatch)
    page.scope.setCurrentIndex(2)
    page.chapters.item(0).setCheckState(QtCore.Qt.Checked)
    page.start()
    _wait(page)
    win.stack.setCurrentIndex(0)
    win._open_theory()
    assert page.chapters.item(0).checkState() == QtCore.Qt.Checked and page.step_states()[0] == "done"


def test_chosen_colour_survives_in_a_mixed_file(tmp_path, monkeypatch):
    win, page, _ = _win(tmp_path, monkeypatch)
    win.tree_store.all()[0].side = "none"
    page.scope.setCurrentIndex(1)
    page.file.setCurrentIndex(page.file.findData("Weiss.pgn"))
    assert page.color.currentData() == chess.WHITE
    page.start()
    assert "other colour" in page._colour_box.text()
    page._colour_btns[1].click()
    _wait(page)
    win.stack.setCurrentIndex(0)
    win._open_theory()
    assert page.color.currentData() == chess.BLACK and page.step_states()[0] == "done"


def test_tick_disappears_when_the_repertoire_changed(tmp_path, monkeypatch):
    win, page, _ = _win(tmp_path, monkeypatch)
    page.start()
    _wait(page)
    tr = next(x for x in page.selected_trees() if x.name == "Schottisch")
    leaf = next(n for n in tr.nodes.values() if not n.children_ids)
    win.stack.setCurrentIndex(0)
    tr.add_child(leaf.id, "f3d4")
    win._open_theory()
    assert page.step_states()[0] == "next" and "has changed" in page.stale_lbl.text()


def test_content_key_ignores_what_lies_beyond_the_limit(tmp_path, monkeypatch):
    win, page, _ = _win(tmp_path, monkeypatch)
    trees = page.selected_trees()
    short, whole = th.content_key(trees, 2), th.content_key(trees, None)
    tr = next(x for x in trees if x.name == "Schottisch")
    tr.add_child(next(n for n in tr.nodes.values() if not n.children_ids).id, "f3d4")
    assert th.content_key(trees, 2) == short and th.content_key(trees, None) != whole
    assert th.content_key(list(reversed(trees)), None) == th.content_key(trees, None)


def test_table_says_that_it_is_incomplete_or_belongs_elsewhere(tmp_path, monkeypatch):
    win, page, _ = _two_files(tmp_path, monkeypatch)
    page.start()
    _wait(page)
    assert page.table_note.isHidden()
    page.color.setCurrentIndex(1)
    assert not page.table_note.isHidden() and "different selection" in page.table_note.text()
    page.color.setCurrentIndex(0)
    page.report.state, page.report.progress.done = th.STATE_CANCELLED, 1
    page._color_steps()
    assert "not finished" in page.table_note.text()


def test_preview_follows_a_quick_change_of_profile(tmp_path, monkeypatch):
    import time
    win, page, _ = _win(tmp_path, monkeypatch)
    seen = []

    def job(trees):
        depth = page._profile().depth

        def run():
            time.sleep(0.2)
            return th.PlanPreview(100, 100, 100 if depth == 22 else 0, 20)
        return run
    monkeypatch.setattr(page, "_preview_job", job)
    page.update_preview_later()
    page.profile.setCurrentIndex(page.profile.findData("tiefe"))
    page._preview_timer.stop()
    page.update_preview_later()
    end = time.monotonic() + 3
    while page._later_key is not None and time.monotonic() < end:
        QtCore.QCoreApplication.processEvents(QtCore.QEventLoop.AllEvents, 20)
    seen.append(page.cache_note.text())
    assert seen[-1].startswith("0 of them")


def test_engine_dialog_refreshes_the_open_page(tmp_path, monkeypatch):
    from dataclasses import replace
    win, page, _ = _win(tmp_path, monkeypatch)
    page.start()
    _wait(page)
    win.engine_settings.profiles["theorie"] = replace(win.engine_settings.profile("theorie"), depth=30)
    page.settings_changed()
    assert "✓" not in page.start_btn.text() and not page.stale_lbl.isHidden() and page._preview_timer.isActive()


def test_reference_profile_never_mixes_core_counts(tmp_path, monkeypatch):
    from dataclasses import replace
    win, page, _ = _win(tmp_path, monkeypatch)
    plan, cache = th.build_plan(page.selected_trees(), chess.WHITE, False), AnalysisCache()
    ref = ec.DEFAULT_PROFILES["referenz"]
    th.TheoryRunner(plan, _engine(), replace(ref, threads=8), cache=cache).run()
    assert th.TheoryRunner(plan, _engine(), ref, cache=cache).run().progress.from_cache == 0
    assert th.TheoryRunner(plan, _engine(), ref, cache=cache).run().progress.from_cache == plan.total


def test_step_two_never_contradicts_a_check_without_master_games(tmp_path, monkeypatch):
    from dataclasses import asdict
    a = _own("a", "Pirc A6a", 90)
    win, flow, ck = _flow(tmp_path, monkeypatch, [a])
    item = {"state": fc.INFO, "new": a.best_uci, "why": fc.R_MATERIAL, "old": a.move_uci, "games": None,
            "material": {a.best_uci: -1}, "evals": {a.move_uci: [0, 0], a.best_uci: [90, 90]}, "depth": 30, "lines": {},
            "settings": asdict(ck.settings), "at": "2026-12-19T10:00:00+00:00", "had_token": True}
    monkeypatch.setattr(ck, "result", lambda *k: item)
    monkeypatch.setattr(flow, "_master_games", lambda r: {a.best_uci: 1646, a.move_uci: 900})
    flow.items = flow._collect()
    flow._show(flow._view(a))
    assert flow.headline.text().startswith("Open:") and flow.keep_btn.objectName() != "primary"
    assert "checked without master games" in flow.explain.text() and "1646" in flow.card_best[1].text()
    assert "not included" in flow._proof(flow._view(a), item) and flow._state(a) == fc.INFO


def test_games_of_club_players_are_not_master_games(tmp_path, monkeypatch):
    a = _own("a", "Pirc A6a", 90)
    win, flow, _ck = _flow(tmp_path, monkeypatch, [a])
    monkeypatch.undo()
    res = SimpleNamespace(status="ok", moves=[SimpleNamespace(uci=a.best_uci, total=40000)])
    flow.page.report.database = SimpleNamespace(source="lichess", results={"a": res})
    assert type(flow)._master_games(flow, a) is None
    flow.page.report.database.source = "masters"
    assert type(flow)._master_games(flow, a) == {a.best_uci: 40000}


def test_ticks_survive_a_reload_of_the_unchanged_file(tmp_path, monkeypatch):
    win, page, _ = _win(tmp_path, monkeypatch)
    page.scope.setCurrentIndex(2)
    page.chapters.item(1).setCheckState(QtCore.Qt.Checked)
    page.start()
    _wait(page)
    for tr in win.tree_store.all():
        tr.id = "neu-" + tr.id                                          # so kommt ein Neuabgleich zurück
    page.refresh_selection()
    assert [tr.name for tr in page.selected_trees()] == ["Schottisch"] and page.step_states()[0] == "done"


def test_opened_report_notices_a_changed_file(tmp_path, monkeypatch):
    win, page, _ = _win(tmp_path, monkeypatch)
    page.start()
    _wait(page)
    path = page.save_report(str(tmp_path / "bericht.json"))
    page.open_report(str(path))
    assert page.step_states()[0] == "done"
    with open(tmp_path / "Weiss.pgn", "a") as fh:
        fh.write("\n")
    page.refresh_selection()
    assert page.step_states()[0] == "next" and "file has been changed" in page.stale_lbl.text()


def test_engine_settings_open_in_front_of_the_accuracy_window(tmp_path, monkeypatch):
    win, page, _ = _win(tmp_path, monkeypatch)
    seen = {}

    def inside():
        win._show_engine_settings()
        seen["parent"] = win._eng_dialog.parent()
        win._eng_dialog.reject()
        next(b for b in page.acc_dialog.findChildren(QtWidgets.QPushButton) if b.text() in ("Done", "Fertig")).click()

    QtCore.QTimer.singleShot(0, inside)
    QtCore.QTimer.singleShot(20000, page.acc_dialog.reject)      # Notbremse: nie hängen bleiben
    assert page.acc_dialog.exec() == QtWidgets.QDialog.Accepted
    assert seen["parent"] is page.acc_dialog
    win._show_engine_settings()                     # aus dem Menü: wie bisher am Hauptfenster
    assert win._eng_dialog.parent() is win
    win._eng_dialog.reject()


def test_save_checks_the_typed_engine_path(tmp_path, monkeypatch):
    from opening_trainer.engine_config import EngineCapabilities, OptionSpec
    win, page, _ = _win(tmp_path, monkeypatch)
    caps = EngineCapabilities("Stockfish 18", "x", "/sf", {
        "Threads": OptionSpec("spin", 1, 1, 1024), "Hash": OptionSpec("spin", 16, 1, 99999),
        "MultiPV": OptionSpec("spin", 1, 1, 256)})
    real = win._engine_probe                        # nur »Feld leer« wird ersetzt, der falsche Pfad echt geprüft
    monkeypatch.setattr(win, "_engine_probe", lambda p: real(p) if p.strip() else (caps, None))
    win._show_engine_settings()
    win._eng_path.setText("/gibtsnicht")
    win._eng_save()
    assert win._eng_dialog.isVisible() and win._eng_warn.text().startswith("✗")
    assert "/gibtsnicht" in win._eng_info.text()
    assert win.engine_settings.stockfish_path is None and not win.engine_settings_path.exists()
    win._eng_path.setText(" ")                      # Feld leeren = mitgelieferte Engine, »Save« genügt
    win._eng_save()
    assert not win._eng_dialog.isVisible() and win.engine_settings.stockfish_path is None
    assert win.engine_settings_path.exists()


def test_a_stored_wrong_path_does_not_shrink_the_profiles(tmp_path, monkeypatch):
    from opening_trainer.engine_config import EngineCapabilities, OptionSpec
    win, page, _ = _win(tmp_path, monkeypatch)
    caps = EngineCapabilities("Stockfish 18", "x", "/sf", {
        "Threads": OptionSpec("spin", 1, 1, 1024), "Hash": OptionSpec("spin", 16, 1, 99999),
        "MultiPV": OptionSpec("spin", 1, 1, 256)})
    real = win._engine_probe
    monkeypatch.setattr(win, "_engine_probe", lambda p: real(p) if p.strip() else (caps, None))
    before = dict(win.engine_settings.profiles)
    win.engine_settings.stockfish_path = "/gibtsnicht"      # so stand es schon in der Datei
    win._show_engine_settings()
    win._eng_path.setText("")
    win._eng_save()
    assert win.engine_settings.stockfish_path is None and win.engine_settings.profiles == before
