"""Einheitliche Form aller Bedienelemente (Design-Red-Team 2026-12-01, Schritt 1).

* ``RADIUS`` / ``CONTROL_PAD``: EINE Rundung und EINE Höhe für Knöpfe, Auswahlfelder,
  Eingabe- und Zahlenfelder.
* ``icon_dir(theme)``: kleine SVG-Bilder (Pfeil, Haken) in Themenfarben, zur Laufzeit in ein
  Zwischenverzeichnis geschrieben — so braucht das App-Paket keine zusätzlichen Dateien.
* ``Combo``: Auswahlfeld, das zu lange Einträge sauber mit »…« kürzt (voller Text als Hinweis)
  und dessen aufklappende Liste ebenfalls rund ist.
* ``UiPolisher``: macht Menüs rund (durchsichtiger Fensterrand, sonst bleiben unter macOS
  eckige Ecken) und markiert Knöpfe mit Menü, damit sie einen eigenen Pfeil bekommen.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from qt_app.fonts import qss

RADIUS = 10            # wie die bisherigen Knöpfe, die Achim als Vorbild gezeigt hat
INNER_RADIUS = 7       # Einträge in Listen/Menüs
CONTROL_PAD = "9px 14px"
CONTROL_MIN_H = 23     # + Polster + Rahmen = ca. 36 px für jedes Bedienelement


def _svg(path: Path, body: str, w: int, h: int) -> None:
    txt = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
           f'{body}</svg>')
    if not path.exists() or path.read_text(encoding="utf-8") != txt:
        path.write_text(txt, encoding="utf-8")


def icon_dir(name: str, t: dict) -> str:
    """Schreibt die Bildchen für ein Theme und liefert den Ordner (mit Schrägstrichen für Qt)."""
    d = Path(tempfile.gettempdir()) / "opening_trainer_ui" / name
    d.mkdir(parents=True, exist_ok=True)
    muted, accent = t["muted"], t["accent"]
    stroke = 'fill="none" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"'
    _svg(d / "down.svg", f'<path d="M2 4 L6 8 L10 4" stroke="{muted}" {stroke}/>', 12, 12)
    _svg(d / "up.svg", f'<path d="M2 8 L6 4 L10 8" stroke="{muted}" {stroke}/>', 12, 12)
    _svg(d / "down_accent.svg", f'<path d="M2 4 L6 8 L10 4" stroke="{accent}" {stroke}/>', 12, 12)
    _svg(d / "check.svg", f'<path d="M3.5 8.5 L6.8 11.5 L12.5 4.5" stroke="{t["on_accent"]}" '
                          f'fill="none" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>', 16, 16)
    return d.as_posix()


class Combo(QtWidgets.QComboBox):
    """Auswahlfeld mit sauberem Kürzen (»…«) statt abgeschnittener Wörter."""

    def __init__(self, *a, **k) -> None:
        super().__init__(*a, **k)
        self.setItemDelegate(QtWidgets.QStyledItemDelegate(self))   # damit die Listen-Regeln greifen
        self.currentIndexChanged.connect(self._sync_tip)

    # Wunschbreite = längster Eintrag (höchstens MAX_PREF), Mindestbreite klein: So bekommt das Feld
    # seinen vollen Platz, wenn er da ist, sprengt aber nie das Fenster — sonst wird sauber gekürzt.
    MAX_PREF = 460
    MIN_CHARS = 8

    def _chrome(self) -> int:
        """Breite von Polster + Pfeilbereich + Rahmen, wie der aktuelle Stil sie tatsächlich zeichnet."""
        opt = QtWidgets.QStyleOptionComboBox()
        self.initStyleOption(opt)
        opt.rect = QtCore.QRect(0, 0, 400, max(self.height(), 30))
        r = self.style().subControlRect(QtWidgets.QStyle.CC_ComboBox, opt,
                                        QtWidgets.QStyle.SC_ComboBoxEditField, self)
        return 400 - r.width() + 4

    def sizeHint(self) -> QtCore.QSize:  # noqa: N802
        base = super().sizeHint()
        fm = self.fontMetrics()
        n = self.count()
        # Alle Einträge messen ist bei Hunderten teuer und Qt fragt sehr oft: merken.
        key = (n, self.itemText(0), self.itemText(n - 1), self.font().toString())
        if getattr(self, "_longest_key", None) != key:
            self._longest_key = key
            self._longest = max((fm.horizontalAdvance(self.itemText(i)) for i in range(n)), default=0)
        longest = self._longest
        return QtCore.QSize(min(self.MAX_PREF, longest + self._chrome()), base.height())

    def minimumSizeHint(self) -> QtCore.QSize:  # noqa: N802
        base = super().minimumSizeHint()
        return QtCore.QSize(self.fontMetrics().horizontalAdvance("M" * self.MIN_CHARS) + self._chrome(),
                            base.height())

    def _sync_tip(self, *_a) -> None:
        txt = self.currentText()
        fm = self.fontMetrics()
        avail = self._text_rect().width()
        self.setToolTip(txt if fm.horizontalAdvance(txt) > avail else "")

    def _text_rect(self) -> QtCore.QRect:
        opt = QtWidgets.QStyleOptionComboBox()
        self.initStyleOption(opt)
        return self.style().subControlRect(QtWidgets.QStyle.CC_ComboBox, opt,
                                           QtWidgets.QStyle.SC_ComboBoxEditField, self)

    def resizeEvent(self, e) -> None:  # noqa: N802 — Qt-Name
        super().resizeEvent(e)
        self._sync_tip()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QtWidgets.QStylePainter(self)
        opt = QtWidgets.QStyleOptionComboBox()
        self.initStyleOption(opt)
        rect = self._text_rect()
        opt.currentText = self.fontMetrics().elidedText(opt.currentText, QtCore.Qt.ElideRight, rect.width())
        p.drawComplexControl(QtWidgets.QStyle.CC_ComboBox, opt)
        p.drawControl(QtWidgets.QStyle.CE_ComboBoxLabel, opt)

    def popup_width(self) -> int:
        """Aufgeklappte Liste so breit wie der längste Eintrag (sonst würden lange
        Namen auch dort gekürzt) — mindestens Feldbreite, höchstens Bildschirmbreite."""
        fm = self.view().fontMetrics()
        longest = max((fm.horizontalAdvance(self.itemText(i)) for i in range(self.count())), default=0)
        want = longest + 48 + self.view().verticalScrollBar().sizeHint().width()
        screen = self.screen() or QtWidgets.QApplication.primaryScreen()
        cap = screen.availableGeometry().width() - 40 if screen is not None else want
        return max(self.width(), min(want, cap))

    def showPopup(self) -> None:  # noqa: N802
        self.view().setMinimumWidth(self.popup_width())
        win = self.view().window()
        if not win.testAttribute(QtCore.Qt.WA_TranslucentBackground):
            win.setWindowFlags(win.windowFlags() | QtCore.Qt.FramelessWindowHint
                               | QtCore.Qt.NoDropShadowWindowHint)
            win.setAttribute(QtCore.Qt.WA_TranslucentBackground)
        super().showPopup()


class UiPolisher(QtCore.QObject):
    """App-weiter Filter: runde Menüs, Pfeil an Knöpfen mit Menü; Mausrad verstellt keine Werte."""

    def eventFilter(self, obj, ev):  # noqa: N802
        if ev.type() == QtCore.QEvent.Wheel and isinstance(obj, (QtWidgets.QAbstractSpinBox, QtWidgets.QComboBox)):
            ev.ignore()                  # beim Blättern darf sich keine Einstellung ändern: weiter an die Seite
            return True
        if ev.type() == QtCore.QEvent.Polish:
            if isinstance(obj, QtWidgets.QMenu) and not obj.testAttribute(QtCore.Qt.WA_TranslucentBackground):
                obj.setWindowFlags(obj.windowFlags() | QtCore.Qt.FramelessWindowHint
                                   | QtCore.Qt.NoDropShadowWindowHint)
                obj.setAttribute(QtCore.Qt.WA_TranslucentBackground)
            elif isinstance(obj, QtWidgets.QPushButton) and obj.menu() is not None \
                    and not obj.property("hasmenu"):
                obj.setProperty("hasmenu", True)
                obj.style().unpolish(obj)
                obj.style().polish(obj)
        return False


_POLISHER: UiPolisher | None = None


def mark_menu_buttons(root: QtWidgets.QWidget) -> None:
    """Knöpfe mit Menü kennzeichnen (Platz für den Pfeil) — VOR dem Setzen des Stylesheets aufrufen."""
    for b in root.findChildren(QtWidgets.QPushButton):
        if b.menu() is not None:
            b.setProperty("hasmenu", True)


def install(app: QtWidgets.QApplication) -> None:
    """Einmal pro Programm (idempotent)."""
    global _POLISHER
    if _POLISHER is None:
        _POLISHER = UiPolisher(app)
        app.installEventFilter(_POLISHER)


def apply_app_rules(t: dict) -> None:
    """Was nicht im Fenster selbst lebt (Hinweise/Tooltips sind eigene Fenster): App-weit setzen,
    dazu den Filter für runde Menüs einmal installieren."""
    app = QtWidgets.QApplication.instance()
    if app is None:
        return
    install(app)
    # Hinweis-Farben über die Palette statt über ein App-Stylesheet: Ein App-Stylesheet poliert bei
    # jedem Theme-Wechsel ALLE Fenster neu (gemessen: Hell/Dunkel 0,2 s -> 1,7 s).
    pal = QtWidgets.QToolTip.palette()
    pal.setColor(QtGui.QPalette.ToolTipBase, QtGui.QColor(t["card"]))
    pal.setColor(QtGui.QPalette.ToolTipText, QtGui.QColor(t["text"]))
    QtWidgets.QToolTip.setPalette(pal)


def control_rules(t: dict, icons: str) -> str:
    """Stylesheet-Regeln für alle Bedienelemente — eine Rundung, eine Höhe, ein Fokusrahmen."""
    R, r = RADIUS, INNER_RADIUS
    return f"""
