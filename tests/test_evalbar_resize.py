"""Bewertungsbalken behält Wert und Drehung, wenn sich die Brettgröße ändert."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets  # noqa: E402
_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from qt_app.board_view import EvalBar  # noqa: E402


def test_resize_keeps_value_and_flip():
    bar = EvalBar(400)
    bar.set_flipped(True)
    bar.set_eval(-640)
    bar.set_board_height(300, 200)
    assert bar._flipped is True
    assert bar._has_value is True
    assert bar._cp == -640
