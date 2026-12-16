"""Prüfwerkzeug »Kein Text verlässt seine Box« (Design-Regel Achim, 2026-12-01).

Geht alle SICHTBAREN Knöpfe, Auswahlfelder und einzeiligen Beschriftungen eines Fensters durch
und meldet jede Stelle, an der der Text nicht vollständig in sein Element passt
(abgeschnitten, übergelaufen oder mit »…« gekürzt, obwohl das nicht gewollt ist)."""
from __future__ import annotations

from PySide6 import QtCore, QtWidgets

from qt_app.ui_style import Combo


def _visible(w: QtWidgets.QWidget) -> bool:
    if isinstance(w.window(), QtWidgets.QDialog) and not w.window().isVisible():
        return False                       # nie geöffnetes eigenes Fenster: nichts zu prüfen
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
        if not _visible(lab) or not QtWidgets.QLabel.text(lab).strip() or not lab.pixmap().isNull():
            continue
        fm = lab.fontMetrics()
        if not lab.wordWrap() and "<" not in QtWidgets.QLabel.text(lab):
            need = fm.horizontalAdvance(QtWidgets.QLabel.text(lab).split("\n")[0])
            if lab.width() + 2 < need:
                out.append(f"Beschriftung »{QtWidgets.QLabel.text(lab)[:50]}«: {lab.width()} px < {need} px")
        # Höhe: Unterlängen (g, p, 3 …) dürfen nicht abgeschnitten werden — auch nicht vom Elternteil
        lines = max(1, QtWidgets.QLabel.text(lab).count("\n") + 1) if not lab.wordWrap() else 1
        # sichtbare Höhe nur werten, wenn das Etikett NICHT in einem Bildlaufbereich steckt
        # (dort ist »halb verdeckt« bloß normales senkrechtes Scrollen)
        in_scroll = False
        p = lab.parentWidget()
        while p is not None:
            if isinstance(p, QtWidgets.QAbstractScrollArea):
                in_scroll = True
                break
            p = p.parentWidget()
        vis = 0 if in_scroll else lab.visibleRegion().boundingRect().height()
        if lab.wordWrap() and not in_scroll:
            # umbrechender Text: braucht er bei dieser Breite mehr Höhe, als er bekommt?
            need_h = lab.heightForWidth(lab.width())
            if need_h > 0 and lab.height() + 2 < need_h:
                out.append(f"Beschriftung »{QtWidgets.QLabel.text(lab)[:40]}«: Höhe {lab.height()} px < benötigt {need_h} px "
                           f"(Zeilen abgeschnitten)")
                continue
        if lab.height() + 1 < fm.height() * lines or (vis and vis + 1 < min(lab.height(), fm.height())):
            out.append(f"Beschriftung »{QtWidgets.QLabel.text(lab)[:40]}«: Höhe {min(lab.height(), vis or lab.height())} px < "
                       f"Schrift {fm.height()} px (unten abgeschnitten)")
    # formatierte, einzeilige Beschriftung: breiter als ihr Platz -> Text läuft in die Nachbarspalte
    for lab in root.findChildren(QtWidgets.QLabel):
        if _visible(lab) and not lab.wordWrap() and "<" in lab.text() and lab.width() + 2 < lab.sizeHint().width():
            out.append(f"Beschriftung »{lab.text()[:50]}«: {lab.width()} px < {lab.sizeHint().width()} px")
    # Listenzeilen: ragt etwas aus der Zeile seitlich über die Liste hinaus?
    for view in root.findChildren(QtWidgets.QListWidget):
        if not _visible(view):
            continue
        port = view.viewport()
        for i in range(view.count()):
            row = view.itemWidget(view.item(i))
            if row is None:
                continue
            cut = [c for c in row.findChildren(QtWidgets.QWidget)
                   if c.isVisibleTo(row) and c.width() > 0
                   and c.mapTo(port, QtCore.QPoint(c.width(), 0)).x() > port.width() + 1]
            if cut:
                what = next((c.text() for c in cut if isinstance(c, QtWidgets.QLabel)), type(cut[0]).__name__)
                out.append(f"Listenzeile {i}: »{what[:50]}« ragt rechts aus der Liste")
                break
    # seitliches Scrollen in Listen/Tabellen/Textansichten (Achims Regel: nie)
    for sa in root.findChildren(QtWidgets.QAbstractScrollArea):
        if _visible(sa) and isinstance(sa, (QtWidgets.QAbstractItemView, QtWidgets.QTextEdit)) \
                and sa.horizontalScrollBar().isVisible() and sa.horizontalScrollBar().maximum() > 0:
            out.append(f"{type(sa).__name__} »{sa.objectName()}«: seitlicher Rollbalken ({sa.horizontalScrollBar().maximum()} px)")
    return out