/* ---- Einheitliche Bedienelemente (Design Schritt 1) ---- */
QPushButton, QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {{ min-height: {CONTROL_MIN_H}px; }}
QPushButton {{ max-height: {CONTROL_MIN_H}px; }}   /* Symbole (🗑, ⚠) machen Knöpfe sonst höher */
QPushButton[hasmenu="true"], QPushButton#more[hasmenu="true"], QPushButton#primary[hasmenu="true"] {{ padding-right: 34px; }}
QPushButton::menu-indicator {{ image: url({icons}/down.svg); subcontrol-origin: padding;
    subcontrol-position: center right; right: 12px; width: 12px; height: 12px; }}
QPushButton:focus {{ border-color: {t['accent']}; }}

QComboBox {{ background: {t['card']}; border: 1px solid {t['field']}; border-radius: {R}px;
    padding: {CONTROL_PAD}; padding-right: 32px; color: {t['text']}; }}
QComboBox:hover, QComboBox:focus {{ border-color: {t['accent']}; }}
QComboBox:disabled {{ background: {t['bg']}; color: {t['muted']}; border-color: {t['border']}; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 30px;
    border: none; background: transparent; }}
QComboBox::down-arrow {{ image: url({icons}/down.svg); width: 12px; height: 12px; }}
QComboBox::down-arrow:hover {{ image: url({icons}/down_accent.svg); }}
QComboBox QAbstractItemView {{ background: {t['card']}; color: {t['text']}; border: 1px solid {t['border']};
    border-radius: {R}px; padding: 5px; outline: 0; selection-background-color: {t['sel']};
    selection-color: {t['text']}; }}
