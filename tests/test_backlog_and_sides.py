"""Achim 2026-12-08 (Redteam): (1) keine neuen Stellungen, solange der Rückstau groß
ist; (3) Weiß und Schwarz kommen in »Heute fällig« abwechselnd, nicht im Block."""
import os
from datetime import date, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

from opening_trainer.position_schedule_store import (  # noqa: E402
    NEW_PAUSE_BACKLOG, NEW_PER_DAY, new_limit_for_backlog)
from opening_trainer.scheduler import Card  # noqa: E402
from opening_trainer.tree_session import interleave  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


# --- reine Logik ---------------------------------------------------------------

def test_new_limit_pauses_above_backlog():
    assert NEW_PAUSE_BACKLOG == 60
    assert new_limit_for_backlog(0) == NEW_PER_DAY
    assert new_limit_for_backlog(60) == NEW_PER_DAY          # genau 60: noch erlaubt
    assert new_limit_for_backlog(61) == 0                    # darüber: Pause
    assert new_limit_for_backlog(302) == 0


def test_interleave_alternates_and_keeps_order():
    assert interleave([1, 2, 3], ["a", "b"]) == [1, "a", 2, "b", 3]
    assert interleave([], ["a", "b"]) == ["a", "b"]
    assert interleave([1, 2], []) == [1, 2]


# --- App ---------------------------------------------------------------------

PGN_WHITE = """[Event "w"]
[ChapterName "Weiss Test"]

1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O *
"""
PGN_BLACK = """[Event "b"]
[ChapterName "Schwarz Test"]

1. e4 c6 2. d4 d5 3. Nc3 dxe4 4. Nxe4 Bf5 5. Ng3 Bg6 *
"""


def _win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    from qt_app import i18n
    monkeypatch.setattr(i18n, "_LANG", "en")
    for name, pgn in (("Weiss Test.pgn", PGN_WHITE), ("Schwarz Test.pgn", PGN_BLACK)):
        f = tmp_path / name
        f.write_text(pgn, encoding="utf-8")
        win._add_pgn_source(str(f))
    win._auto_fill_sides_by_filename()
    return win


def _make_due(win, n_fake: int = 0):
    """Alle echten Stellungen fällig machen (gestern) + ``n_fake`` erfundene fällige
    Karten, die in keinem Kapitel stehen (zählen nicht) — für den Rückstau-Test
    stattdessen echte Karten nutzen."""
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    from opening_trainer.tree_session import build_user_position_index
    for sn, color in (("white", chess.WHITE), ("black", chess.BLACK)):
        for epd in build_user_position_index(win._trainable_trees(sn), color):
            win.position_schedule.set_card(epd, Card(interval_days=3, ease=2.5, due=yesterday,
                                                     reps=2, last_reviewed=yesterday))


def test_sides_alternate_in_daily_round(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    _make_due(win)
    items = win._due_items()
    colors = [c for _, _, c in items]
    assert set(colors) == {chess.WHITE, chess.BLACK}
    # die ersten Stellungen wechseln sich ab, statt erst alle Weiß
    assert colors[0] != colors[1] and colors[1] != colors[2]


def test_no_new_positions_while_backlog_is_large(tmp_path, monkeypatch):
    """Mehr fällige Wiederholungen als die Grenze -> die Runde enthält KEINE neuen
    Stellungen, und die Startseite sagt warum. Grenze im Test klein (2) statt 60."""
    import opening_trainer.position_schedule_store as pss
    from opening_trainer.scheduler import is_new
    from opening_trainer.position_training import PositionTrainer
    from opening_trainer.tree_session import build_user_position_index
    win = _win(tmp_path, monkeypatch)
    assert not win._new_paused()
    assert win._due_items()                              # anfangs: neue Stellungen kommen
    monkeypatch.setattr(pss, "NEW_PAUSE_BACKLOG", 2)
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    epds = list(build_user_position_index(win._trainable_trees("black"), chess.BLACK))
    for epd in epds[:3]:                                 # 3 fällig > Grenze 2
        win.position_schedule.set_card(epd, Card(interval_days=3, ease=2.5, due=yesterday,
                                                 reps=2, last_reviewed=yesterday))
    assert win._new_paused()
    items = win._due_items()
    assert len(items) == 3
    for tree, node_id, color in items:
        tr = PositionTrainer(tree, color, start_node_id=node_id, auto_opponent=True)
        assert not is_new(win.position_schedule.card_for(tr.board.epd()))
    win._refresh_due_overview()
    text = win.home_forecast.text().lower()
    assert "paused" in text and "+ " not in text            # keine »+ N neue«
    # Rückstau wieder klein -> neue Stellungen kommen zurück
    for epd in epds[:2]:
        win.position_schedule.set_card(epd, Card(interval_days=3, ease=2.5,
                                                 due=(date.today() + timedelta(days=3)).isoformat(),
                                                 reps=3, last_reviewed=date.today().isoformat()))
    assert not win._new_paused()
    assert len(win._due_items()) > 1


def test_home_shows_no_pause_hint_when_backlog_small(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win._refresh_due_overview()
    assert "paused" not in win.home_forecast.text().lower()
    assert "new position" in win.home_forecast.text().lower()
