"""Eigene Seite »Runde beendet« (statt einer Karte über der Übungsseite), wie im Entwurf."""
from __future__ import annotations

from PySide6 import QtCore, QtWidgets

from qt_app.i18n import t
from qt_app.ui_blocks import ThinProgress


class SummaryPage(QtWidgets.QWidget):
    """Ergebnisseite nach einer Runde: Titel, Fortschritt, Aufschlüsselung, drei Knöpfe."""

    def __init__(self, win) -> None:
        super().__init__()
        self.win = win
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(44, 70, 44, 30)
        lay.setSpacing(10)
        self.eyebrow = win._lbl("linklabel", "")
        self.eyebrow.setObjectName("okeyebrow")
        self.title = win._lbl("name", "")
        self.sub = win._lbl("hint", "")
        self.sub.setWordWrap(True)
        self.bar = ThinProgress()
        self.bar.setMaximumWidth(680)
        lay.addWidget(self.eyebrow)
        lay.addWidget(self.title)
        lay.addWidget(self.sub)
        lay.addSpacing(8)
        lay.addWidget(self.bar)
        lay.addSpacing(14)
        self.rows = QtWidgets.QVBoxLayout()
        self.rows.setSpacing(10)
        lay.addLayout(self.rows)
        self.note = win._lbl("hint", "")
        self.note.setWordWrap(True)
        lay.addSpacing(8)
        lay.addWidget(self.note)
        lay.addSpacing(10)
        btns = QtWidgets.QHBoxLayout()
        self.primary = QtWidgets.QPushButton("")
        self.primary.setObjectName("primary")
        self.primary.clicked.connect(win._drill_summary_primary_action)
        self.weak = QtWidgets.QPushButton("")
        self.weak.setObjectName("more")
        self.weak.clicked.connect(lambda: win._start_weak_session())
        self.home = QtWidgets.QPushButton(t("Zum Start", "Back to home"))
        self.home.setObjectName("more")
        self.home.clicked.connect(lambda: win._open_home())
        for b in (self.primary, self.weak, self.home):
            btns.addWidget(b)
        btns.addStretch(1)
        lay.addLayout(btns)
        lay.addStretch(1)

    def _row(self, n: int, color_key: str, text: str) -> None:
        h = QtWidgets.QHBoxLayout()
        h.setSpacing(12)
        num = self.win._lbl("rowname", str(n))
        num.setFixedWidth(34)
        dot = QtWidgets.QLabel("●")
        dot.setProperty("dotkey", color_key)
        from qt_app.main_window import UI_THEMES
        th = UI_THEMES[self.win._ui_theme]
        dot.setStyleSheet(f"color: {th[color_key]};")
        lab = self.win._lbl("rowsub", text)
        h.addWidget(num)
        h.addWidget(dot)
        h.addWidget(lab, 1)
        w = QtWidgets.QWidget()
        w.setLayout(h)
        self.rows.addWidget(w)

    def fill(self, d: dict) -> None:
        self.eyebrow.setText(d["eyebrow"])
        self.eyebrow.setVisible(bool(d["eyebrow"]))
        self.title.setText(d["title"])
        self.sub.setText(d["sub"])
        self.bar.setVisible(d["fraction"] is not None)
        if d["fraction"] is not None:
            self.bar.set_fraction(d["fraction"])
        while self.rows.count():
            it = self.rows.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        for n, key, text in d["rows"]:
            self._row(n, key, text)
        self.note.setText(d["note"])
        self.note.setVisible(bool(d["note"]))
        self.primary.setText(d["primary"] or "")
        self.primary.setVisible(bool(d["primary"]))
        self.weak.setText(d["weak"] or "")
        self.weak.setVisible(bool(d["weak"]))