QComboBox QAbstractItemView::item {{ min-height: 26px; padding: 3px 10px; border-radius: {r}px; }}
QComboBox QAbstractItemView::item:hover, QComboBox QAbstractItemView::item:selected {{
    background: {t['sel']}; color: {t['text']}; }}

QLineEdit, QSpinBox, QDoubleSpinBox {{ background: {t['card']}; color: {t['text']};
    border: 1px solid {t['field']}; border-radius: {R}px; padding: {CONTROL_PAD};
    selection-background-color: {t['accent']}; selection-color: {t['on_accent']}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {t['accent']}; }}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{ background: {t['bg']}; color: {t['muted']}; }}
QSpinBox, QDoubleSpinBox {{ padding-right: 28px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-origin: border; subcontrol-position: top right;
    width: 24px; border: none; background: transparent; margin-top: 3px; margin-right: 4px; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-origin: border;
    subcontrol-position: bottom right; width: 24px; border: none; background: transparent;
    margin-bottom: 3px; margin-right: 4px; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({icons}/up.svg); width: 10px; height: 10px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({icons}/down.svg); width: 10px; height: 10px; }}

QCheckBox, QRadioButton {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px; border: 1px solid {t['scroll']};
    background: {t['card']}; }}
QCheckBox::indicator {{ border-radius: 5px; }}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {t['accent']}; }}
QCheckBox::indicator:checked {{ background: {t['accent']}; border-color: {t['accent']};
    image: url({icons}/check.svg); }}
