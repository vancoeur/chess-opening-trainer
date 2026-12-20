"""Korrekturen an der Übungsseite (Blitz, Frei durchspielen), freigegeben 2026-12-20.

Je Punkt mindestens ein Test, der OHNE die Korrektur fehlschlüge. Keine echten Nutzerdaten:
Datenordner in tmp_path, Sprache Deutsch."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from datetime import date, timedelta  # noqa: E402

from _learned import learn_all  # noqa: E402

import chess  # noqa: E402
import pytest  # noqa: E402
from PySide6 import QtCore, QtWidgets  # noqa: E402

from opening_trainer.repertoire_tree import RepertoireTree  # noqa: E402
from opening_trainer.scheduler import Card  # noqa: E402
from qt_app import i18n  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    prev = i18n.language()
    i18n.set_language("de")
    w = mw.MainWindow()
    yield w
    i18n.set_language(prev)
    w._blitz_stop()
    w._stop_all_threads()
    w.deleteLater()


def _tree(win, name, side, ucis):
    tr = RepertoireTree.new(name, side)
    p = tr.root_id
    for u in ucis:
        p = tr.add_child(p, u).id
    win.tree_store.add(tr)
    return tr


CARO = ["e2e4", "c7c6", "d2d4", "d7d5"]
LONG_CARO = ["e2e4", "c7c6", "d2d4", "d7d5", "b1c3", "d5e4"]


def _play(win, uci):
    m = chess.Move.from_uci(uci)
    win._tree_drill_on_move(m.from_square, m.to_square)


def _two_sided(win):
    w = _tree(win, "Weiss", "white", ["e2e4", "e7e5", "g1f3"])
    b = _tree(win, "Schwarz", "black", CARO)
    return w, b


# --- 1) Stellungsbuch je Farbe ---------------------------------------------

def _count_builds(monkeypatch):
    import opening_trainer.position_book as pb
    real = pb.build_position_book
    calls = []

    def counting(trees, color):
        calls.append(color)
        return real(trees, color)
    monkeypatch.setattr(pb, "build_position_book", counting)
    return calls


def test_book_is_kept_per_colour_and_rebuilt_after_change(win, monkeypatch):
    w, _b = _two_sided(win)
    calls = _count_builds(monkeypatch)
    for col in (chess.WHITE, chess.BLACK, chess.WHITE, chess.BLACK):
        win._transposition_book(col)
    assert calls == [chess.WHITE, chess.BLACK]           # je Farbe nur EINMAL gebaut
    w.add_child(w.root_id, "d2d4")                        # Baum geändert -> nur Weiß neu
    win._transposition_book(chess.WHITE)
    win._transposition_book(chess.BLACK)
    assert calls == [chess.WHITE, chess.BLACK, chess.WHITE]


def test_blitz_start_prebuilds_books_before_go(win, monkeypatch):
    _two_sided(win)
    learn_all(win)
    calls = _count_builds(monkeypatch)
    win._start_blitz_session()
    assert win._blitz_waiting                             # noch vor »Los«
    assert set(calls) == {c for _t, _n, c in win._blitz_pool}
    n = len(calls)
    for _ in range(6):
        win._blitz_present_current()
    assert len(calls) == n                                # die Uhr wartet auf kein Buch mehr


# --- 2) Überschriften --------------------------------------------------------

def test_titles_in_blitz_states(win):
    _tree(win, "W", "white", ["e2e4", "e7e5"])
    learn_all(win)
    win._start_blitz_session()
    assert win.drill_title.text() == "Bereit?"
    win._blitz_go()
    assert win.drill_title.text() == "Du bist am Zug"
    win._blitz_finish()
    assert win.drill_title.text() == "Zeit abgelaufen"
    win._tree_drill_solution()                            # Lösung nach Ablauf: Überschrift bleibt
    assert win.drill_title.text() == "Zeit abgelaufen"
    win._start_blitz_session()
    win._blitz_go()
    win._blitz_stop(left_page=True)
    assert win.drill_title.text() == "Runde beendet"


def test_titles_blitz_wrong_answer_shows_solution_title(win):
    _tree(win, "W", "white", ["e2e4", "e7e5"])
    learn_all(win)
    win._start_blitz_session()
    win._blitz_go()
    _play(win, "a2a3")
    win._blitz_show_answer(win._blitz_round, "e4")
    assert win.drill_title.text() == "Lösung"


def test_titles_free_play_states(win):
    b = _tree(win, "S", "black", CARO)
    win._start_tree_drill(b)
    assert win.drill_title.text() == "Du bist am Zug"
    _play(win, "c7c6")
    _play(win, "d7d5")                                    # Linie zu Ende
    assert win.drill_title.text() == "Linie zu Ende"
    win._start_tree_drill(b)
    win._tree_drill_solution()
    assert win.drill_title.text() == "Lösung"
    win.drill_manual_check.setChecked(True)               # manuell: Gegner am Zug
    win._start_tree_drill(b)
    assert win.drill_title.text() == "Gegner am Zug"
    none = _tree(win, "X", "none", ["e2e4"])
    win._start_tree_drill(none)
    assert win.drill_title.text() == "Farbe fehlt"


# --- 3) Statuszeile wächst mit dem Text --------------------------------------

def test_status_label_grows_with_two_line_text(win):
    b = _tree(win, "S", "black", CARO)
    win.resize(1440, 860)
    win.show()
    win._start_tree_drill(b)
    _app.processEvents()
    lab = win.tree_drill_status
    lab.setText("Schwarz am Zug — spiel eine deiner vorbereiteten Optionen: e5, c5, e6, d6, g6, Nf6, Nc6, "
                "b6 und noch ein längerer Zusatz, damit der Text sicher in mehrere Zeilen umbricht")
    _app.processEvents()
    _app.processEvents()
    need = lab.heightForWidth(lab.width())
    assert need > 30                                      # der Test ist nur sinnvoll, wenn es umbricht
    assert lab.height() >= need
    assert lab.textFormat() == QtCore.Qt.TextFormat.PlainText
    lab.setText("Kurz")
    _app.processEvents()
    assert lab.minimumHeight() == 30                      # und schrumpft wieder


# --- 4) Uhr springt nicht ------------------------------------------------------

def test_blitz_clock_position_independent_of_name_length(win):
    _tree(win, "W", "white", ["e2e4", "e7e5"])
    learn_all(win)
    win.resize(1440, 860)
    win.show()
    win._start_blitz_session()
    _app.processEvents()

    def clock_y():
        _app.processEvents()
        _app.processEvents()
        return win.blitz_clock.mapTo(win, QtCore.QPoint(0, 0)).y()
    win.tree_drill_name.setText("Caro-Kann")
    y_short = clock_y()
    win.tree_drill_name.setText("Caro-Kann Defense: Advance Variation, Short Variation")
    y_long = clock_y()
    assert y_short == y_long
    assert win.tree_drill_name.minimumHeight() > 0
    win._blitz_stop()
    assert win.tree_drill_name.minimumHeight() == 0       # in allen anderen Übungen wieder normal


def test_name_reserve_is_released_when_other_exercise_starts(win):
    b = _tree(win, "S", "black", CARO)
    _tree(win, "W", "white", ["e2e4", "e7e5"])
    learn_all(win)
    win._start_blitz_session()
    assert win.tree_drill_name.minimumHeight() > 0
    win._start_tree_drill(b)
    assert win.tree_drill_name.minimumHeight() == 0
    win._start_blitz_session()
    win.stack.setCurrentIndex(1)                          # Seitenwechsel beendet den Blitz
    assert win.tree_drill_name.minimumHeight() == 0


# --- 5) weitere vorbereitete Züge ----------------------------------------------

def _two_option_tree(win):
    tr = _tree(win, "W", "white", ["e2e4", "e7e5"])
    tr.add_child(tr.root_id, "d2d4")                      # zweite eigene Option am Start
    return tr


def test_solution_names_other_prepared_moves(win):
    tr = _two_option_tree(win)
    win._start_tree_drill(tr)
    assert win._also_prepared_text() == " (auch d4)"
    win._tree_drill_solution()
    assert win.tree_drill_status.text() == "Lösung: e4 (auch d4)"


def test_wrong_move_hint_names_other_prepared_moves(win):
    tr = _two_option_tree(win)
    win._start_tree_drill(tr)
    _play(win, "a2a3")
    assert win.tree_drill_status.text().endswith("Richtig wäre: e4 (auch d4)")


def test_blitz_answer_names_other_prepared_moves(win):
    _two_option_tree(win)
    learn_all(win)
    win._start_blitz_session()
    win._blitz_go()
    _play(win, "a2a3")
    win._blitz_show_answer(win._blitz_round, "e4")
    assert win.tree_drill_status.text() == "Richtig ist e4 (auch d4)"


def test_single_move_text_is_unchanged(win):
    tr = _tree(win, "W", "white", ["e2e4", "e7e5"])
    win._start_tree_drill(tr)
    assert win._also_prepared_text() == ""
    win._tree_drill_solution()
    assert win.tree_drill_status.text() == "Lösung: e4"


# --- 6) Freies Durchspielen lässt den Lernplan unberührt ----------------------------

def test_free_play_leaves_new_card_untouched_but_writes_stats(win):
    tr = _tree(win, "S", "black", CARO)
    b = chess.Board()
    b.push_san("e4")
    epd = b.epd()
    n0 = len(win.stats_store.events)
    win._start_tree_drill(tr)
    _play(win, "c7c6")
    _play(win, "d7d5")
    assert win.position_schedule.card_for(epd) == Card()
    assert len(win.stats_store.events) > n0               # Trefferquote bleibt
    assert "Wiederholung" not in win.tree_drill_feedback.text()


def test_free_play_leaves_learned_card_untouched_after_mistake(win):
    tr = _tree(win, "S", "black", CARO)
    b = chess.Board()
    b.push_san("e4")
    epd = b.epd()
    due = (date.today() + timedelta(days=5)).isoformat()
    win.position_schedule.set_card(epd, Card(interval_days=5, due=due, reps=2))
    before = win.position_schedule.card_for(epd)
    n0 = len(win.stats_store.events)
    win._start_tree_drill(tr)
    _play(win, "e7e5")                                    # Fehler
    _play(win, "c7c6")                                    # dann richtig (mit Hilfe)
    assert win.position_schedule.card_for(epd) == before  # kein Zurücksetzen
    assert len(win.stats_store.events) == n0 + 1          # Fehler steht in der Statistik


def test_targeted_round_still_grades_the_schedule(win):
    tr = _tree(win, "S", "black", CARO)
    b = chess.Board()
    b.push_san("e4")
    epd = b.epd()
    node = tr.children_of(tr.root_id)[0]
    before = Card(interval_days=1, due=date.today().isoformat(), reps=1)   # heute fällig
    win.position_schedule.set_card(epd, before)
    win._run_position_session([(tr, node.id, chess.BLACK)], "VARIANTE ÜBEN", kind="targeted")
    assert win._due_session
    _play(win, "c7c6")
    after = win.position_schedule.card_for(epd)
    assert after != before and after.reps == 2            # Runde benotet unverändert


# --- 7) Auswahlfenster --------------------------------------------------------------

def _fake_picker(monkeypatch, which):
    captured = {}

    def fake(parent, title, label, items, current=0, editable=True, *a, **k):
        captured["items"] = list(items)
        return items[which], True
    monkeypatch.setattr(QtWidgets.QInputDialog, "getItem", staticmethod(fake))
    return captured


def test_picker_distinguishes_equal_names(win, monkeypatch):
    t1 = _tree(win, "Gleich", "white", ["e2e4", "e7e5"])
    t2 = _tree(win, "Gleich", "white", ["e2e4", "e7e5"])
    cap = _fake_picker(monkeypatch, 1)
    win._drill_tree = None
    win.editor_tree = None
    win._open_tree_drill()
    items = cap["items"]
    assert len(set(items)) == 2 and items[1] == items[0] + " (2)"
    assert win._drill_tree is t2 and win._drill_tree is not t1   # zweite Wahl öffnet die zweite


def test_picker_is_sorted_by_eco(win, monkeypatch):
    from opening_trainer.opening_id import eco_sort_key
    trees = [_tree(win, "D", "white", ["d2d4", "d7d5"]),
             _tree(win, "C", "white", ["e2e4", "e7e5"]),
             _tree(win, "A", "white", ["c2c4", "e7e5"])]
    insertion = [win._tname_unique(tr) for tr in trees]
    cap = _fake_picker(monkeypatch, 0)
    win._drill_tree = None
    win.editor_tree = None
    win._open_tree_drill()
    items = cap["items"]
    assert items == sorted(items, key=eco_sort_key)
    assert items != insertion


# --- 8) Eröffnung ohne Farbe leert Zugfolge und Idee --------------------------------

def test_tree_without_side_clears_line_and_idea(win):
    b = _tree(win, "S", "black", CARO)
    win._start_tree_drill(b)
    assert win.tree_drill_line.text() != ""
    win.tree_drill_note.setText("alte Idee")
    win.tree_drill_note.setVisible(True)
    none = _tree(win, "X", "none", ["e2e4"])
    win._start_tree_drill(none)
    assert win.tree_drill_line.text() == ""
    assert not win.tree_drill_note.isVisibleTo(win) and win.tree_drill_note.text() == ""


# --- 9) laufende freie Linie nicht neu beginnen ---------------------------------------

def test_open_free_play_after_page_change_keeps_running_line(win):
    tr = _tree(win, "S", "black", LONG_CARO)
    win._start_tree_drill(tr)
    _play(win, "c7c6")
    running = win._tree_trainer
    win.stack.setCurrentIndex(1)                          # andere Seite
    win._open_tree_drill()
    assert win.stack.currentIndex() == 10
    assert win._tree_trainer is running                   # Linie nicht von vorn
    win._open_tree_drill()                                # schon auf Seite 10: wie bisher neu
    assert win._tree_trainer is not running


def test_open_free_play_restarts_after_the_opening_was_edited(win):
    """Redteam 2026-12-20: nach einer Änderung im Editor nicht in der alten Linie festhalten."""
    tr = _tree(win, "S", "black", LONG_CARO)
    win._start_tree_drill(tr)
    _play(win, "c7c6")
    running = win._tree_trainer
    win.stack.setCurrentIndex(9)
    tr.delete_subtree(running.node.id)                    # genau die aktuelle Stellung gelöscht
    win._open_tree_drill()
    assert win.stack.currentIndex() == 10
    assert win._tree_trainer is not running


def test_open_free_play_restarts_when_line_is_over(win):
    tr = _tree(win, "S", "black", CARO)
    win._start_tree_drill(tr)
    _play(win, "c7c6")
    _play(win, "d7d5")
    done = win._tree_trainer
    win.stack.setCurrentIndex(1)
    win._open_tree_drill()
    assert win._tree_trainer is not done


# --- 10) »Lösung zeigen« ausgrauen ---------------------------------------------------------

def test_solution_button_disabled_where_nothing_to_show(win):
    b = _tree(win, "S", "black", CARO)
    win._start_tree_drill(b)
    assert win.drill_solution_btn.isEnabled()
    _play(win, "c7c6")
    _play(win, "d7d5")                                    # Linienende
    assert not win.drill_solution_btn.isEnabled()
    win._start_tree_drill(b)
    assert win.drill_solution_btn.isEnabled()
    win.drill_manual_check.setChecked(True)               # Gegner am Zug
    assert not win.drill_solution_btn.isEnabled()
    win.drill_manual_check.setChecked(False)
    assert win.drill_solution_btn.isEnabled()
    none = _tree(win, "X", "none", ["e2e4"])
    win._start_tree_drill(none)
    assert not win.drill_solution_btn.isEnabled()
    win._start_tree_drill(b)
    assert win.drill_solution_btn.isEnabled()             # bleibt nie fälschlich grau


def test_solution_button_after_blitz_end_and_new_exercise(win):
    b = _tree(win, "S", "black", CARO)
    _tree(win, "W", "white", ["e2e4", "e7e5"])
    learn_all(win)
    win._start_blitz_session()
    win._blitz_go()
    win._blitz_stop(left_page=True)                       # Blitz-Ende ohne Trainer
    assert not win.drill_solution_btn.isEnabled()
    win._start_tree_drill(b)
    assert win.drill_solution_btn.isEnabled()
    node = b.children_of(b.root_id)[0]
    win._run_position_session([(b, node.id, chess.BLACK)], "VARIANTE ÜBEN", kind="targeted")
    assert win.drill_solution_btn.isEnabled()
