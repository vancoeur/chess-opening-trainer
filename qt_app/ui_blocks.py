"""Wiederverwendbare Bausteine im Stil des Entwurfs (Zugfolge-Tabelle, dünner Fortschrittsbalken)."""
from __future__ import annotations

import re

from PySide6 import QtCore, QtGui, QtWidgets



class MoveGrid(QtWidgets.QLabel):
    """Zugfolge »wie im Buch«: ``1.e4 c5 2.c3 Nf6 3.e5 …?`` — nebeneinander, bricht am Rand um.

    Achim 2026-12-17: die Tabelle (ein Zugpaar je Zeile) war zu lang; Zuglisten stehen wie im Buch.
    Nimmt denselben Text wie ein Label (``1.e4 c5 2.Nf3 Nc6  …?``). Zugnummern grau, der letzte
    gespielte Zug fett, das ``…?`` (der gesuchte Zug) in Akzentfarbe. Die Farben setzt das
    Stylesheet über ``qproperty-mutedColor`` / ``qproperty-askColor``."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._raw = ""
        # Echte Farben kommen aus dem Stylesheet (qproperty-…); bis dahin die des Fensters.
        self._muted = self.palette().color(QtGui.QPalette.PlaceholderText)
        self._ask = self.palette().color(QtGui.QPalette.Link)
        self.setObjectName("movegrid")
        self.setWordWrap(True)
        self.setTextFormat(QtCore.Qt.RichText)
        self.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop)
        self.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Minimum)

    def _get_muted(self) -> QtGui.QColor:
        return self._muted

    def _set_muted(self, c: QtGui.QColor) -> None:
        self._muted = QtGui.QColor(c)
        self._render()

    def _get_ask(self) -> QtGui.QColor:
        return self._ask

    def _set_ask(self, c: QtGui.QColor) -> None:
        self._ask = QtGui.QColor(c)
        self._render()

    mutedColor = QtCore.Property(QtGui.QColor, _get_muted, _set_muted)  # noqa: N815 (Qt-Name)
    askColor = QtCore.Property(QtGui.QColor, _get_ask, _set_ask)        # noqa: N815 (Qt-Name)

    def sizeHint(self) -> QtCore.QSize:  # noqa: N802
        """Umbrechender Text: so hoch, wie er bei der jetzigen Breite wirklich ist (sonst bliebe
        unter der Zugfolge eine Lücke von der Höhe, die er ohne Breitenvorgabe hätte)."""
        hint = super().sizeHint()
        if self.width() > 0:
            return QtCore.QSize(hint.width(), self.heightForWidth(self.width()))
        return hint

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self.updateGeometry()

    def text(self) -> str:
        return self._raw

    def setText(self, text: str) -> None:  # noqa: N802 — Name wie beim Label, damit alter Code passt
        self._raw = text or ""
        self._render()

    def _render(self) -> None:
        import html
        ask = "…?" in self._raw
        tokens = self._raw.replace("…?", " ").split()
        moves = [i for i, tok in enumerate(tokens) if re.sub(r"^\d+\.+", "", tok)]
        last = moves[-1] if moves else -1
        parts = []
        for i, tok in enumerate(tokens):
            m = re.match(r"^(\d+\.+)(.*)$", tok)
            num, mv = (m.group(1), m.group(2)) if m else ("", tok)
            cell = ""
            if num:
                cell += f'<span style="color:{self._muted.name()}">{html.escape(num)}</span>'
            if mv:
                mv_html = html.escape(mv)
                cell += f"<b>{mv_html}</b>" if i == last else mv_html
            parts.append((bool(num), cell))
        if ask:
            parts.append((False, f'<b style="color:{self._ask.name()}">…?</b>'))
        # Ein Zugpaar (»6.cxd4 d6«) bricht nicht auseinander: geschütztes Leerzeichen nach dem Weißzug.
        out = ""
        for k, (numbered, cell) in enumerate(parts):
            if k:
                out += "&nbsp;" if parts[k - 1][0] and not numbered else " "
            out += cell
        super().setText(out)


class CappedScroll(QtWidgets.QScrollArea):
    """Rollfeld um einen wachsenden Inhalt: so hoch wie der Inhalt, solange Platz ist, sonst rollt
    es. So kann eine lange Zugfolge oder Notiz das Fenster nicht höher drücken (sonst sprang beim
    Üben das Brett auf eine größere Stufe). ``follow_end`` zeigt immer das Ende (letzter Zug)."""

    def __init__(self, content: QtWidgets.QWidget, min_height: int = 120, follow_end: bool = False,
                 parent=None) -> None:
        super().__init__(parent)
        self._min, self._follow = min_height, follow_end
        self.shrink_first = None      # Teil des Inhalts, der schrumpft, bevor dieses Feld rollt
        self.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.setWidgetResizable(True)
        self.setWidget(content)
        self.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        self.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                           QtWidgets.QSizePolicy.Maximum if follow_end else QtWidgets.QSizePolicy.Preferred)
        content.installEventFilter(self)
        if follow_end:
            self.verticalScrollBar().rangeChanged.connect(lambda _lo, _hi: self._to_end())

    def _to_end(self) -> None:
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

    def sizeHint(self) -> QtCore.QSize:  # noqa: N802
        hint = self.widget().sizeHint()
        return QtCore.QSize(hint.width(), hint.height())

    def minimumSizeHint(self) -> QtCore.QSize:  # noqa: N802
        hint = self.widget().sizeHint()
        return QtCore.QSize(self.widget().minimumSizeHint().width(), min(hint.height(), self._min))

    def _shrink(self) -> None:
        part, content = self.shrink_first, self.widget()
        if part is None:
            return
        width = self.viewport().width()
        natural = content.heightForWidth(width) if content.hasHeightForWidth() else content.sizeHint().height()
        now = min(part.sizeHint().height(), part.maximumHeight())
        cap = max(120, self.viewport().height() - (natural - now))
        if cap != part.maximumHeight():
            part.setMaximumHeight(cap)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        QtCore.QTimer.singleShot(0, self, self._shrink)

    def eventFilter(self, obj, event):  # noqa: N802
        if obj is self.widget() and event.type() == QtCore.QEvent.LayoutRequest:
            self.updateGeometry()
            if self._follow:                     # neuer Inhalt: wieder ans Ende, auch gleich hoch
                QtCore.QTimer.singleShot(0, self, self._to_end)
            else:
                QtCore.QTimer.singleShot(0, self, self._shrink)
        return super().eventFilter(obj, event)


class RowList(QtWidgets.QListWidget):
    """Liste mit mehrzeiligen Zeilen (fetter Titel, graue Zeilen, Zahl rechts). Die Höhe jeder Zeile
    richtet sich nach der wirklichen Breite — nichts wird abgeschnitten oder überlappt."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("findlist")
        self.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)

    def add_row(self, title: str, subs, value: str = "", data=None) -> None:
        it = QtWidgets.QListWidgetItem()
        it.setData(QtCore.Qt.UserRole, data)
        w = QtWidgets.QWidget()
        w.setAttribute(QtCore.Qt.WA_TranslucentBackground, True)
        h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(14, 10, 14, 10)
        v = QtWidgets.QVBoxLayout()
        v.setSpacing(2)
        for text, name in [(title, "steptitle")] + [(s, "hint") for s in subs]:
            lab = QtWidgets.QLabel(text)
            lab.setObjectName(name)
            lab.setWordWrap(True)
            lab.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
            v.addWidget(lab)
        h.addLayout(v, 1)
        if value:
            val = QtWidgets.QLabel(value)
            val.setObjectName("steptitle")
            val.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
            h.addWidget(val)
        self.addItem(it)
        self.setItemWidget(it, w)
        self._fit(it)

    def _fit(self, it) -> None:
        w = self.itemWidget(it)
        if w is None:
            return
        for lab in w.findChildren(QtWidgets.QLabel):
            lab.ensurePolished()
        w.layout().invalidate()
        hint = QtCore.QSize(10, w.layout().totalHeightForWidth(max(120, self.viewport().width())))
        if it.sizeHint() != hint:
            it.setSizeHint(hint)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        for i in range(self.count()):
            self._fit(self.item(i))