QRadioButton::indicator:checked {{ background: {t['card']}; border: 5px solid {t['accent']}; }}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{ background: {t['bg']}; border-color: {t['border']}; }}

QMenu {{ background: {t['card']}; color: {t['text']}; border: 1px solid {t['border']};
    border-radius: {R}px; padding: 6px; }}
QMenu::item {{ padding: 6px 22px 6px 12px; border-radius: {r}px; background: transparent; }}
QMenu::item:selected {{ background: {t['sel']}; color: {t['text']}; }}
QMenu::item:disabled {{ color: {t['muted']}; }}
QMenu::separator {{ height: 1px; background: {t['border']}; margin: 5px 8px; }}

QListWidget, QListView, QTreeWidget, QTreeView, QTableWidget, QTableView, QPlainTextEdit, QTextEdit, QTextBrowser {{
    background: {t['card']}; color: {t['text']}; border: 1px solid {t['border']}; border-radius: {R}px;
    padding: 4px; selection-background-color: {t['sel']}; selection-color: {t['text']}; outline: 0; }}
QTreeView::item, QTableView::item {{ border-radius: {r}px; padding: 3px 4px; }}
/* Listen tragen oft eigene Zeilen-Bausteine (Explorer, Bibliothek, Fortschritt …): KEIN Innenabstand,
   sonst werden deren Beschriftungen unten abgeschnitten und es entsteht seitliches Scrollen. */
QListWidget, QListView {{ padding: 0; }}
QListWidget::item, QListView::item {{ border-radius: {r}px; padding: 0; }}
QListWidget::item:hover, QListView::item:hover, QTreeView::item:hover {{ background: {t['hover']}; }}
QListWidget::item:selected, QListView::item:selected, QTreeView::item:selected, QTableView::item:selected {{
    background: {t['sel']}; color: {t['text']}; }}
QTableView {{ gridline-color: {t['border']}; }}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{ background: {t['header']}; color: {t['muted']}; border: none;
    border-bottom: 1px solid {t['border']}; padding: 6px 8px; {qss("tabellenkopf")} }}
QHeaderView::section:first {{ border-top-left-radius: {r}px; }}
QHeaderView::section:last {{ border-top-right-radius: {r}px; }}
QTableCornerButton::section {{ background: {t['header']}; border: none; }}

QToolTip {{ background: {t['card']}; color: {t['text']}; border: 1px solid {t['border']};
    border-radius: {r}px; padding: 6px 8px; }}
QProgressBar {{ background: {t['bg']}; border: 1px solid {t['border']}; border-radius: {r}px;
    text-align: center; color: {t['text']}; min-height: 14px; }}
QProgressBar::chunk {{ background: {t['accent']}; border-radius: {r}px; }}

/* Arbeitsschritte ①②③: Farben aus dem Theme, gesperrt deutlich grau */
QPushButton#step {{ border-radius: {R}px; padding: {CONTROL_PAD}; {qss("knopf")} }}
QPushButton#step[step_state="done"] {{ background: {t['okbg']}; color: {t['ok']}; border: 1px solid {t['ok']}; }}
QPushButton#step[step_state="next"] {{ background: {t['accent']}; color: {t['on_accent']}; border: 1px solid {t['accent']}; }}
QPushButton#step[step_state="later"] {{ background: {t['card']}; color: {t['muted']}; border: 1px solid {t['border']}; }}
QPushButton#step:disabled {{ background: {t['bg']}; color: {t['muted']}; border: 1px dashed {t['scroll']}; }}
"""
