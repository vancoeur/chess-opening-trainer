"""Nach einem Neustart am selben Tag: ausgefallene Nachfragen gelernter Züge kommen
wieder, und »Heute schon geübt« zählt den ganzen Tag (Achim 2026-12-09)."""
import os
from datetime import date, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

PGN_BLACK = """[Event "x"]
[ChapterName "Skandinavisch"]

1. e4 d5 2. exd5 Qxd5 3. Nc3 Qa5 *
"""


def _win(data, tmp_path, monkeypatch):
    import qt_app.main_window as mw
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    from qt_app import i18n
    monkeypatch.setattr(i18n, "_LANG", "en")
    return win


def _play(win):
    tr = win._tree_trainer
    m = chess.Move.from_uci(tr.expected_solution().uci)
    win._tree_drill_on_move(m.from_square, m.to_square)


def test_learned_then_quit_recall_comes_back_after_restart(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    win = _win(data, tmp_path, monkeypatch)
    f = tmp_path / "Schwarz Skandi.pgn"
    f.write_text(PGN_BLACK, encoding="utf-8")
    win._add_pgn_source(str(f))
    win._auto_fill_sides_by_filename()
    win._drill_learn_new = True
    win._start_due_session()
    for _ in range(3):                                   # alle drei neuen lernen …
        assert win._drill_learn_active
        _play(win)
    assert win._due_learned == 3 and win._due_queue      # … Nachfrage steht aus
    assert win._day().practised == 3 and len(win._day().pending_recall) == 3
    win.close()                                          # beendet — Nachfrage fiel aus

    win2 = _win(data, tmp_path, monkeypatch)             # Neustart, selber Tag
    win2._refresh_due_overview()
    txt = win2.home_forecast.text()
    assert "Plus 3 just-learned moves to check once more." in txt
    assert "Already practised today: 3." in txt
    assert "3" in win2.home_headline.text()
    win2._drill_learn_new = True
    win2._start_due_session()
    assert win2._due_total == 1                          # EINE Nachfrage-Linie
    for _ in range(3):
        assert not win2._drill_learn_active
        assert "once more" in win2.tree_drill_status.text().lower()
        _play(win2)
    assert not win2._due_queue
    assert win2._day().pending_recall == []              # abgehakt
    assert win2._day().practised == 3                    # Nachfrage zählt nicht doppelt
    assert "Practised today in total: 3." in win2.drill_summary_next.text()
    win2._refresh_due_overview()
    assert "check once more" not in win2.home_forecast.text()


def test_yesterdays_pending_recall_is_ignored(tmp_path, monkeypatch):
    from opening_trainer.day_progress import DayProgress
    data = tmp_path / "data"
    data.mkdir()
    old = DayProgress(data / "day_progress.json", date.today() - timedelta(days=1))
    old.practised = 9
    old.add_recall("x")
    old.save()
    win = _win(data, tmp_path, monkeypatch)
    assert win._day().practised == 0 and win._day().pending_recall == []
