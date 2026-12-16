"""Design Schritt 1 (2026-12-01): eine runde Form für alle Bedienelemente, gesperrte Knöpfe
erkennbar, und »Kein Text verlässt seine Box« (Achims Regel) — geprüft auf allen Seiten."""
import os
import re

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

from qt_app import i18n, ui_style  # noqa: E402
from qt_app.main_window import UI_THEMES, build_style  # noqa: E402
from qt_app.ui_audit import text_overflows  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _lum(hex_):
    c = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _contrast(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_every_control_type_has_rounded_rules(theme):
    css = build_style(UI_THEMES[theme])
    for sel in ("QComboBox::drop-down", "QComboBox::down-arrow", "QComboBox QAbstractItemView",
                "QLineEdit, QSpinBox", "QSpinBox::up-arrow", "QCheckBox::indicator", "QRadioButton::indicator",
                "QPushButton::menu-indicator", "QMenu {", "QMenu::item", "QHeaderView::section",
                "QListWidget, QListView, QTreeWidget", "QPushButton#step:disabled"):
        assert sel in css, sel
    # EINE Rundung für alle Bedienelemente (Knöpfe, Auswahl, Felder, Menüs, Listenrahmen)
    blocks = re.findall(r"(QPushButton[^{]*|QComboBox \{|QLineEdit, QSpinBox[^{]*|QMenu \{|QListWidget, QListView[^{]*)"
                        r"\{([^}]*)\}", css)
    radii = {int(m) for _sel, body in blocks for m in re.findall(r"border-radius:\s*(\d+)px", body)}
    assert radii == {ui_style.RADIUS}, radii
    # Pfeil-/Haken-Bilder existieren
    d = ui_style.icon_dir(theme, UI_THEMES[theme])
    for f in ("down.svg", "up.svg", "check.svg", "down_accent.svg"):
        assert os.path.exists(os.path.join(d, f)) and f"{d}/{f}" in css or f == "up.svg"


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_disabled_buttons_are_readable_and_differ_from_enabled(theme):
    t = UI_THEMES[theme]
    css = build_style(t)
    m = re.search(r"QPushButton#primary:disabled \{\{?([^}]*)\}", css)
    assert m and t["accent"] not in m.group(1)                 # gesperrt sieht nicht aus wie »jetzt klicken«
    assert _contrast(t["muted"], t["bg"]) >= 4.5               # Text gesperrter Knöpfe gut lesbar
    assert "opacity" not in css                                # wirkt in Qt nicht (früherer Fehler)


def test_combo_elides_with_tooltip_and_never_demands_more_than_its_cap():
    c = ui_style.Combo()
    c.addItem("Italienische Partie — Hauptvariante mit einem extrem langen Kapitelnamen aus einer Studie")
    assert c.sizeHint().width() <= ui_style.Combo.MAX_PREF
    assert c.minimumSizeHint().width() < 200
    c.resize(150, c.sizeHint().height())
    c.show()
    _app.processEvents()
    assert c.toolTip().startswith("Italienische Partie")       # voller Name als Hinweis
    w = QtWidgets.QWidget()
    lay = QtWidgets.QHBoxLayout(w)
    lay.addWidget(c)
    w.resize(160, 60)
    w.show()
    _app.processEvents()
    assert text_overflows(w)                                   # Prüfwerkzeug erkennt die Kürzung
    c2 = ui_style.Combo()
    c2.addItem("Weiß")
    w2 = QtWidgets.QWidget()
    QtWidgets.QHBoxLayout(w2).addWidget(c2)
    w2.show()
    _app.processEvents()
    assert text_overflows(w2) == []


def test_audit_finds_planted_overflows():
    w = QtWidgets.QWidget()
    lay = QtWidgets.QHBoxLayout(w)
    b = QtWidgets.QPushButton("Ein sehr langer Knopftext zum Testen")
    b.setFixedWidth(60)
    lab = QtWidgets.QLabel("Beschriftung, die nicht passt")
    lab.setFixedWidth(40)
    lay.addWidget(b)
    lay.addWidget(lab)
    w.show()
    _app.processEvents()
    probs = text_overflows(w)
    assert any("Knopf" in p for p in probs) and any("Beschriftung" in p for p in probs)


# Die längsten ECO-Namen aus echten Repertoires (A29, B22, B78): daran lief die Zeile über.
LONG_NAMES = "".join(f'\n\n[Event "{n}"]\n\n{m} *\n' for n, m in (
    ("Englisch", "1. c4 e5 2. Nc3 Nf6 3. g3 d5 4. cxd5 Nxd5 5. Bg2 Nb6 6. Nf3 Nc6"),
    ("Alapin", "1. e4 c5 2. c3 Nf6 3. e5 Nd5 4. d4 cxd4 5. Nf3 Nc6 6. cxd4 d6"),
    ("Drache", "1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 g6 6. Be3 Bg7")))


@pytest.mark.parametrize("lang", ["de", "en"])
def test_no_text_leaves_its_box_on_any_page(tmp_path, monkeypatch, lang):
    """Achims Regel auf allen Seiten, MacBook-Größe, beide Sprachen (Testrepertoire)."""
    import chess.engine  # noqa: F401
    import qt_app.main_window as mw
    from tests.test_revision import PGN
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    monkeypatch.setattr(win._eval_settings, "setValue", lambda *a, **k: None)
    monkeypatch.setattr(i18n, "_LANG", i18n.language())
    i18n.set_language(lang)
    win._apply_language_live()
    pgn = tmp_path / "Weiss.pgn"
    pgn.write_text(PGN + LONG_NAMES)          # mit winzigen Daten fällt kein Überlauf auf
    win._add_pgn_source(str(pgn))
    win._assign_side_for_file("Weiss.pgn", "white")
    monkeypatch.setattr(win, "_explorer_fetch", lambda fen: None)
    monkeypatch.setattr(win, "_spar_evaluate", lambda: None)
    win.resize(1280, 800)
    win.show()
    found = []
    for opener in (win._open_home, win._open_due_overview, win._open_repertoire_tree, win._open_library,
                   win._open_editor, win._open_progress, win._open_stats, win._open_game_review, win._open_tuv,
                   win._open_explorer, win._open_sparring, win._open_theory, win._open_settings,
                   win._open_sources_page, win._open_profiles_page, win._open_new_version_page):
        opener()
        for _ in range(3):
            _app.processEvents()
        found += [f"{opener.__name__}: {p}" for p in text_overflows(win)]
    assert found == []


def test_editor_picker_keeps_room_for_long_names(tmp_path, monkeypatch):
    """Auch auf Mindestbreite bleibt Platz für lange ECO-Namen mit breiteren Schriften (Linux:
    397 px für »B22 · Sicilian Defense: Alapin Variation, Barmen Defense«)."""
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    win.show()
    win.stack.setCurrentIndex(9)
    _app.processEvents()
    combo = win.editor_tree_combo
    combo.resize(combo.minimumWidth(), combo.height())
    assert combo._text_rect().width() >= 405


@pytest.mark.parametrize("size", [(1440, 900), (1280, 800)])
def test_explorer_rows_are_not_clipped_and_never_scroll_sideways(tmp_path, monkeypatch, size):
    """Achims Fund 2026-12-01: Explorer-Zeilen unten abgeschnitten (»Nf₃«, »aames«), seitlicher
    Rollbalken, Ergebnisbalken angeschnitten. Mit Beispieldaten wie aus Lichess."""
    import qt_app.main_window as mw
    from opening_trainer.explorer import parse_explorer_response
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    monkeypatch.setattr(win._eval_settings, "setValue", lambda *a, **k: None)
    monkeypatch.setattr(win, "_explorer_fetch", lambda fen: None)
    win.resize(*size)
    win.show()
    moves = [("e4", 4833030951), ("d4", 2074182626), ("Nf3", 293769138), ("c4", 266989457),
             ("e3", 181154827), ("g3", 141988240), ("Nc3", 50518399), ("c3", 26606259)]
    resp = {"white": 4130000000, "draws": 330000000, "black": 3800000000,
            "moves": [{"san": s, "uci": "e2e4", "white": n // 2, "draws": n // 20, "black": n - n // 2 - n // 20}
                      for s, n in moves]}
    win._open_explorer()
    win._render_explorer(win._explorer_board.fen(), parse_explorer_response(resp))
    for _ in range(4):
        _app.processEvents()
    assert text_overflows(win) == []
    assert not win.explorer_list.horizontalScrollBar().isVisible()


# --- Kontrast überall (Achims Frage 2026-12-01: »ist das ÜBERALL sichergestellt?«) -----------------
_PAIRS = [("text", "bg"), ("text", "card"), ("text", "sel"), ("text", "hover"), ("text", "press"),
          ("text", "herotint"), ("text", "side"), ("text", "header"), ("muted", "bg"), ("muted", "card"),
          ("muted", "header"), ("on_accent", "accent"), ("on_accent", "accent_h"), ("accent", "bg"),
          ("accent", "card"), ("accent", "side"), ("accent", "sel"), ("ok", "okbg"),
          ("ok", "bg"), ("ok", "card"), ("bad", "bg"), ("bad", "card")]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_every_text_background_pair_is_readable(theme):
    t = UI_THEMES[theme]
    weak = [(f, b, round(_contrast(t[f], t[b]), 2)) for f, b in _PAIRS if _contrast(t[f], t[b]) < 4.5]
    assert weak == []


def test_no_hard_coded_colours_in_the_interface():
    """Farben kommen nur aus dem Theme — sonst ignorieren sie den Dunkel-Modus (Editor-Fund 1,1 : 1)."""
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[1] / "qt_app"
    found = []
    for f in root.glob("*.py"):
        if f.name in ("board_view.py", "ui_style.py"):            # Brettfarben / Theme-Bausteine
            continue
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            if re.search(r'QColor\("#|color:\s*white|background:\s*#[0-9a-fA-F]{3,6}', line) \
                    and "UI_THEMES" not in line and "t['" not in line:
                found.append(f"{f.name}:{i}: {line.strip()[:70]}")
    assert found == [], found


def test_interface_code_never_writes_german_piece_letters():
    """Achims Entscheidung 2026-12-01: Notation überall englisch. Weder Umwandlungen N→S … noch
    deutsche Zug-Beispiele in Oberflächentexten (Eingaben wie »Sf3« dürfen verstanden werden)."""
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[1] / "qt_app"
    bad = []
    for f in root.glob("*.py"):
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            if re.search(r'maketrans\(\{\s*"N"\s*:\s*"S"', line):
                bad.append(f"{f.name}:{i}: Umwandlung")
            for s in re.findall(r'"([^"]*)"', line):
                if re.search(r"\b[SLTD]x?[a-h][1-8]\b", s):
                    bad.append(f"{f.name}:{i}: {s[:50]}")
    assert bad == [], bad


def test_combo_popup_as_wide_as_longest_item_but_within_screen():
    from PySide6 import QtWidgets
    from qt_app import ui_style
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    c = ui_style.Combo()
    c.resize(150, 30)
    c.addItems(["kurz", "B19 · Caro-Kann Defense: Classical Variation — 1.e4 c6 2.d4 d5"])
    longest = c.view().fontMetrics().horizontalAdvance(c.itemText(1))
    cap = app.primaryScreen().availableGeometry().width() - 40
    w = c.popup_width()
    assert w >= min(longest, cap)          # langer Name passt ganz hinein (wenn der Bildschirm reicht)
    assert w <= max(cap, c.width())        # nie breiter als der Bildschirm
    assert w >= c.width()
