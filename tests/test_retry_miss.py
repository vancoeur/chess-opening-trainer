"""Achim 2026-12-08 (Redteam): ein falsch gespielter Zug kommt am Ende DERSELBEN
Runde noch einmal zur Abfrage — sonst wird er erst morgen wieder selbst gesucht."""
import os
from datetime import date, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

from opening_trainer.scheduler import Card  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

PGN_BLACK = """[Event "x"]
[ChapterName "Skandinavisch"]

1. e4 d5 2. exd5 Qxd5 3. Nc3 Qa5 *
"""


def _win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    from qt_app import i18n
    monkeypatch.setattr(i18n, "_LANG", "en")
    f = tmp_path / "Schwarz Skandi.pgn"
    f.write_text(PGN_BLACK, encoding="utf-8")
    win._add_pgn_source(str(f))
    win._auto_fill_sides_by_filename()
    # alle Stellungen sind fällige Wiederholungen (gestern fällig)
    from opening_trainer.tree_session import build_user_position_index
    y = (date.today() - timedelta(days=1)).isoformat()
    for epd in build_user_position_index(win._trainable_trees("black"), chess.BLACK):
        win.position_schedule.set_card(epd, Card(interval_days=3, ease=2.5, due=y, reps=2, last_reviewed=y))
    win._drill_learn_new = False
    return win


def _play(win, right: bool):
    tr = win._tree_trainer
    sol = chess.Move.from_uci(tr.expected_solution().uci)
    if right:
        win._tree_drill_on_move(sol.from_square, sol.to_square)
    else:
        bad = next(m for m in tr.board.legal_moves if m != sol)
        win._tree_drill_on_move(bad.from_square, bad.to_square)


def test_missed_position_comes_again_at_round_end(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win._start_due_session()
    total = win._due_total
    assert total == 1                             # drei fällige Züge = EINE Linie
    first_epd = win._tree_trainer.board.epd()
    _play(win, right=False)                       # Fehler …
    _play(win, right=True)                        # … dann mit Hilfe richtig
    assert win._due_total == total + 1            # hinten angehängt
    events_after_miss = len(win.stats_store.events)
    card_after_miss = win.position_schedule.card_for(first_epd)
    assert card_after_miss.reps == 0              # Fehler zählt im Lernplan
    while win._due_queue and win._tree_trainer.board.epd() != first_epd:
        _play(win, right=True)                    # die übrigen auf Anhieb
    assert win._tree_trainer.board.epd() == first_epd
    assert "missed earlier" in win.tree_drill_status.text()
    events_before_retry = len(win.stats_store.events)
    _play(win, right=True)                        # Nachfrage richtig
    card = win.position_schedule.card_for(first_epd)
    assert card.due == (date.today() + timedelta(days=1)).isoformat()   # morgen wieder
    assert len(win.stats_store.events) == events_before_retry          # keine Doppelzählung
    assert events_after_miss <= events_before_retry
    assert win._due_passed == 2 and win._due_wobbled == 1               # Erstversuche zählen
    assert win._due_retried == 1 and win._due_retry_ok == 1
    assert "1 of 1 misses right the second time" in win.drill_summary_stats.text()


def test_retry_missed_again_is_not_punished_twice_and_not_repeated(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win._start_due_session()
    first_epd = win._tree_trainer.board.epd()
    _play(win, right=False)
    _play(win, right=True)
    ease_after_miss = win.position_schedule.card_for(first_epd).ease
    while win._tree_trainer.board.epd() != first_epd:
        _play(win, right=True)
    total = win._due_total
    events = len(win.stats_store.events)
    _play(win, right=False)                       # Nachfrage wieder falsch
    _play(win, right=True)
    assert win.position_schedule.card_for(first_epd).ease == ease_after_miss   # nicht doppelt
    assert win._due_total == total                # nicht endlos wieder angehängt
    assert len(win.stats_store.events) == events  # Statistik zählt nur den Erstversuch
    assert win._due_retry_ok == 0
