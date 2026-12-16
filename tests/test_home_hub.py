"""Start-Hub: Tagesaktion bei vorhandenem Repertoire, sonst Beispiel-Hinweis."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    return mw.MainWindow()


def test_new_user_sees_sample_prompt(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)            # kein Repertoire
    win._open_home()
    assert win.stack.currentIndex() == 12
    assert not win.home_sample_btn.isHidden()    # Beispiel-Knopf sichtbar
    assert win.home_due_btn.isHidden()           # keine Tagesaktion


def test_new_user_sees_three_step_onboarding(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)              # kein Repertoire
    win._open_home()
    assert not win.home_empty.isHidden()           # Erst-Einstiegs-Kärtchen
    assert not win.home_load_btn.isHidden()        # »PGN laden«-Knopf da
    txt = " ".join(l.text() for l in win.home_new_hint.findChildren(QtWidgets.QLabel))
    assert ("Repertoire laden" in txt or "Load a repertoire" in txt)
    assert ("Farbe zuordnen" in txt or "Assign a colour" in txt)
    assert ("Täglich üben" in txt or "Practise daily" in txt)


def test_loading_samples_dismisses_onboarding(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win._open_home()
    assert not win.home_empty.isHidden()
    win._load_sample_lines()                       # Beispiele laden
    win._open_home()
    assert win.home_empty.isHidden()               # Erst-Einstieg verschwindet
    assert not win.home_due_btn.isHidden()         # Tagesaktion erscheint


def test_with_repertoire_shows_train_button(tmp_path, monkeypatch):
    from opening_trainer.repertoire_tree import RepertoireTree
    win = _win(tmp_path, monkeypatch)
    tr = RepertoireTree.new("X", "black")
    nid = tr.add_child(tr.root_id, "e2e4").id
    tr.add_child(nid, "c7c6")                     # fällige Schwarz-Stellung
    win.tree_store.add(tr)
    win._open_home()
    assert not win.home_due_btn.isHidden()        # Tagesaktion sichtbar
    assert win.home_due_btn.isEnabled()           # und aktiv (etwas fällig/neu)
    assert win.home_sample_btn.isHidden()         # kein Beispiel-Hinweis
    low = win.home_forecast.text().lower()
    assert "heute" in win.home_headline.text().lower() or "today" in win.home_headline.text().lower()


def _win_with_due(tmp_path, monkeypatch):
    from opening_trainer.repertoire_tree import RepertoireTree
    win = _win(tmp_path, monkeypatch)
    tr = RepertoireTree.new("X", "black")
    nid = tr.add_child(tr.root_id, "e2e4").id
    tr.add_child(nid, "c7c6")                     # neue Schwarz-Stellung -> heute übbar
    win.tree_store.add(tr)
    win._open_home()
    return win


def test_home_train_today_starts_session_directly(tmp_path, monkeypatch):
    win = _win_with_due(tmp_path, monkeypatch)
    assert win.home_due_btn.isEnabled()
    win.home_due_btn.click()
    assert win.stack.currentIndex() == 10        # DIREKT in die Sitzung, kein Umweg über 11


def test_home_breakdown_link_opens_overview(tmp_path, monkeypatch):
    win = _win_with_due(tmp_path, monkeypatch)
    win.home_breakdown_btn.click()
    assert win.stack.currentIndex() == 11        # Aufschlüsselung pro Eröffnung (entmachtet)


def _black_caro(win):
    """Repertoire mit einer eigenen Schwarz-Stellung (nach 1.e4: …c6)."""
    from opening_trainer.repertoire_tree import RepertoireTree
    tr = RepertoireTree.new("Caro", "black")
    nid = tr.add_child(tr.root_id, "e2e4").id
    tr.add_child(nid, "c7c6")
    win.tree_store.add(tr)
    return tr


def test_repertoires_card_counts_named_openings_not_chapters(tmp_path, monkeypatch):
    from opening_trainer.repertoire_tree import RepertoireTree
    win = _win(tmp_path, monkeypatch)

    def add(name, ucis):
        tr = RepertoireTree.new(name, "black")
        p = tr.root_id
        for u in ucis:
            p = tr.add_child(p, u).id
        win.tree_store.add(tr)

    # 3 Kapitel, aber nur 2 Eröffnungen (2× Caro-Kann + 1× Skandinavisch):
    add("Caro Kapitel 1", ["e2e4", "c7c6", "d2d4", "d7d5"])
    add("Caro Kapitel 2", ["e2e4", "c7c6", "d2d4", "d7d5", "b1c3"])
    add("Skandi Kapitel", ["e2e4", "d7d5"])
    # Lehrmaterial zählt NICHT als Repertoire:
    add("Instructive Game #1 A - B", ["e2e4", "c7c6", "d2d4"])

    win._open_home()
    assert win._home_stat_labels[0].text() == "2"   # Repertoires = 2 Eröffnungen, nicht 4 Kapitel


def test_weak_card_hidden_without_errors(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    _black_caro(win)                              # Repertoire, aber keine Fehler
    win._open_home()
    assert win.home_weak.isHidden()               # nichts wacklig -> Karte weg


def test_weak_card_shows_and_drills_open_errors(tmp_path, monkeypatch):
    import chess
    win = _win(tmp_path, monkeypatch)
    _black_caro(win)
    board = chess.Board()
    board.push(chess.Move.from_uci("e2e4"))       # Schwarz am Zug, soll …c6 spielen
    win.stats_store.add_event(
        source_name="s", line_name="l", fen_before=board.fen(),
        expected_san="c6", played_san="e6", correct=False)   # offener Fehler
    win._open_home()
    assert not win.home_weak.isHidden()           # Schwächen-Karte sichtbar
    assert "1" in win.home_weak_label.text()      # Zähler zeigt die eine Stellung

    win._start_weak_session()                     # Knopf startet die Sitzung
    assert win.stack.currentIndex() == 10         # Drill-Seite
    assert win._due_total == 1                    # genau die wacklige Stellung


def test_weak_card_text_is_honest_when_capped(tmp_path, monkeypatch):
    import chess
    import qt_app.main_window as mw
    monkeypatch.setattr(mw, "WEAK_SESSION_LIMIT", 1)      # Runde nimmt nur 1
    from opening_trainer.repertoire_tree import RepertoireTree
    win = _win(tmp_path, monkeypatch)
    tr = RepertoireTree.new("Caro", "black")              # 1.e4 c6 2.d4 d5
    n1 = tr.add_child(tr.root_id, "e2e4").id
    n2 = tr.add_child(n1, "c7c6").id
    n3 = tr.add_child(n2, "d2d4").id
    tr.add_child(n3, "d7d5")
    win.tree_store.add(tr)
    for ucis, exp, played in ((["e2e4"], "c6", "e6"),
                              (["e2e4", "c7c6", "d2d4"], "d5", "Nf6")):
        b = chess.Board()
        for u in ucis:
            b.push(chess.Move.from_uci(u))
        win.stats_store.add_event(source_name="s", line_name="l",
                                  fen_before=b.fen(), expected_san=exp,
                                  played_san=played, correct=False)
    win._open_home()
    assert not win.home_weak.isHidden()
    assert "2" in win.home_weak_label.text()              # Gesamtzahl ehrlich
    assert "1 hartn" in win.home_weak_label.text() or "1 most" in win.home_weak_label.text()   # aber nur 1 pro Runde
