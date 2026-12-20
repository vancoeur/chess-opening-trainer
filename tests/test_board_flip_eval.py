"""Drehknopf + Bewertungsbalken an ALLEN Brettern.

Reine Logik (``eval_lookup``) + Brett-Rahmen/Bewertungsdienst mit Ersatz-Engine
(kein echtes Stockfish) + Verdrahtung gegen die echte ``MainWindow`` (offscreen).
Echte QSettings werden nicht beschrieben."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from _learned import learn_all  # noqa: E402

import chess  # noqa: E402
from PySide6 import QtCore, QtWidgets  # noqa: E402

from opening_trainer.eval_lookup import (  # noqa: E402
    BLANK, HIDDEN, SHOW, bar_state, eval_tuple, evals_from_cache_entries, terminal_eval)

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

START_KEY = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - hmc0"


# --- reine Logik -------------------------------------------------------------

def test_eval_tuple_formats():
    assert eval_tuple({"cp": 35}) == (35, 0)
    assert eval_tuple({"mate": -3, "winning": False}) == (0, -3)
    assert eval_tuple({"mate": 0, "winning": True}) == (0, 1)
    assert eval_tuple({"x": 1}) is None and eval_tuple(None) is None


def test_cache_index_takes_deepest_and_skips_junk():
    entries = {
        f"Stockfish 18#abc|12|{START_KEY}": {"eval": {"cp": 10}},
        f"Stockfish 18#abc|22|{START_KEY}": {"analysis": {
            "complete": True, "candidates": [{"eval": {"cp": 41}}]}},
        f"Stockfish 18#abc|30|{START_KEY}": {"analysis": {"complete": False, "candidates": []}},
        "kaputt": {"eval": {"cp": 1}},
        "a|b|c": {"eval": {"cp": 1}},
        f"x|5|{START_KEY}x": "keinDict",
    }
    idx = evals_from_cache_entries(entries)
    assert idx[START_KEY] == (41, 0)               # tiefste vollständige Rechnung
    assert len(idx) == 1
    assert evals_from_cache_entries("Unsinn") == {}


def test_terminal_eval():
    mate = chess.Board("rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3")
    assert terminal_eval(mate) == (0, -1)          # Weiß ist matt
    assert terminal_eval(chess.Board()) is None


def test_bar_state_rules():
    assert bar_state(True) == SHOW
    assert bar_state(True, answer_open=True) == BLANK
    assert bar_state(True, blitz=True) == HIDDEN
    assert bar_state(False) == HIDDEN


# --- Brett: Drehknopf ------------------------------------------------------

def test_manual_flip_survives_per_move_reorientation_but_not_side_change():
    from qt_app.board_view import BoardView
    b = BoardView(square_size=30)
    seen = []
    b.flippedChanged.connect(seen.append)
    b.set_flipped(False)
    b.toggle_flip()
    assert b.is_flipped() is True
    b.set_flipped(False)                 # Seite richtet bei jedem Zug neu aus -> bleibt gedreht
    assert b.is_flipped() is True
    b.set_flipped(True)                  # andere Seite -> Handdrehung verfällt
    assert b.is_flipped() is True and b._user_flip is False
    b.toggle_flip()
    assert b.is_flipped() is False
    b.reset_user_flip()                  # neue Übungslinie -> eigene Seite unten
    assert b.is_flipped() is True
    assert seen and seen[-1] is True


# --- Bewertungsdienst mit Ersatz-Engine ------------------------------------

class _FakeWorker(QtCore.QObject):
    evaluated = QtCore.Signal(str, int, int)
    failed = QtCore.Signal(str)

    def __init__(self):
        super().__init__()
        self.calls = []

    @QtCore.Slot(str, str)
    def evaluate(self, key, fen):
        self.calls.append(key)            # antwortet erst, wenn der Test es sagt

    def answer(self, cp=25):
        self.evaluated.emit(self.calls[-1], cp, 0)


def _service(tmp_path=None, cache=None):
    from qt_app.board_panel import EvalService
    path = None
    if cache is not None:
        path = tmp_path / "analysis_cache.json"
        path.write_text(json.dumps({"version": 2, "entries": cache}))
    holder = {}

    def factory():
        holder["w"] = _FakeWorker()
        return holder["w"]
    return EvalService(None, cache_path=path, worker_factory=factory), holder


def test_only_latest_position_is_computed():
    from qt_app.board_panel import BoardPanel, pos_key
    from qt_app.board_view import BoardView
    svc, h = _service()
    panel = BoardPanel(BoardView(square_size=30), svc)
    b = chess.Board()
    positions = []
    for u in ["e2e4", "e7e5", "g1f3", "b8c6"]:
        b.push_uci(u)
        positions.append(b.copy())
    for pos in positions:                 # schnelles Durchklicken
        svc.request(pos)
    assert svc.engine_requests == 1       # nur die erste läuft …
    panel.board.set_board(positions[-1])
    h["w"].answer()                       # … danach NUR die zuletzt gewünschte
    assert svc.engine_requests == 2
    assert h["w"].calls[-1] == pos_key(positions[-1])
    h["w"].answer(cp=-40)
    assert panel.bar._has_value and panel.bar._cp == -40


def test_theory_cache_fills_bar_without_engine(tmp_path):
    from qt_app.board_panel import BoardPanel
    from qt_app.board_view import BoardView
    svc, _h = _service(tmp_path, {f"Stockfish 18#abc|22|{START_KEY}": {
        "analysis": {"complete": True, "candidates": [{"eval": {"cp": 41}}]}}})
    panel = BoardPanel(BoardView(square_size=30), svc)
    panel.board.set_board(chess.Board())
    assert panel.bar._has_value and panel.bar._cp == 41
    assert svc.engine_requests == 0


def test_invisible_panel_does_not_compute():
    from qt_app.board_panel import BoardPanel
    from qt_app.board_view import BoardView
    svc, _h = _service()
    panel = BoardPanel(BoardView(square_size=30), svc)
    panel.board.set_board(chess.Board("8/8/8/4k3/8/8/4P3/4K3 w - - 0 1"))
    panel._ask()                          # Brett nicht sichtbar (Seite verdeckt)
    assert svc.engine_requests == 0


def test_bar_flips_with_board():
    from qt_app.board_panel import BoardPanel
    from qt_app.board_view import BoardView
    panel = BoardPanel(BoardView(square_size=30), None)
    panel.flip_btn.click()
    assert panel.board.is_flipped() and panel.bar._flipped


# --- echte MainWindow --------------------------------------------------------

def _win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    monkeypatch.setattr(win._eval_settings, "setValue", lambda *a, **k: None)  # keine echten QSettings
    return win


def test_every_board_has_flip_button_and_eval_bar(tmp_path, monkeypatch):
    from qt_app.board_panel import BoardPanel
    from qt_app.board_view import BoardView
    win = _win(tmp_path, monkeypatch)
    boards = win.findChildren(BoardView)
    assert len(boards) >= 7
    for b in boards:
        if b is win.home_board or b is win.home_gap_board or b is win.theory_page.flow.board \
                or b is win.proposals_page.board:   # Vorschläge: Vergleichstabelle statt Balken (Entwurf E2)          # Startseite/Heute fällig: bewusst ohne Balken/Drehknopf (Entwurf)
            continue
        panel = b.parentWidget()
        assert isinstance(panel, BoardPanel), b
        assert panel.flip_btn.toolTip()
        assert panel.bar is not None


def _black_caro(win):
    from opening_trainer.repertoire_tree import RepertoireTree
    tr = RepertoireTree.new("Caro", "black")
    p = tr.root_id
    for u in ["e2e4", "c7c6", "d2d4", "d7d5"]:
        p = tr.add_child(p, u).id
    win.tree_store.add(tr)
    return tr


def test_training_hides_eval_until_answer(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    tr = _black_caro(win)
    win._start_tree_drill(tr)
    assert win._tree_trainer.is_user_turn()
    assert win.drill_panel.state() == BLANK              # Frage offen: nichts verraten
    assert not win.drill_panel.bar._has_value
    wrong = chess.Move.from_uci("e7e5")
    win._tree_drill_on_move(wrong.from_square, wrong.to_square)
    assert win.drill_panel.state() == SHOW               # Antwort steht fest -> zeigen


def test_blitz_has_no_eval_bar(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    _black_caro(win)
    learn_all(win)
    win._start_blitz_session()
    assert win.drill_panel.state() == HIDDEN
    assert win.drill_panel.bar.isHidden()
    win._blitz_stop()


def test_manual_flip_resets_on_new_drill_line(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    tr = _black_caro(win)
    win._start_tree_drill(tr)
    assert win.tree_drill_board.is_flipped() is True     # Schwarz unten
    win.drill_panel.flip_btn.click()
    assert win.tree_drill_board.is_flipped() is False
    win._start_tree_drill(tr)                            # neue Linie
    assert win.tree_drill_board.is_flipped() is True


def test_view_menu_switch_hides_all_bars(tmp_path, monkeypatch):
    from qt_app.board_panel import BoardPanel
    win = _win(tmp_path, monkeypatch)
    panels = win.findChildren(BoardPanel)
    win.eval_bar_act.setChecked(False)
    assert all(p.bar.isHidden() for p in panels)
    assert all(not p.flip_btn.isHidden() for p in panels)   # Drehknopf bleibt
    win.eval_bar_act.setChecked(True)
    assert not win.editor_panel.bar.isHidden()
