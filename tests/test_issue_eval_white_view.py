"""Repertoire-Prüfung zeigt Bewertungen aus Sicht von Weiß (auch bei Schwarz-Zügen)."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets  # noqa: E402
_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from opening_trainer.engine_review import MoveIssue  # noqa: E402


def _issue(ply, cp):
    return MoveIssue(ply=ply, move_number=ply // 2 + 1, san="x", best_san="y",
                     loss_cp=200, eval_after_cp=cp, severity="patzer")


def test_black_move_bad_for_black_shows_plus_for_white():
    import qt_app.main_window as mw
    # Schwarz (ply 1) steht nach seinem Zug −2,5 aus EIGENER Sicht = +2,5 für Weiß.
    _m, _b, ev = mw.MainWindow._issue_parts(mw.MainWindow, _issue(1, -250))
    assert ev == "+2.5"


def test_white_move_unchanged():
    import qt_app.main_window as mw
    _m, _b, ev = mw.MainWindow._issue_parts(mw.MainWindow, _issue(0, -250))
    assert ev == "-2.5"
