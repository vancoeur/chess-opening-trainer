"""Prüfwerkzeug »Kein Text verlässt seine Box« (Design-Regel Achim, 2026-12-01).

Geht alle SICHTBAREN Knöpfe, Auswahlfelder und einzeiligen Beschriftungen eines Fensters durch
und meldet jede Stelle, an der der Text nicht vollständig in sein Element passt
(abgeschnitten, übergelaufen oder mit »…« gekürzt, obwohl das nicht gewollt ist)."""
from __future__ import annotations

from PySide6 import QtWidgets

from qt_app.ui_style import Combo


def _visible(w: QtWidgets.QWidget) -> bool:
    return w.isVisibleTo(w.window()) and w.width() > 0 and w.height() > 0


def _outside(w: QtWidgets.QWidget) -> bool:
    """Ragt das Element über den sichtbaren Bereich seines Elternteils (bzw. des Fensters) hinaus?
    Inhalte in Bildlaufbereichen sind ausgenommen (dort darf man scrollen)."""
    p = w.parentWidget()
    while p is not None:
        if isinstance(p, QtWidgets.QAbstractScrollArea) or isinstance(p.parentWidget(), QtWidgets.QAbstractScrollArea):
            return False
        p = p.parentWidget()
    win = w.window()
    tl = w.mapTo(win, w.rect().topLeft())
    return tl.x() + w.width() > win.width() + 1 or tl.x() < -1


def text_overflows(root: QtWidgets.QWidget) -> list[str]:
    out = []
    for w in root.findChildren(QtWidgets.QWidget):
        if isinstance(w, (QtWidgets.QPushButton, QtWidgets.QComboBox, QtWidgets.QLineEdit)) and _visible(w) \
                and _outside(w):
            label = getattr(w, "text", None) or getattr(w, "currentText", None)
            out.append(f"{type(w).__name__} »{(label() if callable(label) else '')[:40]}« ragt über den Fensterrand")
    for b in root.findChildren(QtWidgets.QPushButton):
        if not _visible(b) or not b.text().strip():
            continue
        need = b.sizeHint().width()
        if b.width() + 1 < need:
            out.append(f"Knopf »{b.text().strip()}«: {b.width()} px < benötigt {need} px")
    for c in root.findChildren(QtWidgets.QComboBox):
        if not _visible(c) or not c.currentText():
            continue
        if isinstance(c, Combo):
            avail = c._text_rect().width()
        else:
            avail = c.width() - 40
        need = c.fontMetrics().horizontalAdvance(c.currentText())
        if need > avail + 1:
            out.append(f"Auswahl »{c.currentText()}«: Text {need} px > Platz {avail} px (gekürzt)")
    for lab in root.findChildren(QtWidgets.QLabel):
        if not _visible(lab) or lab.wordWrap() or not lab.text().strip() or not lab.pixmap().isNull() \
                or "<" in lab.text():
            continue
        need = lab.fontMetrics().horizontalAdvance(lab.text().split("\n")[0])
        if lab.width() + 2 < need:
            out.append(f"Beschriftung »{lab.text()[:50]}«: {lab.width()} px < {need} px")
    return out
