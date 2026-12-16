"""Schriften der Oberfläche: EINE Familie (Hanken Grotesk), alle Größen und Stärken an EINER Stelle.

``load_fonts()`` einmal nach QApplication und VOR dem Bau der Widgets aufrufen;
``qss(rolle)`` liefert die Angaben fürs Stylesheet, ``font(rolle)`` ein QFont zum Selbstzeichnen.
"""
from __future__ import annotations

import sys
from html import escape

from PySide6 import QtGui, QtWidgets

from qt_app.paths import assets_root

FAMILY = "Hanken Grotesk"
FILES = ("Regular", "Italic", "Medium", "SemiBold", "Bold")
NATURAL_LINE = 1.303      # natürliche Zeilenhöhe von Hanken Grotesk je Pixel Schriftgröße

# Rolle: (Größe in px, Stärke, Laufweite in px, Zeilenhöhe als Vielfaches der Größe)
ROLES = {
    "titel_start":       (52, 700, -1.0, 1.08),
    "kennzahl":          (46, 700, -0.9, 1.00),
    "titel_theorie":     (36, 700, -0.5, 1.15),
    "aufgabe":           (34, 700, -0.3, 1.15),
    "titel_befunde":     (32, 700, -0.5, 1.15),
    "abschluss":         (30, 700, -0.3, 1.15),
    "befundsatz":        (28, 700, -0.3, 1.18),
    "abschnitt":         (22, 700, 0, 1.45),
    "hinweistitel":      (20, 700, 0, 1.30),
    "unterabschnitt":    (20, 600, 0, 1.30),
    "zugvergleich":      (19, 700, 0, 1.20),
    "bewertung":         (19, 600, 0, 1.45),
    "programmname":      (18, 700, 0, 1.45),
    "einleitung":        (18, 400, 0, 1.45),
    "zugfolge_aktuell":  (17, 700, 0, 1.45),
    "knopf_haupt":       (17, 600, 0, 1.45),
    "text_gross":        (17, 400, 0, 1.45),
    "zahl_fett":         (16, 700, 0, 1.45),
    "knopf":             (16, 600, 0, 1.45),
    "text":              (16, 400, 0, 1.45),
    "klein_fett":        (15, 600, 0, 1.45),
    "navigation":        (15, 500, 0, 1.45),
    "klein":             (15, 400, 0, 1.45),
    "tabellenkopf":      (14, 500, 0, 1.45),
    "beschriftung":      (14, 400, 0, 1.45),
    "schild":            (13, 600, 0, 1.45),
    "navigation_gruppe": (13, 500, 0, 1.45),
}


def load_fonts() -> bool:
    """Lädt die mitgelieferten Schriftdateien. Falsch, wenn eine fehlt (dann greift die Systemschrift)."""
    ok = True
    for name in FILES:
        path = assets_root() / "fonts" / f"HankenGrotesk-{name}.ttf"
        num = QtGui.QFontDatabase.addApplicationFont(str(path))
        if num < 0 or FAMILY not in QtGui.QFontDatabase.applicationFontFamilies(num):
            print(f"Schrift nicht geladen: {path}", file=sys.stderr)
            ok = False
    return ok


def qss(role: str) -> str:
    size, weight, spacing, _line = ROLES[role]
    extra = f" letter-spacing: {spacing}px;" if spacing else ""
    return f"font-size: {size}px; font-weight: {weight};{extra}"


def font(role: str) -> QtGui.QFont:
    size, weight, spacing, _line = ROLES[role]
    f = QtGui.QFont([FAMILY, ".AppleSystemUIFont"])
    f.setPixelSize(size)
    f.setWeight(QtGui.QFont.Weight(weight))
    if spacing:
        f.setLetterSpacing(QtGui.QFont.SpacingType.AbsoluteSpacing, spacing)
    return f


class Headline(QtWidgets.QLabel):
    """Große Überschrift, die umbrechen darf, mit engem Zeilenabstand.
    ``text()`` liefert weiterhin den reinen Text. Die Schrift selbst kommt aus dem Stylesheet."""

    def __init__(self, role: str, text: str = "", **kw) -> None:
        super().__init__(**kw)
        size, _w, _s, line = ROLES[role]
        self._percent = round(100 * line / NATURAL_LINE)
        # Ohne diesen Leerabsatz schneidet Qt unten g, j, p, q, y ab.
        self._pad = max(1, round(size * (NATURAL_LINE - line)))
        self.setWordWrap(True)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802 — Qt-Name
        self._plain = text
        if not text:
            super().setText("")
            return
        super().setText(f'<p style="margin:0; line-height:{self._percent}%">{escape(text)}</p>'
                        f'<p style="margin:0; font-size:1px; line-height:{self._pad}px">&nbsp;</p>')

    def text(self) -> str:
        return self._plain

    def resizeEvent(self, event) -> None:  # noqa: N802 — Qt-Name
        # Umbrechende Überschrift: Höhe nach der Breite nachführen, sonst wird die 2. Zeile abgeschnitten.
        super().resizeEvent(event)
        h = self.heightForWidth(self.width())
        if h > 0 and h != self.minimumHeight():
            self.setMinimumHeight(h)
