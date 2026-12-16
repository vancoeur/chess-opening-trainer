"""Die Meldungszeile zeigt höchstens zwei ganze Zeilen, nie angeschnittene Schrift."""
from PySide6 import QtWidgets

from qt_app.ui_blocks import ElidedLabel


def test_long_message_fits_two_lines():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    text = "Geladener Bericht: " + "36 vollständig analysiert · " * 20 + "\nDatenbank: vollständig"
    label = ElidedLabel(text)
    label.resize(500, label.height())
    label.show()
    app.processEvents()
    rows = label.grab() and QtWidgets.QLabel.text(label).split("\n")
    assert len(rows) == 2 and rows[1].endswith("…")
    assert all(label.fontMetrics().horizontalAdvance(r) <= label.contentsRect().width() for r in rows)
    assert label.text() == text