class ThinProgress(QtWidgets.QWidget):
    """Dünner Fortschrittsbalken (8 px, abgerundet) wie im Entwurf."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._value = 0.0
        self.setFixedHeight(8)
        self.setMinimumWidth(120)
        self.setObjectName("thinprogress")

    def set_fraction(self, f: float) -> None:
        self._value = max(0.0, min(1.0, f))
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        rect = QtCore.QRectF(0, 0, self.width(), self.height())
        path = QtGui.QPainterPath()
        path.addRoundedRect(rect, 4, 4)
        p.setClipPath(path)
        p.fillRect(rect, QtGui.QColor(self.property("track") or "#DDE1E7"))
        p.fillRect(QtCore.QRectF(0, 0, self.width() * self._value, self.height()),
                   QtGui.QColor(self.property("fill") or "#1F5FAE"))


class SegSwitch(QtWidgets.QWidget):
    """Schalter mit 2–3 Feldern statt Auswahlliste (»Weiß | Schwarz«), wie im Entwurf."""

    currentChanged = QtCore.Signal(int)

    def __init__(self, labels, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("segwrap")
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)
        self._group = QtWidgets.QButtonGroup(self)
        self._group.setExclusive(True)
        self._btns = []
        self._lay = lay
        for text in labels:
            self._add(text)
        self._group.idClicked.connect(self.currentChanged.emit)

    def _add(self, text: str) -> None:
        b = QtWidgets.QPushButton(text)
        b.setObjectName("seg2")
        b.setCheckable(True)
        b.setCursor(QtCore.Qt.PointingHandCursor)
        self._group.addButton(b, len(self._btns))
        self._lay.addWidget(b, 1)
        self._btns.append(b)
        if len(self._btns) == 1:
            b.setChecked(True)

    def setCurrentIndex(self, i: int) -> None:  # noqa: N802
        if 0 <= i < len(self._btns) and not self._btns[i].isChecked():
            self._btns[i].setChecked(True)

    def currentIndex(self) -> int:  # noqa: N802
        return max(0, self._group.checkedId())

    def setLabel(self, i: int, text: str) -> None:  # noqa: N802
        self._btns[i].setText(text)


class SegCombo(SegSwitch):
    """SegSwitch mit der Schnittstelle einer Auswahlliste (addItem / currentData / findData /
    currentIndexChanged), damit Seiten ein Feld austauschen können, ohne ihre Logik zu ändern."""

    currentIndexChanged = QtCore.Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__([], parent)
        self._data = []
        self._group.idToggled.connect(lambda i, on: self.currentIndexChanged.emit(i) if on else None)

    def addItem(self, text: str, data=None) -> None:  # noqa: N802
        self._add(text)
        self._data.append(data)

    def count(self) -> int:
        return len(self._btns)

    def currentData(self):  # noqa: N802
        i = self.currentIndex()
        return self._data[i] if 0 <= i < len(self._data) else None

    def findData(self, data) -> int:  # noqa: N802
        return self._data.index(data) if data in self._data else -1


class ElidedLabel(QtWidgets.QLabel):
    """Meldungszeile mit FESTER Höhe (höchstens zwei Zeilen): zu langer Text wird abgeschnitten,
    das Layout springt nie. ``text()`` liefert den ganzen Text; der steht auch als Tooltip da.
    Zeilen »Kapitel: … · Variante: …« (wechseln laufend) werden nicht angezeigt."""

    changed = QtCore.Signal()
    _SKIP = ("Kapitel:", "Chapter:")

    def __init__(self, text: str = "", parent=None) -> None:
        super().__init__("", parent)
        self._full = ""
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
        self.setMinimumWidth(40)
        self.setText(text)

    def _fix_height(self) -> None:
        self.setFixedHeight(self.fontMetrics().lineSpacing() * 2 + 4)

    def setText(self, text: str) -> None:  # noqa: N802
        self._full = text
        self.setToolTip(text if ("\n" in text or len(text) > 90) else "")
        self._fit()
        self.changed.emit()

    def _fit(self) -> None:
        """Höchstens zwei ganze Zeilen, der Rest endet in »…« (nie angeschnittene Schrift)."""
        shown = [x.strip() for x in self._full.split("\n") if x.strip() and not x.strip().startswith(self._SKIP)]
        line, width = " · ".join(shown), max(40, self.contentsRect().width())
        layout = QtGui.QTextLayout(line, self.font())
        layout.beginLayout()
        first = layout.createLine()
        if first.isValid():
            first.setLineWidth(width)
        layout.endLayout()
        cut = first.textLength() if first.isValid() else 0
        rows = [line[:cut].rstrip()]
        if line[cut:].strip():
            rows.append(self.fontMetrics().elidedText(line[cut:].strip(), QtCore.Qt.ElideRight, width))
        super().setText("\n".join(rows))
        self._fix_height()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QtCore.QEvent.FontChange and hasattr(self, "_full"):
            self._fit()

    def text(self) -> str:
        return self._full

    def sizeHint(self) -> QtCore.QSize:  # noqa: N802
        return QtCore.QSize(200, self.height())

    def minimumSizeHint(self) -> QtCore.QSize:  # noqa: N802
        return QtCore.QSize(40, self.height())


class NameCodeLabel(QtWidgets.QLabel):
    """Eröffnungsname + grauer ECO-Code in EINER Zeile: Ist es zu eng, wird der Name mit »…«
    gekürzt — der Code bleibt, und nichts läuft in die Nachbarspalte."""

    def __init__(self, name: str, code: str, muted: str, parent=None) -> None:
        super().__init__(parent)
        self._name, self._code, self._muted = name, code, muted
        self.setTextFormat(QtCore.Qt.RichText)
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.setToolTip(name)
        self._show(name)

    def _show(self, name: str) -> None:
        import html
        tail = f" <span style='color:{self._muted}; font-weight:400'>{self._code}</span>" if self._code else ""
        self.setText(html.escape(name) + tail)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        metrics = self.fontMetrics()
        room = self.width() - metrics.horizontalAdvance(f" {self._code}") - 4
        self._show(metrics.elidedText(self._name, QtCore.Qt.ElideRight, max(room, 40)))


class ClickCard(QtWidgets.QFrame):
    """Anklickbare Karte (Zählkarte/Filter) — wie ein umschaltbarer Knopf, aber mit freiem Inhalt."""

    clicked = QtCore.Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("statcard")
        self._checked = False
        self.setCursor(QtCore.Qt.PointingHandCursor)

    def setChecked(self, on: bool) -> None:
        self._checked = bool(on)
        self.setProperty("checked", self._checked)
        self.style().unpolish(self)
        self.style().polish(self)

    def isChecked(self) -> bool:
        return self._checked

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if e.button() == QtCore.Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)


class TrendBars(QtWidgets.QWidget):
    """Zwei Säulen »früher« und »zuletzt« mit Prozentzahl darüber (Entwurf: Trefferquote)."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._vals = None
        self._colors = ("#c3c9d3", "#a8410f")
        self.setFixedSize(140, 74)

    def set_colors(self, first: str, last: str) -> None:
        self._colors = (first, last)
        self.update()

    def set_values(self, first, last) -> None:
        self._vals = None if first is None or last is None else (first, last)
        self.setVisible(self._vals is not None)
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        if not self._vals:
            return
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        base = self.height() - 4
        for i, v in enumerate(self._vals):
            x = 10 + i * 66
            h = max(4, int(34 * v))
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(QtGui.QColor(self._colors[i]))
            p.drawRoundedRect(QtCore.QRectF(x, base - h, 48, h), 3, 3)
            p.setPen(QtGui.QColor(self._colors[1] if i else self.palette().text().color()))
            f = p.font()
            f.setPixelSize(14)
            f.setWeight(QtGui.QFont.DemiBold)
            p.setFont(f)
            p.drawText(QtCore.QRectF(x - 8, base - h - 20, 64, 18), QtCore.Qt.AlignCenter, f"{round(v * 100)} %")


class WrapLabel(QtWidgets.QLabel):
    """Umbrechender Text, der nie gestaucht wird: die Mindesthöhe folgt Breite und Inhalt."""

    def __init__(self, text: str = "") -> None:
        super().__init__(text)
        self.setWordWrap(True)

    def _fit(self) -> None:
        h = self.heightForWidth(self.width()) if self.text() else 0
        if h >= 0 and h != self.minimumHeight():
            self.setMinimumHeight(h)

    def setText(self, text: str) -> None:  # noqa: N802 — Qt-Name
        super().setText(text)
        self._fit()

    def resizeEvent(self, event) -> None:  # noqa: N802 — Qt-Name
        super().resizeEvent(event)
        self._fit()
