"""»Heute fällig« übt Zugfolgen ab Zug 1, alle eigenen Züge selbst (Achim 2026-12-09)."""
import os
from datetime import date, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

from opening_trainer.repertoire_tree import RepertoireTree  # noqa: E402
from opening_trainer.scheduler import Card  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

Y = (date.today() - timedelta(days=1)).isoformat()
LATER = (date.today() + timedelta(days=20)).isoformat()


def _add(tree, parent, ucis):
    ids = []
    for u in ucis:
        parent = tree.add_child(parent, u).id
        ids.append(parent)
    return ids


def _win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    from qt_app import i18n
    monkeypatch.setattr(i18n, "_LANG", "en")
    win._drill_learn_new = False
    return win


def _card(win, tree, nid, due):
    b = chess.Board()
    for u in tree.path_to(nid):
        b.push_uci(u)
    win.position_schedule.set_card(b.epd(), Card(interval_days=10, ease=2.5, due=due, reps=3, last_reviewed=Y))
    return b.epd()


def _sicilian(win):
    """Schwarz: 1.e4 c5 2.Nf3 d6 3.d4 cxd4 — Abzweig 2.Nc3 Nc6."""
    t = RepertoireTree.new("Sizilianisch", "black")
    main = _add(t, t.root_id, ["e2e4", "c7c5", "g1f3", "d7d6", "d2d4", "c5d4"])
    side = _add(t, main[1], ["b1c3", "b8c6"])
    win.tree_store.add(t)
    for nid in (main[0], main[2], main[4], side[0]):
        _card(win, t, nid, LATER)                 # alles bekannt, nichts fällig …
    return t, main, side


def _play_expected(win):
    tr = win._tree_trainer
    m = chess.Move.from_uci(tr.expected_solution().uci)
    # in der Linie: den Zug DIESER Linie spielen
    child = win._line_path_child() if win._line_active() else None
    if child is not None:
        m = chess.Move.from_uci(child.move_uci)
    win._tree_drill_on_move(m.from_square, m.to_square)


def test_line_starts_at_move_one_and_known_moves_do_not_touch_the_plan(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    t, main, side = _sicilian(win)
    due_epd = _card(win, t, main[4], Y)            # … außer 3…cxd4
    known_epd = _card(win, t, main[0], LATER)
    win._start_due_session()
    assert win._due_total == 1
    tr = win._tree_trainer
    assert len(tr.board.move_stack) == 1           # nach 1.e4 — Start ab Zug 1
    assert "Line 1 of 1" in win.tree_drill_status.text()
    assert "keep following" in win.tree_drill_status.text()          # bekannter Zug
    _play_expected(win)                            # 1…c5 (bekannt)
    assert win.position_schedule.card_for(known_epd).due == LATER      # unverändert
    assert win._due_passed == 0 and not win.stats_store.events
    assert [m.uci() for m in win._tree_trainer.board.move_stack][-1] == "g1f3"   # Gegner folgt der Linie
    _play_expected(win)                            # 2…d6
    assert "counts for your schedule" in win.tree_drill_status.text()   # fälliger Zug
    _play_expected(win)                            # 3…cxd4 — fällig
    assert win._due_passed == 1
    assert win.position_schedule.card_for(due_epd).due > date.today().isoformat()
    assert not win._due_queue and not win.drill_summary.isHidden()
    assert "1 due move in 1 line" in win.drill_summary_stats.text()


def test_forgotten_known_move_counts_and_comes_back(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    t, main, side = _sicilian(win)
    _card(win, t, main[4], Y)
    known_epd = _card(win, t, main[0], LATER)
    win._start_due_session()
    tr = win._tree_trainer
    bad = next(m for m in tr.board.legal_moves if m.uci() not in ("c7c5",))
    win._tree_drill_on_move(bad.from_square, bad.to_square)   # 1…c5 vergessen
    assert "Not yet" in win.tree_drill_status.text()
    assert len(win.stats_store.events) == 1 and not win.stats_store.events[0].correct
    _play_expected(win)                            # mit Hilfe richtig
    assert win.position_schedule.card_for(known_epd).reps == 0          # Lernplan zurückgesetzt
    assert win._due_total == 2                     # am Rundenende noch einmal
    _play_expected(win)
    _play_expected(win)                            # Linie fertig
    assert "missed earlier" in win.tree_drill_status.text()             # Nachfrage 1…c5
    _play_expected(win)
    assert not win._due_queue
    assert "1 known move forgotten on the way" in win.drill_summary_stats.text()


def test_other_prepared_move_is_not_a_mistake_but_line_goes_on(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    w = RepertoireTree.new("Weiß", "white")
    a = _add(w, w.root_id, ["e2e4", "e7e5", "g1f3"])
    b = _add(w, w.root_id, ["d2d4", "d7d5"])
    win.tree_store.add(w)
    _card(win, w, w.root_id, LATER)
    _card(win, w, a[1], Y)                         # fällig: nach 1.e4 e5
    win._start_due_session()
    tr = win._tree_trainer
    assert len(tr.board.move_stack) == 0           # Weiß beginnt
    win._tree_drill_on_move(chess.D2, chess.D4)    # 1.d4 — auch vorbereitet, aber andere Linie
    assert "also prepared" in win.tree_drill_status.text().lower()
    assert len(win._tree_trainer.board.move_stack) == 0 and not win.stats_store.events
    win._tree_drill_on_move(chess.E2, chess.E4)
    win._tree_drill_on_move(chess.G1, chess.F3)    # fällig
    assert win._due_passed == 1 and not win._due_queue


def test_two_branches_two_runs_white_and_black_alternate(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    t, main, side = _sicilian(win)
    _card(win, t, main[4], Y)
    _card(win, t, side[0], Y)                      # 2.Nc3 Nc6 fällig
    w = RepertoireTree.new("Weiß", "white")
    a = _add(w, w.root_id, ["d2d4", "d7d5", "c2c4"])
    win.tree_store.add(w)
    _card(win, w, w.root_id, Y)
    _card(win, w, a[1], Y)
    win._start_due_session()
    assert win._due_total == 3                     # Weiß-Linie + zwei Schwarz-Äste
    sides = [c for _t, _n, c in win._due_queue]
    assert sides[0] != sides[1]                    # abwechselnd
    while win._due_queue:
        _play_expected(win)
    assert win._due_passed == 4 and win._due_wobbled == 0


def test_unlearned_move_on_the_way_is_shown_but_not_scheduled(tmp_path, monkeypatch):
    from opening_trainer.scheduler import is_new
    import opening_trainer.position_schedule_store as pss
    monkeypatch.setattr(pss, "new_limit_for_backlog", lambda *a, **k: 0)   # heute keine Neuen mehr
    win = _win(tmp_path, monkeypatch)
    win._drill_learn_new = True
    t, main, side = _sicilian(win)
    win.position_schedule.cards.pop(_card(win, t, main[2], LATER))    # 2…d6 nie gelernt
    _card(win, t, main[4], Y)
    win._start_due_session()
    _play_expected(win)                                               # 1…c5
    assert "not learned yet" in win.tree_drill_status.text()
    d6 = win._tree_trainer.board.epd()
    _play_expected(win)                                               # nachgespielt
    assert is_new(win.position_schedule.card_for(d6))                 # NICHT eingeplant
    assert win._due_learned == 0
    _play_expected(win)                                               # 3…cxd4 fällig
    assert win._due_passed == 1 and not win._due_queue
