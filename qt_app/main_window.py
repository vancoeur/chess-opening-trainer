from __future__ import annotations

from datetime import date
from pathlib import Path
import os
import sys
import random

import json

import chess
import contextlib
import html
import re
import chess.pgn
from PySide6 import QtCore, QtGui, QtWidgets, QtNetwork

from opening_trainer.pgn_loader import load_pgn_file, load_pgn_folder
from opening_trainer.settings_store import SettingsStore
from opening_trainer.schedule_store import ScheduleStore
from opening_trainer.stats_store import StatsStore
from opening_trainer.scheduler import is_new
from opening_trainer.repertoire import SIDE_WHITE, SIDE_BLACK
from opening_trainer.repertoire_store import RepertoireStore
from opening_trainer.opening_sides import OpeningSides, side_from_name
from opening_trainer.line_notes import LineNotes
from opening_trainer.session_log import overall_progress
from opening_trainer.engine_review import sparring_strength, is_blunder_move
from opening_trainer.scheduler import review as schedule_review
from opening_trainer.scheduler import review_if_due, days_until_due
from opening_trainer.training_state import TrainingState
from opening_trainer.repertoire_tree_store import RepertoireTreeStore
from opening_trainer.position_schedule_store import PositionScheduleStore
from opening_trainer.migration_v2 import run_migration
from opening_trainer.tree_sync import sync_auto_trees
from opening_trainer.catalog import build_catalog
from qt_app.board_view import (
    BoardView, EvalBar, MasteryBar, WdlBar, BOARD_THEMES, set_board_theme,
    set_ui_palette,
)
from qt_app import i18n
from qt_app import fonts
from qt_app.board_panel import BoardPanel, EvalService
from qt_app.ui_blocks import CappedScroll, ElidedLabel, MoveGrid, NameCodeLabel, ThinProgress
from qt_app.fonts import qss
from qt_app import ui_style
from qt_app.i18n import n_, plural_, t
from opening_trainer.mastery import mastery_bucket, summarize_mastery
from opening_trainer.explorer import parse_explorer_response, percent
from opening_trainer.game_review import review_game
from opening_trainer.position_book import build_san_book
from opening_trainer.opening_names_en import to_english
from qt_app.paths import data_dir, sample_pgn_path

# Zwei Oberflächen-Themes (Hell/Dunkel) mit derselben Akzentfarbe. Das Aussehen hängt
# komplett an EINEM Stylesheet aus diesen Paletten — Umschalten ändert nur die Palette.
UI_THEMES = {
    # Richtung »Modern macOS« (Design-Team 2026-12-01): EINE Akzentfarbe (Blau) für Hell und Dunkel,
    # ruhige Grautöne, alle Schrift/Grund-Paare ≥ 4,5 : 1 (tests/test_ui_style.py prüft das).
    "light": dict(
        bg="#ffffff", card="#ffffff", side="#eceef1", header="#eceef1",
        text="#171b22", muted="#545c69", border="#d8dce2", field="#b9c0ca", neutral="#d8dce2",
        accent="#1f5fae", accent_h="#174a89", accent_dis="#c9d6e6", on_accent_dis="#ffffff",
        hover="#dfe3e8", press="#d3d8df", sel="#e3ecf7", scroll="#c3cbd5", herotint="#f4f6f8",
        on_accent="#ffffff", ok="#1e6b43", okbg="#e3f2e8", bad="#b3261e", warn="#b45309", name="light",
    ),
    "dark": dict(
        bg="#1f2226", card="#2a2e33", side="#24282d", header="#24282d",
        text="#eceef1", muted="#9aa0a8", border="#3a3f46", field="#505760", neutral="#3a3f46",
        accent="#5b9be0", accent_h="#74abe6", accent_dis="#34495f", on_accent_dis="#9aa0a8",
        hover="#30353b", press="#363c43", sel="#212d3b", scroll="#4a5059", herotint="#26354a",
        on_accent="#0f1720", ok="#7cc79a", okbg="#22352b", bad="#f08a7e", warn="#e0a15a", name="dark",
    ),
}
# Passende Brettfarbe je Oberflächen-Theme (klassisches Grün passt zu beiden).
THEME_BOARD = {"light": "modern", "dark": "modern"}


# Typografie: durchgängig klare, serifenlose Schrift (Lucida Grande — klassischer,
# ruhiger Mac-App-Look), auch für Überschriften. FONT_SERIF zeigt bewusst auf
# dieselbe Schrift, damit nirgends Serifen erscheinen.
FONT_SANS = "'Hanken Grotesk', '.AppleSystemUIFont', 'Helvetica Neue', Arial, sans-serif"
FONT_SERIF = FONT_SANS


NAV_ICONS = {
    "home": '<path d="M3 9l7-6 7 6v8H3z"/>',
    "due": '<rect x="3" y="4" width="14" height="13" rx="2"/><path d="M3 8h14M7 2v4M13 2v4"/>',
    "blitz": '<circle cx="10" cy="11" r="6.5"/><path d="M10 7.5V11l2 2M8 2h4"/>',
    "free": '<path d="M6 4l10 6-10 6z"/>',
    "tree": '<circle cx="5" cy="10" r="2"/><circle cx="15" cy="5" r="2"/><circle cx="15" cy="15" r="2"/><path d="M7 9l6-3M7 11l6 3"/>',
    "all": '<path d="M4 5h12M4 10h12M4 15h12"/>',
    "editor": '<path d="M4 16l1-4 8-8 3 3-8 8z"/>',
    "progress": '<path d="M3 15l5-5 3 3 6-7"/>',
    "stats": '<circle cx="10" cy="10" r="7"/><path d="M7.5 7.5l5 5M12.5 7.5l-5 5"/>',
    "games": '<rect x="3" y="3" width="14" height="14" rx="2"/><path d="M10 3v14M3 10h14"/>',
    "check": '<path d="M4 10l4 4 8-9"/>',
    "explorer": '<circle cx="9" cy="9" r="5.5"/><path d="M13 13l4 4"/>',
    "engine": '<rect x="5" y="5" width="10" height="10" rx="2"/><path d="M8 2v3M12 2v3M8 15v3M12 15v3M2 8h3M2 12h3M15 8h3M15 12h3"/>',
    "theory": '<path d="M4 17V9M10 17V3M16 17v-5"/>',
    "settings": '<path d="M3 6h8M15 6h2M3 14h2M9 14h8"/><circle cx="13" cy="6" r="2"/><circle cx="7" cy="14" r="2"/>',
}


def nav_icon_dir(theme: dict) -> str:
    """Schreibt die Seitenleisten-Symbole (Linienbilder) in der Textfarbe des Themes."""
    import tempfile
    from pathlib import Path
    d = Path(tempfile.gettempdir()) / "opening_trainer_ui" / ("nav_" + theme.get("name", "x"))
    d.mkdir(parents=True, exist_ok=True)
    for key, body in NAV_ICONS.items():
        txt = (f'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 20 20" fill="none" '
               f'stroke="{theme["text"]}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
        f = d / f"{key}.svg"
        if not f.exists() or f.read_text(encoding="utf-8") != txt:
            f.write_text(txt, encoding="utf-8")
    return d.as_posix()


def build_style(t: dict) -> str:
    from qt_app import ui_style
    icons = ui_style.icon_dir(t.get("name", "theme"), t)
    R = ui_style.RADIUS
    return _base_style(t, R) + ui_style.control_rules(t, icons)


def _base_style(t: dict, R: int) -> str:
    return f"""
QWidget {{ background: {t['bg']}; color: {t['text']}; font-family: {FONT_SANS}; font-size: 15px; }}
QLabel#name, QLabel#brand, QLabel#heroT, QLabel#cardN, QLabel#cathead, QLabel#navgroup {{ font-family: {FONT_SERIF}; }}
QLabel {{ background: transparent; color: {t['text']}; }}
QLabel[tone="ok"] {{ color: {t['ok']}; font-weight: bold; }}
QLabel[tone="bad"] {{ color: {t['bad']}; font-weight: bold; }}
QLabel#heroT[tone="bad"] {{ color: {t['bad']}; }}
QLabel#status[tone="ok"] {{ color: {t['ok']}; }}
QLabel#status[tone="bad"] {{ color: {t['bad']}; }}
QLabel#drilleyebrow {{ color: {t['muted']}; {qss("klein")} }}
QLabel#stepnum {{ {qss("knopf")} border-radius: 18px; background: {t['border']}; color: {t['muted']}; }}
QLabel#stepnum[step_state="next"] {{ background: {t['accent']}; color: {t['on_accent']}; }}
QLabel#stepnum[step_state="done"] {{ background: {t['ok']}; color: {t['on_accent']}; }}
QLabel#steptitle {{ {qss("text_gross")} font-weight: 600; }}
QFrame#evalcard {{ border: 1px solid {t['border']}; border-radius: 10px; }}
QFrame#evalcard QLabel {{ border: none; }}
QListWidget#findlist {{ border: none; }}
QListWidget#findlist::item {{ border-radius: 10px; }}
QListWidget#findlist::item:selected {{ background: {t['sel']}; }}
QPushButton#linkbtn {{ background: transparent; border: none; color: {t['accent']}; padding: 4px 0; {qss("knopf")} }}
QPushButton#linkbtn:hover {{ text-decoration: underline; }}
QFrame#rule {{ background: {t['border']}; border: none; }}
QFrame#warnframe {{ border: 1px solid {t['warn']}; border-radius: 10px; padding: 4px 8px; }}
QPushButton#seg2 {{ background: transparent; border: none; border-radius: 10px; padding: 8px 18px; {qss("knopf")} }}
QLabel#bignum2 {{ {qss('hinweistitel')} color: {t['text']}; }}
QLabel#linklabel {{ color: {t['accent']}; {qss('klein_fett')} }}
QLabel#stepnum {{ background: {t['field']}; border-radius: 14px; {qss('klein_fett')} color: {t['text']}; }}
QLabel#okeyebrow {{ color: {t['ok']}; {qss('knopf')} }}
QFrame#statcard {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: {R}px; }}
QFrame#statcard[checked="true"] {{ border: 2px solid {t['accent']}; }}
QLabel#bignum3 {{ {qss("hinweistitel")} color: {t['text']}; background: transparent; }}
QPushButton#danger {{ color: {t['bad']}; }}
QPushButton#dangerlink {{ background: transparent; border: none; color: {t['bad']}; padding: 4px 0; {qss("knopf")} }}
QPushButton#dangerlink:hover {{ text-decoration: underline; }}
QFrame#hline {{ background: {t['border']}; border: none; }}
QToolButton#swatch {{ background: transparent; border: 2px solid transparent; border-radius: {R}px; padding: 6px; color: {t['text']}; {qss('klein')} }}
QToolButton#swatch:checked {{ border: 2px solid {t['accent']}; }}
QPushButton#seg2:checked {{ background: {t['card']}; color: {t['text']}; }}
QWidget#segwrap {{ background: {t['side']}; border-radius: 12px; }}
QLabel#drillhint {{ {qss("text_gross")} color: {t['muted']}; }}
QLabel#drillhint[tone="ok"] {{ color: {t['ok']}; }}
QLabel#drillhint[tone="bad"] {{ color: {t['bad']}; }}
QFrame#sumcard {{ background: {t['side']}; border: none; border-radius: 10px; }}
QLabel#bignum[tone="bad"] {{ color: {t['bad']}; }}
QLabel#bignum {{ {qss("kennzahl")} color: {t['text']}; }}
QLabel#bigcap {{ {qss("text_gross")} color: {t['text']}; }}
QLabel#relnote {{ color: {t['muted']}; {qss("klein")} }}
QLabel#relnote[tone="ok"] {{ color: {t['ok']}; }}
QLabel#relnote[tone="bad"] {{ color: {t['bad']}; }}
QLabel#sectitle {{ {qss("hinweistitel")} color: {t['text']}; }}
QLabel#drilltitle {{ {qss("aufgabe")} color: {t['text']}; }}
QLabel#drilltitle[tone="ok"] {{ color: {t['ok']}; }}
QLabel#drilltitle[tone="bad"] {{ color: {t['bad']}; }}
QLabel#progresstext {{ {qss("text")} color: {t['text']}; }}
QLabel#zugtitle {{ {qss("knopf")} color: {t['text']}; }}
QFrame#zugbox {{ border: none; border-top: 1px solid {t['border']}; background: transparent; }}
QLabel#movegrid {{ {qss("text_gross")} color: {t['text']}; qproperty-mutedColor: {t['muted']}; qproperty-askColor: {t['accent']}; }}
QLabel#eyebrow {{ color: {t['accent']}; {qss("schild")} }}
QLabel#pagehead {{ background: {t['header']}; color: {t['text']}; {qss("knopf")} padding: 11px 20px; border-bottom: 1px solid {t['border']}; }}
QWidget#tabbar {{ background: {t['bg']}; border-bottom: 1px solid {t['border']}; }}
QPushButton#tabbtn {{ background: transparent; color: {t['muted']}; padding: 10px 20px; border: none; border-bottom: 2px solid transparent; border-radius: 0; {qss("klein_fett")} }}
QPushButton#tabbtn:hover {{ color: {t['text']}; background: transparent; }}
QPushButton#tabbtn:checked {{ color: {t['accent']}; border-bottom: 2px solid {t['accent']}; background: transparent; }}
QLabel#name    {{ {qss("befundsatz")} color: {t['text']}; }}
QLabel#drillname {{ {qss("unterabschnitt")} color: {t['text']}; }}
QLabel#hint    {{ color: {t['muted']}; {qss("klein")} }}
QLabel#propwarn {{ color: {t['warn']}; font-weight: bold; {qss("klein")} }}
QLabel#note    {{ color: {t['muted']}; {qss("klein")} }}
QLabel#status  {{ {qss("text")} color: {t['text']}; }}
QLabel#due     {{ color: {t['muted']}; {qss("beschriftung")} }}
QLabel#empty   {{ color: {t['muted']}; {qss("text")} }}
QLabel#rowname {{ {qss("klein_fett")} color: {t['text']}; }}
QLabel#rowsub  {{ {qss("beschriftung")} color: {t['muted']}; }}
QLabel#duebadge {{ {qss("schild")} background: {t['accent']}; color: {t['on_accent']}; border-radius: 9px; padding: 2px 9px; }}
QListWidget#plainlist {{ background: transparent; border: none; outline: none; }}
QListWidget#plainlist::item {{ background: transparent; border: none; border-bottom: 1px solid {t['border']}; margin: 0; }}
QListWidget#plainlist::item:hover {{ background: {t['hover']}; }}
QListWidget#plainlist::item:selected {{ background: {t['sel']}; border-bottom: 1px solid {t['border']}; }}
QLabel#duenum {{ {qss("zahl_fett")} color: {t['text']}; }}
QLabel#duename {{ {qss("klein_fett")} color: {t['text']}; }}
QLabel#cathead {{ color: {t['text']}; {qss("hinweistitel")} padding: 14px 4px 6px 4px; }}
QLabel#subhead {{ color: {t['accent']}; {qss("klein_fett")} padding: 8px 4px 3px 22px; }}

QPushButton {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: {R}px; padding: 7px 15px; color: {t['text']}; {qss("knopf")} }}
QPushButton:hover {{ background: {t['hover']}; border-color: {t['accent']}; }}
QPushButton:pressed {{ background: {t['press']}; }}
QPushButton:disabled {{ background: {t['bg']}; color: {t['muted']}; border: 1px solid {t['border']}; }}
QPushButton#primary {{ background: {t['accent']}; border: 1px solid {t['accent']}; color: {t['on_accent']}; {qss("knopf_haupt")} padding: 7px 18px; }}
QPushButton#primary:hover {{ background: {t['accent_h']}; border-color: {t['accent_h']}; }}
QPushButton#primary:disabled {{ background: {t['bg']}; color: {t['muted']}; border: 1px solid {t['border']}; }}
QPushButton#more {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: {R}px; padding: 7px 15px; color: {t['text']}; {qss("knopf")} }}
QPushButton#more:hover {{ background: {t['hover']}; border-color: {t['accent']}; }}
QPushButton#more:pressed {{ background: {t['press']}; }}
QPushButton#more:disabled {{ background: {t['bg']}; color: {t['muted']}; border: 1px solid {t['border']}; }}
QPushButton#linkbtn:disabled, QPushButton#dangerlink:disabled {{ color: {t['muted']}; text-decoration: none; background: transparent; border: none; }}
QPushButton#boardflip {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: {R}px; padding: 0px; color: {t['text']}; font-size: 14px; font-weight: 700; }}
QPushButton#boardflip:hover {{ background: {t['hover']}; border-color: {t['accent']}; }}
QPushButton#boardflip:pressed {{ background: {t['press']}; }}
QPushButton#link {{ background: transparent; border: none; padding: 2px 0; color: {t['accent']}; {qss("klein_fett")} text-align: left; }}
QPushButton#link:hover {{ color: {t['accent_h']}; text-decoration: underline; }}
QPushButton#seg {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: {R}px; padding: 7px 14px; color: {t['text']}; }}
QPushButton#seg:hover {{ background: {t['hover']}; }}
QPushButton#seg:checked {{ background: {t['accent']}; border: 1px solid {t['accent']}; color: {t['on_accent']}; {qss("knopf")} }}

/* Seitenleiste (feste Navigation links) */
QWidget#sidebar {{ background: {t['side']}; border-right: 1px solid {t['border']}; }}
QScrollArea#sidebarscroll, QScrollArea#sidebarscroll > QWidget > QWidget {{ background: {t['side']}; border: none; }}
QLabel#brand {{ {qss("programmname")} color: {t['text']}; padding: 2px 6px 2px 6px; }}
QLabel#navgroup {{ color: {t['muted']}; {qss("navigation_gruppe")} padding: 14px 12px 4px 12px; }}
QPushButton#nav {{ text-align: left; background: transparent; border: none; border-radius: {R}px; padding: 7px 12px; color: {t['text']}; {qss("navigation")} }}
QPushButton#nav:hover {{ background: {t['hover']}; }}
QPushButton#navon {{ text-align: left; background: {t['card']}; border: none; border-radius: {R}px; padding: 7px 12px; color: {t['text']}; {qss("klein_fett")} }}

/* Dashboard-Karten der Startseite */
QFrame#hero {{ background: {t['herotint']}; border: 1px solid {t['accent']}; border-radius: 16px; }}
QFrame#statcard {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 14px; }}
QLabel#heroT {{ {qss("abschnitt")} color: {t['text']}; }}
QPushButton#tlink {{ background: transparent; border: none; padding: 4px 0 4px 10px; color: {t['accent']}; {qss("klein_fett")} }}
QPushButton#tlink:hover {{ color: {t['accent_h']}; text-decoration: underline; }}
QLabel#navbadge {{ background: transparent; color: {t['accent']}; {qss("schild")} }}
QLabel#thead {{ color: {t['muted']}; {qss("tabellenkopf")} }}
QLabel#bighead {{ {qss("befundsatz")} color: {t['text']}; }}
QLabel#lead {{ {qss("einleitung")} color: {t['muted']}; }}
QLabel#h2 {{ {qss("abschnitt")} color: {t['text']}; }}
QLabel#statn {{ {qss("zahl_fett")} color: {t['text']}; }}
QLabel#trname {{ {qss("klein_fett")} }}
QLabel#trcount {{ {qss("klein_fett")} color: {t['text']}; }}
QFrame#trow {{ border-top: 1px solid {t['border']}; }}
QLabel#cardN {{ {qss("befundsatz")} color: {t['text']}; }}
QLabel#cardL {{ {qss("klein")} color: {t['muted']}; }}

QWidget#libraryrow {{ background: transparent; }}
QListWidget#library {{ background: transparent; border: none; }}
QListWidget#library::item {{ background: transparent; border: none; margin: 3px 0; }}
QListWidget#library::item:enabled {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: {R}px; color: {t['text']}; }}
QListWidget#library::item:hover:enabled {{ background: {t['hover']}; }}
QListWidget#library::item:selected {{ background: {t['sel']}; border: 1px solid {t['accent']}; color: {t['text']}; }}
QTreeWidget#reptree {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: {R}px; padding: 4px; }}
QTreeWidget#reptree::item {{ padding: 5px 2px; color: {t['text']}; border-radius: 6px; }}
QTreeWidget#reptree::item:hover {{ background: {t['hover']}; }}
QTreeWidget#reptree::item:selected {{ background: {t['sel']}; color: {t['text']}; }}
QTreeWidget#reptree QTreeView {{ background: transparent; }}

QLineEdit#search {{ font-size: 15px; padding: 10px 14px; margin: 2px 0 6px 0; border: 1px solid {t['border']}; border-radius: {R}px; background: {t['card']}; color: {t['text']}; }}
QLineEdit#search:focus {{ border-color: {t['accent']}; }}


QMenuBar {{ background: {t['header']}; color: {t['text']}; }}
QMenuBar::item:selected {{ background: {t['sel']}; }}

QScrollBar:vertical   {{ background: transparent; width: 12px; margin: 0; border-radius: 6px; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 0; border-radius: 6px; }}
QScrollBar::handle:vertical   {{ background: {t['scroll']}; min-height: 36px; border-radius: 6px; }}
QScrollBar::handle:horizontal {{ background: {t['scroll']}; min-width: 36px;  border-radius: 6px; }}
QScrollBar::handle:hover {{ background: {t['accent']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; background: none; border: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
"""


APP_VERSION = "1.7.0"


def _code_stamp() -> str:
    """Stand des Programms: ändert er sich, gelten gemerkte Rechenergebnisse nicht mehr."""
    import opening_trainer.tree_session as ts
    try:
        st = Path(sys.executable if getattr(sys, "frozen", False) else ts.__file__).stat()
        return f"{st.st_size}:{st.st_mtime_ns}"
    except OSError:
        return ""
REPO_URL = "https://github.com/vancoeur/chess-opening-trainer"

# Eine »Schwächen üben«-Runde nimmt höchstens so viele Stellungen (hartnäckigste
# zuerst), damit sie nicht uferlos lang wird. Gibt es mehr offene Fehler, bleibt
# der Rest für die nächste Runde.
WEAK_SESSION_LIMIT = 15

# Repertoire-Baum: eine Variante mit mehr Stellungen fragt vor dem Start nach (das Üben
# selbst bleibt unbegrenzt).
BIG_ROUND = 200

# Länge eines Blitz-Sprints in Sekunden (Tempo-Auffrischung).
BLITZ_SECONDS = 60
BLITZ_RIGHT_MS = 450      # Blitz: so lange bleibt ein richtiger Zug grün stehen
BLITZ_WRONG_RED_MS = 700  # Blitz: so lange steht ein falscher Zug ROT …
BLITZ_ANSWER_MS = 900     # … danach so lange der richtige Zug GRÜN, dann weiter
DRILL_RIGHT_MS = 600      # Üben: so lange bleibt ein richtig gespielter Zug GRÜN stehen

# Stichwort -> Eröffnungs-Familie (erste passende Übereinstimmung gewinnt)
_FAMILY_KEYWORDS = [
    ("sizilian", "Sizilianisch"), ("alapin", "Sizilianisch"),
    ("caro", "Caro-Kann"),
    ("franz", "Französisch"), ("french", "Französisch"),
    ("vier-springer", "Vier-Springer"), ("vierspringer", "Vier-Springer"),
    ("zwei-springer", "Italienisch"), ("giuoco", "Italienisch"), ("italien", "Italienisch"),
    ("evans", "Italienisch"), ("ungarisch", "Italienisch"),
    ("ruy", "Spanisch (Ruy López)"), ("spanisch", "Spanisch (Ruy López)"),
    ("pirc", "Pirc/Modern"), ("moderne", "Pirc/Modern"),
    ("königsgambit", "Königsgambit"), ("koenigsgambit", "Königsgambit"),
    ("skandinav", "Skandinavisch"),
    ("russisch", "Russisch (Petrow)"), ("petrow", "Russisch (Petrow)"),
    ("aljechin", "Aljechin"), ("alekhin", "Aljechin"),
    ("wiener", "Wiener Partie"), ("schottisch", "Schottische Partie"),
    ("königsindisch", "Königsindisch"), ("koenigsindisch", "Königsindisch"),
    ("nimzo", "Nimzo-Indisch"),
    ("damenindisch", "Damenindisch"), ("bogo", "Damenindisch/Bogo"),
    ("grünfeld", "Grünfeld"), ("grunfeld", "Grünfeld"), ("gruenfeld", "Grünfeld"),
    ("slawisch", "Slawisch"), ("slav", "Slawisch"),
    ("damen-gambit", "Damengambit"), ("damengambit", "Damengambit"),
    ("katalan", "Katalanisch"), ("catalan", "Katalanisch"),
    ("london", "London-System"),
    ("holländ", "Holländisch"), ("dutch", "Holländisch"),
    ("benoni", "Benoni/Benkö"), ("benkö", "Benoni/Benkö"), ("benko", "Benoni/Benkö"),
    ("budapest", "Budapester Gambit"), ("schmetterling", "Schmetterlingsindisch"),
    ("englisch", "Englisch"), ("english", "Englisch"),
]

# Die Zugerkennung (opening_id.identify_opening) benennt Familien ausführlicher als die
# Stichwortliste oben. Damit ein Kapitel nicht je nach Schreibweise seines Namens in zwei
# verschiedenen Bibliotheks-Gruppen landet (»Grünfeld« / »Grünfeld-Verteidigung«), werden
# ihre Namen auf dieselben Gruppennamen abgebildet.
_FAMILY_FROM_MOVES = {
    "Aljechin-Verteidigung": "Aljechin",
    "Benko-Gambit": "Benoni/Benkö",
    "Benoni": "Benoni/Benkö",
    "Grünfeld-Verteidigung": "Grünfeld",
    "Englische Eröffnung": "Englisch",
    "Moderne Verteidigung": "Pirc/Modern",
    "Pirc-Verteidigung": "Pirc/Modern",
    "Russische Verteidigung (Petrow)": "Russisch (Petrow)",
    "Ruy López": "Spanisch (Ruy López)",
    "Slawische Verteidigung": "Slawisch",
    "Semi-Slawisch": "Slawisch",
    "Damengambit Abgelehnt": "Damengambit",
    "Damengambit Angenommen": "Damengambit",
    "Damenbauernspiel": "Damengambit",       # Bibliotheks-Gruppen bleiben wie bisher
    "Bogo-Indisch": "Damenindisch",
}

# Englische Anzeigenamen der Eröffnungsfamilien (für den Englisch-Modus).
_FAMILY_EN = {
    "Sizilianisch": "Sicilian",
    "Caro-Kann": "Caro-Kann",
    "Französisch": "French",
    "Vier-Springer": "Four Knights",
    "Italienisch": "Italian",
    "Spanisch (Ruy López)": "Ruy López (Spanish)",
    "Pirc/Modern": "Pirc/Modern",
    "Königsgambit": "King's Gambit",
    "Skandinavisch": "Scandinavian",
    "Russisch (Petrow)": "Petroff (Russian)",
    "Aljechin": "Alekhine",
    "Wiener Partie": "Vienna Game",
    "Schottische Partie": "Scotch Game",
    "Königsindisch": "King's Indian",
    "Nimzo-Indisch": "Nimzo-Indian",
    "Damenindisch": "Queen's Indian",
    "Damenindisch/Bogo": "Queen's Indian / Bogo",
    "Grünfeld": "Grünfeld",
    "Slawisch": "Slav",
    "Damengambit": "Queen's Gambit",
    "Katalanisch": "Catalan",
    "London-System": "London System",
    "Holländisch": "Dutch",
    "Benoni/Benkö": "Benoni / Benko",
    "Budapester Gambit": "Budapest Gambit",
    "Schmetterlingsindisch": "Schmetterlingsindisch",
    "Englisch": "English",
}


class _TuvPath:
    """Ein Wurzel-zu-Blatt-Pfad (Repertoire-Variante) als Prüf-Job. Quakt wie
    eine Line (``.name``/``.moves_uci``) für den unveränderten Worker und die
    Ergebnis-Anzeige, trägt zusätzlich den ``tree`` fürs gezielte Üben."""

    __slots__ = ("name", "moves_uci", "tree")

    def __init__(self, name, moves_uci, tree) -> None:
        self.name = name
        self.moves_uci = moves_uci
        self.tree = tree


class _TuvWorker(QtCore.QObject):
    """Läuft im Hintergrund-Thread: prüft jede Repertoire-Variante mit Stockfish."""

    progress = QtCore.Signal(int, int, str)   # erledigt, gesamt, Linienname
    # [{"line": …, "issues": [MoveIssue, …]}], fertig geprüfte Varianten, Varianten gesamt,
    # wiederverwendete Stellungen aus dem Zwischenspeicher
    finished = QtCore.Signal(list, int, int, int)
    failed = QtCore.Signal(str)               # Fehlertext ("nostockfish" o. Ä.)

    SAVE_EVERY_S = 3.0                        # Zwischenspeicher spätestens alle 3 s sichern

    def __init__(self, jobs: list, cache_path=None) -> None:
        super().__init__()
        self._jobs = jobs                     # [(line, chess.Color), …]
        self._cancel = False
        self._cache_path = cache_path
        self.checked = 0                      # fertig geprüfte Varianten (auch für »fehlgeschlagen nach …«)
        self.total = len(jobs)

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        import chess.engine
        from qt_app.engine import find_stockfish, review_line

        sf = find_stockfish()
        if sf is None:
            self.failed.emit("nostockfish")
            return
        try:
            engine = chess.engine.SimpleEngine.popen_uci(str(sf))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))
            return

        import time
        from opening_trainer.analysis_cache import AnalysisCache
        cache = AnalysisCache.load(self._cache_path) if self._cache_path else None

        def save_cache() -> None:
            if cache is not None:
                try:
                    cache.save(self._cache_path)
                except OSError:
                    pass                      # Zwischenspeicher ist nur Beschleunigung

        from opening_trainer.engine_analysis import engine_fingerprint
        engine_key = engine_fingerprint(engine, str(sf))
        limit = chess.engine.Limit(depth=12)
        results: list = []
        total = len(self._jobs)
        checked = 0
        last_save = time.monotonic()
        error: str | None = None
        try:
            for i, (line, side) in enumerate(self._jobs, 1):
                if self._cancel:
                    break
                self.progress.emit(i, total, line.name)
                issues = review_line(engine, line.moves_uci, side, limit,
                                     start_fen=getattr(getattr(line, "tree", None), "start_fen", None),
                                     cache=cache, engine_key=engine_key)
                checked += 1
                self.checked = checked
                if issues:
                    results.append({"line": line, "issues": issues})
                if time.monotonic() - last_save > self.SAVE_EVERY_S:
                    save_cache()              # Fortschritt sichern -> Wiederaufnahme nach Abbruch/Absturz
                    last_save = time.monotonic()
        except Exception as exc:  # noqa: BLE001 — Engine-Absturz mitten im Lauf
            error = str(exc) or type(exc).__name__
        finally:
            save_cache()
            try:
                engine.quit()
            except Exception:  # noqa: BLE001
                pass
        if error is not None:
            self.failed.emit(error)           # sonst bliebe die Prüfung ewig »laufend«
            return
        self.finished.emit(results, checked, total, cache.hits if cache is not None else 0)




class _SparringWorker(QtCore.QObject):
    """Spielt im Hintergrund-Thread Stockfishs Antwortzug (gedrosselte Stärke)
    und liefert die Bewertung der Stellung danach. Eigene Engine-Instanz."""

    # angefragte_fen, zug_uci, eval_nach_Achims_Zug(Weiß-cp), eval_nach_Antwort(Weiß-cp), mate
    played = QtCore.Signal(str, str, int, int, int)
    evaluated = QtCore.Signal(str, int, int)     # fen, cp(Weiß), mate (für Bar-Auffrischung)
    game_over = QtCore.Signal(str)               # angefragte_fen (Engine hat keinen Zug)
    failed = QtCore.Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._engine = None
        self._broken = False
        self._fail_reason = "nostockfish"

    def _start_engine(self):
        import chess.engine
        if self._engine is None and not self._broken:
            from qt_app.engine import find_stockfish
            sf = find_stockfish()
            if sf is None:
                self._broken = True
                self._fail_reason = "nostockfish"
                return None
            try:
                self._engine = chess.engine.SimpleEngine.popen_uci(str(sf))
            except Exception as exc:  # noqa: BLE001
                self._broken = True
                self._fail_reason = str(exc)
                return None
        return self._engine

    @staticmethod
    def _white_eval(info) -> tuple[int, int]:
        score = info["score"].white()
        mate = score.mate() or 0
        cp = 0 if mate else (score.score() or 0)
        return int(cp), int(mate)

    @QtCore.Slot(str)
    def evaluate(self, fen: str) -> None:
        import chess
        import chess.engine
        engine = self._start_engine()
        if engine is None:
            return
        try:
            cp, mate = self._white_eval(engine.analyse(chess.Board(fen), chess.engine.Limit(depth=10)))
            self.evaluated.emit(fen, cp, mate)
        except Exception:  # noqa: BLE001
            pass

    @QtCore.Slot(str, int, int)
    def play(self, fen: str, skill: int, movetime_ms: int) -> None:
        import chess
        import chess.engine
        engine = self._start_engine()
        if engine is None:
            self.failed.emit(self._fail_reason)   # sonst hängt das Brett ewig auf »denkt …«
            return
        try:
            board = chess.Board(fen)
            if board.is_game_over():
                self.game_over.emit(fen)
                return
            # Bewertung direkt nach Achims Zug (für den Patzer-Hinweis)
            e1_cp, e1_mate = self._white_eval(engine.analyse(board, chess.engine.Limit(depth=10)))
            e1 = e1_mate * 10000 if e1_mate else e1_cp
            engine.configure({"Skill Level": int(skill)})
            result = engine.play(board, chess.engine.Limit(time=movetime_ms / 1000.0))
            if result.move is None:
                self.game_over.emit(fen)
                return
            board.push(result.move)
            e2_cp, e2_mate = self._white_eval(engine.analyse(board, chess.engine.Limit(depth=10)))
            self.played.emit(fen, result.move.uci(), int(e1), int(e2_cp), int(e2_mate))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))

    @QtCore.Slot()
    def shutdown(self) -> None:
        if self._engine is not None:
            try:
                self._engine.quit()
            except Exception:  # noqa: BLE001
                pass
            self._engine = None


class _GameAnalysisWorker(QtCore.QObject):
    """Prüft im Hintergrund die eigenen Züge EINER gespielten Partie mit
    Stockfish (per review_line) und meldet die Patzer/Ungenauigkeiten."""

    done = QtCore.Signal(list)     # list[MoveIssue]
    failed = QtCore.Signal(str)

    def __init__(self, moves_uci: list, side: int, start_fen: str | None = None,
                 cache_path=None) -> None:
        super().__init__()
        self._moves = moves_uci
        self._side = side
        self._start_fen = start_fen
        self._cache_path = cache_path

    @QtCore.Slot()
    def run(self) -> None:
        import chess.engine
        from qt_app.engine import find_stockfish, review_line
        sf = find_stockfish()
        if sf is None:
            self.failed.emit("nostockfish")
            return
        try:
            engine = chess.engine.SimpleEngine.popen_uci(str(sf))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))
            return
        from opening_trainer.analysis_cache import AnalysisCache
        cache = AnalysisCache.load(self._cache_path) if self._cache_path else None
        try:
            from opening_trainer.engine_analysis import engine_fingerprint
            issues = review_line(engine, self._moves, self._side, chess.engine.Limit(depth=12),
                                 start_fen=self._start_fen, cache=cache,
                                 engine_key=engine_fingerprint(engine, str(sf)))
            self.done.emit(issues)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))
        finally:
            if cache is not None:
                try:
                    cache.save(self._cache_path)
                except OSError:
                    pass
            try:
                engine.quit()
            except Exception:  # noqa: BLE001
                pass



NAV_BLITZ = -1          # Seitenleisten-Eintrag »Blitz« (eigene Übung, keine eigene Seite)
NAV_NONE = -2           # keinen Eintrag hervorheben


class SideColumn(QtWidgets.QWidget):
    """Seitenspalte mit gewohnter Breite, die aber nie schmaler wird als ihre Knopftexte
    (nach dem Stylesheet gemessen) — mit breiteren Schriften (z. B. Linux) sonst zu eng."""

    def __init__(self, width: int) -> None:
        super().__init__()
        self._base = width
        self.setSizePolicy(QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Preferred)

    def _width(self) -> int:
        lay = self.layout()
        return max(self._base, lay.minimumSize().width() if lay else 0)

    def sizeHint(self) -> QtCore.QSize:
        return QtCore.QSize(self._width(), super().sizeHint().height())

    def minimumSizeHint(self) -> QtCore.QSize:
        return QtCore.QSize(self._width(), super().minimumSizeHint().height())


class _CommentEdit(QtWidgets.QPlainTextEdit):
    """Kommentarfeld: meldet, wenn der Fokus verlassen wird (dann wird gespeichert)."""
    focusLost = QtCore.Signal()

    def focusOutEvent(self, e) -> None:  # noqa: N802
        super().focusOutEvent(e)
        self.focusLost.emit()


class _FitLabel(QtWidgets.QLabel):
    """Umbrechendes Label (PlainText), dessen Mindesthöhe der Zeilenzahl folgt.

    WARUM: Eine feste setMinimumHeight(30) verdrängt die Höhe-für-Breite des Layouts —
    wurde der Text zweizeilig, blieb das Label 30 hoch und schnitt oben/unten ab.
    Hier wird die Mindesthöhe bei Text-, Größen-, Schrift- und Stilwechsel auf
    max(Grundhöhe, Höhe-für-Breite) gesetzt (nur wenn sie sich ändert → keine Schleife)."""

    def __init__(self, text: str = "", min_height: int = 30) -> None:
        super().__init__(text)
        self.setTextFormat(QtCore.Qt.TextFormat.PlainText)   # wie _plain_label: nie Markup rendern
        self.setWordWrap(True)
        self._base_height = min_height
        self._fitting = False
        self.setMinimumHeight(min_height)

    def _fit(self) -> None:
        if self._fitting:
            return
        need = self._base_height
        self._fitting = True
        try:
            # Unsichtbar/noch nicht eingebaut: Breite ist ein Platzhalter -> nur die Grundhöhe.
            if self.isVisible() and self.width() > 0 and self.hasHeightForWidth():
                # Qt rechnet die gesetzte Mindesthöhe in heightForWidth ein: erst lösen, dann
                # messen — sonst bliebe das Label nach einem langen Text für immer hoch.
                self.setMinimumHeight(0)
                need = max(need, self.heightForWidth(self.width()))
            if self.minimumHeight() != need:
                self.setMinimumHeight(need)
        finally:
            self._fitting = False

    def setText(self, text: str) -> None:  # noqa: N802
        super().setText(text)
        self._fit()

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._fit()

    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self._fit()

    def changeEvent(self, e) -> None:  # noqa: N802
        super().changeEvent(e)
        if e.type() in (QtCore.QEvent.Type.FontChange, QtCore.QEvent.Type.StyleChange):
            self._fit()


class MainWindow(QtWidgets.QMainWindow):
    _sparRequested = QtCore.Signal(str, int, int)
    _sparEvalRequested = QtCore.Signal(str)
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Opening Trainer")

        data = data_dir()
        from opening_trainer import disk_cache
        disk_cache.set_dir(data)          # Rechenergebnisse über den Neustart merken
        self.settings_path = data / "settings.json"
        self.settings_store = SettingsStore.load(self.settings_path)
        self.schedule_path = data / "schedule.json"
        self.schedule_store = ScheduleStore.load(self.schedule_path)
        self.stats_path = data / "training_stats.json"
        self.stats_store = StatsStore.load(self.stats_path)
        self.repertoire_store = RepertoireStore.load(data / "repertoire.json")
        self.sides_path = data / "opening_sides.json"
        self.opening_sides = OpeningSides.load(self.sides_path)
        self.notes_path = data / "line_notes.json"
        self.line_notes = LineNotes.load(self.notes_path)
        self._side_filter = None  # None=alle, "white", "black", "none"
        self.search_query = ""
        self._progress_filter = "wackelt"  # (Entwurf: startet bei »Wackelt«)  # Fortschritt-Filter: alle | sitzt | wackelt | neu
        self._explorer_board = None      # chess.Board des Explorer-Browsens
        self._explorer_seed_plies = 0
        self._explorer_cache: dict = {}  # fen -> ExplorerResult (schont die API)
        self._explorer_nam = None        # QNetworkAccessManager (lazy)
        # Legacy-Linien NUR für die einmalige Migration parsen — NICHT als Dauer-
        # zustand halten. Die Bibliothek/Partien/Seiten-Zuordnung leiten ihre
        # Eröffnungen jetzt aus den Bäumen ab (siehe _catalog()).
        # Nur wenn der Umzug noch aussteht: das Parsen aller Quellen kostete sonst bei JEDEM Start Sekunden.
        from opening_trainer.migration_v2 import MARKER_NAME
        legacy_lines = (self._load_lines()
                        if not (data / MARKER_NAME).exists() or not self.opening_sides.sides else [])
        self._migrate_sides_from_groups(legacy_lines)
        self.train_color = chess.BLACK if self.settings_store.settings.train_color == "black" else chess.WHITE

        # Repertoire-Bäume sind die alleinige Datenhaltung: einmalige, idempotente
        # Migration der linearen Bestandsdaten, danach laden + synchronisieren.
        self.trees_path = data / "repertoire_trees.json"
        self.position_schedule_path = data / "position_schedule.json"
        self.day_progress_path = data / "day_progress.json"   # Tagesstand über Neustart
        self.analysis_cache_path = data / "analysis_cache.json"   # Stockfish-Zwischenspeicher je Stellung
        self.pgn_log_path = data / "pgn_fehlerprotokoll.txt"        # was beim Einlesen nicht übernommen wurde
        self._pgn_issues: list = []
        # Engine-Einstellungen (Pfad + Analyseprofile). Neue, eigene Datei; Training
        # und Sparring benutzen die Profile NICHT.
        from opening_trainer.engine_config import EngineSettings
        from qt_app.engine import set_custom_stockfish
        self.engine_settings_path = data / "engine_settings.json"
        self.engine_settings = EngineSettings.load(self.engine_settings_path)
        set_custom_stockfish(self.engine_settings.stockfish_path)
        try:
            run_migration(data, legacy_lines)
        except Exception:  # noqa: BLE001 — die Migration darf den Start nie verhindern
            pass
        self.tree_store = RepertoireTreeStore.load(self.trees_path)
        self.position_schedule = PositionScheduleStore.load(self.position_schedule_path)
        # Auto-Bäume + Positions-Karten aus den aktuell geladenen Quellen erzeugen,
        # damit die positions-basierte Tagessitzung für JEDES geladene Repertoire
        # funktioniert (nicht nur die einmal-migrierten Daten). ADDITIV.
        self._sync_auto_trees()
        self._damaged_files = self._collect_damaged_files()
        if self._damaged_files:
            QtCore.QTimer.singleShot(0, self._warn_damaged_files)

        self.training: TrainingState | None = None
        self.current_line = None
        self.editor_tree = None        # aktuell bearbeiteter RepertoireTree
        from opening_trainer.editor_history import EditHistory
        self._editor_history = EditHistory()   # Rückgängig im Editor (⌘Z)
        # B6 Zurückschreiben: Stand je Kapitel vor der ersten Änderung, Sicherung je Datei 1× pro Sitzung
        self._wb_state: dict = {}
        self._wb_retry: dict = {}       # Kennung -> (Dateiname, Stand davor): Datei war kurz gesperrt
        self._editor_comment_for = None  # (Baum-Kennung, Knoten), zu dem das Kommentarfeld gehört
        self._editor_comment_loaded = ""  # Feldinhalt beim Anzeigen (nur Getipptes wird gespeichert)
        self._editor_opening = False     # _open_editor/_editor_open_at zeichnen selbst
        self._wb_backed_up: set = set()
        self._wb_backup_of: dict = {}
        self.editor_node = None        # aktueller Knoten (ID) im Editor
        self._editor_pos = chess.Board()
        self._tree_trainer = None      # PositionTrainer für das Baum-Üben
        self._tree_drill_wrong = False
        self._tree_wrong_played_san = None
        self._tree_wrong_logged = False
        self._drill_tree = None        # aktuell geübter Baum
        self._drill_manual = False     # True: Gegnerzüge selbst spielen
        self._drill_learn_new = True   # neue Stellungen erst zeigen (Learn-Modus)
        self._drill_learn_active = False  # aktuell wird eine neue Stellung „gelernt"
        self._due_session = False      # True: „Heute fällig (Bäume)"-Sitzung läuft
        self._due_queue: list = []     # offene fällige Stellungen (tree, node_id, color)
        self._due_total = 0
        # Zähler für das Sitzungs-Abschluss-Kärtchen (pro Runde zurückgesetzt):
        self._due_passed = 0           # auf Anhieb richtig
        self._due_wobbled = 0          # richtig, aber mit Hilfe/nach Fehler
        self._due_learned = 0          # neue Stellung im Lern-Modus abgehakt
        self._line_mode = False        # »Heute fällig« als Zugfolgen (Linien ab Zug 1)
        self._run_due: dict = {}
        self._line_slips = 0
        self._line_runs = 0
        self._line_path: set = set()
        self._line_graded = frozenset()
        self._line_end = None
        self._line_cur = None
        self._line_show_only = False
        self._due_recall: set = set()  # eben gelernte Stellungen, am Rundenende nochmal abgefragt
        self._due_retry: set = set()   # eben FALSCH gespielte Stellungen, am Rundenende nochmal
        self._due_retried = 0          # so viele Fehler wurden in dieser Runde nachgefragt …
        self._due_retry_ok = 0         # … und so viele davon beim zweiten Mal richtig
        self._drill_pause_token = None  # Trainer, dessen grüne Bestätigung gerade steht
        self._summary_primary_kind = None   # Haupt-Knopf des Abschluss-Kärtchens
        self._due_kind = "due"              # Sitzungstyp: due | weak | targeted
        # Blitz-Sprint (Tempo-Auffrischung): eigener Modus neben _due_session,
        # rührt Lernplan/Statistik NICHT an — zählt nur den Punktestand.
        self._blitz = False
        self._blitz_score = 0
        self._blitz_pool: list = []    # voller Vorrat, aus dem die Runde nachfüllt
        self._blitz_remaining = 0
        self._blitz_over = False
        self._blitz_wrong = 0          # Fehler dieser Runde (stehen im Endstand)
        self._blitz_waiting = False    # Stellung steht, Uhr wartet auf »Los«
        self._blitz_busy = False       # kurze Pause nach einem Zug (grün/rot zeigen)
        self._blitz_last_right = False
        self._blitz_round = 0          # entwertet verspätete Pausen-Timer alter Runden
        self._blitz_ended = False      # Runde durch Seitenwechsel beendet (»Neu« = neue Runde)
        self._blitz_timer = QtCore.QTimer(self)
        self._blitz_timer.setInterval(1000)
        self._blitz_timer.timeout.connect(self._blitz_tick)
        self._had_wrong = False
        self._queue: list = []
        self._drill = False
        self._drill_queue: list = []
        self._drill_current = None
        self._drill_board = None

        self._eval_settings = QtCore.QSettings("OpeningTrainer", "OpeningTrainer")
        # Ohne gespeicherte Wahl folgt die Sprache der Systemsprache des Macs.
        _sys_lang = "de" if QtCore.QLocale.system().name().startswith("de") else "en"
        i18n.set_language(self._eval_settings.value("language", _sys_lang, type=str))
        # Brettfarbe aus den Einstellungen anwenden, bevor die Bretter gebaut werden.
        self._board_theme = self._eval_settings.value("board_theme", "modern", type=str)
        if self._board_theme not in BOARD_THEMES:
            self._board_theme = "modern"
        set_board_theme(self._board_theme)
        # Oberflächen-Theme (hell/dunkel) — wird im Stylesheet angewandt.
        self._ui_theme = self._eval_settings.value("ui_theme", "light", type=str)
        if self._ui_theme not in UI_THEMES:
            self._ui_theme = "light"
        _pal = UI_THEMES[self._ui_theme]
        set_ui_palette(_pal["muted"], _pal["border"], _pal["neutral"])
        self._show_eval_bar = self._eval_settings.value("show_eval_bar", True, type=bool)
        # Ein gemeinsamer Bewertungsdienst für die Balken an ALLEN Brettern
        # (rechnet nur für sichtbare Bretter; nutzt den Speicher der Theorieanalyse).
        self.eval_service = EvalService(self, cache_path=self.analysis_cache_path,
                                        enabled=self._show_eval_bar)
        from qt_app.engine import find_stockfish
        self._stockfish_available = find_stockfish() is not None

        self._spar_thread = None
        self._spar_worker = None
        self._spar_board = None          # chess.Board des laufenden Sparrings
        self._spar_color = chess.WHITE   # Farbe, die Achim spielt
        self._spar_level = self._eval_settings.value("spar_level", "mittel", type=str)
        self._spar_thinking = False
        self._spar_floor_plies = 0       # bis hierher darf „Zug zurück" gehen (Eröffnungsstellung)
        self._spar_prev_eval = None      # Bewertung (Weiß-cp) vor Achims Zug, für Patzer-Hinweis
        self._spar_judge = False         # nächste Engine-Antwort betrifft einen Zug von Achim?
        self._lichess_token = self._eval_settings.value("lichess_token", "", type=str)
        self._player_name = self._eval_settings.value("player_name", "", type=str)
        self._games_loaded_path = None   # zuletzt geladene Partien-PGN (für Neu-Auswertung)
        self._viewer_start_fen = None    # Startstellung der gerade gezeigten Partie (FEN-Kopf)
        self._viewer_moves: list = []
        self._viewer_pos = 0
        self._viewer_dev = None
        self._viewer_drill_fen = None
        self._viewer_color = chess.WHITE
        self._viewer_issues: dict = {}   # ply -> MoveIssue (Stockfish-Patzer der Partie)
        self._viewer_anal_thread = None
        self._viewer_anal_worker = None
        self._viewer_anal_owner = None   # die Zugliste, für die die laufende Analyse gestartet wurde
        self._viewer_payload = None      # zuletzt geöffnete Partie (Wiederanzeige nach Sprachwechsel)
        self._viewer_analysed = False
        self._game_review_results = None # zuletzt gezeigte Partien-Auswertung (dito)
        self._tuv_last = None            # letztes Ergebnis der Repertoire-Prüfung (dito)

        self._threads_stopped = False
        # Navigations-Historie: »Zurück« führt zur zuletzt besuchten Seite.
        self._nav_history: list[int] = []
        self._nav_current = 0
        self._nav_suppress = False
        # App-Standardschrift = Avenir Next, BEVOR Widgets gebaut werden: sonst
        # berechnen Listen ihre Zeilenhöhe noch mit der alten (niedrigeren)
        # Schrift und schneiden Unterlängen (g, y, p) ab. Pixelgröße leicht über
        # der größten Zeilen-Schrift (15 px), damit nichts klemmt.
        _app0 = QtWidgets.QApplication.instance()
        if _app0 is not None:
            fonts.load_fonts()                          # Hanken Grotesk (aus assets/fonts)
            _f = fonts.font("text")
            _f.setPixelSize(17)                         # etwas größer als die Zeilen-Schrift
            _app0.setFont(_f)
        self._build_ui()
        self._build_menu()
        self._install_shortcuts()
        self._restore_geometry()
        # Threads sicher beenden, EGAL wie die App geschlossen wird (⌘Q, app.quit(),
        # letztes Fenster zu) — closeEvent allein deckt nicht alle Beende-Wege ab,
        # sonst zerstört Qt beim Interpreter-Shutdown noch laufende Worker → SIGABRT.
        app = QtWidgets.QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._stop_all_threads)
        pass
        pass
        # Primäre Tagessitzung ist die stellungs-basierte Wiederholung: beim Start
        # dorthin springen, wenn etwas fällig/neu ist (sonst auf der Startseite bleiben).
        self._open_default_session()

    # --- Menü / Tastatur / Fenster ---------------------------------------

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu(t("Datei", "File"))
        load_act = file_menu.addAction(t("PGN laden …", "Load PGN …"))
        load_act.setShortcut(QtGui.QKeySequence.StandardKey.Open)          # ⌘O
        load_act.triggered.connect(lambda: self._load_pgn_dialog())
        folder_act = file_menu.addAction(t("Ordner laden …", "Load folder …"))
        folder_act.setShortcut(QtGui.QKeySequence("Shift+Ctrl+O"))         # ⇧⌘O
        folder_act.triggered.connect(lambda: self._load_folder_dialog())
        file_menu.addSeparator()
        manage_act = file_menu.addAction(t("Geladene Dateien verwalten …", "Manage loaded files …"))
        manage_act.triggered.connect(self._open_sources_page)
        trees_act = file_menu.addAction(t("Eigene Bäume verwalten/aufräumen …", "Manage/clean custom trees …"))
        trees_act.triggered.connect(self._manage_trees)
        reset_act = file_menu.addAction(t("Repertoire leeren …", "Clear repertoire …"))
        reset_act.triggered.connect(self._reset_repertoire)
        file_menu.addSeparator()
        log_act = file_menu.addAction(t("PGN-Fehlerprotokoll …", "PGN error log …"))
        log_act.triggered.connect(self._show_pgn_protocol)
        eng_act = file_menu.addAction(t("Engine-Einstellungen …", "Engine settings …"))
        eng_act.triggered.connect(self._show_engine_settings)
        self.strict_pgn_act = file_menu.addAction(t("Strenge PGN-Prüfung (Theorie-Freigabe)",
                                                    "Strict PGN validation (theory release)"))
        self.strict_pgn_act.setCheckable(True)
        self.strict_pgn_act.setChecked(self._strict_pgn())
        self.strict_pgn_act.toggled.connect(self._set_strict_pgn)

        # (Das frühere »Gehe zu«-Menü ist entfallen — die feste Seitenleiste links
        #  übernimmt die Navigation. Die gewohnten Tastenkürzel bleiben über
        #  _install_shortcuts erhalten.)

        view_menu = self.menuBar().addMenu(t("Ansicht", "View"))

        appearance_menu = view_menu.addMenu(t("Erscheinungsbild", "Appearance"))
        self._theme_actions = {}
        appearance_group = QtGui.QActionGroup(self)
        for code, label in [("light", t("Hell", "Light")), ("dark", t("Dunkel", "Dark"))]:
            act = appearance_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(self._ui_theme == code)
            act.triggered.connect(lambda _=False, c=code: self._set_ui_theme(c))
            appearance_group.addAction(act)
            self._theme_actions[code] = act

        theme_menu = view_menu.addMenu(t("Brettfarbe", "Board color"))
        theme_group = QtGui.QActionGroup(self)
        self._board_actions = {}
        for code, label in [
            ("modern", t("Modern (grau)", "Modern (grey)")),
            ("green", t("Grün", "Green")),
            ("brown", t("Holz", "Wood")),
            ("blue", t("Blau", "Blue")),
            ("grey", t("Grau", "Grey")),
        ]:
            act = theme_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(self._board_theme == code)
            act.triggered.connect(lambda _=False, c=code: self._set_board_theme(c))
            theme_group.addAction(act)
            self._board_actions[code] = act

        lang_menu = view_menu.addMenu(t("Sprache", "Language"))
        self._lang_actions = {}
        group = QtGui.QActionGroup(self)
        for code, label in [("de", "Deutsch"), ("en", "English")]:
            act = lang_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(i18n.language() == code)
            act.triggered.connect(lambda _=False, c=code: self._set_language(c))
            group.addAction(act)
            self._lang_actions[code] = act

        view_menu.addSeparator()
        self.eval_bar_act = view_menu.addAction(t("Bewertungsbalken zeigen", "Show evaluation bar"))
        self.eval_bar_act.setCheckable(True)
        self.eval_bar_act.setChecked(self._show_eval_bar)
        self.eval_bar_act.toggled.connect(self._set_show_eval_bar)

        help_menu = self.menuBar().addMenu(t("Hilfe", "Help"))
        start_act = help_menu.addAction(t("Erste Schritte", "Getting started"))
        start_act.triggered.connect(self._show_getting_started)
        web_act = help_menu.addAction(t("Projektseite öffnen (GitHub)", "Open project website (GitHub)"))
        web_act.triggered.connect(
            lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl(REPO_URL))
        )
        help_menu.addSeparator()
        act = help_menu.addAction(t("Über Opening Trainer", "About Opening Trainer"))
        act.setMenuRole(QtGui.QAction.MenuRole.AboutRole)
        act.triggered.connect(self._show_about)

    def _set_language(self, code: str) -> None:
        if code == i18n.language():
            return
        busy = self._running_work()
        if busy and not self._confirm_language_switch(busy):
            act = getattr(self, "_lang_actions", {}).get(i18n.language())
            if act is not None:                 # Häkchen im Menü zurück auf die alte Sprache
                act.setChecked(True)
            return
        self._eval_settings.setValue("language", code)
        i18n.set_language(code)
        self._apply_language_live(cancelled=busy)

    def _running_work(self) -> list:
        """Laufende Hintergrundarbeiten, die ein Sprachwechsel (kompletter Neuaufbau der
        Oberfläche) abbrechen würde — als Klartext für die Rückfrage."""
        out = []
        page = getattr(self, "theory_page", None)
        if page is not None and getattr(page, "_thread", None) is not None:
            out.append(t("Theorieanalyse", "Theory analysis"))
        if getattr(self, "_tuv_thread", None) is not None:
            out.append(t("Repertoire-Prüfung", "Repertoire check"))
        if getattr(self, "_viewer_anal_thread", None) is not None:
            out.append(t("Partie-Analyse", "Game analysis"))
        if getattr(self, "_blitz", False):
            out.append(t("Blitz-Sprint", "Blitz sprint"))
        return out

    def _confirm_language_switch(self, busy: list) -> bool:
        """Rückfrage vor dem Sprachwechsel bei laufender Arbeit; Standard = Nein."""
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Icon.Warning)
        box.setWindowTitle(t("Sprache wechseln", "Change language"))
        box.setText(t("Gerade läuft: " + ", ".join(busy) + ".\n\nDer Sprachwechsel baut die Oberfläche neu auf "
                      "und bricht das ab. Bereits fertig Berechnetes bleibt gespeichert; ein neuer Start setzt "
                      "dort fort.\n\nTrotzdem jetzt wechseln?",
                      "Currently running: " + ", ".join(busy) + ".\n\nChanging the language rebuilds the "
                      "interface and cancels this. Results already completed stay saved; starting again "
                      "resumes from there.\n\nChange now anyway?"))
        yes = box.addButton(t("Ja, abbrechen und wechseln", "Yes, cancel and change"),
                            QtWidgets.QMessageBox.ButtonRole.AcceptRole)
        no = box.addButton(t("Nein, weiterlaufen lassen", "No, keep running"),
                           QtWidgets.QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(no)
        box.exec()
        return box.clickedButton() is yes

    def _apply_language_live(self, cancelled: list | None = None) -> None:
        """Oberfläche sofort in der neuen Sprache neu aufbauen — ohne Neustart.
        Fenstergröße und aktuelle Seite bleiben erhalten; die Daten (Repertoire,
        Lernplan, Statistik) liegen auf self und überleben den Neuaufbau. Was nur in
        Widgets stand (Theorieseite, Ergebnislisten, Bretter), wird danach aus dem
        gemerkten Zustand wieder angezeigt (``_restore_pages_after_rebuild``)."""
        self._editor_comment_commit()         # offener Kommentar geht beim Neuaufbau nicht verloren
        geo = self.saveGeometry()
        idx = self.stack.currentIndex() if getattr(self, "stack", None) is not None else 0
        page = getattr(self, "theory_page", None)
        theory_snap = page.snapshot_state() if page is not None else None
        tuv_was_running = getattr(self, "_tuv_thread", None) is not None
        tuv_shown_sig = getattr(self, "_tuv_shown_sig", None)   # der Neuaufbau setzt ihn zurück
        viewer_was_analysing = getattr(self, "_viewer_anal_thread", None) is not None
        # Transiente Auswahl merken, die der komplette Neuaufbau sonst verliert.
        fam_combo = getattr(self, "reptree_family_combo", None)
        keep_family = fam_combo.currentData() if fam_combo is not None else None
        side_combo = getattr(self, "reptree_side_combo", None)
        keep_side = side_combo.currentData() if side_combo is not None else None
        # Seiten-Indizes bleiben beim Neuaufbau gleich -> Zurück-Verlauf behalten
        # (früher geleert: dann führte »‹ Zurück« auf die leere Platzhalterseite 0).
        keep_history = [i for i in self._nav_history if i != 0]
        # Hintergrund-Worker stoppen (sie verweisen auf die alten Widgets); sie
        # werden bei Bedarf neu erzeugt.
        self._stop_all_threads()
        self._threads_stopped = False
        # Menü + zentrale Oberfläche in der neuen Sprache neu bauen.
        self.menuBar().clear()
        self._build_menu()
        self._build_ui()
        self.restoreGeometry(geo)
        self._refresh_library()
        # Repertoire-Baum-Auswahl (Seite + Familie) wiederherstellen.
        if keep_side is not None:
            self.reptree_side_combo.setCurrentIndex(0 if keep_side == "white" else 1)
        self._reptree_refresh_families()
        if keep_family is not None:
            j = self.reptree_family_combo.findData(keep_family)
            if j >= 0:
                self.reptree_family_combo.setCurrentIndex(j)
        # Eine laufende Übe-Sitzung nicht als leeres Brett zeigen: entweder frisch
        # neu darstellen (Tages-/Baum-Drill), oder — bei Blitz/keiner Sitzung — auf
        # einen sauberen Stand (Start-Hub) statt einer toten Drill-Seite.
        if idx == 10 and self._tree_trainer is not None and not self._blitz:
            (self._due_present_current if self._due_session else self._tree_drill_present)()
            self.stack.setCurrentIndex(10)
        elif idx == 10:
            self.stack.setCurrentIndex(self._home_index())
        else:
            self.stack.setCurrentIndex(min(idx, self.stack.count() - 1))
        self._restore_pages_after_rebuild(theory_snap, tuv_was_running, viewer_was_analysing, tuv_shown_sig)
        if self.stack.currentIndex() in (15, 16, 17, 18):
            self._refresh_subpage(self.stack.currentIndex())
        try:
            self._refresh_home()                 # füllt auch die Zahl neben »Heute fällig« in der Seitenleiste
        except Exception:  # noqa: BLE001
            pass
        self._editor_update_undo()          # neuer »Rückgängig«-Knopf: Zustand der Historie zeigen
        self._nav_history[:] = keep_history
        self._nav_current = self.stack.currentIndex()

    def _restore_pages_after_rebuild(self, theory_snap, tuv_was_running: bool, viewer_was_analysing: bool,
                                     tuv_shown_sig=None) -> None:
        """Nach dem Neuaufbau jede Seite wieder mit ihrem Zustand anzeigen (die Modelle
        liegen auf self, die Widgets sind neu). Jede Seite einzeln abgesichert."""
        def safe(fn):
            try:
                fn()
            except Exception:  # noqa: BLE001 — eine Seite darf die anderen nicht verhindern
                pass
        if theory_snap is not None:
            safe(lambda: self.theory_page.restore_state(theory_snap))
        # Gegen Stockfish: laufende Partie wieder aufs Brett
        if self._spar_board is not None:
            def spar():
                self.spar_board.train_color = self._spar_color
                self.spar_board.set_flipped(self._spar_color == chess.BLACK)
                self.spar_eval.set_flipped(self._spar_color == chess.BLACK)
                st = self._spar_board.move_stack
                last = (st[-1].from_square, st[-1].to_square) if st else None
                self.spar_board.set_board(self._spar_board, last_move=last)
                was_thinking = self._spar_thinking
                self._spar_thinking = False          # die alte Engine-Anfrage ist mit dem Neuaufbau weg
                self._update_spar_level_buttons()
                self._update_spar_color_buttons()
                self._spar_update_status()
                self._update_spar_buttons()
                if was_thinking and not self._spar_board.is_game_over() \
                        and self._spar_board.turn != self._spar_color:
                    self._spar_engine_move()         # Engine-Zug neu anfordern
                else:
                    self._spar_evaluate()
            safe(spar)
        # Eröffnungs-Explorer
        if self._explorer_board is not None:
            def explorer():
                color = self._train_color_for(self.current_line) if self.current_line else chess.WHITE
                self.explorer_board.set_flipped(color == chess.BLACK)
                st = self._explorer_board.move_stack
                last = (st[-1].from_square, st[-1].to_square) if st else None
                self.explorer_board.set_board(self._explorer_board, last_move=last)
                self._explorer_update_nav()
                self._explorer_fetch(self._explorer_board.fen())
            safe(explorer)
        # Partien auswerten: zuletzt gezeigte Auswertung
        if getattr(self, "_game_review_results", None) is not None:
            safe(self._update_games_name_btn)
            safe(lambda: self._render_game_reviews(self._game_review_results))
        # Partie-Ansicht
        if getattr(self, "_viewer_payload", None) is not None:
            safe(lambda: self._viewer_present_again(viewer_was_analysing))
        # Repertoire-Editor: gleicher Baum, gleicher Knoten
        if self.editor_tree is not None and self.editor_tree.id in self.tree_store.trees:
            def editor():
                self._editor_refresh_combo()
                node = self.editor_node if self.editor_node in self.editor_tree.nodes else self.editor_tree.root_id
                self._editor_goto_node(node)
            safe(editor)
        # Repertoire-Prüfung: letztes Ergebnis wieder zeigen bzw. Abbruch ehrlich melden
        if tuv_was_running:
            self._tuv_shown_sig = None
            safe(lambda: self.tuv_status.setText(t(
                "⏹ Prüfung durch den Sprachwechsel abgebrochen — bitte neu starten (schon geprüfte "
                "Stellungen werden wiederverwendet).",
                "⏹ Check cancelled by the language change — please start again (already checked "
                "positions are reused).")))
        elif getattr(self, "_tuv_last", None) is not None and tuv_shown_sig is not None:
            self._tuv_run_sig = tuv_shown_sig        # Ergebnis gehört zu diesem Stand; ist das Repertoire
            safe(lambda: self._on_tuv_finished(*self._tuv_last))   # inzwischen anders, meldet es das ehrlich
        # Fortschritt (wird sonst nur beim Öffnen gefüllt)
        safe(self._refresh_progress)
        safe(self._refresh_stats)
    def _set_board_theme(self, code: str) -> None:
        """Brettfarbe live umschalten — alle vorhandenen Bretter neu zeichnen."""
        self._board_theme = code
        self._eval_settings.setValue("board_theme", code)
        set_board_theme(code)
        for bv in self.findChildren(BoardView):   # ALLE Bretter (früher fehlten 3 + Tippfehler)
            bv.update()


    def _tcolor(self, color) -> str:
        return t("Weiß", "White") if color == chess.WHITE else t("Schwarz", "Black")

    def _chapter_info(self) -> dict:
        """Baum-ID → (ECO-Titel oder None, Hauptlinie UCI, Start-FEN, Kapitelname).

        Schlüssel ist die BAUM-ID, nie der Kapitelname: Namen sind nur innerhalb einer Datei
        eindeutig (»?« steht in vielen ChessBase-Dateien). Zwischengespeichert; neu berechnet,
        sobald sich Bäume (Name/Größe) ändern."""
        trees = self.tree_store.all() if hasattr(self, "tree_store") else []
        sig = tuple((tr.id, tr.name, len(tr.nodes)) for tr in trees)
        if getattr(self, "_chapter_info_sig", None) != sig:
            from opening_trainer.opening_id import title_for
            from opening_trainer.tree_session import tree_mainline_uci
            info, by_name, by_title = {}, {}, {}
            for tr in trees:
                moves = tree_mainline_uci(tr)
                title = None if tr.start_fen else title_for(tr.headers, moves)
                info[tr.id] = (title, moves, tr.start_fen, tr.name)
                by_name.setdefault(tr.name, []).append(tr.id)
                if title:
                    by_title.setdefault(title, []).append(tr.id)
            self._chapter_ids_by_name, self._chapter_ids_by_title = by_name, by_title
            self._chapter_info_cache, self._chapter_info_sig = info, sig
        return self._chapter_info_cache

    def _chapter_entry(self, ref):
        """``ref`` = Baum, Baum-ID oder (nur als Notbehelf) Kapitelname → (ID oder None,
        Titel, Züge, Start-FEN, Name). Ein Name, den mehrere Dateien mit VERSCHIEDENEM
        Inhalt tragen, liefert bewusst keinen Titel — nie »den ersten Treffer«."""
        info = self._chapter_info()
        tid = getattr(ref, "id", None)
        if tid is None and ref in info:
            tid = ref
        if tid in info:
            return (tid, *info[tid])
        name = getattr(ref, "name", ref) or ""
        ids = self._chapter_ids_by_name.get(name, []) if name else []
        if ids and len({info[i][0] for i in ids}) == 1 and len({tuple(info[i][1]) for i in ids}) == 1:
            return (ids[0], *info[ids[0]])
        return (None, None, [], None, name)

    def _tname(self, ref) -> str:
        """Eröffnungsname für die Anzeige: ECO-Code + Eröffnungsname aus den Zügen des
        Kapitels (»B12 · Caro-Kann Defense: Advance Variation«), überall gleich wie in
        »Alle Eröffnungen«. Ohne Treffer: der Kapitelname (im Englisch-Modus übersetzt).
        ``ref`` = möglichst der Baum selbst (siehe ``_chapter_entry``)."""
        _tid, title, _m, _f, name = self._chapter_entry(ref)
        if title:
            return title
        return to_english(name) if i18n.language() == "en" else name

    def _chapter_moves_text(self, ref, max_plies: int = 16) -> str:
        """Hauptlinie eines Kapitels als Buch-Zugfolge (»1.e4 c6 2.d4 d5 …«) — unterscheidet
        Kapitel mit gleichem ECO-Titel. Leer, wenn unbekannt."""
        from opening_trainer.catalog import mainline_text
        _tid, _title, moves, fen, _name = self._chapter_entry(ref)
        return mainline_text(moves, max_plies=max_plies, start_fen=fen) if moves else ""

    def _tname_unique(self, ref) -> str:
        """Wie ``_tname``; tragen mehrere Kapitel denselben ECO-Titel (Auswahllisten,
        Zeilen ohne Unterzeile), wird die Zugfolge angehängt, damit man sie unterscheiden kann."""
        tid, _t, mine, _f, name = self._chapter_entry(ref)
        title = self._tname(ref)
        info = self._chapter_info()
        same = self._chapter_ids_by_title.get(title, [])
        if tid is not None and len(same) > 1:
            # Zugfolge so weit zeigen, bis sie sich von jedem gleichnamigen Kapitel
            # unterscheidet (mindestens 10 Halbzüge) — Achim 2026-12-09: zwei Einträge
            # »A19 · … 5.Nf3 Nc6 …« sahen sonst völlig gleich aus.
            from opening_trainer.catalog import distinguishing_plies
            plies = distinguishing_plies(mine, [info[o][1] for o in same if o != tid])
            if plies is not None and plies > 16:
                plies = None                   # zu lang zum Lesen -> Kapitelname statt 26 Halbzügen
            moves = self._chapter_moves_text(ref, max_plies=plies or 10)
            if plies is None:
                # gleiche Hauptlinie: den eigenen (gesäuberten) Kapitelnamen dazunehmen,
                # bei namenlosen/mehrfach vergebenen Namen zusätzlich die Datei
                from opening_trainer.comments import clean_chapter_name
                own = clean_chapter_name(name) or name
                tree = self.tree_store.get(tid)
                src = (tree.headers.get("_source") or "") if tree else ""
                if src and len(self._chapter_ids_by_name.get(name, [])) > 1:
                    own = f"{Path(src).stem}: {own}"
                return f"{title} — {moves} ({own})" if moves else f"{title} ({own})"
            if moves:
                return f"{title} — {moves}"
        return title

    def _tname_drill(self, ref, plies_played: int) -> str:
        """Kapitelname für die Übe-Kopfzeile. Wie ``_tname_unique``, aber die angehängte
        Zugfolge reicht höchstens bis zur aktuellen Stellung — sonst stand die gesuchte
        Antwort oft schon im Namen (»… — 1.e4 e5 2.Nf3 …« bei der Frage nach 2.Nf3;
        Red-Team 2026-12-05: 58 von 256 Blitz-Stellungen)."""
        title = self._tname(ref)
        if len(self._chapter_ids_by_title.get(title, [])) > 1 and plies_played > 0:
            moves = self._chapter_moves_text(ref, max_plies=min(10, plies_played))
            if moves:
                return f"{title} — {moves}"
        return title

    def _display_name(self, line) -> str:
        return self._tname(line.tree or line.name)

    def _library_title(self, line) -> str:
        """Titel in »Alle Eröffnungen«: ECO-Code + Eröffnungsname aus den Zügen
        (»B13 · Caro-Kann Defense: Exchange Variation«) statt des rohen Kapitelnamens.
        Nur wenn die Züge nichts hergeben, bleibt der Kapitelname."""
        from opening_trainer.opening_id import title_for
        headers = getattr(getattr(line, "tree", None), "headers", None)
        return title_for(headers, getattr(line, "moves_uci", None) or []) or self._display_name(line)

    @staticmethod
    def _plain_label(text: str = "") -> QtWidgets.QLabel:
        """QLabel, das seinen Inhalt IMMER wörtlich anzeigt (PlainText). Schützt
        davor, dass Markup aus fremden PGN-Namen/Spielernamen als HTML/Rich-Text
        gerendert wird (Red-Team-Härtung)."""
        lbl = QtWidgets.QLabel(text)
        lbl.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        return lbl

    def _empty_state(self, de: str, en: str) -> QtWidgets.QWidget:
        """Zentrierter, freundlicher Leer-Zustand (statt kahler Fläche oben links)."""
        w = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.addStretch(1)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        lbl = self._plain_label(t(de, en))
        lbl.setObjectName("empty")
        lbl.setAlignment(QtCore.Qt.AlignCenter)
        lbl.setWordWrap(True)
        # FESTE Breite (statt nur Maximalbreite): sonst rechnet Qt die Wordwrap-Höhe
        # falsch und die Zeilen überlappen/werden abgeschnitten.
        lbl.setFixedWidth(440)
        row.addWidget(lbl)
        row.addStretch(1)
        v.addLayout(row)
        v.addStretch(1)
        return w

    # ---- Repertoire-Editor (Bäume bauen/korrigieren) --------------------
    def _build_editor_page(self) -> QtWidgets.QWidget:
        from qt_app.ui_blocks import SegCombo
        self._editor_comment_for = None      # neues, leeres Feld (auch nach Sprachwechsel): gehört noch zu keinem Zug
        page = QtWidgets.QWidget()
        top = QtWidgets.QHBoxLayout(page)
        top.setContentsMargins(44, 36, 44, 24)
        top.setSpacing(30)

        left = QtWidgets.QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(self._lbl("name", t("Repertoire-Editor", "Repertoire editor")))
        left.addSpacing(8)
        self.editor_board = BoardView(square_size=62)   # 62: Platz für Balken + Drehknopf
        self.editor_board.edit_mode = True
        self.editor_board.moveRequested.connect(self._editor_on_move)
        self.editor_panel = BoardPanel(self.editor_board, self.eval_service)
        self.editor_panel.setMaximumWidth(50 * 8 + 80)     # Entwurf: Brett deutlich kleiner, damit die Zugliste Platz hat
        left.addWidget(self.editor_panel, 0, QtCore.Qt.AlignTop)

        nav = QtWidgets.QHBoxLayout()
        nav.setSpacing(8)
        prev_btn = QtWidgets.QPushButton("‹")
        next_btn = QtWidgets.QPushButton("›")
        for b_, d in ((prev_btn, -1), (next_btn, 1)):
            b_.setObjectName("more")
            b_.setFixedWidth(44)
            b_.setCursor(QtCore.Qt.PointingHandCursor)
            b_.clicked.connect(lambda _=False, dd=d: self._editor_step(dd))
            nav.addWidget(b_)
        start_btn = QtWidgets.QPushButton(t("Grundstellung", "Start position"))
        start_btn.setObjectName("more")
        start_btn.clicked.connect(self._editor_goto_root)
        self.editor_undo_btn = QtWidgets.QPushButton(t("Rückgängig", "Undo"))
        self.editor_undo_btn.setObjectName("more")
        self.editor_undo_btn.setEnabled(False)
        self.editor_undo_btn.clicked.connect(self._editor_undo)
        self._page_shortcut(page, QtGui.QKeySequence.StandardKey.Undo, self._editor_undo)   # ⌘Z
        nav.addWidget(start_btn)
        nav.addWidget(self.editor_undo_btn)
        nav.addStretch(1)
        left.addLayout(nav)
        self.editor_hint = self._plain_label(t(
            "Spiel einen Zug auf dem Brett, um ihn anzuhängen. Ein anderer Zug an derselben Stelle "
            "wird zur Nebenvariante.",
            "Play a move on the board to add it. A different move at the same place becomes a side line."))
        self.editor_hint.setObjectName("hint")
        self.editor_hint.setWordWrap(True)
        self.editor_hint.setMaximumWidth(520)
        left.addWidget(self.editor_hint)
        left.addStretch(1)
        top.addLayout(left, 0)

        side = QtWidgets.QVBoxLayout()
        side.setSpacing(12)
        self.editor_tree_combo = ui_style.Combo()
        self.editor_tree_combo.setMinimumWidth(490)   # lange ECO-Namen lesbar
        self.editor_tree_combo.currentIndexChanged.connect(self._editor_combo_changed)
        side.addWidget(self.editor_tree_combo)

        self.editor_side_combo = SegCombo()
        for code, label in [("white", t("Weiß", "White")), ("black", t("Schwarz", "Black")), ("none", t("Keine", "None"))]:
            self.editor_side_combo.addItem(label, code)
        self.editor_side_combo.currentIndexChanged.connect(self._editor_side_changed)
        seg_row = QtWidgets.QHBoxLayout()
        seg_row.addWidget(self.editor_side_combo, 0)
        seg_row.addStretch(1)
        side.addLayout(seg_row)

        row = QtWidgets.QHBoxLayout()
        row.setSpacing(22)
        self.editor_train_btn = QtWidgets.QPushButton(t("Diesen Baum üben", "Train this tree"))
        self.editor_train_btn.setObjectName("linkbtn")
        self.editor_train_btn.clicked.connect(lambda: self._start_tree_drill(self.editor_tree))
        new_btn = QtWidgets.QPushButton(t("Neuer Baum", "New tree"))
        new_btn.setObjectName("linkbtn")
        new_btn.clicked.connect(self._editor_new_tree)
        export_btn = QtWidgets.QPushButton(t("Als PGN exportieren", "Export as PGN"))
        export_btn.setObjectName("linkbtn")
        export_btn.clicked.connect(self._editor_export)
        del_tree_btn = QtWidgets.QPushButton(t("Baum löschen", "Delete tree"))
        del_tree_btn.setObjectName("dangerlink")
        del_tree_btn.clicked.connect(self._editor_delete_tree)
        for b_ in (self.editor_train_btn, new_btn, export_btn, del_tree_btn):
            b_.setCursor(QtCore.Qt.PointingHandCursor)
            row.addWidget(b_)
        row.addStretch(1)
        side.addLayout(row)

        # Ergebnis des Zurückschreibens in die PGN-Datei (B6) — Hinweiszeile statt Fenster
        self.editor_file_note = self._plain_label("")
        self.editor_file_note.setObjectName("hint")
        self.editor_file_note.setWordWrap(True)
        self.editor_file_note.setVisible(False)
        side.addWidget(self.editor_file_note)

        from qt_app.move_text import MoveTextView
        self.editor_moves = MoveTextView(show_heads=False)
        self.editor_moves.moveActivated.connect(lambda _g, n: self._editor_goto_node(n["node_id"]))
        side.addWidget(self.editor_moves, 1)

        head = QtWidgets.QHBoxLayout()
        head.setSpacing(22)
        self.editor_move_title = self._lbl("rowname", "")
        head.addWidget(self.editor_move_title, 1)
        self.editor_promote_btn = QtWidgets.QPushButton(t("Zur Hauptlinie machen", "Make main line"))
        self.editor_promote_btn.setObjectName("linkbtn")
        self.editor_promote_btn.setToolTip(t(
            "Rückt diese Variante eine Stufe nach vorn. Bei verschachtelten Varianten mehrmals drücken.",
            "Moves this variation one level forward. For nested variations, press several times."))
        self.editor_promote_btn.clicked.connect(lambda: self._editor_promote())
        self.editor_delete_btn = QtWidgets.QPushButton(t("Zug löschen", "Delete move"))
        self.editor_delete_btn.setObjectName("dangerlink")
        self.editor_delete_btn.clicked.connect(lambda: self._editor_delete())
        for b_ in (self.editor_promote_btn, self.editor_delete_btn):
            b_.setCursor(QtCore.Qt.PointingHandCursor)
            head.addWidget(b_)
        side.addLayout(head)
        side.addWidget(self._lbl("hint", t("Kommentar", "Comment")))
        self.editor_comment_edit = _CommentEdit()
        self.editor_comment_edit.setFixedHeight(84)
        self.editor_comment_edit.setPlaceholderText(t("Kommentar zu diesem Zug …", "Comment on this move …"))
        self.editor_comment_edit.focusLost.connect(self._editor_comment_commit)
        side.addWidget(self.editor_comment_edit)
        self.editor_save_note = self._plain_label(t(
            "Änderungen schreibt der Editor in deine PGN-Datei zurück und legt vorher eine Sicherung an.",
            "The editor writes changes back to your PGN file and makes a backup first."))
        self.editor_save_note.setObjectName("hint")
        self.editor_save_note.setWordWrap(True)
        side.addWidget(self.editor_save_note)

        top.addLayout(side, 1)
        return page

    def _editor_step(self, d: int) -> None:
        """‹ › : einen Zug zurück / vor (vor = Hauptlinie)."""
        tr = self.editor_tree
        if tr is None or self.editor_node not in tr.nodes:
            return
        node = tr.nodes[self.editor_node]
        if d < 0 and node.parent_id is not None:
            self._editor_goto_node(node.parent_id)
        elif d > 0 and node.children_ids:
            self._editor_goto_node(node.children_ids[0])

    def _editor_show_node(self) -> None:
        """Kopf über dem Kommentarfeld: gewählter Zug + dessen Kommentar."""
        tr = self.editor_tree
        on_move = (tr is not None and self.editor_node in tr.nodes and self.editor_node != tr.root_id)
        for w in (self.editor_delete_btn, self.editor_comment_edit):
            w.setEnabled(on_move)
        # »Zur Hauptlinie« nur, wenn es noch etwas nach vorn zu rücken gibt
        self.editor_promote_btn.setEnabled(bool(on_move and tr.promotable(self.editor_node)))
        self.editor_comment_edit.blockSignals(True)
        if not on_move:
            self.editor_move_title.setText(t("Kein Zug gewählt", "No move selected"))
            self.editor_comment_edit.setPlainText("")
        else:
            node = tr.nodes[self.editor_node]
            try:
                board = chess.Board()
                for u in tr.path_to(node.id)[:-1]:
                    board.push_uci(u)
                san = board.san(chess.Move.from_uci(node.move_uci))
                num = f"{board.fullmove_number}." if board.turn == chess.WHITE else f"{board.fullmove_number}…"
                self.editor_move_title.setText(num + self._reptree_germ(san))
            except Exception:  # noqa: BLE001
                self.editor_move_title.setText(node.move_uci or "")
            if self.editor_comment_edit.toPlainText() != node.comment:
                self.editor_comment_edit.setPlainText(node.comment)
        self.editor_comment_edit.blockSignals(False)
        # Zu welchem Zug gehört der Feldinhalt? Daran hängt das Speichern (nie am »aktuellen« Zug).
        self._editor_comment_for = (tr.id, node.id) if on_move else None
        self._editor_comment_loaded = self.editor_comment_edit.toPlainText()

    def _editor_comment_commit(self) -> None:
        """Kommentarfeld sichern — immer in den Zug, zu dem es angezeigt wurde
        (``_editor_comment_for``), auch wenn der Editor schon woanders steht."""
        edit = getattr(self, "editor_comment_edit", None)
        target = getattr(self, "_editor_comment_for", None)
        if edit is None or target is None:
            return
        tr = self.tree_store.get(target[0])
        if tr is None or target[1] not in tr.nodes or target[1] == tr.root_id:
            return
        from opening_trainer.comments import pgn_safe_comment
        node = tr.nodes[target[1]]
        if edit.toPlainText() == self._editor_comment_loaded:
            return                               # nichts getippt: nie einen anderswo geänderten Kommentar überschreiben
        text = pgn_safe_comment(edit.toPlainText())    # PGN-Klammern würden den Kommentar zerreißen
        if text == (node.comment or "").strip():
            return
        cur = (self.editor_tree, self.editor_node)
        self.editor_tree, self.editor_node = tr, target[1]
        try:
            self._editor_snapshot(t("Kommentar", "Comment"))
            self._editor_make_permanent()
            node.comment = text
            self._editor_save()
        finally:
            self.editor_tree, self.editor_node = cur
        self._editor_comment_loaded = edit.toPlainText()
        if cur[0] is tr and cur[1] == target[1]:
            if edit.toPlainText() != text:
                edit.blockSignals(True)
                edit.setPlainText(text)
                edit.blockSignals(False)
                self._editor_comment_loaded = edit.toPlainText()
            self._editor_render_list()

    def _open_editor(self) -> None:
        trees = self.tree_store.all()
        keep = self.editor_tree is not None and self.editor_tree.id in self.tree_store.trees
        if self.editor_tree is not None and not keep and trees:
            self._editor_revalidate()            # Datei wurde von außen geändert: dasselbe Kapitel neu holen
            keep = True
        if not keep:
            self.editor_tree = trees[0] if trees else None
        self._editor_opening = True              # wir zeichnen selbst (kein _editor_revalidate)
        try:
            self.stack.setCurrentIndex(9)
        finally:
            self._editor_opening = False
        if self.editor_tree is None:
            self._editor_refresh_combo()
            self._editor_new_tree()
            return
        self._editor_refresh_combo()
        # Stelle behalten: wer den Editor wieder öffnet, steht dort, wo er aufgehört hat
        node = self.editor_node if keep and self.editor_node in self.editor_tree.nodes \
            else self.editor_tree.root_id
        self._editor_goto_node(node)

    def _editor_refresh_combo(self) -> None:
        self.editor_tree_combo.blockSignals(True)
        self.editor_tree_combo.clear()
        from opening_trainer.catalog import picker_entries
        items = [(self._tname_unique(tree) or t("(ohne Namen)", "(unnamed)"), tree.id)
                 for tree in self.tree_store.all()]
        for text, tid in picker_entries(items):     # nach ECO sortiert, keine zwei gleichen Zeilen
            self.editor_tree_combo.addItem(text, tid)
        if self.editor_tree is not None:
            idx = self.editor_tree_combo.findData(self.editor_tree.id)
            if idx >= 0:
                self.editor_tree_combo.setCurrentIndex(idx)
        self.editor_tree_combo.blockSignals(False)

    def _editor_combo_changed(self, _index: int) -> None:
        tid = self.editor_tree_combo.currentData()
        tree = self.tree_store.get(tid) if tid else None
        if tree is not None:
            if tree is not self.editor_tree:
                self._editor_note("")            # Datei-Hinweis gehört zum vorigen Kapitel
            self.editor_tree = tree
            self._editor_goto_node(tree.root_id)

    def _editor_new_tree(self) -> None:
        self._editor_comment_commit()
        from opening_trainer.repertoire_tree import RepertoireTree
        name, ok = QtWidgets.QInputDialog.getText(
            self, t("Neuer Baum", "New tree"), t("Name des Repertoires:", "Repertoire name:"))
        if not ok:
            return
        items = [t("Weiß", "White"), t("Schwarz", "Black")]
        choice, ok2 = QtWidgets.QInputDialog.getItem(
            self, t("Seite", "Side"),
            t("Welche Farbe spielst du in diesem Repertoire?",
              "Which color do you play in this repertoire?"),
            items, 0, False)
        if not ok2:
            return
        side = "white" if choice == items[0] else "black"
        tree = RepertoireTree.new(name=name.strip() or t("Neues Repertoire", "New repertoire"), side=side)
        self.tree_store.add(tree)
        self._editor_save()
        self.editor_tree = tree
        self._editor_refresh_combo()
        self._editor_goto_node(tree.root_id)

    def _editor_delete_tree(self) -> None:
        self._editor_comment_commit()
        from opening_trainer.repertoire_tree import RepertoireTree
        if self.editor_tree is None:
            return
        name = self._tname(self.editor_tree) or t("(ohne Namen)", "(unnamed)")
        if self.editor_tree.headers.get("_auto") == "1":
            # Kapitel aus einer PGN-Datei: Löschen in der App wäre nur scheinbar — beim
            # nächsten Start liest die Datei es wieder ein (Entscheidung 2026-12-06: klar sagen).
            src = self.editor_tree.headers.get("_source") or t("einer PGN-Datei", "a PGN file")
            QtWidgets.QMessageBox.information(
                self, t("Kapitel kommt aus einer Datei", "Chapter comes from a file"),
                t(f"»{name}« stammt aus der Datei »{src}« und wird bei jedem Start neu daraus "
                  "gelesen. Hier löschen hätte deshalb keine dauerhafte Wirkung.\n\n"
                  "So wirst du es los:\n"
                  "• das Kapitel in der PGN-Datei entfernen, oder\n"
                  "• die ganze Datei ausladen: Einstellungen → Geladene Dateien.",
                  f"»{name}« comes from the file »{src}« and is read from it again at every "
                  "start, so deleting it here would have no lasting effect.\n\n"
                  "To get rid of it:\n"
                  "• remove the chapter from the PGN file, or\n"
                  "• unload the whole file: File → Manage loaded repertoires."))
            return
        if QtWidgets.QMessageBox.warning(
            self, t("Baum löschen?", "Delete tree?"),
            t(f"Den ganzen Baum »{name}« löschen?\n\nDas entfernt alle seine Varianten "
              "und kann nicht rückgängig gemacht werden.",
              f"Delete the whole tree »{name}«?\n\nThis removes all its lines and "
              "cannot be undone."),
            QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.Cancel,
            QtWidgets.QMessageBox.StandardButton.Cancel,
        ) != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        self._editor_history.forget_tree(self.editor_tree.id)
        self.tree_store.remove(self.editor_tree.id)
        self._editor_comment_for = None          # das Kapitel gibt es nicht mehr
        self._editor_save()
        trees = self.tree_store.all()
        if trees:
            self.editor_tree = trees[0]
        else:                                   # letzter Baum -> leeren Baum anlegen
            self.editor_tree = RepertoireTree.new(t("Neues Repertoire", "New repertoire"), side="white")
            self.tree_store.add(self.editor_tree)
            self._editor_save()
        self._editor_refresh_combo()
        self._editor_goto_node(self.editor_tree.root_id)

    def _editor_from_file(self, tr) -> bool:
        """Kapitel einer PGN-Datei — auch wenn die Datei gerade nur kurz gesperrt ist."""
        return tr.headers.get("_auto") == "1" or tr.id in self._wb_retry

    def _editor_followers(self, tr, code: str) -> int:
        """Wie viele andere Kapitel derselben Datei mitwechseln, wenn ``tr`` auf ``code`` kommt."""
        if not self._editor_from_file(tr):
            return 0
        import types
        src = tr.headers.get("_source") or tr.headers.get("_from_source") or ""
        line = types.SimpleNamespace(source_name=src, name=tr.name)
        return self._side_followers(line, code)

    def _editor_apply_followers(self, also: int, revalidate: bool = True) -> None:
        """Mitläufer-Kapitel sofort nachführen: Neuaufbau aus Zuordnung + Dateien."""
        if not also:
            return
        QtWidgets.QApplication.setOverrideCursor(QtGui.QCursor(QtCore.Qt.WaitCursor))
        try:
            self._sync_auto_trees()
            if revalidate:
                self._editor_revalidate()
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()

    def _editor_side_changed(self, _index: int) -> None:
        self._editor_comment_commit()
        tr = self.editor_tree
        if tr is None:
            return
        code = self.editor_side_combo.currentData()
        if not code or code == tr.side:
            return
        old = tr.side
        also = self._editor_followers(tr, code)
        if self._editor_from_file(tr) and ((code == "none" and old in ("white", "black")) or also):
            many = t(f" Mit geändert: {n_(also, 'Kapitel', 'Kapitel', '', '')} aus derselben Datei "
                     "ohne eigene Zuordnung.",
                     f" Also changed: {n_(also, '', '', 'chapter', 'chapters')} from the same file "
                     "without an assignment of their own.") if also else ""
            name = self._tname(tr) or t("(ohne Namen)", "(unnamed)")
            if code == "none":
                title = t("Eröffnung nicht mehr üben?", "Stop practising this opening?")
                text = t(f"{name} wird dann nicht mehr geübt. Dein Lernstand bleibt erhalten und ist wieder "
                         "da, sobald du Weiß oder Schwarz wählst.",
                         f"{name} will then no longer be practised. Your progress is kept and is back as "
                         "soon as you pick White or Black.") + many
            else:
                title = t("Farbe ändern?", "Change colour?")
                text = t(f"Die Farbe von {name} wird geändert.", f"The colour of {name} will be changed.") + many
            answer = QtWidgets.QMessageBox.question(
                self, title, text,
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
            if answer != QtWidgets.QMessageBox.Yes:
                self.editor_side_combo.blockSignals(True)       # Schalter zurück, nichts ändern
                self.editor_side_combo.setCurrentIndex(max(0, self.editor_side_combo.findData(old)))
                self.editor_side_combo.blockSignals(False)
                return
        # Farbwechsel-Schnappschuss: Rückgängig stellt dann auch die Farbe zurück
        self._editor_history.push(tr, self.editor_node, t("Seite ändern", "Change side"), side_change=True)
        self._editor_update_undo()
        self._editor_make_permanent()
        tr.set_side(code)
        self._editor_save()
        self._editor_apply_followers(also)
        tr = self.editor_tree
        if tr is not None:
            self.editor_board.set_flipped(tr.side == "black")
            self.editor_board.set_board(self._editor_pos)
            self._editor_render_list()           # eigene Züge (fett) + Lücken hängen an der Seite
        if tr is None or tr.id not in self._wb_retry:   # Warnung »Datei gesperrt« nicht überdecken
            self._editor_side_note(code, also)

    def _editor_side_note(self, code: str, also: int) -> None:
        label = {"white": t("Weiß", "White"), "black": t("Schwarz", "Black")}.get(
            code, t("Keine, das Kapitel wird nicht geübt", "None, the chapter is not practised"))
        self._editor_note(t(f"✓ Farbe gespeichert: {label}.", f"✓ Colour saved: {label}.")
                          + (t(f" Mit geändert: {n_(also, 'Kapitel', 'Kapitel', '', '')}.",
                               f" Also changed: {n_(also, '', '', 'chapter', 'chapters')}.") if also else ""))

    def _editor_pos_for_node(self, node_id: str) -> chess.Board:
        board = chess.Board(self.editor_tree.start_fen) if self.editor_tree.start_fen else chess.Board()
        for uci in self.editor_tree.path_to(node_id):
            move = chess.Move.from_uci(uci)
            if move not in board.legal_moves:
                break
            board.push(move)
        return board

    def _editor_goto_root(self) -> None:
        if self.editor_tree is not None:
            self._editor_goto_node(self.editor_tree.root_id)

    def _editor_goto_node(self, node_id: str) -> None:
        self._editor_comment_commit()            # vor dem Wechsel: Feldinhalt gehört noch zum alten Zug
        if self.editor_tree is None or node_id not in self.editor_tree.nodes:
            return
        self.editor_node = node_id
        self._editor_pos = self._editor_pos_for_node(node_id)
        node = self.editor_tree.nodes[node_id]
        last = None
        if node.parent_id is not None and node.move_uci:
            m = chess.Move.from_uci(node.move_uci)
            last = (m.from_square, m.to_square)
        self.editor_board.set_flipped(self.editor_tree.side == "black")
        self.editor_board.set_board(self._editor_pos, last_move=last)
        self.editor_side_combo.blockSignals(True)
        si = self.editor_side_combo.findData(self.editor_tree.side)
        if si >= 0:
            self.editor_side_combo.setCurrentIndex(si)
        self.editor_side_combo.blockSignals(False)
        # Üben braucht eine Seite — sonst Knopf deaktivieren statt erst auf der
        # Drill-Seite zu scheitern.
        playable = self.editor_tree.side in ("white", "black")
        self.editor_train_btn.setEnabled(playable)
        self.editor_train_btn.setToolTip("" if playable else t(
            "Setz oben die Seite (Weiß/Schwarz), um diesen Baum zu üben.",
            "Set the side (White/Black) above to train this tree."))
        self._editor_render_list()
        self._editor_show_node()

    def _editor_make_permanent(self) -> None:
        """Vor der ersten Änderung eines Kapitels aus einer PGN-Datei den Stand merken.

        Entscheidung Achim 2026-12-06 (B6): **die PGN-Datei hat Vorrang** — das Kapitel
        bleibt mit seiner Datei verbunden; ``_editor_save`` schreibt die Änderung in die
        Datei zurück. Nur wenn das nicht sicher geht, wird es wie früher abgekoppelt
        (``_editor_decouple``)."""
        if self.editor_tree is not None:
            self._editor_reconnect(self.editor_tree)   # war die Datei nur kurz gesperrt: wieder verbinden
        tr = self.editor_tree
        if tr is None or tr.headers.get("_auto") != "1":
            return
        from opening_trainer.pgn_writeback import snapshot
        if tr.id not in self._wb_state:
            self._wb_state[tr.id] = snapshot(tr)

    def _editor_reconnect(self, tr) -> None:
        """Kapitel, das wegen einer kurz gesperrten Datei abgekoppelt wurde, wieder mit
        seiner Datei verbinden (Stand vor der misslungenen Änderung = Vergleichsstand)."""
        entry = self._wb_retry.pop(tr.id, None)
        if entry is None:
            return
        src_name, before = entry
        tr.headers.pop("_edited", None)
        tr.headers.pop("_from_source", None)
        tr.headers["_auto"] = "1"
        tr.headers["_source"] = src_name
        self._wb_state[tr.id] = before

    def _editor_retry_pending(self) -> None:
        """Noch nicht geschriebene Änderungen gesperrter Dateien erneut versuchen."""
        pending = getattr(self, "_wb_retry", None)
        if not pending:
            return
        cur = self.editor_tree
        try:
            for tid in list(pending):
                tr = self.tree_store.get(tid)
                if tr is None:
                    pending.pop(tid, None)
                    continue
                self.editor_tree = tr
                self._editor_reconnect(tr)
                self._editor_save()          # scheitert es wieder, steht der Eintrag erneut in _wb_retry
        finally:
            self.editor_tree = cur

    def _editor_revalidate(self) -> None:
        """Nach einem Neuaufbau (Sync) zeigt der Editor evtl. ein Kapitel-Objekt, das es im
        Bestand nicht mehr gibt: auf das gleichnamige neue Kapitel derselben Quelle umstellen."""
        tr = self.editor_tree
        if tr is None:
            return
        if self.tree_store.get(tr.id) is tr:
            node = tr.nodes.get(self.editor_node)
            shown = self._editor_comment_for
            if self.editor_side_combo.currentData() != tr.side or node is None or (
                    shown == (tr.id, node.id) and node.comment != self._editor_comment_loaded):
                self._editor_goto_node(self.editor_node if node else tr.root_id)   # anderswo geändert
            return
        src = tr.headers.get("_source") or tr.headers.get("_from_source")
        same = [c for c in self.tree_store.all() if c.name == tr.name
                and (c.headers.get("_source") or c.headers.get("_from_source")) == src]
        rest = self.tree_store.all()
        new = same[0] if len(same) == 1 else (rest[0] if rest else None)
        node = self.editor_node
        self.editor_tree = new
        self._editor_note("")
        self._editor_refresh_combo()
        if new is None:
            self.editor_node = None
            self._editor_render_list()
            self._editor_show_node()
        else:
            self._editor_goto_node(node if node in new.nodes else new.root_id)
        self._editor_update_undo()

    def _editor_decouple(self, tr) -> None:
        """Altes Verhalten: Auto-Baum wird dauerhafter Editor-Baum (Auto-Marke weg,
        Editor-Marke + Herkunft merken, damit der Sync ihn nicht doppelt baut)."""
        if tr.headers.pop("_auto", None) is not None:
            tr.headers["_edited"] = "1"
            src = tr.headers.pop("_source", None)
            if src is not None:
                tr.headers["_from_source"] = src
        self._wb_state.pop(tr.id, None)

    def _source_file_for(self, source_name: str):
        """Die geladene PGN-Datei mit diesem Dateinamen — nur bei GENAU einem Treffer."""
        from opening_trainer.tree_sync import pgn_files_of_source
        found = set()
        for src in self._effective_sources():
            for f in pgn_files_of_source(src):
                if f.name == source_name:
                    try:
                        found.add(f.resolve())
                    except OSError:
                        found.add(f)
        return next(iter(found)) if len(found) == 1 else None

    def _editor_note(self, text: str) -> None:
        note = getattr(self, "editor_file_note", None)
        if note is not None:
            note.setText(text)
            note.setVisible(bool(text))

    def _editor_writeback(self) -> None:
        """Geändertes Datei-Kapitel in seine PGN-Datei zurückschreiben (B6)."""
        tr = self.editor_tree
        if tr is None or tr.id not in self._wb_state or tr.headers.get("_auto") != "1":
            return
        from opening_trainer.pgn_writeback import WritebackError, snapshot, write_chapter_back
        src_name = tr.headers.get("_source") or ""
        # Seite steht nicht in der Datei, sondern in der Seiten-Zuordnung je Kapitel
        if tr.side in ("white", "black", "none") and \
                self.opening_sides.side_of(src_name, tr.name) != tr.side:
            self.opening_sides.set_side(src_name, tr.name, tr.side)
            self.opening_sides.save(self.sides_path)
        before, after = self._wb_state[tr.id], snapshot(tr)
        if after["marks"] == before["marks"]:
            return                                   # Züge, Kommentare und Zeichen unverändert
        path = self._source_file_for(src_name)
        try:
            if path is None:
                raise WritebackError(t(f"die Datei »{src_name}« ist nicht (eindeutig) geladen",
                                       f"the file »{src_name}« is not (uniquely) loaded"))
            if path.resolve() == sample_pgn_path().resolve():   # liegt im App-Paket: nie hineinschreiben
                raise WritebackError(t("die Beispiel-Datei gehört zum Programm",
                                       "the sample file is part of the program"))
            first = path not in self._wb_backed_up
            res = write_chapter_back(path, before, tr, data_dir() / "PGN-Sicherungen",
                                     make_backup=first)
        except OSError as exc:
            # Datei nur kurz gesperrt (z. B. Cloud-Sync): wie bisher absichern, aber merken —
            # die nächste Änderung bzw. das Beenden versucht es noch einmal.
            self._wb_retry[tr.id] = (src_name, before)
            self._editor_decouple(tr)
            self.tree_store.save(self.trees_path)
            self._editor_note(t(
                f"⚠ Die Datei »{src_name}« ist gerade nicht beschreibbar ({exc}). Die Änderung ist "
                "in der App gespeichert; die App versucht es bei der nächsten Änderung und beim "
                "Beenden noch einmal.",
                f"⚠ The file »{src_name}« cannot be written right now ({exc}). The change is saved "
                "in the app; the app will try again at the next change and when quitting."))
            return
        except WritebackError as exc:
            self._wb_retry.pop(tr.id, None)
            self._editor_decouple(tr)
            self.tree_store.save(self.trees_path)
            self._editor_note(t(
                f"⚠ Nur in der App gespeichert — nicht in die Datei »{src_name}« "
                f"geschrieben ({exc}). Die Datei bleibt unverändert.",
                f"⚠ Saved in the app only — not written to the file »{src_name}« "
                f"({exc}). The file is unchanged."))
            return
        self._wb_state[tr.id] = after
        self._wb_retry.pop(tr.id, None)
        if first:
            self._wb_backed_up.add(path)
            self._wb_backup_of[path] = res.get("backup")
        backup = self._wb_backup_of.get(path)
        bname = Path(backup).name if backup else ""
        self._editor_note(t(
            f"✓ In der Datei »{path.name}« gespeichert."
            + (f" Die alte Fassung ist gesichert: »{bname}« im Ordner »PGN-Sicherungen« "
               "des Datenordners." if backup else ""),
            f"✓ Saved in the file »{path.name}«."
            + (f" The old version is backed up: »{bname}« in the folder »PGN-Sicherungen« "
               "of the data folder." if backup else "")))

    def _editor_on_move(self, from_square: int, to_square: int) -> None:
        self._editor_comment_commit()
        if self.editor_tree is None or self.editor_node is None:
            return
        promotion = None
        piece = self._editor_pos.piece_at(from_square)
        if (piece is not None and piece.piece_type == chess.PAWN
                and chess.square_rank(to_square) in (0, 7)
                and chess.Move(from_square, to_square, promotion=chess.QUEEN) in self._editor_pos.legal_moves):
            # Umwandlung: Figur wählen lassen (nur bei legalem Zug fragen)
            names = [(t("Dame", "Queen"), chess.QUEEN), (t("Turm", "Rook"), chess.ROOK),
                     (t("Läufer", "Bishop"), chess.BISHOP), (t("Springer", "Knight"), chess.KNIGHT)]
            choice, ok = QtWidgets.QInputDialog.getItem(
                self, t("Umwandlung", "Promotion"),
                t("In welche Figur soll der Bauer umgewandelt werden?", "Promote the pawn to which piece?"),
                [n for n, _p in names], 0, False)
            if not ok:
                self.editor_board.set_board(self._editor_pos)       # Zug zurücknehmen: Brett neu zeichnen
                return
            promotion = dict(names)[choice]
        try:
            move = self._editor_pos.find_move(from_square, to_square, promotion)
        except ValueError:
            return
        if not any(self.editor_tree.nodes[c].move_uci == move.uci()
                   for c in self.editor_tree.nodes[self.editor_node].children_ids):
            self._editor_snapshot(t("Zug eintragen", "Add move"))   # nur echte Änderungen
            self._editor_make_permanent()
        child = self.editor_tree.add_child(self.editor_node, move.uci())
        self._editor_save()
        self._editor_goto_node(child.id)

    def _editor_promote(self) -> None:
        self._editor_comment_commit()
        if self.editor_tree and self.editor_node and self.editor_node != self.editor_tree.root_id:
            target = self.editor_tree.promotable(self.editor_node)
            if target is None:
                return                                  # ist schon ganz Hauptlinie: nichts ändern
            self._editor_snapshot(t("Zur Hauptlinie", "To main line"))
            self._editor_make_permanent()
            self.editor_tree.promote(target)            # eine Stufe pro Druck
            self._editor_save()
            self._editor_render_list()
            self.editor_promote_btn.setEnabled(self.editor_tree.promotable(self.editor_node) is not None)

    def _editor_delete(self) -> None:
        self._editor_comment_commit()
        if not self.editor_tree or not self.editor_node or self.editor_node == self.editor_tree.root_id:
            return
        parent = self.editor_tree.nodes[self.editor_node].parent_id
        label = self._editor_move_label(self.editor_node)
        more = self.editor_tree.subtree_size(self.editor_node) - 1
        if more:
            text = t(f"Den Zug {label} löschen — und {more} "
                     f"{'Zug' if more == 1 else 'Züge'} dahinter?",
                     f"Delete the move {label} — and {more} "
                     f"{'move' if more == 1 else 'moves'} after it?")
        else:
            text = t(f"Den Zug {label} löschen?", f"Delete the move {label}?")
        box = QtWidgets.QMessageBox(
            QtWidgets.QMessageBox.Icon.Question, t("Zug löschen?", "Delete move?"),
            text + "\n\n" + t("Mit »Rückgängig« (⌘Z) holst du ihn zurück.",
                               "»Undo« (⌘Z) brings it back."),
            QtWidgets.QMessageBox.StandardButton.NoButton, self)
        delete_btn = box.addButton(t("Löschen", "Delete"), QtWidgets.QMessageBox.ButtonRole.DestructiveRole)
        cancel_btn = box.addButton(t("Abbrechen", "Cancel"), QtWidgets.QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel_btn)               # Enter löscht NICHT
        box.exec()
        if box.clickedButton() is not delete_btn:
            return
        self._editor_snapshot(t(f"Zug löschen: {label}", f"Delete move: {label}"))
        self._editor_make_permanent()
        self.editor_tree.delete_subtree(self.editor_node)
        self._editor_save()
        self._editor_goto_node(parent or self.editor_tree.root_id)

    def _editor_move_label(self, node_id: str) -> str:
        """»5.Nf3« / »5…Nf6« — der Zug dieses Knotens mit Zugnummer, englische Notation."""
        node = self.editor_tree.nodes[node_id]
        board = self._editor_pos_for_node(node.parent_id or self.editor_tree.root_id)
        try:
            move = chess.Move.from_uci(node.move_uci)
            san = board.san(move)
        except (ValueError, TypeError, AssertionError):
            return str(node.move_uci or "")
        sep = "." if board.turn == chess.WHITE else "…"
        return f"{board.fullmove_number}{sep}{san}"

    def _editor_snapshot(self, label: str) -> None:
        """Vor einer Änderung den Stand des Kapitels für »Rückgängig« merken."""
        if self.editor_tree is not None:
            self._editor_history.push(self.editor_tree, self.editor_node, label)
            self._editor_update_undo()

    def _editor_update_undo(self) -> None:
        btn = getattr(self, "editor_undo_btn", None)
        if btn is None:
            return
        can = self._editor_history.can_undo()
        btn.setEnabled(can)
        btn.setToolTip(t(f"Rückgängig: {self._editor_history.last_label()}",
                         f"Undo: {self._editor_history.last_label()}") if can else "")

    def _editor_undo(self) -> None:
        """Letzte Editor-Änderung zurücknehmen (stellt das ganze Kapitel wieder her)."""
        from opening_trainer.repertoire_tree import RepertoireTree
        self._editor_comment_commit()            # offener Text wird erst gesichert; Undo nimmt dann nur ihn zurück
        # Nach einem Neuaufbau fehlt der Vergleichsstand des Kapitels -> aus dem Bestand holen
        lid = self._editor_history.last_tree_id()
        current = self.tree_store.get(lid) if lid else None
        if current is not None:
            self.editor_tree = current
            self._editor_make_permanent()
        snap = self._editor_history.pop()
        if snap is None:
            return
        tree = RepertoireTree.from_dict(snap.tree_data)
        if current is not None and current.headers.get("_auto") == "1":
            tree.headers = dict(current.headers)   # Verbindung zur Datei behalten (war sie kurz gesperrt, fehlt sie im Schritt)
        also = 0
        if snap.keeps_side and current is not None:
            tree.side = current.side             # anderswo gesetzte Farbe bleibt
        elif not snap.keeps_side:
            also = self._editor_followers(tree, tree.side)   # VOR dem Speichern: alte Farbe, Mitläufer
        self.tree_store.trees[tree.id] = tree
        self.editor_tree = tree                  # vor dem Speichern: Zurückschreiben nimmt das aktuelle Kapitel
        self._editor_save()
        self._editor_apply_followers(also, revalidate=False)
        tree = self.tree_store.get(tree.id) or self.editor_tree or tree
        self.editor_tree = tree
        self._editor_comment_for = None          # sonst würde der zurückgenommene Text aus dem Feld wieder gespeichert
        self._editor_refresh_combo()
        node = snap.node_id if snap.node_id in tree.nodes else tree.root_id
        self._editor_goto_node(node)
        if not snap.keeps_side and tree.id not in self._wb_retry:
            self._editor_side_note(tree.side, also)
        self._editor_update_undo()

    def _editor_comment(self) -> None:
        self._editor_comment_commit()
        if not self.editor_tree or not self.editor_node or self.editor_node == self.editor_tree.root_id:
            return
        node = self.editor_tree.nodes[self.editor_node]
        text, ok = QtWidgets.QInputDialog.getMultiLineText(
            self, t("Kommentar", "Comment"), t("Kommentar zu diesem Zug:", "Comment on this move:"), node.comment)
        from opening_trainer.comments import pgn_safe_comment
        text = pgn_safe_comment(text)
        if ok and text != node.comment:
            self._editor_snapshot(t("Kommentar", "Comment"))
            self._editor_make_permanent()
            node.comment = text
            self._editor_save()
            self._editor_render_list()
            self._editor_show_node()

    def _editor_export(self) -> None:
        self._editor_comment_commit()
        if self.editor_tree is None:
            return
        from opening_trainer.pgn_tree_export import export_trees
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, t("Als PGN exportieren", "Export as PGN"), "repertoire.pgn",
            t("PGN-Dateien (*.pgn)", "PGN files (*.pgn)"))
        if not path:
            return
        try:
            Path(path).write_text(export_trees([self.editor_tree]), encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            QtWidgets.QMessageBox.warning(self, t("Export fehlgeschlagen", "Export failed"), str(exc))
            return
        QtWidgets.QMessageBox.information(
            self, t("Exportiert", "Exported"),
            t(f"Repertoire (mit allen Varianten) gespeichert:\n{path}",
              f"Repertoire (with all variations) saved:\n{path}"))

    def _editor_save(self) -> None:
        self.tree_store.save(self.trees_path)
        self._editor_writeback()

    def _editor_render_list(self) -> None:
        """Zugtext »wie im Buch« (derselbe Baustein wie im Repertoire-Baum): gerade
        Strecken als ein Absatz, eingerückt nur an echten Verzweigungen; eigene Züge
        fett, fehlende eigene Antworten als »⚠ Lücke«; der aktuelle Zug ist markiert
        und bleibt im Bild."""
        from opening_trainer.tree_session import _outline_nodes
        view = self.editor_moves
        view.set_colors(self._reptree_colors())
        tree = self.editor_tree
        if tree is None:
            view.set_groups([])
            return
        side = {"white": chess.WHITE, "black": chess.BLACK}.get(tree.side)   # »—«: keine eigene Seite
        nodes, leaves, gaps = _outline_nodes(tree, side)
        view.set_groups([{"name": tree.name, "nodes": nodes, "lines": leaves, "gaps": gaps}],
                        self._reptree_germ)
        view.select_node(self.editor_node if self.editor_node != tree.root_id else None)

    # ---- Baum üben (positions-basiert, additiv neben dem normalen Training) ----
    def _build_tree_drill_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        pv = QtWidgets.QVBoxLayout(page)
        pv.setContentsMargins(44, 36, 44, 30)
        pv.setSpacing(20)
        # Kopfzeile wie im Entwurf: »Runde beenden« · Stand · dünner Fortschrittsbalken
        self.drill_top = QtWidgets.QWidget()
        top = QtWidgets.QHBoxLayout(self.drill_top)
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(20)
        self.drill_back_btn = QtWidgets.QPushButton(t("Runde beenden", "End round"))
        self.drill_back_btn.setObjectName("more")
        self.drill_back_btn.clicked.connect(self._go_back)   # zur vorigen Seite
        self.drill_back_btn.setToolTip(t("Taste Escape", "Key Escape"))
        top.addWidget(self.drill_back_btn)
        self.drill_progress_lbl = QtWidgets.QLabel("")
        self.drill_progress_lbl.setObjectName("progresstext")
        self.drill_progress_lbl.setTextFormat(QtCore.Qt.RichText)
        top.addWidget(self.drill_progress_lbl)
        self.drill_progress_bar = ThinProgress()
        self._style_drill_bar()
        top.addWidget(self.drill_progress_bar, 1)
        pv.addWidget(self.drill_top)
        layout = QtWidgets.QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(44)
        pv.addLayout(layout, 1)

        self.tree_drill_board = BoardView(square_size=70)
        self.tree_drill_board.set_preferred_square(70)
        self.tree_drill_board.moveRequested.connect(self._tree_drill_on_move)
        self.drill_panel = BoardPanel(self.tree_drill_board, self.eval_service)
        layout.addWidget(self.drill_panel, 5, QtCore.Qt.AlignTop)

        side = QtWidgets.QVBoxLayout()
        side.setSpacing(24)
        head = QtWidgets.QVBoxLayout()
        head.setSpacing(4)
        self.drill_eyebrow = QtWidgets.QLabel(t("Baum üben", "Train tree"))
        self.drill_eyebrow.setObjectName("drilleyebrow")
        head.addWidget(self.drill_eyebrow)
        side.addLayout(head)
        # Blitz-Anzeige: Uhr + Punktestand (nur im Blitz-Modus sichtbar).
        self.blitz_bar = QtWidgets.QWidget()
        bb = QtWidgets.QHBoxLayout(self.blitz_bar)
        bb.setContentsMargins(0, 0, 0, 0)
        bb.setSpacing(16)
        self.blitz_clock = QtWidgets.QLabel("60")
        self.blitz_clock.setObjectName("bignum")
        self.blitz_score_label = QtWidgets.QLabel(t("Punkte: 0", "Score: 0"))
        self.blitz_score_label.setObjectName("heroT")
        bb.addWidget(self.blitz_clock)
        bb.addWidget(self.blitz_score_label)
        bb.addStretch(1)
        self.blitz_bar.setVisible(False)
        side.addWidget(self.blitz_bar)
        self.blitz_go_btn = QtWidgets.QPushButton(t("▶  Los", "▶  Go"))
        self.blitz_go_btn.setObjectName("primary")
        self.blitz_go_btn.setToolTip(t("Taste Enter", "Key Enter"))
        self.blitz_go_btn.clicked.connect(self._blitz_go)
        self.blitz_go_btn.setVisible(False)
        side.addWidget(self.blitz_go_btn, 0, QtCore.Qt.AlignLeft)
        self.tree_drill_combo = ui_style.Combo()
        self.tree_drill_combo.currentIndexChanged.connect(self._drill_combo_changed)
        side.addWidget(self.tree_drill_combo)
        self.drill_manual_check = QtWidgets.QCheckBox(
            t("Gegnerzüge selbst spielen", "Play the opponent's moves myself"))
        self.drill_manual_check.toggled.connect(self._drill_toggle_manual)
        side.addWidget(self.drill_manual_check)
        # Learn-Modus: neue Stellungen erst MIT Lösung zeigen, dann abfragen.
        self.drill_learn_check = QtWidgets.QCheckBox(
            t("Neue Stellungen erst zeigen (lernen)", "Show new positions first (learn)"))
        self.drill_learn_check.setChecked(True)
        self.drill_learn_check.toggled.connect(self._drill_toggle_learn)
        side.addWidget(self.drill_learn_check)
        self.tree_drill_name = self._plain_label("—")
        self.tree_drill_name.setObjectName("drillname")   # kleiner als ein Seitentitel
        self.tree_drill_name.setWordWrap(True)
        head.addWidget(self.tree_drill_name)
        self.drill_free_head = QtWidgets.QWidget()
        fh = QtWidgets.QVBoxLayout(self.drill_free_head)
        fh.setContentsMargins(0, 0, 0, 0)
        fh.setSpacing(2)
        fh.addWidget(self._lbl("name", t("Frei durchspielen", "Free-play")))
        fh.addWidget(self._lbl("hint", t("Ohne Uhr und ohne Lernplan.", "No clock, no schedule.")))
        self.drill_free_head.setVisible(False)
        self.drill_title = QtWidgets.QLabel(t("Du bist am Zug", "Your move"))
        self.drill_title.setObjectName("drilltitle")
        self.drill_title.setWordWrap(True)
        side.addWidget(self.drill_title)
        # Linien-Kontext: die Züge bis zur aktuellen Stellung (»wo bin ich?«).
        self.tree_drill_line = MoveGrid()
        zug_box = QtWidgets.QFrame()
        zug_box.setObjectName("zugbox")
        zb = QtWidgets.QVBoxLayout(zug_box)
        zb.setContentsMargins(0, 18, 0, 0)
        zb.setSpacing(10)
        zh = QtWidgets.QLabel(t("Zugfolge", "Move list"))
        zh.setObjectName("zugtitle")
        zb.addWidget(zh)
        move_list = CappedScroll(self.tree_drill_line, follow_end=True)
        zb.addWidget(move_list)
        self.drill_zugbox = zug_box
        side.addWidget(zug_box)
        # »Idee zu dieser Stellung«: Kommentar des vorgesehenen Zuges (falls vorhanden).
        self.tree_drill_note = self._plain_label("")
        self.tree_drill_note.setObjectName("note")
        self.tree_drill_note.setWordWrap(True)
        self.tree_drill_note.setVisible(False)
        side.addWidget(self.tree_drill_note)
        self.tree_drill_status = _FitLabel("")       # PlainText + Umbruch + mitwachsende Mindesthöhe
        self.tree_drill_status.setObjectName("drillhint")
        side.addWidget(self.tree_drill_status)
        # Bleibende Feedback-Zeile (überdauert den Wechsel zur nächsten Stellung):
        # zeigt nach jeder Antwort, wann die Stellung wieder fällig wird.
        self.tree_drill_feedback = self._plain_label("")
        self.tree_drill_feedback.setObjectName("hint")
        self.tree_drill_feedback.setWordWrap(True)
        side.addWidget(self.tree_drill_feedback)

        # Sitzungs-Abschluss-Kärtchen: erscheint, wenn die Runde leer läuft.
        self.drill_summary = QtWidgets.QFrame()
        self.drill_summary.setObjectName("hero")
        self.drill_summary.setVisible(False)
        sm = QtWidgets.QVBoxLayout(self.drill_summary)
        sm.setSpacing(10)
        self.drill_summary_title = QtWidgets.QLabel(t("Geschafft! 🎉", "Done! 🎉"))
        self.drill_summary_title.setObjectName("heroT")
        self.drill_summary_stats = self._plain_label("")
        self.drill_summary_stats.setWordWrap(True)
        self.drill_summary_next = self._plain_label("")
        self.drill_summary_next.setObjectName("hint")
        self.drill_summary_next.setWordWrap(True)
        sm.addWidget(self.drill_summary_title)
        sm.addWidget(self.drill_summary_stats)
        sm.addWidget(self.drill_summary_next)
        sm_btns = QtWidgets.QHBoxLayout()
        self.drill_summary_primary = QtWidgets.QPushButton("")
        self.drill_summary_primary.setObjectName("primary")
        self.drill_summary_primary.clicked.connect(lambda: self._drill_summary_primary_action())
        self.drill_summary_home = QtWidgets.QPushButton(t("‹  Zurück zum Start", "‹  Back to home"))
        self.drill_summary_home.setObjectName("more")
        self.drill_summary_home.clicked.connect(lambda: self._open_home())
        sm_btns.addWidget(self.drill_summary_primary)
        sm_btns.addWidget(self.drill_summary_home)
        sm_btns.addStretch(1)
        sm.addLayout(sm_btns)
        side.addWidget(self.drill_summary)

        # »Weiter«: nach einem richtigen Zug MIT Idee bleibt die Stellung samt Idee stehen,
        # bis man weiterklickt (Achim 2026-12-08) — sonst stand die Idee unter der
        # nächsten, fremden Stellung.
        self.drill_next_btn = QtWidgets.QPushButton(t("Weiter  ▶", "Continue  ▶"))
        self.drill_next_btn.setObjectName("primary")
        self.drill_next_btn.setToolTip(t("Leertaste oder Enter", "Space or Enter"))
        self.drill_next_btn.clicked.connect(self._drill_continue)
        self.drill_next_btn.setVisible(False)
        side.addWidget(self.drill_next_btn, 0, QtCore.Qt.AlignLeft)

        self.drill_action_row = QtWidgets.QWidget()
        btns = QtWidgets.QHBoxLayout(self.drill_action_row)
        btns.setContentsMargins(0, 0, 0, 0)
        sol = QtWidgets.QPushButton(t("Lösung zeigen", "Show solution"))
        sol.clicked.connect(self._tree_drill_solution)
        self.drill_solution_btn = sol          # im Blitz ausgeblendet (würde den Zug verraten)
        again = QtWidgets.QPushButton(t("Neu", "Restart"))
        again.clicked.connect(self._tree_drill_restart)
        btns.addWidget(sol)
        btns.addWidget(again)
        btns.addStretch(1)
        side.addWidget(self.drill_action_row)
        side.addStretch(1)


        # Tasten beim Üben (nur auf dieser Seite): Lösung zeigen = Anfangsbuchstabe in
        # der Oberflächensprache (DE »L«ösung, EN »S«how solution; der Sprachwechsel baut
        # die Seite neu, die Taste wechselt mit), Enter = Blitz »Los«.
        sol_key = self.drill_solution_key()
        sol.setToolTip(t(f"Taste {sol_key}", f"Key {sol_key}"))
        for keys, slot in ((sol_key, self._tree_drill_solution),
                           ("Return", self._drill_enter_key), ("Enter", self._drill_enter_key),
                           ("Space", self._drill_continue)):
            self._page_shortcut(page, keys, slot)
        self._page_shortcut(page, "Escape", self._go_back)

        # Reihenfolge wie im Entwurf: Kopf · Titel + Hinweis · Knöpfe · Zugfolge · Häkchen
        while side.count():
            side.takeAt(0)
        for w in (self.blitz_bar, self.blitz_go_btn, self.tree_drill_combo, self.drill_title,
                  self.tree_drill_status, self.tree_drill_note, self.drill_next_btn,
                  self.drill_action_row, self.tree_drill_feedback, self.drill_summary,
                  self.drill_zugbox, self.drill_manual_check, self.drill_learn_check):
            side.addWidget(w, 0, QtCore.Qt.AlignLeft if w in (self.blitz_go_btn, self.drill_next_btn) else QtCore.Qt.Alignment())
        side.insertLayout(0, head)
        side.insertWidget(0, self.drill_free_head)
        side.addStretch(1)
        column = QtWidgets.QWidget()              # ganze Spalte rollt, statt das Fenster zu dehnen
        column.setLayout(side)
        side.setContentsMargins(0, 0, 0, 0)
        self.drill_column = CappedScroll(column, min_height=320)
        self.drill_column.shrink_first = move_list
        layout.addWidget(self.drill_column, 4)
        return page

    def _page_shortcut(self, page: QtWidgets.QWidget, keys, slot) -> None:
        """Tastenkürzel einer Seite, das im GANZEN Fenster gilt, solange die Seite sichtbar ist.

        Auf dem Mac holen Knöpfe und das Brett beim Klicken keinen Tastaturfokus — er bleibt
        in der Seitenleiste. Ein seitengebundenes Kürzel (WidgetWithChildren) feuerte dort
        nie (Red-Team 2026-12-05). WindowShortcut am Seiten-Widget ist nur aktiv, solange die
        Seite im Stapel sichtbar ist; beim Neuaufbau (Sprachwechsel) verschwindet es mit ihr.
        In Textfeldern bleibt die Taste beim Textfeld (Buchstaben tippen, ⌘Z im Text)."""
        sc = QtGui.QShortcut(QtGui.QKeySequence(keys), page)
        sc.setContext(QtCore.Qt.WindowShortcut)

        def fire() -> None:
            if not page.isVisible():
                return
            fw = QtWidgets.QApplication.focusWidget()
            if isinstance(fw, (QtWidgets.QLineEdit, QtWidgets.QTextEdit, QtWidgets.QPlainTextEdit)) \
                    and not fw.isReadOnly():
                return
            slot()
        sc.activated.connect(fire)

    @staticmethod
    def drill_solution_key() -> str:
        """Taste für »Lösung zeigen« in der aktuellen Sprache."""
        return t("L", "S")

    def _drill_enter_key(self) -> None:
        """Enter beim Üben: Blitz starten (»Los«). Neue Stellungen werden nicht mehr
        per Knopf/Enter abgehakt, sondern durch Nachspielen des gezeigten Zuges."""
        if self._blitz and self._blitz_waiting:
            self._blitz_go()
        else:
            self._drill_continue()

    def _drill_continue(self) -> None:
        """»Weiter« nach einer gelesenen Idee (Knopf, Leertaste, Enter)."""
        if not self.drill_next_btn.isHidden() and getattr(self, "_drill_pause_go", None):
            self._drill_pause_go()

    def _open_tree_drill(self) -> None:
        """Menü-Einstieg „Bäume üben": einen Baum wählen und drillen."""
        tree = self._drill_tree or self.editor_tree
        # Von einer anderen Seite zurück zur noch laufenden freien Linie: nur die Seite zeigen,
        # nicht von vorn beginnen (Klick auf der Übungsseite selbst verhält sich wie bisher).
        # Wurde die Eröffnung inzwischen im Editor geändert, gilt die alte Linie nicht mehr.
        from opening_trainer.tree_session import _tree_signature
        tr0 = self._tree_trainer
        if (self.stack.currentIndex() != 10 and tree is not None and tree is self._drill_tree
                and not self._blitz and not self._blitz_ended and not self._due_session
                and tr0 is not None and tr0.tree is tree
                and self.tree_store.trees.get(tree.id) is tree
                # VOR is_finished(): die aktuelle Stellung kann im Editor gelöscht worden sein.
                and getattr(self, "_free_tree_sig", None) == _tree_signature(tree)
                and not tr0.is_finished() and len(tr0.board.move_stack) > 0):
            self.stack.setCurrentIndex(10)
            self._update_nav_active(10)
            return
        if tree is None or tree.id not in self.tree_store.trees:
            trees = self.tree_store.all()
            tree = None
            if len(trees) == 1:
                tree = trees[0]
            elif trees:                       # nicht still einen Baum wählen: du suchst ihn aus
                from opening_trainer.opening_id import eco_sort_key
                entries = [(self._tname_unique(tr) or t("(ohne Namen)", "(unnamed)"), tr) for tr in trees]
                entries.sort(key=lambda e: eco_sort_key(e[0]))   # wie die Liste auf der Seite
                seen: dict = {}
                names = []
                for label, _tr in entries:       # gleiche Beschriftungen unterscheiden: » (2)«, » (3)«
                    seen[label] = seen.get(label, 0) + 1
                    names.append(label if seen[label] == 1 else f"{label} ({seen[label]})")
                pick, ok = QtWidgets.QInputDialog.getItem(
                    self, t("Frei durchspielen", "Free play"),
                    t("Welche Eröffnung möchtest du durchspielen?", "Which opening do you want to play through?"),
                    names, 0, False)
                if not ok:
                    return
                tree = entries[names.index(pick)][1]
        if tree is None:
            QtWidgets.QMessageBox.information(
                self, t("Keine Bäume", "No trees"),
                t("Lege zuerst im Repertoire-Editor (⌘E) einen Baum an.",
                  "Create a tree in the repertoire editor (⌘E) first."))
            return
        self._start_tree_drill(tree)

    def _start_tree_drill(self, tree=None) -> None:
        self._drill_idea = ""                     # Idee einer früheren Übung nicht mitnehmen
        self._drill_pause_token = None
        self.drill_next_btn.setVisible(False)
        tree = tree if tree is not None else (self._drill_tree or self.editor_tree)
        if tree is None:
            return
        self._blitz_stop()                         # falls vorher ein Blitz lief
        self._hide_session_summary()               # falls das Abschluss-Kärtchen noch stand
        self._due_session = False
        self._update_nav_active(self.stack.currentIndex())   # Leiste: richtige Übung markieren
        self._drill_learn_active = False           # Lern-Modus einer Tagessitzung nicht mitschleppen (sonst Brett taub)
        self._drill_manual = self.drill_manual_check.isChecked()  # Häkchen ist maßgeblich (Tagessitzung setzte es intern auf False)
        self.tree_drill_feedback.setText("")
        self._set_drill_mode(t("BAUM ÜBEN", "TRAIN TREE"))
        self.tree_drill_combo.setVisible(True)
        self.drill_manual_check.setVisible(True)
        self.drill_learn_check.setVisible(False)   # Learn-Modus nur in der Tagessitzung
        self._drill_tree = tree
        self._drill_refresh_combo()
        self.tree_drill_name.setText(self._tname_unique(tree))
        self.stack.setCurrentIndex(10)
        if tree.side not in ("white", "black"):
            self._tree_trainer = None
            self.tree_drill_board.set_board(chess.Board())
            self._drill_tone("", t("Farbe fehlt", "No colour set"))
            self.tree_drill_status.setText(t(
                "Diesem Baum fehlt die Seite. Setz sie im Editor auf Weiß oder Schwarz.",
                "This tree has no side yet. Set it to White or Black in the editor."))
            self._drill_update_context()        # leert Zugfolge + Idee der vorigen Eröffnung
            self._drill_sync_eval()             # Balken passend, »Lösung zeigen« grau
            return
        from opening_trainer.position_training import PositionTrainer
        side = chess.WHITE if tree.side == "white" else chess.BLACK
        # Gegner wählt an Verzweigungen zufällig -> über mehrere Durchläufe werden
        # ALLE vorbereiteten Äste geübt. Im manuellen Modus spielt der Nutzer Weiß selbst.
        from opening_trainer.tree_session import _tree_signature
        self._free_tree_sig = _tree_signature(tree)     # siehe _open_tree_drill
        self._tree_trainer = PositionTrainer(
            tree, side, opponent_pick=random.choice, auto_opponent=not self._drill_manual,
            **self._transposition_book(side))
        self._tree_drill_wrong = False
        self._tree_wrong_played_san = None
        self._tree_wrong_logged = False
        self.tree_drill_board.train_color = side
        self.tree_drill_board.edit_mode = self._drill_manual   # manuell: beide Farben ziehbar
        self.tree_drill_board.reset_user_flip()                # neue Linie: eigene Seite unten
        self._tree_drill_present()

    def _drill_toggle_manual(self, checked: bool) -> None:
        self._drill_manual = checked
        if self._drill_tree is not None:
            self._start_tree_drill(self._drill_tree)

    def _drill_refresh_combo(self) -> None:
        self.tree_drill_combo.blockSignals(True)
        self.tree_drill_combo.clear()
        from opening_trainer.opening_id import eco_sort_key
        entries = [(self._tname_unique(tr) or t("(ohne Namen)", "(unnamed)"), tr.id)
                   for tr in self.tree_store.all()]
        entries.sort(key=lambda e: eco_sort_key(e[0]))      # aufsteigend nach ECO-Code
        for label, tid in entries:
            self.tree_drill_combo.addItem(label, tid)
        if self._drill_tree is not None:
            idx = self.tree_drill_combo.findData(self._drill_tree.id)
            if idx >= 0:
                self.tree_drill_combo.setCurrentIndex(idx)
        self.tree_drill_combo.blockSignals(False)

    def _drill_combo_changed(self, _index: int) -> None:
        tid = self.tree_drill_combo.currentData()
        tree = self.tree_store.get(tid) if tid else None
        if tree is not None and (self._drill_tree is None or tree.id != self._drill_tree.id):
            self._start_tree_drill(tree)

    # ---- „Heute fällig": Übersicht + stellungs-basierte Tagessitzung ----
    def _build_due_overview_page(self) -> QtWidgets.QWidget:
        """»Heute fällig«, wie die frühere Startseite (Achim 2026-12-16): oben Tageszahl und Knöpfe,
        daneben die nächste Stellung; darunter die größten fälligen Eröffnungen und »Dein Repertoire«.
        »Alle Eröffnungen zeigen« wechselt zur vollständigen Liste."""
        page = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(page)
        root.setContentsMargins(44, 36, 44, 24)
        root.setSpacing(0)
        self.due_hero = QtWidgets.QWidget()
        hero = QtWidgets.QHBoxLayout(self.due_hero)
        hero.setContentsMargins(0, 0, 0, 0)
        hero.setSpacing(48)
        col = QtWidgets.QVBoxLayout()
        col.setSpacing(0)
        col.addSpacing(68)                  # Text beginnt unterhalb der Brett-Oberkante
        self.home_headline = fonts.Headline("befundsatz")
        self.home_headline.setObjectName("bighead")
        col.addWidget(self.home_headline)
        col.addSpacing(24)
        self.home_forecast = self._plain_label("")
        self.home_forecast.setObjectName("lead")
        self.home_forecast.setWordWrap(True)
        col.addWidget(self.home_forecast)
        col.addSpacing(26)
        btns = QtWidgets.QHBoxLayout()
        btns.setSpacing(12)
        self.due_overview_all_btn = QtWidgets.QPushButton(t("Heute üben", "Train today"))
        self.due_overview_all_btn.setObjectName("primary")
        self.due_overview_all_btn.setMinimumHeight(48)
        # Lambda: das clicked(bool)-Argument NICHT an _start_due_session durchreichen.
        self.due_overview_all_btn.clicked.connect(lambda: self._start_due_session())
        self.home_due_btn = self.due_overview_all_btn
        btns.addWidget(self.due_overview_all_btn)
        # Schwächen + Blitz: je in einem Behälter, damit sie einzeln ein- und ausgeblendet werden.
        self.home_weak = QtWidgets.QWidget()
        wl = QtWidgets.QHBoxLayout(self.home_weak)
        wl.setContentsMargins(0, 0, 0, 0)
        self.home_weak_btn = QtWidgets.QPushButton(t("Schwächen üben", "Drill weak spots"))
        self.home_weak_btn.setObjectName("more")
        self.home_weak_btn.setMinimumHeight(48)
        self.home_weak_btn.clicked.connect(self._start_weak_session)
        wl.addWidget(self.home_weak_btn)
        btns.addWidget(self.home_weak)
        self.home_blitz = QtWidgets.QWidget()
        bl = QtWidgets.QHBoxLayout(self.home_blitz)
        bl.setContentsMargins(0, 0, 0, 0)
        self.home_blitz_btn = QtWidgets.QPushButton(t("Blitz starten", "Start blitz"))
        self.home_blitz_btn.setObjectName("more")
        self.home_blitz_btn.setMinimumHeight(48)
        self.home_blitz_btn.clicked.connect(self._start_blitz_session)
        bl.addWidget(self.home_blitz_btn)
        btns.addWidget(self.home_blitz)
        btns.addStretch(1)
        col.addLayout(btns)
        col.addSpacing(14)
        self.home_weak_label = self._plain_label("")
        self.home_weak_label.setObjectName("cardL")
        self.home_weak_label.setWordWrap(True)
        col.addWidget(self.home_weak_label)
        col.addStretch(1)
        hero.addLayout(col, 1)
        self.home_board_box = QtWidgets.QWidget()
        bx = QtWidgets.QVBoxLayout(self.home_board_box)
        bx.setContentsMargins(0, 0, 0, 0)
        bx.setSpacing(10)
        self.home_board = BoardView(square_size=42, margin=0)
        self.home_board.set_preferred_square(42)
        self.home_board.setFixedSize(42 * 8, 42 * 8)
        self.home_board.set_rounded(True)
        bx.addWidget(self.home_board)
        self.home_board_cap = QtWidgets.QLabel("")
        self.home_board_cap.setObjectName("hint")
        self.home_board_cap.setWordWrap(True)
        bx.addWidget(self.home_board_cap)
        bx.addStretch(1)
        self.home_board_box.setFixedWidth(42 * 8)
        hero.addWidget(self.home_board_box, 0, QtCore.Qt.AlignTop)
        root.addWidget(self.due_hero)
        root.addSpacing(30)
        columns = QtWidgets.QHBoxLayout()
        columns.setSpacing(48)
        root.addLayout(columns, 1)
        self.due_short = QtWidgets.QWidget()
        self.due_short.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Ignored)
        short = QtWidgets.QVBoxLayout(self.due_short)
        short.setContentsMargins(0, 0, 0, 0)
        short.setSpacing(0)
        lh = QtWidgets.QHBoxLayout()
        h2 = QtWidgets.QLabel(t("Heute fällig", "Due today"))
        h2.setObjectName("h2")
        lh.addWidget(h2)
        lh.addStretch(1)
        self.home_all_btn = QtWidgets.QPushButton("")
        self.home_all_btn.setObjectName("tlink")
        self.home_all_btn.setCursor(QtCore.Qt.PointingHandCursor)
        self.home_all_btn.clicked.connect(lambda: self._set_due_full(True))
        lh.addWidget(self.home_all_btn)
        short.addLayout(lh)
        self.home_rows = QtWidgets.QVBoxLayout()
        self.home_rows.setSpacing(0)
        short.addLayout(self.home_rows)
        short.addStretch(1)
        columns.addWidget(self.due_short, 1)
        self._home_due_rows: list = []
        self._home_fit_n = -1
        self._due_full = False
        self.due_full = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(self.due_full)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)
        back = QtWidgets.QPushButton(t("‹ Zurück zur Übersicht", "‹ Back to the overview"))
        back.setObjectName("linkbtn")
        back.setCursor(QtCore.Qt.PointingHandCursor)
        back.clicked.connect(lambda: self._set_due_full(False))
        outer.addWidget(back, 0, QtCore.Qt.AlignLeft)
        self.due_overview_forecast = self._plain_label("")
        self.due_overview_forecast.setObjectName("hint")
        self.due_overview_forecast.setTextFormat(QtCore.Qt.RichText)
        outer.addWidget(self.due_overview_forecast)
        self.due_rules_toggle = QtWidgets.QPushButton(t("▸ So wird gezählt", "▸ How this is counted"))
        self.due_rules_toggle.setObjectName("linkbtn")
        self.due_rules_toggle.setCursor(QtCore.Qt.PointingHandCursor)
        outer.addWidget(self.due_rules_toggle, 0, QtCore.Qt.AlignLeft)
        self.due_overview_rules = self._plain_label("")      # wie die Zahlen zustande kommen
        self.due_overview_rules.setObjectName("rowsub")
        self.due_overview_rules.setWordWrap(True)
        self.due_overview_rules.setVisible(False)
        outer.addWidget(self.due_overview_rules)

        def _toggle_rules() -> None:
            on = not self.due_overview_rules.isVisible()
            self.due_overview_rules.setVisible(on)
            self.due_rules_toggle.setText(t("▾ So wird gezählt", "▾ How this is counted") if on
                                          else t("▸ So wird gezählt", "▸ How this is counted"))
        self.due_rules_toggle.clicked.connect(_toggle_rules)
        # Kopfzeile der Tabelle
        self.due_table_head = QtWidgets.QWidget()
        hl = QtWidgets.QHBoxLayout(self.due_table_head)
        hl.setContentsMargins(8, 0, 8, 4)
        self.due_count_lbl = QtWidgets.QLabel("")
        self.due_count_lbl.setObjectName("hint")
        hl.addWidget(self.due_count_lbl, 1)
        for text, width in ((t("Farbe", "Colour"), self._DUE_COL_COLOUR), (t("Fällig", "Due"), self._DUE_COL_DUE),
                            ("", self._DUE_COL_BTN)):
            h = QtWidgets.QLabel(text)
            h.setObjectName("hint")
            h.setFixedWidth(width)
            if text == t("Fällig", "Due"):
                h.setAlignment(QtCore.Qt.AlignRight)
                h.setContentsMargins(0, 0, 18, 0)
            hl.addWidget(h)
        outer.addWidget(self.due_table_head)
        self.due_overview_list = QtWidgets.QListWidget()
        self.due_overview_list.setObjectName("plainlist")
        self.due_overview_list.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.due_overview_list.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        outer.addWidget(self.due_overview_list, 1)
        columns.addWidget(self.due_full, 1)
        self.due_full.setVisible(False)
        self.home_stats = QtWidgets.QWidget()
        right = QtWidgets.QVBoxLayout(self.home_stats)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        h3 = QtWidgets.QLabel(t("Dein Repertoire", "Your repertoire"))
        h3.setObjectName("h2")
        h3.setMinimumHeight(34)
        right.addWidget(h3)
        right.addSpacing(6)
        self.home_mastery = MasteryBar(height=22)
        self.home_mastery.setMinimumWidth(120)
        right.addWidget(self.home_mastery)
        right.addSpacing(14)
        self._home_mastery_labels = []
        for dot, caption in (("#779556", t("sitzen", "solid")), ("#d8a657", t("wackeln", "shaky")),
                             ("#c9ced6", t("sind neu", "are new"))):
            line = QtWidgets.QHBoxLayout()
            line.setSpacing(8)
            n = QtWidgets.QLabel("0")
            n.setObjectName("trcount")
            n.setMinimumHeight(30)
            n.setMinimumWidth(40)
            n.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            line.addWidget(n)
            d = QtWidgets.QLabel("●")
            d.setStyleSheet(f"color: {dot}; background: transparent;")
            line.addWidget(d)
            line.addWidget(QtWidgets.QLabel(caption), 1)
            right.addLayout(line)
            self._home_mastery_labels.append(n)
        right.addSpacing(10)
        self.home_rep_note = QtWidgets.QLabel("")
        self.home_rep_note.setObjectName("cardL")
        self.home_rep_note.setWordWrap(True)
        right.addWidget(self.home_rep_note)
        self._home_stat_labels = [QtWidgets.QLabel("0") for _ in range(3)]   # Kennzahlen (unsichtbar, für Tests/Texte)
        right.addStretch(1)
        self.home_stats.setFixedWidth(42 * 8)
        columns.addWidget(self.home_stats, 0, QtCore.Qt.AlignTop)
        self._page_shortcut(page, "Return", self._due_return_key)
        self._due_page = page
        page.installEventFilter(self)
        return page

    def _due_return_key(self) -> None:
        """Eingabetaste auf »Heute fällig«: ein mit der Tastatur gewählter Knopf (z. B. »Üben« einer
        Zeile) gilt, sonst startet die ganze Runde."""
        focused = QtWidgets.QApplication.focusWidget()
        if isinstance(focused, QtWidgets.QAbstractButton) and self._due_page.isAncestorOf(focused):
            focused.click()
        else:
            self.due_overview_all_btn.click()          # gesperrt -> Qt tut nichts

    def _set_due_full(self, full: bool) -> None:
        self._due_full = full
        # Erst ausblenden, dann einblenden: sonst verlangt die Seite kurz alles nebeneinander
        # und das Fenster wird breiter (und bleibt es).
        parts = [(self.due_full, full), (self.due_short, not full), (self.due_hero, not full),
                 (self.home_stats, not full and bool(self.tree_store.all()))]
        for widget, show in sorted(parts, key=lambda p: p[1]):
            widget.setVisible(show)
        if full:                                 # Zeilenbreiten hängen von der jetzt sichtbaren Liste ab
            self._refresh_due_overview_now()
        else:
            QtCore.QTimer.singleShot(0, self._fit_home_rows)

    def eventFilter(self, obj, event):  # noqa: N802 — Qt-Name
        if obj is getattr(self, "_due_page", None) and event.type() in (QtCore.QEvent.Resize, QtCore.QEvent.Show):
            QtCore.QTimer.singleShot(0, self._fit_home_rows)
        return super().eventFilter(obj, event)

    def _fit_home_rows(self) -> None:
        n = self._home_row_count(len(self._home_due_rows))
        if n != self._home_fit_n:
            self._render_home_rows()

    def _home_row_count(self, total: int) -> int:
        """So viele Zeilen, wie bis zur Unterkante passen — nie eine angeschnittene."""
        if not self.due_short.isVisible():
            return min(total, 6)
        room = self.due_short.height() - 40 - 40          # Überschrift, Tabellenkopf
        return max(min(total, 1), min(total, room // 49))

    def _render_home_rows(self) -> None:
        rows = self._home_due_rows
        while self.home_rows.count():
            it = self.home_rows.takeAt(0)
            if it.widget() is not None:
                it.widget().hide()
                it.widget().deleteLater()
        n = self._home_fit_n = self._home_row_count(len(rows))
        if not rows:
            text = (t("Nichts fällig — schau morgen wieder vorbei.", "Nothing due — come back tomorrow.")
                    if self.tree_store.all() else
                    t("Noch kein Repertoire — lade eine PGN-Datei unter Einstellungen → Geladene Dateien.",
                      "No repertoire yet — load a PGN file under Settings → Loaded files."))
            lab = self._plain_label(text)
            lab.setObjectName("hint")
            lab.setWordWrap(True)
            self.home_rows.addWidget(lab)
            return
        head = QtWidgets.QWidget()
        hl = QtWidgets.QHBoxLayout(head)
        hl.setContentsMargins(0, 10, 9, 6)
        hl.setSpacing(8)
        head.setMinimumHeight(40)
        for text, width, align in ((t("Eröffnung", "Opening"), 0, QtCore.Qt.AlignLeft),
                                   (t("Farbe", "Colour"), 72, QtCore.Qt.AlignLeft),
                                   (t("Fällig", "Due"), 48, QtCore.Qt.AlignRight)):
            lab = QtWidgets.QLabel(text)
            lab.setObjectName("thead")
            lab.setMinimumHeight(22)
            if width:
                lab.setFixedWidth(width)
            lab.setAlignment(align | QtCore.Qt.AlignVCenter)
            hl.addWidget(lab, 0 if width else 1)
        hl.addSpacing(64)
        self.home_rows.addWidget(head)
        muted = UI_THEMES[getattr(self, "_ui_theme", "light")]["muted"]
        for r in rows[:n]:
            tree = r["tree"]
            row = QtWidgets.QFrame()
            row.setObjectName("trow")
            rl = QtWidgets.QHBoxLayout(row)
            rl.setContentsMargins(0, 6, 0, 6)
            rl.setSpacing(8)
            found = re.match(r"^([A-E]\d\d) · (.*)$", self._tname(tree))
            name = (NameCodeLabel(found.group(2), found.group(1), muted) if found
                    else NameCodeLabel(self._tname(tree), "", muted))
            name.setObjectName("trname")
            rl.addWidget(name, 1)
            colour = QtWidgets.QLabel(t("Weiß", "White") if tree.side == "white" else t("Schwarz", "Black"))
            colour.setFixedWidth(72)
            rl.addWidget(colour)
            now = r["due"] + r["recall"]
            count = QtWidgets.QLabel(str(now) if now else t(f"{r['new']} neu", f"{r['new']} new"))
            count.setObjectName("trcount")
            count.setFixedWidth(48)
            count.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            rl.addWidget(count)
            go = QtWidgets.QPushButton(t("Üben", "Train"))
            go.setObjectName("linkbtn")
            go.setCursor(QtCore.Qt.PointingHandCursor)
            go.setFixedSize(64, 28)
            go.clicked.connect(lambda _c=False, tr=tree: self._start_due_session(only_tree=tr))
            rl.addWidget(go)
            row.setFixedHeight(49)
            self.home_rows.addWidget(row)

    _DUE_COL_COLOUR = 80
    _DUE_COL_DUE = 70
    _DUE_COL_BTN = 70

    def _due_line_texts(self, rows: list) -> dict:
        """Baum-ID → Zugfolge-Zeile für Zeilen, deren Titel mehrfach vorkommt."""
        from opening_trainer.catalog import line_labels
        from opening_trainer.comments import clean_chapter_name
        from opening_trainer.tree_session import tree_mainline_uci
        groups: dict = {}
        for r in rows:
            groups.setdefault(self._tname(r["tree"]), []).append(r["tree"])
        texts: dict = {}
        for trees in groups.values():
            if len(trees) > 1:
                labels = line_labels([(tree_mainline_uci(tr), tr.start_fen,
                                       clean_chapter_name(tr.name) or tr.name) for tr in trees])
                texts.update({tr.id: lbl for tr, lbl in zip(trees, labels)})
        return texts

    def _round_counts(self, only_tree=None, allowance=None, owned=None) -> tuple[int, int, int]:
        """(fällig, neu, nochmal) — genau das, was der zugehörige Knopf abfragt."""
        from opening_trainer.tree_session import count_due_new
        if only_tree is not None and owned is None:
            owned = self._owned_epds()
        items = self._due_items(only_tree=only_tree, allowance=allowance, owned=owned)
        due, new = count_due_new(items, self.position_schedule)
        recall = self._pending_recall_items(only_tree, skip=items, owned=owned)
        return due, new, len(recall)

    @staticmethod
    def _round_text(due: int, new: int, recall: int) -> str:
        parts = []
        if due:
            parts.append(t(f"{due} fällig", f"{due} due"))
        if new:
            parts.append(t(f"{new} neu", f"{new} new"))
        if recall:
            parts.append(t(f"{recall} nochmal", f"{recall} again"))
        return " + ".join(parts)

    def _due_heading(self, text: str) -> None:
        label = self._plain_label(text)
        label.setObjectName("rowsub")
        label.setContentsMargins(8, 12, 8, 6)
        item = QtWidgets.QListWidgetItem()
        item.setFlags(QtCore.Qt.NoItemFlags)
        item.setSizeHint(QtCore.QSize(200, 44))
        self.due_overview_list.addItem(item)
        self.due_overview_list.setItemWidget(item, label)

    def _due_overview_row(self, r: dict, line: str | None = None) -> QtWidgets.QWidget:
        """Eine Tabellenzeile: Name (fett) + ECO-Code, Zugfolge darunter | Farbe | Fällig | Üben."""
        w = QtWidgets.QWidget()
        lay = QtWidgets.QHBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(0)
        full = self._tname(r["tree"]) or t("(ohne Namen)", "(unnamed)")
        name_txt, code = full, ""
        if len(full) > 6 and full[3:6] == " · ":
            code, name_txt = full.split(" · ", 1)
        muted = UI_THEMES[getattr(self, "_ui_theme", "light")]["muted"]
        name = NameCodeLabel(name_txt, code, muted)
        name.setObjectName("duename")
        title_row = QtWidgets.QHBoxLayout()
        title_row.addWidget(name, 1)
        title_box = QtWidgets.QVBoxLayout()
        title_box.setSpacing(2)
        title_box.addLayout(title_row)
        moves = line or self._chapter_moves_text(r["tree"], max_plies=12)
        if moves:                       # Zugfolge in eigener Zeile: unterscheidet gleiche ECO-Titel
            mv = self._plain_label(moves)
            mv.setObjectName("rowsub")
            mv.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
            title_box.addWidget(mv)
        colour = QtWidgets.QLabel(t("Weiß", "White") if r["tree"].side == "white" else t("Schwarz", "Black"))
        colour.setFixedWidth(self._DUE_COL_COLOUR)
        # Fällig-Spalte: Zahl der fälligen Stellungen; Neues/Nochmal klein darunter (nie »0 fällig«)
        due_box = QtWidgets.QVBoxLayout()
        due_box.setSpacing(0)
        due = QtWidgets.QLabel(str(r["due"]) if r["due"] else "–")
        due.setObjectName("duenum" if r["due"] else "rowsub")
        due.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        due_box.addWidget(due)
        rest = []
        if r["new"]:
            rest.append(t(f"{r['new']} neu", f"{r['new']} new"))
        if r["recall"]:
            rest.append(t(f"{r['recall']} nochmal", f"{r['recall']} again"))
        counts = QtWidgets.QLabel("  ·  ".join(rest))
        counts.setObjectName("rowsub")
        counts.setAlignment(QtCore.Qt.AlignRight)
        if rest:
            due_box.addWidget(counts)
        due_wrap = QtWidgets.QWidget()
        due_wrap.setFixedWidth(self._DUE_COL_DUE)
        due_wrap.setLayout(due_box)
        due_box.setContentsMargins(0, 0, 18, 0)
        btn = QtWidgets.QPushButton(t("Üben", "Train"))
        btn.setObjectName("linkbtn")
        btn.setCursor(QtCore.Qt.PointingHandCursor)
        btn.setFixedWidth(self._DUE_COL_BTN)
        btn.setStyleSheet("text-align: right;")
        btn.setEnabled((r["due"] + r["new"] + r["recall"]) > 0)
        btn.clicked.connect(lambda _=False, tr=r["tree"]: self._start_due_session(only_tree=tr))
        lay.addLayout(title_box, 1)
        lay.addWidget(colour, 0, QtCore.Qt.AlignVCenter)
        lay.addWidget(due_wrap, 0, QtCore.Qt.AlignVCenter)
        lay.addWidget(btn, 0, QtCore.Qt.AlignVCenter)
        return w

    def _open_due_overview(self) -> None:
        self._set_due_full(False)                  # immer mit der Übersicht beginnen
        self._show_refreshed(11, self._refresh_due_overview)

    def _refresh_due_overview(self) -> None:
        with self._forecast_once():
            self._refresh_due_overview_now()

    def _refresh_due_overview_now(self) -> None:
        """Übersicht vor dem Üben: Vorschau + Aufschlüsselung pro Eröffnung."""
        from opening_trainer.tree_session import due_breakdown, due_forecast, sort_due_rows
        self._refresh_today_now()
        today = date.today()
        allowance = self._new_allowance()
        rows: list = []
        fc = {"today": 0, "tomorrow": 0, "week": 0, "new": 0}
        for side_name, color in (("white", chess.WHITE), ("black", chess.BLACK)):
            trees = self._trainable_trees(side_name)
            rows += due_breakdown(trees, color, self.position_schedule, today)
            f = due_forecast(trees, color, self.position_schedule, today)
            for k in fc:
                fc[k] += f[k]
        # Zeilenzahlen = Runde des Zeilenknopfs (nicht der Gesamtbestand der Eröffnung).
        owned = self._owned_epds()
        for r in rows:
            r["due"], r["new"], r["recall"] = self._round_counts(r["tree"], allowance, owned)
        rows = sort_due_rows(rows, self._tname)

        due_n, new_n, recall_n = self._round_counts(allowance=allowance)
        total = due_n + new_n + recall_n
        week_cum = fc["today"] + fc["tomorrow"] + fc["week"]   # kumulativ: fällig in 8 Tagen (inkl. heute)
        def _num(x: int) -> str:
            return f"{x:,}".replace(",", "." if t("d", "e") == "d" else ",")
        self.due_overview_forecast.setText(t(
            f"Wiederholungen: <b style='color:{UI_THEMES[self._ui_theme]['text']}'>{_num(fc['today'])}</b> heute, "
            f"{_num(week_cum)} in den nächsten acht Tagen. {_num(fc['new'])} Stellungen noch nie geübt.",
            f"Reviews: <b style='color:{UI_THEMES[self._ui_theme]['text']}'>{_num(fc['today'])}</b> today, "
            f"{_num(week_cum)} in the next eight days. {_num(fc['new'])} positions never trained."))

        from opening_trainer.position_schedule_store import NEW_PER_DAY
        white, black = allowance["white"], allowance["black"]
        rules = []
        if due_n:
            rules.append(t(
                f"Jede fällige Stellung steht in genau einer Zeile — zusammen sind es {due_n}.",
                f"Each due position is in exactly one row — together they make {due_n}."))
        rules.append(self._new_pause_hint() if self._new_paused() else t(
            f"Neu: höchstens {NEW_PER_DAY} je Farbe und Tag, egal in welcher Zeile. "
            f"Heute noch offen: Weiß {white}, Schwarz {black}.",
            f"New: at most {NEW_PER_DAY} per colour per day, whichever row you use. "
            f"Still open today: White {white}, Black {black}."))
        rules.append(t(
            "Gezählt werden Stellungen, nicht Züge: jede Zugfolge beginnt bei Zug 1.",
            "The numbers count positions, not moves: every line starts at move 1."))
        rules.append(t(
            "Was du falsch machst oder vergessen hast, kann fällig bleiben — die Zahl kann beim Üben "
            "also auch steigen.",
            "What you get wrong or had forgotten can stay due — so the number may even go up while you practise."))
        self.due_overview_rules.setText("\n".join(rules))

        # Kurztabelle: die Eröffnungen mit dem meisten Fälligen zuerst (bzw. mit Neuem).
        short = [r for r in rows if r["due"] + r["recall"] + r["new"]]
        self._home_due_rows = sorted(short, key=lambda r: (-(r["due"] + r["recall"]), -r["new"], self._tname(r["tree"])))
        self._render_home_rows()
        _n = len(rows)
        self.home_all_btn.setText(
            t("Eine Eröffnung zeigen", "Show one opening") if _n == 1
            else t(f"Alle {_n} Eröffnungen zeigen", f"Show all {_n} openings"))
        self.home_all_btn.setVisible(bool(rows))
        self.due_overview_all_btn.setToolTip(self._round_text(due_n, new_n, recall_n) if total else "")
        self.due_overview_all_btn.setEnabled(total > 0)
        n_due_rows = sum(1 for r in rows if r.get("due", 0) > 0)
        n_new_rows = sum(1 for r in rows if r.get("new", 0) > 0)
        if n_due_rows:
            self.due_count_lbl.setText(
                n_(n_due_rows, "Eröffnung", "Eröffnungen", "opening", "openings")
                + t(" mit Fälligem", " with due positions"))
        elif n_new_rows:
            self.due_count_lbl.setText(
                n_(n_new_rows, "Eröffnung", "Eröffnungen", "opening", "openings")
                + t(" mit Neuem", " with new positions"))
        else:
            self.due_count_lbl.setText("")
        self.due_table_head.setVisible(bool(rows))
        self.due_rules_toggle.setVisible(bool(rows))

        self.due_overview_list.clear()
        if not rows:
            item = QtWidgets.QListWidgetItem(
                t("Nichts fällig — schau morgen wieder vorbei. 🎉", "Nothing due — come back tomorrow. 🎉")
                if self.tree_store.all() else
                t("Noch kein Repertoire — lade eine PGN-Datei unter Einstellungen → Geladene Dateien.",
                  "No repertoire yet — load a PGN file under Settings → Loaded files."))
            item.setFlags(QtCore.Qt.NoItemFlags)
            self.due_overview_list.addItem(item)
        else:
            # Platz für den vertikalen Scrollbalken lassen -> kein horizontaler Überlauf.
            width = max(self.due_overview_list.viewport().width() - 18, 600)
            lines = self._due_line_texts(rows)
            shown = [r for r in rows if r["due"] + r["recall"]] or rows
            rest_n = len(rows) - len(shown)
            for r in shown:
                row = self._due_overview_row(r, lines.get(r["tree"].id))
                item = QtWidgets.QListWidgetItem()
                # Mindesthöhe, damit der „üben"-Knopf nicht gestaucht wird und sein
                # Text verschwindet (row.sizeHint() ist beim Befüllen noch zu klein).
                item.setSizeHint(QtCore.QSize(width, max(row.sizeHint().height(), 50)))
                self.due_overview_list.addItem(item)
                self.due_overview_list.setItemWidget(item, row)
                self._fit_row(item, row)
            if rest_n:
                self._due_heading(t(
                    f"Die übrigen {rest_n} Eröffnungen haben heute nichts Fälliges.",
                    f"The other {rest_n} openings have nothing due today."))

    def _trainable_trees(self, side_name: str) -> list:
        """Kapitel einer Seite für »Heute fällig« und dessen Zahlen — OHNE Lehrmaterial
        (Musterpartien, Mittelspielpläne, Einführungen …). Diese bleiben im Repertoire-
        Baum sichtbar und lassen sich dort gezielt üben, landen aber nicht im täglichen
        Lernplan. Stellungen, die zugleich in einem echten Eröffnungskapitel stehen,
        bleiben über jenes Kapitel fällig."""
        from opening_trainer.comments import is_instructional
        return [tr for tr in self.tree_store.by_side(side_name) if not is_instructional(tr.name)]

    def _new_allowance(self) -> dict:
        """Wie viele neue Stellungen heute je Farbe noch drankommen dürfen. EIN Limit
        für »Alles üben« und jeden Zeilenknopf (Achim 2026-12-10)."""
        from opening_trainer.position_schedule_store import new_limit_for_backlog
        from opening_trainer.tree_session import build_user_position_index
        today = date.today()
        limit = new_limit_for_backlog(self._due_forecast_all()["today"])
        out = {}
        for side_name, color in (("white", chess.WHITE), ("black", chess.BLACK)):
            index = build_user_position_index(self._trainable_trees(side_name), color)
            out[side_name] = max(0, limit - self.position_schedule.introduced_on(index, today))
        return out

    def _owned_epds(self) -> dict:
        """Baum-ID → Stellungen, die in dessen Zeile zählen (jede nur in EINER Zeile)."""
        from opening_trainer.tree_session import owned_epds
        out: dict = {}
        for side_name, color in (("white", chess.WHITE), ("black", chess.BLACK)):
            out.update(owned_epds(self._trainable_trees(side_name), color))
        return out

    def _due_items(self, only_tree=None, only_side=None, allowance=None, owned=None) -> list:
        """Heute fällige/neue eigene Stellungen — über das ganze Repertoire (beide
        Seiten), oder nur für eine Eröffnung (``only_tree``) bzw. eine Seite
        (``only_side`` = "white"/"black")."""
        from opening_trainer.tree_session import due_drill_items, due_items_for_tree, interleave
        from opening_trainer.position_schedule_store import new_limit_for_backlog
        today = date.today()
        # Großer Rückstau (über beide Seiten): erst festigen, keine neuen Stellungen.
        new_limit = new_limit_for_backlog(self._due_forecast_all()["today"])
        items: list = []
        if only_tree is not None:
            side = chess.WHITE if only_tree.side == "white" else chess.BLACK
            allowance = allowance or self._new_allowance()
            owned = self._owned_epds() if owned is None else owned
            for tree, node_id in due_items_for_tree(only_tree, side, self.position_schedule, today,
                                                    new_limit=allowance[only_tree.side],
                                                    introduced_today=0,
                                                    only=owned.get(only_tree.id)):
                items.append((tree, node_id, side))
            return items
        sides = (("white", chess.WHITE), ("black", chess.BLACK))
        if only_side in ("white", "black"):
            sides = ((only_side, chess.WHITE if only_side == "white" else chess.BLACK),)
        per_side = []
        for side_name, color in sides:
            trees = self._trainable_trees(side_name)
            per_side.append([(tree, node_id, color) for tree, node_id
                             in due_drill_items(trees, color, self.position_schedule, today,
                                                new_limit=new_limit)])
        # Weiß und Schwarz ABWECHSELND (nicht erst alles Weiß): wer nach 15 Minuten
        # aufhört, soll beide Seiten geübt haben (Achim 2026-12-08).
        return interleave(*per_side) if len(per_side) == 2 else per_side[0]

    def _new_paused(self) -> bool:
        """Sind neue Stellungen wegen großen Rückstaus gerade pausiert?"""
        from opening_trainer.position_schedule_store import NEW_PER_DAY, new_limit_for_backlog
        return new_limit_for_backlog(self._due_forecast_all()["today"]) < NEW_PER_DAY

    def _new_pause_hint(self) -> str:
        from opening_trainer.position_schedule_store import NEW_PAUSE_BACKLOG
        return t(f"Neue Stellungen pausieren, bis höchstens {NEW_PAUSE_BACKLOG} fällig sind — erst festigen.",
                 f"New positions are paused until at most {NEW_PAUSE_BACKLOG} are due — consolidate first.")

    # ---- Repertoire-Baum: alle Linien einer Seite als EIN verzweigter Baum ----
    def _build_repertoire_tree_page(self) -> QtWidgets.QWidget:
        from qt_app.ui_blocks import SegCombo
        page = QtWidgets.QWidget()
        top = QtWidgets.QVBoxLayout(page)
        top.setContentsMargins(44, 36, 44, 24)
        top.setSpacing(6)
        top.addWidget(self._lbl("name", t("Repertoire-Baum", "Repertoire tree")))
        self.reptree_hint = QtWidgets.QLabel("")
        self.reptree_hint.setObjectName("hint")
        self.reptree_hint.setWordWrap(True)
        top.addWidget(self.reptree_hint)
        top.addSpacing(10)
        layout = QtWidgets.QHBoxLayout()
        layout.setSpacing(30)
        top.addLayout(layout, 1)

        left = QtWidgets.QVBoxLayout()
        left.setSpacing(6)
        self.reptree_board = BoardView(square_size=58)
        self.reptree_panel = BoardPanel(self.reptree_board, self.eval_service)
        left.addWidget(self.reptree_panel, 0, QtCore.Qt.AlignTop)
        left.addSpacing(8)
        self.reptree_title = ElidedLabel("")
        self.reptree_title.setObjectName("rowname")
        self.reptree_sub = QtWidgets.QLabel("")
        self.reptree_sub.setObjectName("hint")
        left.addWidget(self.reptree_title)
        left.addWidget(self.reptree_sub)
        left.addSpacing(6)
        # EIN anpassbarer Haupt-Button: übt genau das, was markiert ist (ganzes
        # Repertoire / eine Variante / eine Stellung). Immer sinnvoll & aktiv.
        self._reptree_target = ("repertoire", None)
        self.reptree_train_btn = QtWidgets.QPushButton(t("Ganzes Repertoire üben", "Train whole repertoire"))
        self.reptree_train_btn.setObjectName("primary")
        self.reptree_train_btn.clicked.connect(lambda: self._reptree_primary_action())
        self.reptree_gap_btn = QtWidgets.QPushButton(t("⚠  Im Editor ergänzen", "⚠  Add in editor"))
        self.reptree_gap_btn.setObjectName("more")
        self.reptree_gap_btn.setEnabled(False)
        self.reptree_gap_btn.clicked.connect(self._reptree_fill_gap)
        btn_row = QtWidgets.QHBoxLayout()
        btn_row.addWidget(self.reptree_train_btn)
        btn_row.addWidget(self.reptree_gap_btn)
        btn_row.addStretch(1)
        left.addLayout(btn_row)
        left.addStretch(1)
        layout.addLayout(left, 0)

        col = QtWidgets.QVBoxLayout()
        col.setSpacing(10)
        side_row = QtWidgets.QHBoxLayout()
        side_row.setSpacing(14)
        self.reptree_side_combo = SegCombo()
        self.reptree_side_combo.addItem(t("Weiß", "White"), "white")
        self.reptree_side_combo.addItem(t("Schwarz", "Black"), "black")
        self.reptree_side_combo.currentIndexChanged.connect(self._reptree_side_changed)
        # Zweite Auswahl: konkretes Repertoire (»Alles« oder eine Eröffnung).
        self.reptree_family_combo = ui_style.Combo()
        self.reptree_family_combo.currentIndexChanged.connect(lambda _i: self._refresh_repertoire_tree())
        side_row.addWidget(self.reptree_side_combo, 0)
        side_row.addWidget(self.reptree_family_combo, 1)
        col.addLayout(side_row)
        # Zugfolgen »wie im Buch« (eine Zeile pro gerader Strecke, eingerückt nur an
        # Verzweigungen) statt einer Treppe aus Halbzügen — kein seitliches Scrollen.
        from qt_app.move_text import MoveTextView
        self.reptree_tree = MoveTextView()
        self.reptree_tree.groupActivated.connect(self._reptree_group_selected)
        self.reptree_tree.moveActivated.connect(self._reptree_move_selected)
        self.reptree_tree.proposalRequested.connect(lambda pid: self._open_proposals_page(pid))
        self.reptree_tree.trainRequested.connect(self._reptree_train_group)
        col.addWidget(self.reptree_tree, 1)
        # »Ganzes Repertoire üben« auch dann erreichbar, wenn eine Variante vorgewählt ist.
        self.reptree_all_btn = QtWidgets.QPushButton(t("Ganzes Repertoire üben", "Train whole repertoire"))
        self.reptree_all_btn.setObjectName("more")
        self.reptree_all_btn.setEnabled(False)
        self.reptree_all_btn.clicked.connect(lambda: self._reptree_train())
        col.addWidget(self.reptree_all_btn, 0, QtCore.Qt.AlignLeft)

        holder = QtWidgets.QWidget()
        holder.setLayout(col)
        layout.addWidget(holder, 1)
        return page

    @staticmethod
    def _family_of_name(name: str) -> str:
        """Eröffnungs-Familie aus dem Linien-Namen: »B18 · Caro-Kann: Klassisch«
        → »Caro-Kann«. So lassen sich die Bäume zu benannten Repertoires
        gruppieren (= die Auswahl, die der Nutzer erwartet)."""
        f = name or ""
        if "·" in f:
            f = f.split("·", 1)[1]
        if ":" in f:
            f = f.split(":", 1)[0]
        return f.strip() or t("Sonstige", "Other")

    def _tree_family(self, tree) -> str:
        """Repertoire-Familie eines Baums — ZUERST aus den ZÜGEN erkannt
        (kanonisch, reload-stabil, fasst »Sizilianisch Najdorf/Alapin/…« zu
        einem »Sizilianisch« zusammen und behebt Schreibweisen-Dubletten wie
        »Französisch«/»Franzoesisch«). Nur wenn die Züge unbekannt sind, dient
        der (normalisierte) PGN-Name als Rückfall."""
        from opening_trainer.opening_id import identify_opening
        from opening_trainer.tree_session import tree_mainline_uci
        detected = identify_opening(tree_mainline_uci(tree))
        if detected:
            return detected
        raw = (tree.name or "").strip()
        return self._family_of_name(raw) if raw else t("Sonstige", "Other")

    def _collect_damaged_files(self) -> list[str]:
        """Dateinamen der Speicher, die beim Start (ganz oder teilweise) unlesbar
        waren. Von jeder liegt eine Kopie »….defekt« im Datenordner."""
        stores = [
            (self.settings_store, self.settings_path),
            (self.schedule_store, self.schedule_path),
            (self.stats_store, self.stats_path),
            (self.repertoire_store, self.settings_path.parent / "repertoire.json"),
            (self.opening_sides, self.sides_path),
            (self.line_notes, self.notes_path),
            (self.tree_store, self.trees_path),
            (self.position_schedule, self.position_schedule_path),
        ]
        names = [path.name for store, path in stores if getattr(store, "damaged", False)]
        # Stockfish-Zwischenspeicher: nur schnelle Prüfung (Datei ist groß); beim
        # Erkennen sofort laden -> legt die Sicherungskopie »….defekt« an.
        from opening_trainer.analysis_cache import AnalysisCache
        cache_path = self.analysis_cache_path
        if AnalysisCache.looks_truncated(cache_path):
            AnalysisCache.load(cache_path)
            names.append(cache_path.name)
        return names

    def _warn_damaged_files(self) -> None:
        """Nicht-blockierender Hinweis: welche Datei beschädigt war, was übernommen
        wurde und wo die Sicherungskopie liegt."""
        folder = str(self.settings_path.parent).replace(str(Path.home()), "~", 1)
        names = "\n".join(f"  • {n}" for n in self._damaged_files)
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Warning)
        one = len(self._damaged_files) == 1
        box.setWindowTitle(plural_(len(self._damaged_files), "Beschädigte Datei", "Beschädigte Dateien",
                              "Damaged file", "Damaged files"))
        box.setText(t(
            ("Beim Start war eine gespeicherte Datei beschädigt:\n" if one
             else "Beim Start waren gespeicherte Dateien beschädigt:\n") + names +
            "\n\nAlles Lesbare wurde übernommen, nur kaputte Einträge wurden "
            "übersprungen. Das Original liegt unverändert als Kopie »….defekt« im Ordner:\n" + folder,
            ("A saved file was damaged at startup:\n" if one
             else "Saved files were damaged at startup:\n") + names +
            "\n\nEverything readable was kept; only broken entries were skipped. "
            "The original is kept unchanged as a »….defekt« copy in:\n" + folder))
        box.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        box.open()

    def _reptree_families(self, side_name: str) -> list:
        """Sortierte, eindeutige Repertoire-Familien der Seite (für die Auswahl).
        Lehr-/Puzzle-Material (Einführung, Musterpartie, »Game Puzzle« …) gehört
        NICHT als eigene Familie hierher — es landet in der Übersicht in der
        Sammelgruppe »Lehrmaterial«, nicht in den Eröffnungs-Filter."""
        from opening_trainer.comments import is_instructional
        fams = {self._tree_family(tr) for tr in self.tree_store.by_side(side_name)
                if not is_instructional(tr.name)}
        return sorted(fams, key=str.casefold)

    def _open_repertoire_tree(self) -> None:
        # Voreinstellung nur beim ersten Öffnen (oder wenn die gezeigte Farbe kein Repertoire
        # mehr hat): die Seite zeigen, für die ein Repertoire existiert. Danach bleibt die Wahl.
        shown = self.reptree_side_combo.currentData()
        if not getattr(self, "_reptree_opened", False) or not self.tree_store.by_side(shown):
            self.reptree_side_combo.blockSignals(True)
            if self.tree_store.by_side("black") and not self.tree_store.by_side("white"):
                self.reptree_side_combo.setCurrentIndex(1)
            elif self.tree_store.by_side("white"):
                self.reptree_side_combo.setCurrentIndex(0)
            self.reptree_side_combo.blockSignals(False)
        self._reptree_opened = True

        def refresh():
            self._reptree_refresh_families()
            self._refresh_repertoire_tree()
        self._show_refreshed(13, refresh)

    def _show_refreshed(self, idx: int, refresh) -> None:
        """Seite zeigen und genau EINMAL aufbauen: ein Seitenwechsel baut in
        ``_on_page_changed`` selbst auf; nur wer schon dort ist, frischt hier auf."""
        if self.stack.currentIndex() == idx:
            refresh()
        else:
            self.stack.setCurrentIndex(idx)

    def _reptree_side_changed(self, _i: int) -> None:
        self._reptree_refresh_families()
        self._refresh_repertoire_tree()

    # Schwarz-Verteidigungen: als Weiß spielt man GEGEN sie (Label »gegen X«).
    _DEFENSES = frozenset({
        "Sizilianisch", "Französisch", "Caro-Kann", "Skandinavisch",
        "Aljechin-Verteidigung", "Pirc-Verteidigung", "Moderne Verteidigung",
        "Russische Verteidigung (Petrow)", "Philidor-Verteidigung", "Nimzo-Indisch",
        "Königsindisch", "Damenindisch", "Bogo-Indisch", "Grünfeld-Verteidigung", "Slawische Verteidigung",
        "Semi-Slawisch", "Holländisch", "Benoni", "Benko-Gambit", "Indische Verteidigung",
    })

    def _reptree_family_label(self, fam: str, side_name: str) -> str:
        """Anzeigetext einer Familie: im WEISS-Repertoire bekommt eine Schwarz-
        Verteidigung ein »gegen« vorangestellt (du spielst dagegen)."""
        # Englisch: nur die Anzeige wird übersetzt; die Auswahldaten (itemData) bleiben deutsch.
        if side_name == "white" and fam in self._DEFENSES:
            return t(f"gegen {fam}", f"vs {to_english(fam)}")
        return t(fam, to_english(fam))

    def _reptree_refresh_families(self) -> None:
        """Füllt die Repertoire-Auswahl passend zur gewählten Seite: »Alles«
        plus jede benannte Familie (Verteidigungen als »gegen …« bei Weiß).
        Die aktuelle Auswahl bleibt erhalten, wenn es sie noch gibt — so springt der
        Filter beim Auffrischen/Seitenwechsel nicht ungewollt zurück auf »Alles«."""
        combo = self.reptree_family_combo
        keep = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        side_name = self.reptree_side_combo.currentData()
        combo.addItem(t("Alles", "All"), None)
        for fam in self._reptree_families(side_name):
            combo.addItem(self._reptree_family_label(fam, side_name), fam)
        idx = combo.findData(keep) if keep is not None else 0
        combo.setCurrentIndex(idx if idx >= 0 else 0)
        combo.blockSignals(False)

    def _refresh_all_views(self, library: bool = True, tree: bool = True, due: bool = True) -> None:
        """Nach JEDER Änderung an Bäumen/Quellen/Seiten ALLE abgeleiteten Ansichten
        nachziehen — nicht nur die Bibliothek. Sonst zeigt eine Liste/Combo/Kachel
        (Repertoire-Baum-Auswahl, Dashboard, Fällig-Übersicht) veralteten Stand, bis
        man die Seite wechselt oder neu startet. Jede Auffrischung ist einzeln
        abgesichert, damit eine fehlschlagende die Datenänderung nicht sabotiert."""
        fns = ([self._refresh_library] if library else []) + [self._reptree_refresh_families] + \
              ([self._refresh_repertoire_tree] if tree else []) + [self._refresh_home] + \
              ([self._refresh_due_overview] if due else []) + [lambda: self.sources_page.refresh(),
               lambda: self.theory_page.refresh_selection() if self.stack.currentIndex() == 14 else None]
        for fn in fns:
            try:
                fn()
            except Exception:  # noqa: BLE001 — Anzeige-Auffrischung darf die Operation nie brechen
                pass

    def _reptree_selected_trees(self):
        """(Bäume, Farbe) für die aktuelle Seiten-/Repertoire-Auswahl."""
        side_name = self.reptree_side_combo.currentData()
        color = chess.WHITE if side_name == "white" else chess.BLACK
        trees = self.tree_store.by_side(side_name)
        fam = self.reptree_family_combo.currentData()
        if fam is not None:
            trees = [tr for tr in trees if self._tree_family(tr) == fam]
        return trees, color

    def _reptree_germ(self, text: str) -> str:
        """Zugschreibweise für die Anzeige: IMMER englisch (N, B, R, Q) — Achims Entscheidung
        2026-12-01, unabhängig von der Oberflächensprache (einheitlich mit Engine, PGN, Lichess)."""
        return text

    def _refresh_repertoire_tree(self) -> None:
        from opening_trainer.tree_session import (GAP_SCHEMA, _tree_signature, build_user_position_index,
                                                  repertoire_gaps, variation_outline)
        from opening_trainer.opening_id import eco_sort_key
        side_name = self.reptree_side_combo.currentData()
        fam_sel = self.reptree_family_combo.currentData()
        # Ansicht merken (aufgeklappt, gewählter Zug, Rollposition), aber nur wenn Farbe,
        # Familie und Sprache gleich geblieben sind — sonst beginnt sie wie bisher vorn.
        state_id = (side_name, fam_sel, i18n.language())
        snap = None
        if getattr(self, "_reptree_state", None) == state_id and self.reptree_tree.group_count():
            snap = self.reptree_tree.view_state()
        self._reptree_state = state_id
        self.reptree_all_btn.setText(
            t("Ganzes Repertoire üben", "Train whole repertoire") if fam_sel is None else
            t(f"Alles üben: {self._reptree_family_label(fam_sel, side_name)}",
              f"Train all: {self._reptree_family_label(fam_sel, side_name)}"))
        self.reptree_all_btn.setEnabled(False)
        self.reptree_tree.set_colors(self._reptree_colors())
        self.reptree_tree.set_groups([])
        self.reptree_gap_btn.setEnabled(False)
        self._reptree_fen = None
        self._reptree_gap = None
        self._reptree_set_target("repertoire")     # Standard: ganzes Repertoire
        trees, color = self._reptree_selected_trees()
        all_side = self.tree_store.by_side(side_name)
        # Ob eine Antwort schon da ist, hängt von ALLEN Bäumen der Farbe ab (nicht nur der
        # gewählten Familie) -> deren Signatur gehört in den Zwischenspeicher-Schlüssel.
        key = (color, fam_sel is not None, i18n.language(), GAP_SCHEMA,
               tuple((tr.id, _tree_signature(tr)) for tr in all_side),
               tuple((tr.id, tr.name, tr.side, tr.start_fen,
                      tuple((nid, n.move_uci, getattr(n, "comment", ""), tuple(n.children_ids))
                            for nid, n in tr.nodes.items())) for tr in trees))
        answered_box: list = []

        def answered() -> set:
            if not answered_box:
                # Lehrmaterial beantwortet nichts (es wird nicht täglich geübt) — wie die Startseite.
                answered_box.append(set(build_user_position_index(self._trainable_trees(side_name), color)))
            return answered_box[0]
        cache = self.__dict__.setdefault("_reptree_cache", {})
        slot = (color, self.reptree_family_combo.currentData())
        from opening_trainer import disk_cache
        disk_name = f"cache_tree_{int(color)}.json"
        disk_key = ""
        if fam_free := self.reptree_family_combo.currentData() is None:   # nur »Alles« (der teure Fall)
            import hashlib
            disk_key = hashlib.blake2b(repr((key, GAP_SCHEMA, APP_VERSION, _code_stamp())).encode("utf-8"),
                                       digest_size=16).hexdigest()
        if slot not in cache or cache[slot][0] != key:
            stored = disk_cache.load(disk_name, disk_key) if fam_free else None
            if stored:                        # Bäume stehen nur als Kennung in der Datei
                for gap in stored["gaps"]:
                    gap["tree"] = self.tree_store.get(gap["tree"])
                from opening_trainer.repertoire_tree import RepertoireTree
                for grp in stored["groups"]:            # je Variante ein zusammengeführter Baum
                    grp["tree"] = RepertoireTree.from_dict(grp["tree"])
                if any(g["tree"] is None for g in stored["gaps"]):
                    stored = None
            cache[slot] = ((key, stored["gaps"], stored["groups"]) if stored
                           else (key, repertoire_gaps(trees, color, answered=answered()), None))
        self._reptree_gap_map = {g["epd"]: g for g in cache[slot][1]}
        # Ist eine einzelne Familie gewählt (nicht »Alles«)? Dann das Familien-
        # Präfix der Varianten-Namen weglassen (die Familie steht ja in der Auswahl).
        single_family = self.reptree_family_combo.currentData() is not None
        groups = cache[slot][2]
        if groups is None:
            groups = variation_outline(trees, color, misc_label=t("Lehrmaterial", "Study material"),
                                       strip_family=single_family, answered=answered())
            # Nach ECO-Code sortieren, Lehrmaterial zuletzt (variation_outline selbst bleibt
            # in der Reihenfolge der Kapitel).
            misc_name = t("Lehrmaterial", "Study material")
            groups = sorted(groups, key=lambda g: (g["name"] == misc_name, eco_sort_key(g["name"])))
            cache[slot] = (key, cache[slot][1], groups)
            if fam_free:
                try:
                    disk_cache.save(disk_name, disk_key,
                                    {"gaps": [{**g, "tree": g["tree"].id} for g in cache[slot][1]],
                                     "groups": [{**g, "tree": g["tree"].to_dict()} for g in groups]})
                except (TypeError, ValueError):   # nicht speicherbar -> eben jedes Mal rechnen
                    pass
        self.reptree_board.set_flipped(color == chess.BLACK)
        self.reptree_board.set_board(chess.Board())
        self.reptree_train_btn.setEnabled(bool(groups))
        self.reptree_all_btn.setEnabled(bool(groups))
        if not groups:
            self.reptree_title.setText("")
            self.reptree_sub.setText("")
            self.reptree_hint.setText(t(
                "Für diese Auswahl ist kein Repertoire geladen.",
                "No repertoire loaded for this selection."))
            return
        variations = sum(g["lines"] for g in groups)              # vollständige Linien
        fam = self.reptree_family_combo.currentData()
        scope = (self._reptree_family_label(fam, self.reptree_side_combo.currentData())
                 if fam is not None else t("ganzes Repertoire", "whole repertoire"))
        nvar = len(groups)
        nv_de = "benannte Variante" if nvar == 1 else "benannte Varianten"
        nv_en = "named variation" if nvar == 1 else "named variations"
        var_de = "Linie" if variations == 1 else "Linien"
        var_en = "line" if variations == 1 else "lines"
        gaps_n = sum(g["gaps"] for g in groups)       # = die Lücken, die in der Liste stehen
        luecke = "Lücke" if gaps_n == 1 else "Lücken"
        gap_en = "gap" if gaps_n == 1 else "gaps"
        gaps_de = f" · ⚠ {gaps_n} {luecke}" if gaps_n else ""
        gaps_en = f" · ⚠ {gaps_n} {gap_en}" if gaps_n else ""
        self.reptree_hint.setText(t(
            f"{nvar} {nv_de} mit {variations} {var_de}{gaps_de}. Fett gedruckt sind deine eigenen Züge.",
            f"{nvar} {nv_en} with {variations} {var_en}{gaps_en}. Bold moves are your own."))
        self._reptree_show_scope(scope, variations)
        # Nicht stillschweigend verschwinden lassen: Bäume ohne zugeordnete Seite
        # tauchen in keiner Seitenauswahl auf -> sichtbar machen.
        unassigned = sum(1 for tr in self.tree_store.all()
                         if tr.side not in ("white", "black"))
        if unassigned:
            self.reptree_hint.setText(self.reptree_hint.text() + t(
                f"  ⚠ {unassigned} Eröffnung(en) ohne zugeordnete Seite — in »Alle "
                "Eröffnungen« Weiß/Schwarz zuordnen, damit sie hier erscheinen.",
                f"  ⚠ {unassigned} opening(s) with no side assigned — set White/Black in "
                "»All openings« so they show up here."))
        try:                                          # ◆ an Zügen mit offenem Vorschlag (Entwurf E3)
            groups = self.proposal_center.decorate(groups, color)
        except Exception:  # noqa: BLE001 — Anzeige darf nie am Hinweis scheitern
            pass
        self.reptree_tree.set_groups(groups, self._reptree_germ)   # erst nur die Namen (zugeklappt)
        restored = self.reptree_tree.restore_view_state(snap) if snap else None
        if restored is None:
            self.reptree_tree.set_expanded(0, False)
            self.reptree_tree.activate_group(0)    # Entwurf: die erste Variante ist aufgeklappt und gewählt
        elif restored[0] == "move":                # Brett, Titel, Knöpfe wie vor dem Neuaufbau
            self._reptree_move_selected(restored[1], restored[2])
        else:
            self._reptree_group_selected(restored[1])

    @staticmethod
    def _fit_row(item, widget) -> None:
        """Zeilenhöhe eines Listen-Bausteins ERST NACH dem Stylesheet bestimmen: Vorher kennt der
        Baustein seine endgültige Schriftgröße nicht, und Unterlängen (g, 3 …) würden abgeschnitten."""
        widget.ensurePolished()
        for ch in widget.findChildren(QtWidgets.QWidget):
            ch.ensurePolished()
        hint = widget.sizeHint()
        # Karten-Listen (#library) haben oben/unten je 3 px Außenabstand + 1 px Rahmen je Eintrag —
        # die gehen von der Zeilenhöhe ab und müssen dazugerechnet werden.
        lst = widget.parentWidget().parentWidget() if widget.parentWidget() is not None else None
        extra = 8 if lst is not None and lst.objectName() == "library" else 0
        height = hint.height()
        lay = widget.layout()
        if lay is not None and lay.hasHeightForWidth() and lst is not None and lst.viewport().width() > 50:
            height = lay.totalHeightForWidth(lst.viewport().width())   # Umbruch für die ECHTE Breite
        item.setSizeHint(QtCore.QSize(item.sizeHint().width(), max(height + extra, 1)))

    def _reptree_colors(self) -> dict:
        th = UI_THEMES[self._ui_theme]
        # Dunkel: Listenwert hebt die Auswahl zu wenig vom Hintergrund ab -> eigener Blauton
        sel = th["sel"] if self._ui_theme == "light" else "#34506f"
        return {"accent": th["accent"], "muted": th["muted"], "text": th["text"], "sel": sel,
                "on_accent": th["on_accent"], "line": th["border"],
                "bad": "#c0392b" if self._ui_theme == "light" else "#ef8a7d"}

    def _reptree_group_user_fens(self, group) -> list:
        """Alle eigenen Stellungen (FEN vor dem Zug) einer Varianten-Gruppe — für
        die Brett-Vorschau."""
        fens: list = []
        seen: set = set()

        def walk(nodes):
            for n in nodes:
                if n["is_user_move"] and n["fen_before"] not in seen:
                    seen.add(n["fen_before"])
                    fens.append(n["fen_before"])
                walk(n["children"])

        walk(group["nodes"])
        return fens

    def _reptree_group_user_items(self, group) -> list:
        """Eigene Stellungen einer Varianten-Gruppe als (Baum, Knoten, Farbe) —
        nachgeschlagen im EIGENEN (verschmolzenen) Baum der Gruppe. So bleibt die
        gewählte Eröffnung erhalten: eine geteilte Stellung (v. a. die Grundstellung)
        wird NICHT über den mehrdeutigen Gesamt-Index einem fremden Baum (z. B.
        Englisch statt Italienisch) zugeordnet."""
        tree = group.get("tree")
        if tree is None:                                   # Rückfall (alte Gruppen ohne Baum)
            out = []
            for f in self._reptree_group_user_fens(group):
                loc = self._locate_in_trees(f)
                if loc is not None:
                    out.append(loc)
            return out
        from opening_trainer.tree_session import build_user_position_index, locate_position
        color = chess.WHITE if self.reptree_side_combo.currentData() == "white" else chess.BLACK
        index = build_user_position_index([tree], color)   # NUR dieser Baum -> eindeutig
        items: list = []
        seen: set = set()
        for fen in self._reptree_group_user_fens(group):
            epd = " ".join(fen.split(" ")[:4])
            if epd in seen:
                continue
            hit = locate_position(index, epd)
            if hit is not None:
                seen.add(epd)
                items.append((hit[0], hit[1], color))
        return items

    def _reptree_locate_fen(self, group, fen):
        """Löst EINE Stellung (FEN) im EIGENEN Baum der gewählten Gruppe auf →
        (Baum, Knoten, Farbe). Gleiche Absicherung wie bei der Variante: eine
        geteilte Stellung (v. a. die Grundstellung) landet NICHT über den
        mehrdeutigen Gesamt-Index bei einer fremden Eröffnung. Ohne Baum
        (alte Gruppen) Rückfall auf die seitenweite Suche."""
        tree = (group or {}).get("tree") if group else None
        if tree is None:
            return self._locate_in_trees(fen)
        from opening_trainer.tree_session import build_user_position_index, locate_position
        color = chess.WHITE if self.reptree_side_combo.currentData() == "white" else chess.BLACK
        hit = locate_position(build_user_position_index([tree], color),
                              " ".join(fen.split(" ")[:4]))
        if hit is not None:
            return (hit[0], hit[1], color)
        return self._locate_in_trees(fen)

    def _reptree_train_group(self, group) -> None:
        """»▶ üben« am Variantenkopf: diese Variante sofort üben."""
        if group is None:
            return
        items = self._reptree_group_user_items(group)
        if items and self._confirm_big_round(len(items)):
            self._run_position_session(items, t("VARIANTE ÜBEN", "TRAIN VARIATION"), kind="targeted")

    def _confirm_big_round(self, n: int) -> bool:
        """Bei sehr großen Runden (> BIG_ROUND) vorher fragen; Vorgabe Nein."""
        if n <= BIG_ROUND:
            return True
        shown = f"{n:,}".replace(",", ".") if i18n.language() == "de" else f"{n:,}"
        box = QtWidgets.QMessageBox
        answer = box.question(
            self, t("Große Runde", "Large round"),
            t(f"Diese Variante hat {shown} Stellungen. Alle in einer Runde üben?",
              f"This variation has {shown} positions. Train all of them in one round?"),
            box.Yes | box.No, box.No)
        return answer == box.Yes

    def _reptree_set_target(self, kind, group=None, fen=None) -> None:
        """Legt fest, WAS der Haupt-Button übt, und passt seine Beschriftung an —
        so ist er nie ein grauer »kaputt aussehender« Knopf, sondern immer klar."""
        if kind == "variation":
            self._reptree_target = ("variation", group)
            label = t("Variante üben", "Train variation")
        elif kind == "position":
            self._reptree_target = ("position", (group, fen))
            label = t("Stellung üben", "Drill position")
        else:
            self._reptree_target = ("repertoire", None)
            label = t("Ganzes Repertoire üben", "Train whole repertoire")
        self.reptree_train_btn.setText(label)
        self._reptree_describe(kind, group)

    def _reptree_show_scope(self, scope: str, lines: int) -> None:
        self._reptree_scope = (scope, lines)
        if getattr(self, "_reptree_target", ("repertoire", None))[0] == "repertoire":
            self._reptree_describe("repertoire", None)

    def _reptree_describe(self, kind, group) -> None:
        """Name und Größe der gewählten Variante unter dem Brett (wie im Entwurf)."""
        if kind in ("variation", "position") and group:
            raw = group.get("name") or ""
            code = ""
            if " · " in raw[:8]:
                code, raw = raw.split(" · ", 1)
            self.reptree_title.setText(raw)
            n = group.get("lines", 0)
            lw = t("Linie", "line") if n == 1 else t("Linien", "lines")
            # Eine einzelne Stellung hat keine »43 Linien« (das ist die Zahl der Variante).
            size = t("1 Stellung", "1 position") if kind == "position" else f"{n} {lw}"
            self.reptree_sub.setText((code + ", " if code else "") + size)
        else:
            scope, lines = getattr(self, "_reptree_scope", ("", 0))
            self.reptree_title.setText(scope[:1].upper() + scope[1:])
            self.reptree_sub.setText(f"{lines} " + (t("Linie", "line") if lines == 1 else t("Linien", "lines")))

    def _reptree_primary_action(self) -> None:
        kind, payload = self._reptree_target
        if kind == "position" and payload:
            group, fen = payload
            item = self._reptree_locate_fen(group, fen)
            if item:
                self._run_position_session([item], t("STELLUNG ÜBEN", "DRILL POSITION"), kind="targeted")
        elif kind == "variation" and payload:
            items = self._reptree_group_user_items(payload)
            if items and self._confirm_big_round(len(items)):
                self._run_position_session(items, t("VARIANTE ÜBEN", "TRAIN VARIATION"), kind="targeted")
        else:
            self._reptree_train()

    def _reptree_group_selected(self, group) -> None:
        """Variantenkopf angeklickt: Knopf übt diese Variante, Brett zeigt ihre erste eigene Stellung."""
        if group is not None:
            self._reptree_set_target("variation", group=group)
            fens = self._reptree_group_user_fens(group)
            if fens:
                try:
                    self.reptree_board.set_board(chess.Board(fens[0]))
                except ValueError:
                    pass
        self._reptree_gap = None
        self.reptree_gap_btn.setEnabled(False)

    def _reptree_move_selected(self, group, r) -> None:
        """Zug angeklickt: Brett nach dem Zug; eigener Zug -> »Diese Stellung üben«,
        Gegnerzug -> die Variante; Lücke -> »Im Editor ergänzen«."""
        try:
            board = chess.Board(r["fen_before"])
            move = chess.Move.from_uci(r["move_uci"])
        except (ValueError, KeyError):
            return
        last = (move.from_square, move.to_square)
        board.push(move)
        self.reptree_board.set_board(board, last_move=last)
        if r["is_user_move"]:
            self._reptree_set_target("position", group=group, fen=r["fen_before"])
        elif group:
            self._reptree_set_target("variation", group=group)
        else:
            self._reptree_set_target("repertoire")
        self._reptree_gap = None
        if r.get("is_gap"):
            target = self._reptree_gap_target(group, r)
            if target is not None:
                self._reptree_gap = {"tree": target[0], "node_id": target[1], "epd": board.epd(), "line": ""}
            else:                                   # Rückfall: Lücke über die Stellung suchen
                self._reptree_gap = self._reptree_gap_map.get(board.epd())
        self.reptree_gap_btn.setEnabled(self._reptree_gap is not None)

    def _reptree_gap_target(self, group, r):
        """(Kapitel, Knoten) im Editor, das genau die angeklickte Zugfolge enthält. Dieselbe
        Stellung kann über zwei Zugfolgen in zwei Kapiteln stehen -> nach dem Pfad suchen,
        nicht nach der Stellung. Ein Kapitel, in dem der Knoten Blatt ist, hat Vorrang."""
        gtree = (group or {}).get("tree")
        nid = r.get("node_id")
        if gtree is None or nid not in gtree.nodes:
            return None
        path = gtree.path_to(nid)
        trees, _color = self._reptree_selected_trees()
        found = []
        for tr in trees:
            if tr.start_fen:
                continue
            node = tr.root
            for uci in path:
                node = tr.child_with_move(node.id, uci)
                if node is None:
                    break
            if node is not None:
                found.append((tr, node.id, not node.children_ids))
        if not found:
            return None
        best = next((f for f in found if f[2]), found[0])
        return best[0], best[1]

    def _reptree_fill_gap(self) -> None:
        """Springt zur Lücke im Editor, damit man die fehlende Antwort eintragen kann."""
        g = self._reptree_gap
        if g:
            self._editor_open_at(g["tree"], g["node_id"])

    def _editor_open_at(self, tree, node_id) -> None:
        if tree is None or tree.id not in self.tree_store.trees:
            return
        self._editor_comment_commit()            # Kommentar des bisherigen Kapitels zuerst sichern
        self.editor_tree = tree
        self._editor_opening = True              # wir zeichnen selbst (kein _editor_revalidate)
        try:
            self.stack.setCurrentIndex(9)
        finally:
            self._editor_opening = False
        self._editor_refresh_combo()
        self._editor_goto_node(node_id if node_id in tree.nodes else tree.root_id)

    def _limited_items(self, trees) -> tuple[list, bool]:
        """Runde für »Ganzes Repertoire üben« / »Datei üben«: Fälliges plus Neues
        innerhalb des Tageslimits (Achim 2026-12-10); ist nichts davon da, die schon
        gelernten Stellungen. Zweiter Wert: gibt es überhaupt Trainierbares?"""
        from opening_trainer.scheduler import is_new
        from opening_trainer.tree_session import due_drill_items, build_user_position_index
        today = date.today()
        allowance = self._new_allowance()
        due: list = []
        learned: list = []
        trainable = False
        for side_name, color in (("white", chess.WHITE), ("black", chess.BLACK)):
            side_trees = [tr for tr in trees if tr.side == side_name]
            if not side_trees:
                continue
            due += [(tr, nid, color) for tr, nid in due_drill_items(
                side_trees, color, self.position_schedule, today,
                new_limit=allowance[side_name], introduced_today=0)]
            index = build_user_position_index(side_trees, color)
            trainable = trainable or bool(index)
            learned += [(tr, nid, color) for epd, (tr, nid) in index.items()
                        if not is_new(self.position_schedule.card_for(epd))]
        return due or learned, trainable

    def _show_no_new_left(self) -> None:
        QtWidgets.QMessageBox.information(
            self, t("Heute nichts Neues mehr", "No new positions today"),
            self._new_pause_hint() if self._new_paused() else
            t("Hier ist noch nichts gelernt, und das Tageslimit für neue Stellungen ist für heute "
              "erreicht. Morgen geht es weiter.",
              "Nothing here is learned yet, and today's limit for new positions is used up. "
              "Continue tomorrow."))

    def _reptree_train(self) -> None:
        """Übt das oben gewählte Repertoire: fällige/neue Stellungen (Tageslimit);
        ist nichts davon da, alles schon Gelernte."""
        trees, _color = self._reptree_selected_trees()
        if not trees:
            return
        items, trainable = self._limited_items(trees)
        if items:
            self._run_position_session(items, t("REPERTOIRE ÜBEN", "TRAIN REPERTOIRE"))
        elif trainable:
            self._show_no_new_left()

    # ---- Start-Hub: Dashboard (Navigation macht die Seitenleiste) ----
    def _build_home_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(page)
        outer.setContentsMargins(44, 36, 44, 30)
        outer.setSpacing(18)


        # Hinweis, wenn beim Einlesen etwas NICHT (vollständig) übernommen wurde —
        # nichts soll beim automatischen Abgleich kommentarlos wegfallen.
        self.home_pgn_warn = QtWidgets.QFrame()
        self.home_pgn_warn.setObjectName("warnframe")
        warn = QtWidgets.QHBoxLayout(self.home_pgn_warn)
        warn.setContentsMargins(0, 0, 0, 0)
        self.home_pgn_warn_label = self._plain_label("")
        self.home_pgn_warn_label.setWordWrap(True)
        warn.addWidget(self.home_pgn_warn_label, 1)
        warn_btn = QtWidgets.QPushButton(t("Details ansehen", "Show details"))
        warn_btn.setObjectName("more")
        warn_btn.clicked.connect(self._show_pgn_protocol)
        warn.addWidget(warn_btn, 0)
        self.home_pgn_warn.setVisible(False)
        outer.addWidget(self.home_pgn_warn)

        # --- mit Repertoire: die nächste Lücke (Aufbauen; Wiederholen liegt auf »Heute fällig«) ---
        self.home_gap = QtWidgets.QWidget()
        gl = QtWidgets.QHBoxLayout(self.home_gap)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.setSpacing(56)
        col = QtWidgets.QVBoxLayout()
        col.setSpacing(0)
        col.addSpacing(40)
        self.home_gap_eyebrow = self._plain_label("")
        self.home_gap_eyebrow.setObjectName("lead")
        col.addWidget(self.home_gap_eyebrow)
        col.addSpacing(10)
        self.home_gap_headline = fonts.Headline("befundsatz")
        self.home_gap_headline.setObjectName("bighead")
        col.addWidget(self.home_gap_headline)
        col.addSpacing(28)
        self.home_gap_name = self._plain_label("")
        self.home_gap_name.setObjectName("rowname")
        self.home_gap_name.setWordWrap(True)
        col.addWidget(self.home_gap_name)
        col.addSpacing(8)
        self.home_gap_line = self._plain_label("")
        self.home_gap_line.setObjectName("lead")
        self.home_gap_line.setWordWrap(True)
        col.addWidget(self.home_gap_line)
        col.addSpacing(28)
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(12)
        self.home_gap_add_btn = QtWidgets.QPushButton(t("Antwort festlegen", "Add an answer"))
        self.home_gap_add_btn.setObjectName("primary")
        self.home_gap_add_btn.setMinimumHeight(48)
        self.home_gap_add_btn.clicked.connect(self._home_gap_add)
        row.addWidget(self.home_gap_add_btn)
        self.home_gap_next_btn = QtWidgets.QPushButton(t("Nächste Lücke", "Next gap"))
        self.home_gap_next_btn.setObjectName("more")
        self.home_gap_next_btn.setMinimumHeight(48)
        self.home_gap_next_btn.clicked.connect(self._home_gap_next)
        row.addWidget(self.home_gap_next_btn)
        row.addStretch(1)
        col.addLayout(row)
        col.addSpacing(36)
        more = QtWidgets.QHBoxLayout()
        self.home_gap_more = self._plain_label("")
        self.home_gap_more.setObjectName("cardL")
        self.home_gap_more.setWordWrap(True)
        more.addWidget(self.home_gap_more, 1)
        self.home_gap_all_btn = QtWidgets.QPushButton(t("Repertoire-Baum", "Repertoire tree"))
        self.home_gap_all_btn.setObjectName("more")
        self.home_gap_all_btn.clicked.connect(self._open_repertoire_tree)
        more.addWidget(self.home_gap_all_btn)
        col.addLayout(more)
        col.addStretch(1)
        gl.addLayout(col, 1)
        self.home_gap_board = BoardView(square_size=58, margin=0)
        self.home_gap_board.set_preferred_square(58)
        self.home_gap_board.setMaximumSize(58 * 8, 58 * 8)
        self.home_gap_board.set_rounded(True)
        gl.addWidget(self.home_gap_board, 0, QtCore.Qt.AlignTop)
        outer.addWidget(self.home_gap, 1)

        # --- erster Start (noch kein Repertoire): drei Wege zum Anfangen ---
        self.home_empty = QtWidgets.QWidget()
        ev = QtWidgets.QVBoxLayout(self.home_empty)
        ev.setContentsMargins(0, 50, 0, 0)
        ev.setSpacing(0)
        welcome = fonts.Headline("befundsatz")
        welcome.setObjectName("bighead")
        welcome.setText(t("Wie willst du anfangen?", "How do you want to start?"))
        ev.addWidget(welcome)
        ev.addSpacing(14)
        intro = self._plain_label(t("Zum Üben braucht das Programm zuerst ein Repertoire.",
                                    "You need a repertoire before there is anything to train."))
        intro.setObjectName("lead")
        intro.setWordWrap(True)
        ev.addWidget(intro)
        ev.addSpacing(30)
        ways = (
            ("home_load_btn", "primary", t("PGN-Datei laden", "Load a PGN file"),
             t("Ich habe schon ein Repertoire, zum Beispiel als Lichess-Studie.",
               "I already have a repertoire, for example a Lichess study."),
             t("Datei wählen", "Choose file"), lambda: self._load_pgn_dialog()),
            ("home_enter_btn", "more", t("Selbst ziehen", "Play the moves"),
             t("Zug für Zug am Brett eintragen.", "Enter them on the board, move by move."),
             t("Brett öffnen", "Open board"), lambda: self._open_editor()),
            ("home_sample_btn", "more", t("Beispiel ansehen", "Try the samples"),
             t("Ein paar Eröffnungen zum Ausprobieren.", "A few openings to look around."),
             t("Beispiele laden", "Load samples"), lambda: self._load_sample_lines()),
        )
        for attr, style, head, body, caption, action in ways:
            box = QtWidgets.QFrame()
            box.setObjectName("trow")
            box.setMaximumWidth(760)
            line = QtWidgets.QHBoxLayout(box)
            line.setContentsMargins(0, 14, 0, 14)
            txt = QtWidgets.QVBoxLayout()
            txt.setSpacing(4)
            txt.addWidget(self._lbl("rowname", head))
            sub = self._lbl("rowsub", body)
            sub.setWordWrap(True)
            txt.addWidget(sub)
            line.addLayout(txt, 1)
            btn = QtWidgets.QPushButton(caption)
            btn.setObjectName(style)
            btn.clicked.connect(lambda _c=False, run=action: run())
            line.addWidget(btn, 0, QtCore.Qt.AlignVCenter)
            setattr(self, attr, btn)
            ev.addWidget(box)
        ev.addStretch(1)
        outer.addWidget(self.home_empty, 1)
        return page

    def _open_home(self) -> None:
        self._show_refreshed(12, self._refresh_home)

    def _refresh_home(self) -> None:
        with self._forecast_once():
            self._refresh_home_now()

    def _refresh_home_now(self) -> None:
        has_rep = bool(self.tree_store.all())
        if self._pgn_issues:
            self.home_pgn_warn_label.setText(
                t("⚠ Beim Einlesen deiner PGN-Dateien gab es Probleme: ",
                  "⚠ There were problems reading your PGN files: ")
                + self._pgn_issue_summary() + ".")
        self.home_pgn_warn.setVisible(bool(self._pgn_issues))
        due_items = self._due_items()
        recall_items = self._pending_recall_items(skip=due_items)
        due_total = len(due_items) + len(recall_items)
        self._set_due_badge(due_total)
        self.home_empty.setVisible(not has_rep)
        self.home_gap.setVisible(has_rep)
        if has_rep:
            self._home_gaps = self._collect_gaps()
            self._home_gap_i = 0
            self._show_home_gap()

    def _collect_gaps(self) -> list:
        """Stellen, an denen eine Linie ohne eigene Antwort endet — frühe zuerst (sie kommen am
        ehesten aufs Brett). Was in einem anderen Kapitel weitergeht, ist keine Lücke."""
        import hashlib
        from opening_trainer import disk_cache
        from opening_trainer.comments import is_instructional
        from opening_trainer.tree_session import (GAP_SCHEMA, _tree_signature, build_user_position_index,
                                                  repertoire_gaps)
        trees = [tr for tr in self.tree_store.all() if not is_instructional(tr.name)]
        key = hashlib.blake2b(repr(([(tr.id, _tree_signature(tr)) for tr in trees], GAP_SCHEMA, _code_stamp())
                                   ).encode("utf-8"), digest_size=16).hexdigest()
        if getattr(self, "_gap_memo", ("", []))[0] == key:
            return self._gap_memo[1]
        found = disk_cache.load("cache_gaps.json", key)
        if found is None:
            found = []
            for side_name, color in (("white", chess.WHITE), ("black", chess.BLACK)):
                side_trees = [tr for tr in trees if tr.side == side_name]
                known = set(build_user_position_index(side_trees, color))
                for gap in repertoire_gaps(side_trees, color):
                    if gap["epd"] not in known:
                        known.add(gap["epd"])
                        found.append([gap["tree"].id, gap["node_id"], gap["line"]])
            found.sort(key=lambda g: len(g[2].split()))
            disk_cache.save("cache_gaps.json", key, found)
        self._gap_memo = (key, found)
        return found

    def _show_home_gap(self) -> None:
        gaps = self._home_gaps
        for w in (self.home_gap_name, self.home_gap_line, self.home_gap_board,
                  self.home_gap_add_btn, self.home_gap_next_btn, self.home_gap_more):
            w.setVisible(bool(gaps))
        if not gaps:
            self.home_gap_eyebrow.setText(t("Dein Repertoire", "Your repertoire"))
            self.home_gap_headline.setText(t("Keine Lücken: Jede Linie endet mit deinem Zug.",
                                             "No gaps: every line ends with your move."))
            self.home_gap_more.setText(t("Jetzt üben? → Heute fällig in der Seitenleiste.",
                                         "Ready to train? → Due today in the sidebar."))
            self.home_gap_more.setVisible(True)
            return
        self._home_gap_i %= len(gaps)
        tree_id, node_id, line = gaps[self._home_gap_i]
        tree = self.tree_store.get(tree_id)
        board = chess.Board(tree.start_fen) if getattr(tree, "start_fen", None) else chess.Board()
        numbered, last, ucis = [], None, []
        for i, san in enumerate(line.split()):
            if board.turn == chess.WHITE:
                numbered.append(f"{board.fullmove_number}.{san}")
            else:
                numbered.append(f"{board.fullmove_number}…{san}" if i == 0 else san)
            last = board.push_san(san)
            ucis.append(last.uci())
        mover = t("Weiß", "White") if board.turn == chess.WHITE else t("Schwarz", "Black")
        self.home_gap_eyebrow.setText(t("Die nächste Lücke in deinem Repertoire",
                                        "Next gap in your repertoire"))
        self.home_gap_headline.setText(t("Hier hast du noch keine Antwort", "You have no answer here yet"))
        from opening_trainer.opening_id import eco_title
        own_start = getattr(tree, "start_fen", None)     # eigene Startstellung: Züge sagen nichts
        self.home_gap_name.setText((None if own_start else eco_title(ucis)) or self._tname(tree))
        self.home_gap_line.setText(" ".join(numbered) + f" — {mover} {t('am Zug', 'to move')}.")
        self.home_gap_board.set_flipped(board.turn == chess.BLACK)
        self.home_gap_board.set_board(board, (last.from_square, last.to_square) if last else None)
        rest = len(gaps) - 1
        pos = self._home_gap_i + 1
        self.home_gap_next_btn.setVisible(rest > 0)
        self.home_gap_more.setText(t(f"Lücke {pos} von {len(gaps)}. Die frühen kommen zuerst.",
                                     f"Gap {pos} of {len(gaps)}. Early ones come first.") if len(gaps) > 1 else "")

    def _home_gap_next(self) -> None:
        self._home_gap_i += 1
        self._show_home_gap()

    def _home_gap_add(self) -> None:
        tree_id, node_id, _line = self._home_gaps[self._home_gap_i]
        self.editor_tree = self.tree_store.get(tree_id)
        self._open_editor()
        self._editor_goto_node(node_id)

    def _refresh_today_now(self) -> None:
        """Der Tages-Teil von »Heute fällig«: große Zahl, Knöpfe, Brett, »Dein Repertoire«."""
        from opening_trainer.tree_session import due_forecast, build_user_position_index
        today = date.today()
        fc = {"today": 0, "tomorrow": 0, "week": 0, "new": 0}
        for side_name, color in (("white", chess.WHITE), ("black", chess.BLACK)):
            f = due_forecast(self._trainable_trees(side_name), color, self.position_schedule, today)
            for k in fc:
                fc[k] += f[k]
        has_rep = bool(self.tree_store.all())
        # »diese Woche« KUMULATIV (fällig in 8 Tagen, inkl. heute/morgen) — die
        # disjunkten Eimer von due_forecast bleiben unangetastet, nur die Anzeige
        # summiert, weil »diese Woche« intuitiv »innerhalb 8 Tagen« heißt.
        week_cum = fc["today"] + fc["tomorrow"] + fc["week"]
        # _round_counts liefert die korrekte tageslimitierte Aufteilung.
        due_part, new_part, recall_n = self._round_counts()
        total = due_part + new_part + recall_n
        _rd = n_(due_part, "Wiederholung", "Wiederholungen", "review", "reviews")
        _nw = n_(new_part, "neue Stellung", "neue Stellungen", "new position", "new positions")
        if total and self._new_paused():
            round_de = (f"{self._day().practised} hast du heute schon geübt. " if self._day().practised else "") + f"Heutige Runde: {_rd}. " + self._new_pause_hint()
            round_en = (f"Already practised today: {self._day().practised}. " if self._day().practised else "") + f"Today's round: {_rd}. " + self._new_pause_hint()
        else:
            if total and (due_part or new_part):
                round_de = f"\nHeutige Runde: {_rd} + {_nw}."
                round_en = f"\nToday's round: {_rd} + {_nw}."
            else:
                round_de = round_en = ""
        if recall_n:
            if due_part or new_part:
                round_de += (" Dazu 1 eben gelernter Zug zur Nachfrage." if recall_n == 1
                             else f" Dazu {recall_n} eben gelernte Züge zur Nachfrage.")
                round_en += (" Plus 1 just-learned move to check once more." if recall_n == 1
                             else f" Plus {recall_n} just-learned moves to check once more.")
            else:
                round_de = ("\n1 eben gelernter Zug zur Nachfrage." if recall_n == 1
                            else f"\n{recall_n} eben gelernte Züge zur Nachfrage.")
                round_en = ("\n1 just-learned move to check once more." if recall_n == 1
                            else f"\n{recall_n} just-learned moves to check once more.")
        practised = self._day().practised
        if practised and not (total and self._new_paused()):
            round_de += f"\nHeute schon geübt: {practised}."
            round_en += f"\nAlready practised today: {practised}."
        self.home_forecast.setText(t(round_de.strip(), round_en.strip()))
        self._set_due_badge(total)
        self.home_headline.setText(t(
            f"{total} Stellungen sind heute fällig" if total != 1 else "1 Stellung ist heute fällig",
            f"{total} positions are due today" if total != 1 else "1 position is due today"))
        # Kennzahl-Karten füllen. »Repertoires« = benannte Eröffnungen JE SEITE
        # (Familie via _tree_family), NICHT Kapitel/Bäume; Lehrmaterial zählt nicht.
        from opening_trainer.comments import is_instructional
        fams = set()
        for sn in ("white", "black"):
            for tr in self.tree_store.by_side(sn):
                if not is_instructional(tr.name):
                    fams.add((sn, self._tree_family(tr)))
        reps = len(fams)
        from opening_trainer.comments import is_instructional as _is_instr
        _trainable = [tr for tr in self.tree_store.all() if not _is_instr(tr.name)]
        positions = (len(build_user_position_index(_trainable, chess.WHITE))
                     + len(build_user_position_index(_trainable, chess.BLACK)))
        for label, value in zip(self._home_stat_labels, (reps, positions, week_cum)):
            label.setText(str(value))
        self._refresh_home_mastery(reps, positions)
        # Schwächen-Karte: nur zeigen, wenn es offene Fehler gibt.
        weak = len(self._weak_fens())
        this_round = min(weak, WEAK_SESSION_LIMIT)      # eine Runde ist gedeckelt
        blitz_de = f"Blitz: {BLITZ_SECONDS} Sekunden, zählt nicht für den Lernplan."
        blitz_en = f"Blitz: {BLITZ_SECONDS} seconds, does not count for the schedule."
        if weak == 1:
            self.home_weak_label.setText(t("Schwächen: 1 Stellung sitzt noch nicht. " + blitz_de,
                                           "Weak spots: 1 position is not solid yet. " + blitz_en))
        elif weak > 0:
            self.home_weak_label.setText(t(
                f"Schwächen: die {this_round} hartnäckigsten von {weak}. " + blitz_de,
                f"Weak spots: the {this_round} most stubborn of {weak}. " + blitz_en))
        else:
            self.home_weak_label.setText(t(blitz_de, blitz_en))
        self.home_weak_btn.setText(t("Schwächen üben", "Drill weak spots"))
        self.home_weak_label.setVisible(has_rep)
        due_items = self._due_items()
        self._refresh_next_position(has_rep, due_items)
        self.home_headline.setVisible(has_rep)
        self.home_forecast.setVisible(has_rep)
        self.home_due_btn.setVisible(has_rep)
        self.home_weak.setVisible(has_rep and weak > 0)
        self.home_blitz.setVisible(has_rep)
        self.home_stats.setVisible(has_rep and not self._due_full)

    def _set_due_badge(self, total: int) -> None:
        if getattr(self, "_nav_badge", None) is not None:
            self._nav_badge.setText(str(total) if total else "")

    def _refresh_home_mastery(self, reps: int, positions: int) -> None:
        from opening_trainer.tree_session import tree_progress_rows
        from opening_trainer.comments import is_instructional as _is_instr
        rows = []
        for color, side_name in ((chess.WHITE, "white"), (chess.BLACK, "black")):
            trainable = [tr for tr in self.tree_store.by_side(side_name) if not _is_instr(tr.name)]
            for r in tree_progress_rows(trainable, color, self.stats_store):
                cov = r["positions_trained"] / r["positions_total"] if r["positions_total"] else 0.0
                rows.append((r["attempts"], r["accuracy"], cov))
        c = summarize_mastery(rows)
        self.home_mastery.set_counts(c["sitzt"], c["wackelt"], c["neu"])
        for lab, key in zip(self._home_mastery_labels, ("sitzt", "wackelt", "neu")):
            lab.setText(str(c[key]))
        self.home_rep_note.setText(t(
            f"{len(rows)} Eröffnungen in {reps} Repertoires, zusammen {format(positions, ',').replace(',', '.')}"
            + " Stellungen. Sitzt heißt: mindestens 85\u00a0% Trefferquote und drei Viertel der Stellungen geübt.",
            f"{len(rows)} openings in {reps} repertoires, {positions:,} positions in total. "
            "Solid means: at least 85\u00a0% hit rate and three quarters of the positions practised."))

    def _refresh_next_position(self, has_rep: bool, due_items: list) -> None:
        """Brett mit der nächsten fälligen Stellung."""
        self.home_board_box.setVisible(has_rep and bool(due_items))
        if has_rep and due_items:
            tree, node_id, color = due_items[0]
            try:
                board = chess.Board(tree.start_fen) if getattr(tree, "start_fen", None) else chess.Board()
                last = None
                for mv in tree.path_to(node_id):          # Zugfolge (UCI) bis zur Stellung
                    move = chess.Move.from_uci(mv)
                    board.push(move)
                    last = (move.from_square, move.to_square)
                self.home_board.set_flipped(color == chess.BLACK)
                self.home_board.set_board(board, last)
                mover = t("Weiß", "White") if board.turn == chess.WHITE else t("Schwarz", "Black")
                self.home_board_cap.setText(
                    f"<b>{mover} {t('am Zug', 'to move')}.</b> {self._tname(tree)}")
            except Exception as exc:               # eine kaputte Stellung darf die Startseite nie stören
                self.home_board_box.setVisible(False)
    def _open_default_session(self) -> None:
        """Beim Start auf den Start-Hub (von dort verzweigt alles); ohne die
        Navigations-Historie zu füllen (man startet frisch zuhause)."""
        self._go_home()
        from opening_trainer.tree_session import save_position_cache
        save_position_cache()
        from opening_trainer.opening_id import save_title_cache
        save_title_cache()

    def _run_position_session(self, items, eyebrow: str, kind: str = "targeted", lines: bool = False,
                              recall_items=()) -> None:
        """Fährt eine stellungs-basierte Sitzung über die übergebenen
        ``(tree, node_id, color)``-Items auf der Drill-Seite — gemeinsamer Kern
        für »Heute fällig«, »Stellung üben« (Einzel-Drill) und »Fehler üben«.
        ``kind`` steuert das Abschluss-Kärtchen: due | weak | targeted."""
        self._blitz_stop()                         # falls vorher ein Blitz lief
        # »Heute fällig« übt ZUGFOLGEN: jede fällige Stellung wird über ihre Linie ab
        # Zug 1 erreicht, mehrere fällige derselben Linie in EINEM Durchgang (Achim
        # 2026-12-09: »alles selbst ziehen«). Schwächen/gezielte Übungen bleiben einzeln.
        self._line_mode = bool(lines)
        self._run_due = {}
        self._line_slips = 0
        if self._line_mode:
            from opening_trainer.tree_session import group_into_lines
            runs = group_into_lines(items)
            self._run_due = {(tr.id, end): graded for tr, end, _c, graded in runs}
            self._line_runs = len(runs)
            items = [(tr, end, c) for tr, end, c, _g in runs]
        self._due_queue = list(items)
        self._due_total = len(self._due_queue)
        self._due_kind = kind
        self._session_replay = (list(items), eyebrow, kind)   # für »Neu«: dieselbe Übung
        self._due_passed = self._due_wobbled = self._due_learned = 0
        self._due_recall = set()
        self._due_retry = set()
        self._due_retried = self._due_retry_ok = 0
        if self._line_mode:
            for tree, nid, color in recall_items:       # ausgefallene Nachfragen (Neustart)
                self._due_recall.add((tree.id, nid))
                self._line_queue_again(tree, nid, color, start=0)
        self._drill_pause_token = None
        self.drill_next_btn.setVisible(False)
        self._hide_session_summary()
        self._due_session = True
        self._drill_manual = False
        self._update_nav_active(self.stack.currentIndex())   # Leiste: richtige Übung markieren
        self.tree_drill_feedback.setText("")
        self._set_drill_mode(eyebrow)
        self.tree_drill_combo.setVisible(False)
        self.drill_manual_check.setVisible(False)
        # Learn-Modus ist nur in Tages-/gezielten Runden wählbar — Schwächen werden
        # IMMER direkt abgefragt, dort hätte das Häkchen keine Wirkung.
        self.drill_learn_check.setVisible(kind != "weak")
        self.stack.setCurrentIndex(10)
        self._due_present_current()

    def _trees_for_source(self, src: str) -> list:
        """Alle (Auto-)Bäume, die aus dieser geladenen Quelle (Datei/Ordner) stammen."""
        from opening_trainer.tree_sync import pgn_files_of_source
        names = {f.name for f in pgn_files_of_source(src)} or {Path(src).name}
        return [t for t in self.tree_store.all() if t.headers.get("_source") in names]

    def _train_trees(self, trees, eyebrow: str) -> bool:
        """Übt genau diese Bäume: fällige/neue Stellungen zuerst (Tageslimit), sonst
        alles schon Gelernte. Gibt zurück, ob es hier Trainierbares gibt."""
        self._drill_idea = ""                     # Idee einer früheren Übung nicht mitnehmen
        items, trainable = self._limited_items(trees)
        if items:
            self._run_position_session(items, eyebrow)
        elif trainable:
            self._show_no_new_left()
        return trainable

    def _train_source(self, src: str) -> None:
        trees = self._trees_for_source(src)
        if not self._train_trees(trees, t("DATEI ÜBEN", "TRAIN FILE")):
            QtWidgets.QMessageBox.information(
                self, t("Nichts zu üben", "Nothing to train"),
                t("Diese Datei enthält (noch) keine trainierbaren Stellungen — ist ihr eine Seite zugeordnet?",
                  "This file has no trainable positions (yet) — is a side assigned to it?"))

    def _start_due_session(self, only_tree=None, only_side=None) -> None:
        self._drill_idea = ""                     # Idee einer früheren Übung nicht mitnehmen
        items = self._due_items(only_tree, only_side)
        # Nach einem Neustart: ausgefallene Nachfragen von heute gelernten Zügen ans Rundenende.
        recall = self._pending_recall_items(only_tree, only_side, skip=items)
        self._run_position_session(items, t("HEUTE FÄLLIG", "DUE TODAY"), kind="due", lines=True,
                                   recall_items=recall)

    def _weak_fens(self, limit=None) -> list:
        """FENs der offenen Fehlerstellungen über beide Seiten (häufigste zuerst)
        — Grundlage für die Schwächen-Kachel und die »Schwächen üben«-Sitzung.
        ``limit`` deckelt auf die N hartnäckigsten, ``None`` = alle."""
        from opening_trainer.tree_session import weak_position_fens
        return weak_position_fens(
            self.tree_store.by_side("white"),
            self.tree_store.by_side("black"),
            self.stats_store,
            limit=limit,
        )

    def _start_weak_session(self) -> None:
        """Übt gezielt nur die wackligen Stellungen (offene Fehler), häufigste
        zuerst und auf eine Runde gedeckelt — nutzt dieselbe Sitzungs-Maschinerie
        wie »Heute fällig«."""
        self._drill_idea = ""                     # Idee einer früheren Übung nicht mitnehmen
        self._drill_positions_for_fens(
            self._weak_fens(limit=WEAK_SESSION_LIMIT), t("SCHWÄCHEN", "WEAK SPOTS"), kind="weak")

    # --- Blitz-Sprint (Tempo-Auffrischung) -------------------------------

    def _start_blitz_session(self) -> None:
        """Startet einen Blitz-Sprint: gemischter Vorrat aller eigenen Stellungen,
        die Uhr läuft, jeder Treffer ein Punkt. Lernplan und Fehler-Statistik
        bleiben dabei unberührt — reine Tempo-Übung."""
        self._drill_idea = ""                     # Idee einer früheren Übung nicht mitnehmen
        from opening_trainer.tree_session import blitz_pool
        # Nur Stellungen, die schon gelernt sind (Achims Wahl 2026-12-05), ohne Lehrmaterial.
        pool = blitz_pool(self._trainable_trees("white"), self._trainable_trees("black"),
                          self.position_schedule)
        if not pool:
            has_rep = bool(self.tree_store.by_side("white") or self.tree_store.by_side("black"))
            QtWidgets.QMessageBox.information(
                self, t("Nichts zu üben", "Nothing to train"),
                t("Blitz fragt nur Stellungen ab, die du schon gelernt hast — davon gibt es noch keine. "
                  "Übe zuerst »Heute fällig«." if has_rep else
                  "Lade zuerst ein Repertoire — dann gibt es Stellungen für den Blitz.",
                  "Blitz only asks positions you have already learned — there are none yet. "
                  "Practise »Due today« first." if has_rep else
                  "Load a repertoire first — then there are positions to blitz."))
            return
        # Stellungsbuch beider vorkommender Farben JETZT bauen (kann ~1 s dauern), damit
        # die Uhr nach »Los« nicht darauf wartet.
        for _col in {c for _tr, _nid, c in pool}:
            self._transposition_book(_col)
        self._blitz_timer.stop()                   # »Neu« mitten in der Runde: alte Uhr anhalten
        self._drill_pause_token = None             # stehende Idee einer Übung nicht mitnehmen
        self.drill_next_btn.setVisible(False)
        self._blitz_pool = pool
        self._hide_session_summary()               # falls das Abschluss-Kärtchen noch stand
        self._blitz = True
        self._due_session = False
        self._blitz_over = False
        self._update_nav_active(self.stack.currentIndex())   # Leiste: richtige Übung markieren
        self._blitz_score = 0
        self._blitz_wrong = 0
        self._blitz_waiting = True                 # Uhr startet erst mit »Los« (Enter)
        self._blitz_busy = False
        self._blitz_ended = False
        self._blitz_round += 1
        self._blitz_remaining = BLITZ_SECONDS
        self._drill_manual = False
        self._tree_drill_wrong = False
        self._tree_wrong_played_san = None
        self._tree_wrong_logged = False
        self._set_drill_mode("⏱ BLITZ")
        n = len(pool)
        self.tree_drill_feedback.setText(plural_(
            n, f"{BLITZ_SECONDS} Sekunden, deine bisher einzige gelernte Stellung. Richtig = grün, "
               "falsch = rot (dann zeigt das Brett kurz den richtigen Zug).",
            f"{BLITZ_SECONDS} Sekunden, deine {n} gelernten Stellungen gemischt. Richtig = grün, "
            "falsch = rot (dann zeigt das Brett kurz den richtigen Zug).",
            f"{BLITZ_SECONDS} seconds, your 1 learned position. Right = green, wrong = red "
            "(the board then briefly shows the correct move).",
            f"{BLITZ_SECONDS} seconds, your {n} learned positions shuffled. Right = green, wrong = red "
            "(the board then briefly shows the correct move)."))
        # Normale Übe-Steuerung aus, Blitz-Anzeige an.
        self.tree_drill_combo.setVisible(False)
        self.drill_manual_check.setVisible(False)
        self.drill_learn_check.setVisible(False)
        self.drill_solution_btn.setVisible(False)  # Blitz: kein Zug-Verraten (Knopf + Taste)
        self.blitz_bar.setVisible(True)
        self._blitz_reserve_name_height(True)      # Uhr/Punkte springen nicht mit der Namenslänge
        self._blitz_update_labels()
        self._due_queue = self._blitz_shuffled()
        self._due_total = len(self._due_queue)
        self.stack.setCurrentIndex(10)
        self._blitz_present_current()
        self.blitz_go_btn.setVisible(True)
        self._drill_tone("", t("Bereit?", "Ready?"))   # vor »Los« ist noch niemand »am Zug«
        self.tree_drill_status.setText(t("Bereit? »Los« (oder Enter) startet die Uhr.",
                                         "Ready? »Go« (or Enter) starts the clock."))

    def _blitz_reserve_name_height(self, on: bool) -> None:
        """Im Blitz Platz für 3 Namenszeilen fest reservieren (oben ausgerichtet), sonst
        springen Uhr und Punktestand, wenn der Eröffnungsname 1–3 Zeilen hat. Aus = normal."""
        lab = self.tree_drill_name
        if on:
            lab.ensurePolished()                   # Schrift aus dem Stylesheet, nicht die Vorgabe
            probe = QtWidgets.QLabel("X\nX\nX")      # so hoch, wie Qt drei Zeilen wirklich setzt
            probe.setFont(lab.font())
            m = lab.contentsMargins()
            h = probe.sizeHint().height() + m.top() + m.bottom()
            lab.setMinimumHeight(h)
            lab.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop)
        else:
            lab.setMinimumHeight(0)
            lab.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)   # QLabel-Vorgabe

    def _blitz_go(self) -> None:
        """»Los«: erst jetzt läuft die Uhr, erst jetzt sind Züge möglich."""
        if not self._blitz or not self._blitz_waiting or self._blitz_over:
            return
        self._blitz_waiting = False
        self.blitz_go_btn.setVisible(False)
        self._drill_tone("")                       # »Bereit?« weg, normale Überschrift
        self.tree_drill_status.setText(t("Du bist am Zug.", "Your move."))
        self._blitz_update_labels()
        self._blitz_timer.start()

    def _drill_tone(self, tone: str, title: str | None = None) -> None:
        """Statuszeile einfärben: "ok" = grün (richtig), "bad" = rot (falsch), "" = normal.
        ``title`` überschreibt die Überschrift (Farbe/tone bleibt) — für Zustände, in denen
        »Du bist am Zug« nicht stimmt (Lösung, Linienende, Zeit abgelaufen …)."""
        if title is None:
            title = {"ok": t("Richtig", "Correct"), "bad": t("Leider falsch", "Not quite")}.get(
                tone, t("Du bist am Zug", "Your move"))
        if hasattr(self, "drill_title"):
            self.drill_title.setText(title)
            self.drill_title.setProperty("tone", tone)
            self.drill_title.style().unpolish(self.drill_title)
            self.drill_title.style().polish(self.drill_title)
        lab = self.tree_drill_status
        if (lab.property("tone") or "") == tone:
            return
        lab.setProperty("tone", tone)
        lab.style().unpolish(lab)
        lab.style().polish(lab)

    def _blitz_shuffled(self) -> list:
        items = list(self._blitz_pool)
        random.shuffle(items)
        return items

    def _blitz_update_labels(self) -> None:
        self.blitz_clock.setText(f"{self._blitz_remaining}")
        # Letzte 10 Sekunden: Uhr rot (nur während die Uhr läuft).
        low = (self._blitz and not self._blitz_waiting and not self._blitz_over
               and self._blitz_remaining <= 10)
        tone = "bad" if low else ""
        if (self.blitz_clock.property("tone") or "") != tone:
            self.blitz_clock.setProperty("tone", tone)
            self.blitz_clock.style().unpolish(self.blitz_clock)
            self.blitz_clock.style().polish(self.blitz_clock)
        self.blitz_score_label.setText(t(f"✓ {self._blitz_score}   ✗ {self._blitz_wrong}",
                                         f"✓ {self._blitz_score}   ✗ {self._blitz_wrong}"))

    def _blitz_present_current(self) -> None:
        """Zeigt die aktuelle Blitz-Stellung — ohne Learn-Modus, ohne »X von Y«.
        Ist der Vorrat leer, wird neu gemischt: in 60 s gehen die Aufgaben nie aus."""
        if not self._due_queue:
            self._due_queue = self._blitz_shuffled()
        tree, node_id, color = self._due_queue[0]
        from opening_trainer.position_training import PositionTrainer
        self._tree_trainer = PositionTrainer(tree, color, start_node_id=node_id, auto_opponent=True,
                                             **self._transposition_book(color))
        self._tree_drill_wrong = False
        self._tree_wrong_played_san = None
        self._tree_wrong_logged = False
        self._drill_learn_active = False
        self.tree_drill_board.edit_mode = False
        self.tree_drill_board.train_color = color
        # Kopfzeile (»Du spielst Weiß/Schwarz · …«) setzt _drill_update_context.
        self._drill_tone("")
        last = None
        if self._tree_trainer.last_move_uci:
            m = chess.Move.from_uci(self._tree_trainer.last_move_uci)
            last = (m.from_square, m.to_square)
        self.tree_drill_board.set_flipped(color == chess.BLACK)
        self.tree_drill_board.reset_user_flip()
        self.tree_drill_board.set_board(self._tree_trainer.board, last_move=last)
        self.tree_drill_status.setText(t("Du bist am Zug.", "Your move."))
        self._drill_update_context()
        self._drill_sync_eval()

    def _blitz_advance(self) -> None:
        if self._due_queue:
            self._due_queue.pop(0)
        self._blitz_present_current()

    def _blitz_after_pause(self, round_id: int) -> None:
        """Nach der kurzen Grün-/Rot-Pause zur nächsten Stellung — nur wenn die Runde
        noch dieselbe ist und läuft (Zeitablauf/Verlassen/Neu entwerten den Timer)."""
        if round_id != self._blitz_round or not self._blitz or self._blitz_over:
            return
        self._blitz_busy = False
        self._blitz_advance()

    def _blitz_answer(self, right: bool, move: chess.Move, fen_before: str, expected_san: str | None) -> None:
        """Blitz-Antwort zeigen: richtig = Zug GRÜN + »✓ Richtig«; falsch = Zielfeld ROT,
        richtiger Zug GRÜN + »✗ Falsch — richtig: …«. Dann kurz warten und weiter.
        Ein Fehler zählt (✗), Raten bis es passt gibt es nicht mehr."""
        self._blitz_busy = True
        self._blitz_last_right = right
        board = self.tree_drill_board
        if right:
            self._blitz_score += 1
            after = chess.Board(fen_before)
            after.push(move)
            board.set_board(after)
            board.show_correct(move.from_square, move.to_square)
            self._drill_tone("ok")
            self.tree_drill_status.setText(t("✓ Richtig", "✓ Correct"))
            pause = BLITZ_RIGHT_MS
        else:
            # Falsch = NUR ROT (beide Felder des falschen Zuges). Erst danach, wenn das
            # Rot weg ist, erscheint der richtige Zug GRÜN — nie beide Farben zugleich.
            self._blitz_wrong += 1
            board.mark_wrong(move.to_square, move.from_square)
            self._drill_tone("bad")
            self.tree_drill_status.setText(t("✗ Falsch", "✗ Wrong"))
            r = self._blitz_round
            self._blitz_update_labels()
            QtCore.QTimer.singleShot(BLITZ_WRONG_RED_MS, lambda: self._blitz_show_answer(r, expected_san))
            return
        self._blitz_update_labels()
        r = self._blitz_round
        QtCore.QTimer.singleShot(pause, lambda: self._blitz_after_pause(r))

    def _blitz_show_answer(self, round_id: int, expected_san: str | None) -> None:
        """Nach dem Rot: richtigen Zug BLAU zeigen (gezeigt), dann weiter zur nächsten Stellung."""
        if round_id != self._blitz_round or not self._blitz or self._blitz_over:
            return
        board = self.tree_drill_board
        board._clear_wrong()
        sol = self._tree_trainer.expected_solution() if self._tree_trainer else None
        if sol is not None:
            m = chess.Move.from_uci(sol.uci)
            board.show_solution(m.from_square, m.to_square)
        san = self._reptree_germ(expected_san or (sol.san if sol else "")) or "—"
        self._drill_tone("", t("Lösung", "Solution"))   # gezeigt = blau, nicht »du warst richtig«
        self.tree_drill_status.setText(t(f"Richtig ist {san}", f"The move is {san}")
                                       + self._also_prepared_text(expected_san))
        QtCore.QTimer.singleShot(BLITZ_ANSWER_MS, lambda: self._blitz_after_pause(round_id))

    def _blitz_tick(self) -> None:
        self._blitz_remaining -= 1
        if self._blitz_remaining <= 0:
            self._blitz_remaining = 0
            self._blitz_update_labels()
            self._blitz_finish()
            return
        self._blitz_update_labels()

    def _blitz_finish(self) -> None:
        """Zeit abgelaufen: Uhr stoppen, Brett sperren, Endstand zeigen.
        Der Trainer bleibt erhalten (``_blitz_over`` sperrt Züge), damit
        »Lösung zeigen« die letzte Stellung noch farbig markieren kann."""
        self._blitz_timer.stop()
        self._blitz_over = True
        tr = self._tree_trainer
        if self._blitz_busy and self._blitz_last_right and tr is not None:
            # Zeit lief in der Grün-Pause ab: das Brett zeigt noch den eigenen Zug, der
            # Trainer steht schon nach der Gegnerantwort. Die echte Stellung zeigen, damit
            # »Lösung zeigen« zur sichtbaren Stellung passt (Red-Team M1).
            last = None
            if tr.last_move_uci:
                m = chess.Move.from_uci(tr.last_move_uci)
                last = (m.from_square, m.to_square)
            self.tree_drill_board.set_board(tr.board, last_move=last)
            self._drill_update_context()
        self._blitz_busy = False
        self._blitz_update_labels()                # Uhr nicht mehr rot
        self.drill_solution_btn.setVisible(True)   # nach Ablauf darf man nachsehen (zählt nicht mehr)
        self._drill_tone("", t("Zeit abgelaufen", "Time's up"))
        self.tree_drill_status.setText(self._blitz_result_text(t("⏱ Zeit!", "⏱ Time!")))
        self.tree_drill_feedback.setText("")

    def _blitz_result_text(self, head: str) -> str:
        return head + " " + t(
            f"{self._blitz_score} richtig · {self._blitz_wrong} falsch. »Neu« startet eine neue Runde.",
            f"{self._blitz_score} correct · {self._blitz_wrong} wrong. »Restart« for another round.")

    def _blitz_stop(self, left_page: bool = False) -> None:
        """Blitz beenden: Uhr stoppen, Anzeige und Modus aus.

        ``left_page``: die Übe-Seite wurde mitten in der Runde verlassen. Dann wird die
        Seite in einen ruhenden »Runde beendet«-Zustand gesetzt (kein Trainer mehr) —
        sonst stand nach »Zurück« ein scheinbares Blitz-Brett da, dessen Züge in Lernplan
        und Statistik landeten (Red-Team 2026-12-05)."""
        was_running = self._blitz
        self._blitz_timer.stop()
        self._blitz_round += 1                    # offene Pausen-Timer entwerten
        self._blitz = False
        self._blitz_over = False
        self._blitz_waiting = False
        self._blitz_busy = False
        self.blitz_bar.setVisible(False)
        self.blitz_go_btn.setVisible(False)
        self.drill_solution_btn.setVisible(True)
        self._blitz_reserve_name_height(False)    # Namens-Platz nur im Blitz reserviert
        self._blitz_ended = bool(left_page and was_running)
        if self._blitz_ended:
            self._tree_trainer = None
            self.drill_solution_btn.setVisible(False)   # ohne Trainer gäbe es nichts zu zeigen
            b = self.tree_drill_board
            b.correct_squares = b.solution_squares = b.wrong_square = None
            b.update()
            self._drill_tone("", t("Runde beendet", "Round ended"))
            self.tree_drill_status.setText(self._blitz_result_text(t("Blitz-Runde beendet:", "Blitz round ended:")))
            self.tree_drill_feedback.setText("")
            self.tree_drill_line.setText("")
            self.tree_drill_note.setVisible(False)
        self._drill_sync_solution_btn()           # nie fälschlich grau bleiben (und ohne Trainer grau)

    def _drill_positions_for_fens(self, fens, eyebrow: str, kind: str = "targeted") -> None:
        """Lenkt die alten Einzelstellungs-Drills (Statistik-Fehler, »Fehler
        üben«, Partie-Abweichung) auf eine stellungs-basierte Sitzung um, indem
        jede Stellung über die Bäume auf (tree, node, color) aufgelöst wird."""
        items = []
        for fen in fens:
            loc = self._locate_in_trees(fen)
            if loc is not None:
                items.append(loc)
        if items:
            self._run_position_session(items, eyebrow, kind=kind)
        else:
            # Nicht kommentarlos nichts tun: die Stellungen gehören zu keinem
            # geladenen Repertoire (mehr) — z. B. Datei entfernt/umbenannt.
            QtWidgets.QMessageBox.information(
                self, t("Nichts zu üben", "Nothing to train"),
                t("Diese Stellungen gehören zu keinem geladenen Repertoire mehr — "
                  "vielleicht wurde die Eröffnung entfernt oder umbenannt.",
                  "These positions no longer belong to any loaded repertoire — "
                  "the opening may have been removed or renamed."))

    def _locate_in_trees(self, fen: str):
        """(tree, node_id, color) für eine Stellung (FEN) über beide Seiten,
        sonst ``None``. EPD = die ersten vier FEN-Felder."""
        from opening_trainer.tree_session import build_user_position_index, locate_position
        epd = " ".join(fen.split(" ")[:4])
        for side_name, color in (("white", chess.WHITE), ("black", chess.BLACK)):
            index = build_user_position_index(self.tree_store.by_side(side_name), color)
            hit = locate_position(index, epd)
            if hit is not None:
                return (hit[0], hit[1], color)
        return None

    def _hide_session_summary(self) -> None:
        """Kärtchen weg, normale Drill-Ansicht zurück (Brett + per-Stellung-Zeilen)."""
        self.drill_summary.setVisible(False)
        for w in (self.tree_drill_board, self.tree_drill_name,
                  self.tree_drill_status, self.tree_drill_feedback,
                  self.drill_action_row, self.drill_back_btn):
            w.setVisible(True)

    @contextlib.contextmanager
    def _forecast_once(self):
        """Innerhalb dieses Blocks wird die Fälligkeits-Übersicht nur EINMAL gerechnet (sie läuft
        über alle Stellungen; »Heute fällig« fragte sie sonst je Zeile neu ab, 10 s Wartezeit)."""
        outer = getattr(self, "_fc_memo", None)
        if outer is None:
            self._fc_memo = {}
        try:
            yield
        finally:
            if outer is None:
                self._fc_memo = None

    def _due_forecast_all(self) -> dict:
        """Fällig-Vorschau über beide Seiten zusammengefasst (heute/morgen/Woche/neu)."""
        from opening_trainer.tree_session import due_forecast
        memo = getattr(self, "_fc_memo", None)
        if memo:
            return dict(memo["fc"])
        today = date.today()
        fc = {"today": 0, "tomorrow": 0, "week": 0, "new": 0}
        for side_name, color in (("white", chess.WHITE), ("black", chess.BLACK)):
            f = due_forecast(self._trainable_trees(side_name), color, self.position_schedule, today)
            for k in fc:
                fc[k] += f.get(k, 0)
        if memo is not None:
            memo["fc"] = dict(fc)
        return fc

    def _show_session_summary(self) -> None:
        """Sitzungs-Abschluss-Kärtchen mit ehrlichen Zahlen + passender Weiter-Aktion."""
        for w in (self.tree_drill_board, self.tree_drill_combo, self.drill_manual_check,
                  self.drill_learn_check, self.tree_drill_name, self.tree_drill_line,
                  self.tree_drill_note, self.tree_drill_status, self.tree_drill_feedback,
                  self.drill_action_row, self.blitz_bar,
                  self.drill_back_btn):
            w.setVisible(False)

        def _primary_weak(n):    # Haupt-Knopf: »Schwächen üben (N)«
            self._summary_primary_kind = "weak"
            self.drill_summary_primary.setText(
                t(f"▶  Schwächen üben ({n})", f"▶  Drill weak spots ({n})"))
            self.drill_summary_primary.setVisible(True)

        def _primary_none():
            self._summary_primary_kind = None
            self.drill_summary_primary.setVisible(False)

        if not self._due_total:
            # Nur bei »Heute üben« mit leerem Lernplan erreichbar.
            if not self.tree_store.all():
                self.drill_summary_title.setText(t("Noch kein Repertoire", "No repertoire yet"))
                self.drill_summary_stats.setText(t(
                    "Lade zuerst eine PGN-Datei: Einstellungen → Geladene Dateien.",
                    "Load a PGN file first: Settings → Loaded files."))
            else:
                self.drill_summary_title.setText(t("Nichts fällig 🎉", "Nothing due 🎉"))
                self.drill_summary_stats.setText(t(
                    "Für heute ist alles wiederholt — schau morgen wieder vorbei.",
                    "Everything's reviewed for today — come back tomorrow."))
            self.drill_summary_next.setText("")
            weak = len(self._weak_fens())
            _primary_weak(weak) if weak else _primary_none()
            self._present_summary_page()
            return

        # --- abgeschlossene Runde: Zahlen (für alle Sitzungstypen gleich) ---
        self.drill_summary_title.setText(t("Geschafft! 🎉", "Done! 🎉"))
        parts_de, parts_en = [], []
        if self._due_passed:
            parts_de.append(f"{self._due_passed} auf Anhieb")
            parts_en.append(f"{self._due_passed} first try")
        if self._due_wobbled:
            parts_de.append(f"{self._due_wobbled} mit Hilfe")
            parts_en.append(f"{self._due_wobbled} with help")
        if self._due_learned:
            parts_de.append(f"{self._due_learned} neu gelernt")
            parts_en.append(f"{self._due_learned} newly learned")
        if self._line_slips:
            parts_de.append("1 bekannter Zug unterwegs vergessen" if self._line_slips == 1
                            else f"{self._line_slips} bekannte Züge unterwegs vergessen")
            parts_en.append("1 known move forgotten on the way" if self._line_slips == 1
                            else f"{self._line_slips} known moves forgotten on the way")
        if self._due_retried:
            parts_de.append(f"{self._due_retry_ok} von {self._due_retried} Fehlern beim zweiten Mal richtig")
            parts_en.append(f"{self._due_retry_ok} of {self._due_retried} misses right the second time")
        done = self._due_passed + self._due_wobbled + self._due_learned
        detail_de = (" — " + " · ".join(parts_de)) if parts_de else ""
        detail_en = (" — " + " · ".join(parts_en)) if parts_en else ""
        noun_de = "Stellung" if done == 1 else "Stellungen"
        noun_en = "position" if done == 1 else "positions"
        if self._line_mode and self._line_runs:
            n = self._line_runs
            noun_de = ("fälliger Zug" if done == 1 else "fällige Züge") + \
                (" in 1 Linie" if n == 1 else f" in {n} Linien")
            noun_en = ("due move" if done == 1 else "due moves") + \
                (" in 1 line" if n == 1 else f" in {n} lines")
        self.drill_summary_stats.setText(t(
            f"{done} {noun_de} geübt{detail_de}",
            f"{done} {noun_en} practised{detail_en}"))

        # --- Vorschau + Haupt-Knopf: passend zum Sitzungstyp ---
        if self._due_kind == "weak":
            remaining = len(self._weak_fens())
            if remaining:
                sp = "Stellung" if remaining == 1 else "Stellungen"
                self.drill_summary_next.setText(t(
                    f"Noch {remaining} wacklige {sp} übrig.",
                    f"{remaining} weak spot{'s' if remaining != 1 else ''} still to go."))
                self.drill_summary_primary.setText(
                    t(f"▶  Weiter: Schwächen üben ({remaining})",
                      f"▶  Keep drilling weak spots ({remaining})"))
                self._summary_primary_kind = "weak"
                self.drill_summary_primary.setVisible(True)
            else:
                self.drill_summary_next.setText(t(
                    "Alle Schwächen abgearbeitet — stark! 💪",
                    "All weak spots cleared — nice! 💪"))
                _primary_none()
        else:
            # due / targeted: Lernplan-Vorschau
            fc = self._due_forecast_all()
            if fc["today"] > 0:
                self.drill_summary_next.setText(t(
                    f"Heute noch offen: {fc['today']}.",
                    f"Still open today: {fc['today']}."))
                self._summary_primary_kind = "continue"
                self.drill_summary_primary.setText(t("▶  Weiter üben", "▶  Keep training"))
                self.drill_summary_primary.setVisible(True)
            else:
                self.drill_summary_next.setText(t(
                    f"Alles erledigt. Morgen wieder fällig: {fc['tomorrow']}.",
                    f"All done. Due again tomorrow: {fc['tomorrow']}."))
                weak = len(self._weak_fens())
                _primary_weak(weak) if weak else _primary_none()
            practised = self._day().practised if self._due_kind == "due" else 0
            if practised:
                self.drill_summary_next.setText(self.drill_summary_next.text() + t(
                    f"  Heute insgesamt geübt: {practised}.", f"  Practised today in total: {practised}."))
        self._present_summary_page()

    def _present_summary_page(self) -> None:
        """Ergebnisseite (Seite 19) aus denselben Zahlen füllen wie früher die Karte."""
        self.drill_summary.setVisible(True)     # Zustandsmarke »Runde ist zu Ende« (die Karte selbst liegt hinter Seite 19)
        due_kind = getattr(self, "_due_kind", "due")
        weak_n = len(self._weak_fens())
        d = {"eyebrow": "", "rows": [], "fraction": None, "note": "", "primary": "", "weak": ""}
        if not self._due_total:
            d["title"] = self.drill_summary_title.text()
            d["sub"] = self.drill_summary_stats.text()
        else:
            done = self._due_passed + self._due_wobbled + self._due_learned
            noun_de = "Stellung" if done == 1 else "Stellungen"
            noun_en = "position" if done == 1 else "positions"
            if self._line_mode and self._line_runs:
                n = self._line_runs
                noun_de = ("fälliger Zug" if done == 1 else "fällige Züge") + (" in 1 Linie" if n == 1 else f" in {n} Linien")
                noun_en = ("due move" if done == 1 else "due moves") + (" in 1 line" if n == 1 else f" in {n} lines")
            d["eyebrow"] = t("Runde geschafft", "Round finished")
            d["title"] = t(f"{done} {noun_de} geübt", f"{done} {noun_en} practised")
            fc = self._due_forecast_all()
            practised = self._day().practised if due_kind == "due" else 0
            if due_kind == "weak":
                d["sub"] = self.drill_summary_next.text()
            else:
                open_n = fc["today"]
                if practised:
                    d["sub"] = t(f"Heute hast du {practised} Stellungen geübt. {open_n} sind noch offen.",
                                 f"Today you practised {practised} positions. {open_n} are still open.")
                    d["fraction"] = practised / max(1, practised + open_n)
                else:
                    d["sub"] = self.drill_summary_next.text()
                    d["fraction"] = done / max(1, done + open_n)
            d["rows"] = [
                (self._due_passed, "ok", t("auf Anhieb richtig", "right first time")),
                (self._due_wobbled, "warn", t("mit Hilfe", "with help")),
                (self._due_learned, "neutral", t("neu gelernt", "newly learned")),
            ]
            notes = []
            if self._line_slips:
                notes.append(t(f"{self._line_slips} bekannte Züge unterwegs vergessen.",
                               f"{self._line_slips} known moves forgotten on the way."))
            if self._due_retried:
                notes.append(t(f"{self._due_retry_ok} von {self._due_retried} Fehlern waren beim zweiten Mal richtig.",
                               f"{self._due_retry_ok} of {self._due_retried} misses were right the second time."))
            d["note"] = " ".join(notes)
        kind = getattr(self, "_summary_primary_kind", None)
        if kind == "continue":
            d["primary"] = t("Weiter üben", "Keep training")
        elif kind == "weak":
            d["primary"] = t(f"Weiter: Schwächen üben ({weak_n})", f"Keep drilling weak spots ({weak_n})")
        if weak_n and kind != "weak":
            d["weak"] = t("Schwächen üben", "Drill weak spots")
        self.summary_page.fill(d)
        self.stack.setCurrentIndex(19)
        while self._nav_history and self._nav_history[-1] in (10, 19):   # »Zurück« führt NICHT in die leere Übungsseite
            self._nav_history.pop()
        self._update_nav_active(19)

    def _drill_summary_primary_action(self) -> None:
        if self._summary_primary_kind == "continue":
            self._start_due_session()
        elif self._summary_primary_kind == "weak":
            self._start_weak_session()

    def _due_present_current(self) -> None:
        self._drill_tone("")
        if not self._due_queue:
            self._tree_trainer = None
            self._show_session_summary()
            return
        # Die bleibende Rückmeldezeile gehört ab jetzt zur VORIGEN Stellung — sonst
        # sieht »✓ Sitzt« unter einer neuen Stellung aus, als säße die schon.
        prev = t("Vorige Stellung: ", "Previous position: ")
        fb = self.tree_drill_feedback.text()
        if fb and not fb.startswith(prev):
            self.tree_drill_feedback.setText(prev + fb)
        if self._line_active():
            self._line_start_run()
            return
        tree, node_id, color = self._due_queue[0]
        recall = (tree.id, node_id) in self._due_recall
        retry = (tree.id, node_id) in self._due_retry
        from opening_trainer.position_training import PositionTrainer
        self._tree_trainer = PositionTrainer(tree, color, start_node_id=node_id, auto_opponent=True,
                                             **self._transposition_book(color))
        self._tree_drill_wrong = False
        self._tree_wrong_played_san = None
        self._tree_wrong_logged = False
        self.tree_drill_board.edit_mode = False
        self.tree_drill_board.train_color = color
        done = self._due_total - len(self._due_queue)
        self.tree_drill_name.setText(self._tname_unique(tree))
        last = None
        if self._tree_trainer.last_move_uci:
            m = chess.Move.from_uci(self._tree_trainer.last_move_uci)
            last = (m.from_square, m.to_square)
        self.tree_drill_board.set_flipped(color == chess.BLACK)
        self.tree_drill_board.reset_user_flip()                # neue Übungsstellung
        self.tree_drill_board.set_board(self._tree_trainer.board, last_move=last)
        from opening_trainer.scheduler import is_new
        epd = self._tree_trainer.board.epd()
        # Schwächen-Runde: immer direkt abfragen (nicht erst zeigen) — man will
        # genau die wackligen Stellungen geprüft bekommen, nicht vorgesagt.
        learn = bool(self._drill_learn_new and self._due_kind != "weak"
                     and is_new(self.position_schedule.card_for(epd)))
        self._drill_learn_active = learn
        if learn:
            # Learn-Modus: den vorgesehenen Zug BLAU zeigen — du spielst ihn gleich nach.
            sol = self._tree_trainer.expected_solution()
            san = sol.san if sol else "—"
            if sol is not None:
                m = chess.Move.from_uci(sol.uci)
                self.tree_drill_board.show_solution(m.from_square, m.to_square)
            self.tree_drill_status.setText(t(
                f"Neu — Stellung {done + 1} von {self._due_total}. Der Zug hier ist {san} "
                "(blau markiert). Spiel ihn jetzt auf dem Brett nach.",
                f"New — position {done + 1} of {self._due_total}. The move here is {san} "
                "(marked blue). Now play it on the board."))
        elif retry:
            self.tree_drill_status.setText(t(
                f"Noch einmal (vorhin falsch) — Stellung {done + 1} von {self._due_total}. Du bist am Zug.",
                f"Once more (missed earlier) — position {done + 1} of {self._due_total}. Your move."))
        elif recall:
            self.tree_drill_status.setText(t(
                f"Noch einmal (eben gelernt) — Stellung {done + 1} von {self._due_total}. Du bist am Zug.",
                f"Once more (just learned) — position {done + 1} of {self._due_total}. Your move."))
        else:
            title_de, title_en = {"due": ("Heute fällig", "Due today"),
                                  "weak": ("Schwächen", "Weak spots")}.get(self._due_kind, ("Übung", "Drill"))
            self.tree_drill_status.setText(t(
                f"{title_de} — Stellung {done + 1} von {self._due_total}. Du bist am Zug.",
                f"{title_en} — position {done + 1} of {self._due_total}. Your move."))
        self._drill_update_context()
        self._drill_sync_eval()

    def _drill_sync_eval(self) -> None:
        """Bewertungsbalken beim Üben: grau, solange die Antwort offen ist (er würde
        sie sonst verraten), im Blitz ganz aus; nach Fehler/Lösung/Linienende sichtbar."""
        from opening_trainer.eval_lookup import bar_state
        tr = self._tree_trainer
        answer_open = bool(
            tr is not None and not tr.is_finished() and tr.is_user_turn()
            and not self._drill_learn_active and not self._tree_drill_wrong)
        self.drill_panel.set_state(bar_state(True, blitz=self._blitz, answer_open=answer_open))
        self._drill_sync_solution_btn()

    def _drill_sync_solution_btn(self) -> None:
        """»Lösung zeigen« nur, wo es einen eigenen Zug zu zeigen gibt: nicht am Linienende,
        nicht beim Gegnerzug (manueller Modus), nicht ohne Trainer/Farbe. Sichtbarkeit
        (Blitz) regeln die Aufrufer wie bisher — hier nur aktiv/grau."""
        tr = self._tree_trainer
        ok = bool(tr is not None and tr.node.id in tr.tree.nodes    # im Editor gelöscht?
                  and not tr.is_finished() and tr.is_user_turn())
        self.drill_solution_btn.setEnabled(ok)

    def _drill_update_context(self) -> None:
        """Vereinte Ansicht: zeigt die Linie bis hierher (»wo bin ich?«) und die
        »Idee« (Kommentar des vorgesehenen Zuges, falls vorhanden)."""
        tr = self._tree_trainer
        if tr is None:
            self.tree_drill_line.setText("")
            self.tree_drill_note.setText("")
            self.tree_drill_note.setVisible(False)
            return
        # Zugfolge »wie im Buch«: 1.e4 c6 2.d4 d5 (englische Notation, Entscheidung 2026-12-01)
        from opening_trainer.catalog import mainline_text
        moves = [mv.uci() for mv in tr.board.move_stack]
        name = self._tname_drill(tr.tree, len(moves))
        if self._blitz:                          # Weiß/Schwarz wechseln zufällig
            name = (t("Du spielst Weiß", "You play White") if tr.side == chess.WHITE
                    else t("Du spielst Schwarz", "You play Black")) + " · " + name
        import re as _re
        m_ = _re.match(r"^([A-E]\d\d) · (.*)$", name)
        side_txt = t("du spielst Weiß", "you play White") if tr.side == chess.WHITE else t("du spielst Schwarz", "you play Black")
        if m_:
            self.drill_eyebrow.setText(f"{m_.group(1)}, {side_txt}")
            name = m_.group(2)
        else:
            self.drill_eyebrow.setText(side_txt[0].upper() + side_txt[1:])
        self.tree_drill_name.setText(name)
        self._drill_update_progress()
        line = mainline_text(moves, max_plies=len(moves), start_fen=tr.tree.start_fen or None)
        if tr.is_user_turn() and not tr.is_finished():
            line = (line + "  …?") if line else t("Du bist am Zug …?", "Your move …?")
        self.tree_drill_line.setText(line)
        # Idee = Kommentar zu DEINEM eben beantworteten Zug — erst NACH der Antwort,
        # sonst verrät der Kommentar den gesuchten Zug (Prüfung 2026-12-05: ~100 Fälle).
        note = "" if self._blitz else (getattr(self, "_drill_idea", "") or "")
        self.tree_drill_note.setText(note)
        self.tree_drill_note.setVisible(bool(note))

    def _set_drill_mode(self, label: str) -> None:
        """Übungsart merken (Eyebrow-Text zeigt danach ECO + Seite, siehe _drill_update_context)."""
        self.drill_eyebrow.setProperty("mode", label)
        self.drill_eyebrow.setText(label.capitalize())

    def _drill_update_progress(self) -> None:
        """Kopfzeile: »Noch N Zugfolgen, M heute geübt« + dünner Balken (nur in Runden).
        »Heute fällig« übt Zugfolgen; eine davon kann mehrere fällige Stellungen enthalten."""
        on = bool(getattr(self, "_due_session", False)) and getattr(self, "_due_total", 0) > 0 and not self._blitz
        self.drill_progress_lbl.setVisible(on)
        self.drill_progress_bar.setVisible(on)
        if not on:
            return
        left = len(self._due_queue)
        practised = self._day().practised
        if self._line_mode:
            rest = t(f"Noch {n_(left, 'Zugfolge', 'Zugfolgen', '', '')}", f"{n_(left, '', '', 'line', 'lines')} left")
        else:
            rest = t(f"Noch {left} fällig", f"{left} still due")
        self.drill_progress_lbl.setText(f"<b>{rest}</b>, " + t(f"{practised} heute geübt", f"{practised} practised today"))
        done = self._due_total - left
        self.drill_progress_bar.set_fraction(done / self._due_total if self._due_total else 0.0)

    def _tree_drill_present(self) -> None:
        tr = self._tree_trainer
        if tr is None:
            return
        self._drill_tone("")
        last = None
        if tr.last_move_uci:
            m = chess.Move.from_uci(tr.last_move_uci)
            last = (m.from_square, m.to_square)
        self.tree_drill_board.set_flipped(tr.side == chess.BLACK)
        self.tree_drill_board.set_board(tr.board, last_move=last)
        if tr.is_finished():
            self._drill_tone("", t("Linie zu Ende", "End of line"))
            self.tree_drill_status.setText(t("Linie zu Ende 🎉 — »Neu« startet von vorn.",
                                             "End of line 🎉 — »Restart« to begin again."))
        elif not tr.is_user_turn():
            self._drill_tone("", t("Gegner am Zug", "Opponent to move"))
            opp = self._tcolor(chess.WHITE if tr.side == chess.BLACK else chess.BLACK)
            opts = self._reptree_germ(", ".join(sorted(tr.opponent_moves().values())))
            self.tree_drill_status.setText(t(
                f"{opp} am Zug — spiel eine deiner vorbereiteten Optionen: {opts}",
                f"{opp} to move — play one of your prepared options: {opts}"))
        else:
            self.tree_drill_status.setText(t("Du bist am Zug.", "Your move."))
        self._drill_update_context()
        self._drill_sync_eval()

    def _drill_toggle_learn(self, checked: bool) -> None:
        self._drill_learn_new = checked
        if self._due_session and self._due_queue:
            self._due_present_current()        # aktuelle Stellung passend neu zeigen

    def _drill_learn_move(self, move: chess.Move) -> None:
        """Learn-Modus: der gezeigte (blaue) Zug muss nachgespielt werden. Ein anderer
        Zug wird nur kurz rot markiert — er zählt NICHT als Fehler (du lernst ja gerade)."""
        tr = self._tree_trainer
        sol = tr.expected_solution() if tr is not None else None
        if sol is None:
            return
        if move.uci() != sol.uci:
            self.tree_drill_board.flash_wrong(move.to_square, move.from_square)
            self._drill_tone("bad")
            san = self._reptree_germ(sol.san)
            self.tree_drill_status.setText(t(
                f"Das war nicht der gezeigte Zug. Spiel {san} nach (blau markiert).",
                f"That wasn't the move shown. Play {san} (marked blue)."))
            return
        self._drill_mark_learned(move)

    def _drill_mark_learned(self, move: chess.Move) -> None:
        """Gezeigten Zug richtig nachgespielt: die Stellung ist »gelernt«. Sie wird für
        morgen eingeplant und kommt am Ende DIESER Runde noch einmal zur echten Abfrage.
        In die Trefferquote geht sie NICHT ein — Nachspielen ist kein Wissen."""
        tr = self._tree_trainer
        if tr is None or not self._drill_learn_active:
            return
        if self._line_active():
            self._line_mark_learned(move)
            return
        epd = tr.board.epd()
        hit = next((k for k in tr.tree.children_of(tr.node.id) if k.move_uci == move.uci()), None)
        self._set_drill_idea(tr.board.copy(), hit)  # das »Warum« gleich beim Lernen zeigen
        new_card = schedule_review(self.position_schedule.card_for(epd), True, date.today())
        self.position_schedule.set_card(epd, new_card)
        self.position_schedule.save(self.position_schedule_path)
        self._drill_learn_active = False
        self.tree_drill_feedback.setText(t(
            "Gelernt — kommt am Ende dieser Runde noch einmal zur Abfrage.",
            "Learned — you'll be asked once more at the end of this round."))
        if self._due_session:
            self._due_learned += 1
            self._day_note(practised=1, learned_epd=epd)
        if self._due_queue:
            item = self._due_queue.pop(0)
            if self._due_session:                 # am Rundenende ohne Hilfe abfragen
                self._due_recall.add((item[0].id, item[1]))
                self._due_queue.append(item)
                self._due_total += 1
        self._drill_show_right(tr.board, move, self._due_present_current)

    def _drill_show_right(self, board_before, move: chess.Move, then) -> None:
        """Richtig gespielten Zug kurz GRÜN zeigen (Brett + Zeile), dann ``then``."""
        after = board_before.copy()
        after.push(move)
        board = self.tree_drill_board
        board.set_board(after, last_move=None)
        board.show_correct(move.from_square, move.to_square)
        self._drill_tone("ok")
        self.tree_drill_status.setText(t("✓ Richtig", "✓ Correct"))
        # Gibt es eine Idee zu diesem Zug, bleibt die Stellung damit stehen, bis man
        # »Weiter« drückt — die Erklärung gehört zu DIESER Stellung, nicht zur nächsten.
        wait_for_reader = bool(not self._blitz and getattr(self, "_drill_idea", ""))
        if DRILL_RIGHT_MS <= 0 and not wait_for_reader:
            then()
            return
        token = self._tree_trainer
        self._drill_pause_token = token

        def _go():
            if self._drill_pause_token is not token:   # inzwischen andere Übung/Stellung
                return
            self._drill_pause_token = None
            if wait_for_reader:
                self.drill_next_btn.setVisible(False)
                self._drill_idea = ""                  # gelesen — nicht unter der nächsten Stellung
            then()
        self._drill_pause_go = _go                     # (Tests rufen das direkt, statt zu warten)
        if wait_for_reader:
            self._drill_update_context()               # Idee unter DIESER Stellung zeigen
            # Zugzeile genau bis zum Brett: OHNE die schon vorbereitete Gegnerantwort
            # (der Trainer hat sie intern gespielt — sie darf hier nicht auftauchen).
            from opening_trainer.catalog import mainline_text
            tree = self._tree_trainer.tree if self._tree_trainer is not None else None
            moves = [mv.uci() for mv in after.move_stack]
            self.tree_drill_line.setText(mainline_text(
                moves, max_plies=len(moves), start_fen=(tree.start_fen or None) if tree else None))
            self.tree_drill_status.setText(t(
                "✓ Richtig — lies kurz die Idee, dann »Weiter« (Leertaste).",
                "✓ Correct — read the idea, then »Continue« (Space)."))
            self.drill_next_btn.setVisible(True)
            return
        QtCore.QTimer.singleShot(DRILL_RIGHT_MS, _go)

    def _tree_drill_on_move(self, from_square: int, to_square: int) -> None:
        if self._blitz_over:                    # Zeit abgelaufen: keine Züge mehr
            return
        if self._blitz and (self._blitz_waiting or self._blitz_busy):   # vor »Los« / in der Pause
            return
        tr = self._tree_trainer
        if tr is None or tr.is_finished():
            return
        if self._drill_pause_token is not None and self._drill_pause_token is tr:
            return                                # grüne Bestätigung steht noch
        try:
            move = tr.board.find_move(from_square, to_square)
        except ValueError:
            return
        if self._drill_learn_active:
            self._drill_learn_move(move)
            return

        if not tr.is_user_turn():
            # Manueller Modus: der Nutzer spielt den Gegnerzug (muss ein Ast sein).
            if tr.play_opponent_move_uci(move.uci()):
                self._tree_drill_present()
            else:
                self.tree_drill_board.flash_wrong(to_square, from_square)
                opts = self._reptree_germ(", ".join(sorted(tr.opponent_moves().values()))) or "—"
                self.tree_drill_status.setText(t(
                    "Das ist nicht vorbereitet. Spiel eine deiner Optionen: " + opts,
                    "That move isn't prepared. Play one of your options: " + opts))
            return

        if self._line_active() and self._line_redirect(move):
            return
        fen_before = tr.board.fen()
        epd_before = tr.board.epd()
        self._drill_tone("")                     # Farbe der letzten Antwort weg
        self._drill_idea = ""                    # alte Idee weg — die neue kommt erst mit der Antwort
        kids_before = tr.tree.children_of(tr.node.id)
        board_before = tr.board.copy()
        result = tr.play_user_move_uci(move.uci())
        if result.kind == "correct":
            hit = next((k for k in kids_before if k.move_uci == move.uci()), None)
            self._set_drill_idea(board_before, hit)

        if result.kind == "wrong" and self._blitz:
            self._blitz_answer(False, move, fen_before, result.expected_san)
            return

        if result.kind == "wrong":
            self._tree_drill_wrong = True
            self._tree_wrong_played_san = result.played_san   # den TATSÄCHLICHEN Fehlzug merken
            # Sofort speichern (einmal je Stellung) — sonst geht der Fehler verloren,
            # wenn man danach abbricht, die Seite oder die Sprache wechselt.
            if not self._drill_is_retry():         # Nachfrage zählt nicht doppelt in die Statistik
                self._log_drill_miss(tr, fen_before, result.expected_san, result.played_san)
            self.tree_drill_board.flash_wrong(to_square, from_square)
            # Im Blitz keinen verratenden Hinweis zeigen — nur »nochmal«.
            hint = ""
            if not self._blitz and result.expected_san:
                hint = ("  " + t("Richtig wäre:", "Correct would be:") + " " + self._reptree_germ(result.expected_san)
                        + self._also_prepared_text(result.expected_san))
            self._drill_tone("bad")
            self.tree_drill_feedback.setText("")     # »✓ …« der vorigen Antwort gilt nicht für den Fehler
            self.tree_drill_status.setText(t("✗ Noch nicht.", "✗ Not yet.") + hint)
            self._drill_sync_eval()          # Antwort steht fest (falsch) -> Balken zeigen
            return

        if result.kind == "correct":
            if self._blitz:                      # Tempo-Modus: grün zeigen, Punkt, weiter —
                self._blitz_answer(True, move, fen_before, None)   # Lernplan/Statistik unberührt
                return
            if self._line_active():
                self._line_after_correct(tr, result, move, board_before, fen_before, epd_before)
                return
            passed = not self._tree_drill_wrong
            recall = bool(self._due_session and self._due_queue
                          and (self._due_queue[0][0].id, self._due_queue[0][1]) in self._due_recall)
            retry = self._drill_is_retry()
            if self._due_session and not recall and not retry:   # Nachfrage zählt nicht doppelt
                if passed:
                    self._due_passed += 1
                else:
                    self._due_wobbled += 1
                self._day_note(practised=1)
            if recall:
                self._day_note(recalled_epd=epd_before)
            if retry and passed:
                self._due_retry_ok += 1
            today = date.today()
            if not self._due_session:
                # Freies Durchspielen lässt den Lernplan unberührt (Achim 2026-12-20: »Ohne Uhr
                # und ohne Lernplan«) — keine Karte ändern/speichern, keine »Sitzt«-Zeile.
                # Trefferquote/Fehlerliste (stats_store) unten bleiben wie bisher.
                self.tree_drill_feedback.setText(t("✓ Richtig.", "✓ Correct.") if passed else
                                                 t("✓ Richtig, mit Hilfe.", "✓ Correct, with help."))
            else:
                card = self.position_schedule.card_for(epd_before)
                if retry and not passed:
                    # Nachfrage wieder falsch: die Karte steht schon auf »heute fällig« —
                    # nicht ein zweites Mal bestrafen (Leichtigkeit nicht weiter senken).
                    new_card = card
                else:
                    # Nicht fällige Karte + richtig = Lernplan bleibt (kein Aufblähen durch
                    # mehrfaches Üben am selben Tag); ein Fehler setzt immer zurück.
                    # Nachfrage richtig = wie eine bestandene Wiederholung: morgen wieder.
                    new_card = review_if_due(card, passed, today)
                    self.position_schedule.set_card(epd_before, new_card)
                    self.position_schedule.save(self.position_schedule_path)
                self._show_next_review(new_card, passed)
            if tr.switched_chapter:                 # Zugumstellung: richtig, anderes Kapitel
                chap = self._tname(tr.switched_tree or tr.switched_chapter)
                note = (t(f"Dein Zug steht im Kapitel »{chap}«.", f"Your move is in the chapter »{chap}«.")
                        if self._due_session else
                        t(f"Dein Zug steht im Kapitel »{chap}« — dort geht es weiter.",
                          f"Your move is in the chapter »{chap}« — continuing there."))
                fb = self.tree_drill_feedback.text()
                self.tree_drill_feedback.setText(fb + "\n" + note if fb else note)
            # Bei »mit Hilfe« (passed=False) den zuvor gespielten FALSCHEN Zug
            # protokollieren, nicht den jetzt korrekten — sonst zeigt die Statistik
            # als »du spieltest« immer den richtigen Zug.
            if not retry and (passed or not self._tree_wrong_logged):
                self.stats_store.add_event(
                    source_name="", line_name=tr.tree.name, fen_before=fen_before,
                    expected_san=result.expected_san,
                    played_san=result.played_san if passed else self._tree_wrong_played_san,
                    correct=passed)
                self.stats_store.save(self.stats_path)
            self._tree_drill_wrong = False
            self._tree_wrong_played_san = None
            self._tree_wrong_logged = False
            if self._due_session:
                if self._due_queue:
                    item = self._due_queue.pop(0)  # erledigte Stellung abhaken
                    if not passed and not recall and not retry:
                        # Fehler: am Ende DIESER Runde noch einmal selbst finden
                        # (Achim 2026-12-08) — sonst erst morgen, dann ist er oft weg.
                        self._due_retry.add((item[0].id, item[1]))
                        self._due_queue.append(item)
                        self._due_total += 1
                        self._due_retried += 1
                nxt = self._due_present_current
            else:
                nxt = self._tree_drill_present
            self._drill_show_right(board_before, move, nxt)   # erst kurz GRÜN, dann weiter

    # ---- Tagesstand (über einen Neustart hinweg) ---------------------------
    def _day(self):
        """Heutiger Stand von »Heute fällig« (frisch gelesen — gilt nur für heute)."""
        from opening_trainer.day_progress import DayProgress
        return DayProgress.load(getattr(self, "day_progress_path", None), date.today())

    def _day_note(self, practised: int = 0, learned_epd=None, recalled_epd=None) -> None:
        """Tagesstand fortschreiben — nur für »Heute fällig«."""
        if self._due_kind != "due":
            return
        dp = self._day()
        dp.add_practised(practised)
        if learned_epd:
            dp.add_recall(learned_epd)
        if recalled_epd:
            dp.recall_done(recalled_epd)
        try:
            dp.save()
        except OSError:
            pass                                   # Anzeige-Hilfe — Üben nie blockieren

    def _pending_recall_items(self, only_tree=None, only_side=None, skip=(), owned=None) -> list:
        """Heute gelernte Stellungen, deren Nachfrage durch Beenden ausgefallen ist,
        als (tree, node_id, color) — ohne die, die ohnehin in der Runde sind."""
        from opening_trainer.tree_session import build_user_position_index
        pending = self._day().pending_recall
        if not pending:
            return []
        skip_keys = {(tr.id, nid) for tr, nid, _c in skip}
        out = []
        for side_name, color in (("white", chess.WHITE), ("black", chess.BLACK)):
            if only_tree is not None:
                if only_tree.side != side_name:
                    continue
                trees = [only_tree]
            elif only_side not in (None, side_name):
                continue
            else:
                trees = self._trainable_trees(side_name)
            index = build_user_position_index(trees, color)
            if only_tree is not None:               # wie die Zeile: nur eigene Stellungen
                own = (self._owned_epds() if owned is None else owned).get(only_tree.id)
                if own is not None:
                    index = {e: loc for e, loc in index.items() if e in own}
            for epd in pending:
                loc = index.get(epd)
                if loc is not None and (loc[0].id, loc[1]) not in skip_keys:
                    out.append((loc[0], loc[1], color))
        return out

    # ---- »Heute fällig« als Zugfolgen (Linien ab Zug 1) ---------------------
    def _line_active(self) -> bool:
        return bool(getattr(self, "_line_mode", False) and self._due_session
                    and not self._blitz and self._due_queue)

    def _line_flag(self, keys: set) -> bool:
        """Ist der gerade abgefragte Zug eine Nachfrage/Nochmal-Abfrage (``keys``)
        am Rundenende? Nur benotete Züge des laufenden Durchgangs zählen."""
        tree = self._due_queue[0][0]
        cur = getattr(self, "_line_cur", None)
        return bool(cur in self._line_graded and (tree.id, cur) in keys)

    def _line_queue_again(self, tree, node_id, color, start: int = 1) -> None:
        """Zug für das Rundenende vormerken. Liegt er auf derselben Linie wie ein schon
        vorgemerkter, wird daraus EIN Durchgang (nicht drei Mini-Linien)."""
        from opening_trainer.tree_session import _ancestor_ids
        flagged = self._due_retry | self._due_recall
        anc_new = _ancestor_ids(tree, node_id)
        for i in range(start, len(self._due_queue)):
            t2, e2, c2 = self._due_queue[i]
            if t2.id != tree.id or (t2.id, e2) not in flagged:
                continue
            old = self._run_due.get((t2.id, e2), frozenset({e2}))
            if e2 in anc_new:                          # neuer Zug liegt tiefer: Linie verlängern
                self._run_due.pop((t2.id, e2), None)
                self._due_queue[i] = (tree, node_id, color)
                self._run_due[(tree.id, node_id)] = old | {node_id}
                return
            if node_id in _ancestor_ids(t2, e2):       # liegt schon auf dem Weg
                self._run_due[(t2.id, e2)] = old | {node_id}
                return
        self._due_queue.append((tree, node_id, color))
        self._run_due[(tree.id, node_id)] = frozenset({node_id})
        self._due_total += 1

    def _line_start_run(self) -> None:
        """Neuen Durchgang beginnen: Partie ab Zug 1, Gegnerzüge entlang des Weges."""
        from opening_trainer.position_training import PositionTrainer
        tree, end, color = self._due_queue[0]
        path = {tree.root_id, end}
        node = tree.nodes[end]
        while node.parent_id is not None:
            path.add(node.parent_id)
            node = tree.nodes[node.parent_id]
        self._line_path = path
        self._line_end = end
        self._line_graded = self._run_due.get((tree.id, end), frozenset({end}))

        def pick(children):                       # Gegner folgt genau dieser Linie
            return next((c for c in children if c.id in path), children[0])

        self._tree_trainer = PositionTrainer(tree, color, opponent_pick=pick, auto_opponent=True)
        self.tree_drill_board.edit_mode = False
        self.tree_drill_board.train_color = color
        self.tree_drill_board.set_flipped(color == chess.BLACK)
        self.tree_drill_board.reset_user_flip()   # neue Linie: eigene Seite unten
        self.tree_drill_name.setText(self._tname_unique(tree))
        self._line_present_turn()

    def _line_present_turn(self) -> None:
        """Eigener Zug in der laufenden Linie: Brett zeigen, Art der Frage festlegen
        (fällig / bekannt / neu zum Lernen)."""
        from opening_trainer.scheduler import is_new
        tr = self._tree_trainer
        if tr is None or tr.is_finished() or not tr.is_user_turn() or tr.node.id not in self._line_path:
            # Linie verlassen oder zu Ende (sollte nicht vorkommen): nächster Durchgang.
            if self._due_queue:
                self._due_queue.pop(0)
            self._due_present_current()
            return
        self._drill_tone("")
        self._tree_drill_wrong = False
        self._tree_wrong_played_san = None
        self._tree_wrong_logged = False
        self._line_cur = tr.node.id
        last = None
        if tr.last_move_uci:
            m = chess.Move.from_uci(tr.last_move_uci)
            last = (m.from_square, m.to_square)
        self.tree_drill_board.set_board(tr.board, last_move=last)
        graded = tr.node.id in self._line_graded
        card = self.position_schedule.card_for(tr.board.epd())
        learn = bool(self._drill_learn_new and is_new(card))
        self._drill_learn_active = learn
        self._line_show_only = bool(learn and not graded)   # unbekannter Zug auf dem Weg: nur zeigen
        done = self._due_total - len(self._due_queue)
        head_de = f"Linie {done + 1} von {self._due_total}"
        head_en = f"Line {done + 1} of {self._due_total}"
        if learn and self._line_show_only:
            sol = tr.expected_solution()
            san = sol.san if sol else "—"
            if sol is not None:
                m = chess.Move.from_uci(sol.uci)
                self.tree_drill_board.show_solution(m.from_square, m.to_square)
            self.tree_drill_status.setText(t(
                f"{head_de} — noch nicht gelernt (kommt später dran). Der Zug hier ist {san} "
                "(blau markiert). Spiel ihn nach.",
                f"{head_en} — not learned yet (comes later). The move here is {san} "
                "(marked blue). Play it."))
        elif learn:
            sol = tr.expected_solution()
            san = sol.san if sol else "—"
            if sol is not None:
                m = chess.Move.from_uci(sol.uci)
                self.tree_drill_board.show_solution(m.from_square, m.to_square)
            self.tree_drill_status.setText(t(
                f"Neu — {head_de}. Der Zug hier ist {san} (blau markiert). Spiel ihn jetzt nach.",
                f"New — {head_en}. The move here is {san} (marked blue). Now play it."))
        elif self._line_flag(self._due_retry):
            self.tree_drill_status.setText(t(
                f"Noch einmal (vorhin falsch) — {head_de}. Du bist am Zug.",
                f"Once more (missed earlier) — {head_en}. Your move."))
        elif self._line_flag(self._due_recall):
            self.tree_drill_status.setText(t(
                f"Noch einmal (eben gelernt) — {head_de}. Du bist am Zug.",
                f"Once more (just learned) — {head_en}. Your move."))
        elif graded:
            self.tree_drill_status.setText(t(
                f"Heute fällig — {head_de}. Du bist am Zug — dieser Zug zählt für den Lernplan.",
                f"Due today — {head_en}. Your move — this one counts for your schedule."))
        else:
            self.tree_drill_status.setText(t(
                f"{head_de} — weiter in der Zugfolge. Du bist am Zug.",
                f"{head_en} — keep following the moves. Your move."))
        self._drill_update_context()
        self._drill_sync_eval()

    def _line_path_child(self):
        tr = self._tree_trainer
        return next((c for c in tr.tree.children_of(tr.node.id) if c.id in self._line_path), None)

    def _line_redirect(self, move) -> bool:
        """Anderer, ebenfalls vorbereiteter Zug (eigene Alternative oder Zugumstellung)
        mitten in der Linie: kein Fehler — aber diese Linie geht mit ihrem Zug weiter."""
        tr = self._tree_trainer
        if tr.node.id == self._line_end:
            return False                          # am Ziel zählt jeder vorbereitete Zug
        child = self._line_path_child()
        if child is None or move.uci() == child.move_uci:
            return False
        alt = self._transposition_book(tr.side)["alt_book"].get(tr.board.epd())
        prepared = move.uci() in tr.expected_moves() or (alt is not None and move.uci() in alt.moves)
        if not prepared:
            return False
        try:
            san = tr.board.san(chess.Move.from_uci(child.move_uci))
        except ValueError:
            san = child.move_uci
        self._drill_tone("")
        self.tree_drill_status.setText(t(
            f"Auch vorbereitet — in dieser Linie geht es aber mit {san} weiter.",
            f"Also prepared — but this line continues with {san}."))
        return True

    def _line_after_correct(self, tr, result, move, board_before, fen_before, epd_before) -> None:
        """Richtiger eigener Zug in der Linie. Nur FÄLLIGE Züge zählen für Lernplan und
        Trefferquote; ein bekannter Zug zählt nur, wenn er unterwegs vergessen war."""
        node_id = self._line_cur
        tree = tr.tree
        graded = node_id in self._line_graded
        passed = not self._tree_drill_wrong
        recall = self._line_flag(self._due_recall)
        retry = self._line_flag(self._due_retry)
        today = date.today()
        card = self.position_schedule.card_for(epd_before)
        if graded:
            if not recall and not retry:
                if passed:
                    self._due_passed += 1
                else:
                    self._due_wobbled += 1
                self._day_note(practised=1)
            if recall:
                self._day_note(recalled_epd=epd_before)
            if retry and passed:
                self._due_retry_ok += 1
            if retry and not passed:
                new_card = card                   # Nachfrage wieder falsch: nicht doppelt bestrafen
            else:
                new_card = review_if_due(card, passed, today)
                self.position_schedule.set_card(epd_before, new_card)
                self.position_schedule.save(self.position_schedule_path)
            self._show_next_review(new_card, passed)
            if not retry and (passed or not self._tree_wrong_logged):
                self.stats_store.add_event(
                    source_name="", line_name=tree.name, fen_before=fen_before,
                    expected_san=result.expected_san,
                    played_san=result.played_san if passed else self._tree_wrong_played_san,
                    correct=passed)
                self.stats_store.save(self.stats_path)
        elif not passed:
            # Bekannter Zug unterwegs vergessen: echter Fehler (steht schon in der
            # Statistik) — Lernplan zurücksetzen, am Rundenende noch einmal.
            self._line_slips += 1
            self.position_schedule.set_card(epd_before, review_if_due(card, False, today))
            self.position_schedule.save(self.position_schedule_path)
            self.tree_drill_feedback.setText(t(
                "✓ Richtig (mit Hilfe) — diesen Zug hattest du vergessen; er kommt am Rundenende noch einmal.",
                "✓ Correct (with help) — you had forgotten this move; it comes back at the end of the round."))
        if not passed and not recall and not retry:
            key = (tree.id, node_id)
            if key not in self._due_retry:
                self._due_retry.add(key)
                self._line_queue_again(tree, node_id, tr.side)
                self._due_retried += 1
        self._tree_drill_wrong = False
        self._tree_wrong_played_san = None
        self._tree_wrong_logged = False
        if node_id == self._line_end or tr.is_finished() or tr.node.id not in self._line_path:
            if self._due_queue:
                self._due_queue.pop(0)            # Durchgang geschafft
            nxt = self._due_present_current
        else:
            nxt = self._line_present_turn
        self._drill_show_right(board_before, move, nxt)

    def _line_mark_learned(self, move) -> None:
        """Gezeigten Zug in der Linie nachgespielt. Gehört er zu den heute neuen
        Stellungen, ist er »gelernt« (morgen fällig, Abfrage am Rundenende); ein nur
        gezeigter Zug auf dem Weg wird NICHT eingeplant."""
        tr = self._tree_trainer
        node_id = self._line_cur
        board_before = tr.board.copy()
        hit = next((k for k in tr.tree.children_of(tr.node.id) if k.move_uci == move.uci()), None)
        self._set_drill_idea(board_before, hit)
        self._drill_learn_active = False
        if not getattr(self, "_line_show_only", False):
            epd = tr.board.epd()
            new_card = schedule_review(self.position_schedule.card_for(epd), True, date.today())
            self.position_schedule.set_card(epd, new_card)
            self.position_schedule.save(self.position_schedule_path)
            self._due_learned += 1
            self._day_note(practised=1, learned_epd=epd)
            key = (tr.tree.id, node_id)
            if key not in self._due_recall:
                self._due_recall.add(key)
                self._line_queue_again(tr.tree, node_id, tr.side)
            self.tree_drill_feedback.setText(t(
                "Gelernt — kommt am Ende dieser Runde noch einmal zur Abfrage.",
                "Learned — you'll be asked once more at the end of this round."))
        self._line_show_only = False
        tr.play_user_move_uci(move.uci())
        if node_id == self._line_end or tr.is_finished() or tr.node.id not in self._line_path:
            if self._due_queue:
                self._due_queue.pop(0)
            nxt = self._due_present_current
        else:
            nxt = self._line_present_turn
        self._drill_show_right(board_before, move, nxt)

    def _drill_is_retry(self) -> bool:
        """Ist die aktuelle Stellung die Nachfrage eines vorhin falsch gespielten Zuges?"""
        if self._line_active():
            return self._line_flag(self._due_retry)
        return bool(self._due_session and self._due_queue
                    and (self._due_queue[0][0].id, self._due_queue[0][1]) in self._due_retry)

    def _set_drill_idea(self, board_before, node) -> None:
        """Merkt die »💡 Idee« zum eben beantworteten Zug (Kommentar ohne Codes und
        ohne Arbeitsnotizen), angezeigt unter der nächsten Stellung."""
        from opening_trainer.comments import idea_text
        self._drill_idea = ""
        if node is None or self._blitz or not node.comment:
            return
        text = idea_text(node.comment)
        if not text:
            return
        try:
            mv = chess.Move.from_uci(node.move_uci)
            num = board_before.fullmove_number
            san = (f"{num}." if board_before.turn == chess.WHITE else f"{num}…") + board_before.san(mv)
        except ValueError:
            san = ""
        self._drill_idea = (t(f"💡 Idee zu {san}: ", f"💡 Idea behind {san}: ") if san
                            else t("💡 Idee: ", "💡 Idea: ")) + text

    def _log_drill_miss(self, tr, fen_before: str, expected_san, played_san) -> None:
        """Fehlschlag in der aktuellen Stellung einmal in die Statistik schreiben."""
        if self._tree_wrong_logged:
            return
        self.stats_store.add_event(
            source_name="", line_name=tr.tree.name, fen_before=fen_before,
            expected_san=expected_san, played_san=played_san, correct=False)
        self.stats_store.save(self.stats_path)
        self._tree_wrong_logged = True

    def _transposition_book(self, color) -> dict:
        """Stellungsbuch ALLER Kapitel einer Seite für den Trainer (Zugumstellung:
        ein Zug aus einem anderen Kapitel zählt als richtig). Zwischengespeichert,
        neu gebaut, sobald sich Kapitel oder Züge ändern."""
        from opening_trainer.position_book import build_position_book
        trees = self.tree_store.by_side("white" if color == chess.WHITE else "black")
        sig = (color, id(self.tree_store), hash(tuple(
            (t.id, nid, n.move_uci, n.parent_id) for t in trees for nid, n in t.nodes.items())))
        # Je Farbe ein Eintrag: sonst baut jeder Farbwechsel (Blitz W/S) das Buch neu (~1 s).
        cache = getattr(self, "_transpo_cache", None)
        if not isinstance(cache, dict):
            cache = self._transpo_cache = {}
        entry = cache.get(color)
        if entry is None or entry[0] != sig:
            node_tree = {nid: tr for tr in trees for nid in tr.nodes}
            entry = (sig, {"alt_book": build_position_book(trees, color), "alt_trees": node_tree})
            cache[color] = entry
        return entry[1]

    def _show_next_review(self, card, passed: bool) -> None:
        """Macht die Spaced-Repetition-Mechanik sichtbar: wann die Stellung wieder
        fällig wird."""
        if passed:
            x = days_until_due(card, date.today())
            unit = t("Tag", "day") if x == 1 else t("Tagen", "days")
            self.tree_drill_feedback.setText(t(
                f"✓ Sitzt — nächste Wiederholung in {x} {unit}.",
                f"✓ Got it — next review in {x} {unit}."))
        else:
            self.tree_drill_feedback.setText(t(
                "✓ Richtig (mit Hilfe) — bleibt fällig und kommt bald wieder.",
                "✓ Correct (with help) — stays due and comes back soon."))

    def _tree_drill_restart(self) -> None:
        if self._blitz or self._blitz_ended:
            self._start_blitz_session()          # »Neu« = neue Blitz-Runde
        elif self._due_session:
            # »Neu« startet DIESELBE Art Übung neu: Tagessitzung/Schwächen frisch
            # berechnet, eine gezielte Auswahl (Kapitel, Stellung, Fehler) mit
            # denselben Stellungen — früher sprang jede Übung in »Heute fällig«.
            items, eyebrow, kind = getattr(self, "_session_replay", (None, None, "due"))
            if kind == "due" or not items:
                self._start_due_session()
            elif kind == "weak":
                self._start_weak_session()
            else:
                self._run_position_session(items, eyebrow, kind=kind)
        elif self._drill_tree is not None:
            self._start_tree_drill(self._drill_tree)

    def _also_prepared_text(self, named_san: str | None = None) -> str:
        """Zusatz »(auch Rg1)« mit den übrigen vorbereiteten eigenen Zügen der Stellung, die
        der Trainer gerade zeigt (SAN, alphabetisch, nur legale, ohne den schon genannten
        ``named_san``). Leer, wenn es keinen weiteren gibt."""
        tr = self._tree_trainer
        if tr is None:
            return ""
        named = named_san
        if named is None:
            sol = tr.expected_solution()
            named = sol.san if sol else None
        sans = set()
        for uci in tr.expected_moves():
            try:
                mv = chess.Move.from_uci(uci)
            except ValueError:
                continue
            if mv in tr.board.legal_moves:
                sans.add(tr.board.san(mv))
        sans.discard(named)
        if not sans:
            return ""
        lst = ", ".join(self._reptree_germ(s) for s in sorted(sans))
        return " " + t(f"(auch {lst})", f"(also {lst})")

    def _tree_drill_solution(self) -> None:
        tr = self._tree_trainer
        if tr is None or (self._blitz and not self._blitz_over):   # laufender Blitz: geschenkter Punkt
            return
        if self._drill_learn_active or (self._drill_pause_token is not None
                                        and self._drill_pause_token is tr):
            return                                # Zug ist schon gezeigt bzw. eben richtig gespielt
        sol = tr.expected_solution()
        if sol is not None:
            self._tree_drill_wrong = True       # Lösung gezeigt => zählt als nicht bestanden
            if not self._blitz:                 # Blitz rührt die Statistik nie an
                # ohne gespielten Zug = »Lösung angesehen« (nicht »du spieltest <Lösung>«)
                self._log_drill_miss(tr, tr.board.fen(), sol.san, None)
            move = chess.Move.from_uci(sol.uci)
            hit = next((k for k in tr.tree.children_of(tr.node.id) if k.move_uci == sol.uci), None)
            self._set_drill_idea(tr.board.copy(), hit)
            self._drill_update_context()
            self.tree_drill_board._clear_wrong()     # nie Rot und Grün zugleich
            self.tree_drill_board.show_solution(move.from_square, move.to_square)
            text = (t("Lösung:", "Solution:") + " " + self._reptree_germ(sol.san)
                    + self._also_prepared_text(sol.san))
            if self._blitz_over:                 # Endstand bleibt stehen, Lösung darunter
                self.tree_drill_feedback.setText(text)
            else:
                self._drill_tone("", t("Lösung", "Solution"))
                self.tree_drill_status.setText(text)
            self._drill_sync_eval()

    def _show_getting_started(self) -> None:
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle(t("Erste Schritte", "Getting started"))
        box.setTextFormat(QtCore.Qt.TextFormat.RichText)
        box.setText(t(
            "<b>So legst du los:</b>"
            "<ul>"
            "<li><b>Eigenes Repertoire laden:</b> Seitenleiste »Alle Eröffnungen« → "
            "»PGN laden …« — z. B. eine als PGN exportierte Lichess-Studie. Oder "
            "probier zuerst die <b>Beispiel-Eröffnungen</b> auf dem Startbildschirm.</li>"
            "<li><b>Üben:</b> Spiel die richtigen Züge aufs Brett. Die App plant "
            "Wiederholungen automatisch (»heute dran«).</li>"
            "<li><b>Stockfish ist eingebaut:</b> Repertoire-Prüfung, »War mein Zug gut?«, "
            "Bewertungs-Leiste und Sparring — nichts zu installieren.</li>"
            "<li><b>Lichess-Explorer:</b> braucht einen kostenlosen Token — der Knopf "
            "»Zugang zu Lichess einrichten« (Explorer) richtet ihn in einem Klick ein.</li>"
            "<li><b>Partien auswerten:</b> lade eine PGN deiner gespielten Partien und "
            "sieh, wo du vom Repertoire abgewichen bist und wo du gepatzt hast.</li>"
            "<li><b>Verzweigte Repertoires (Bäume):</b> wenn dein Gegner mehrere Antworten "
            "hat, baust du im <b>Repertoire-Editor</b> (Seitenleiste, ⌘E) "
            "eigene Varianten — oder lädst eine varianten-reiche PGN (z. B. Lichess-Studie); "
            "der Import übernimmt die Verzweigungen. Üben: »Heute fällig« (Tagessitzung, ⌘D) "
            "oder im »Repertoire-Baum« (⌘R) eine Variante/Stellung markieren — der Knopf "
            "unten übt genau das.</li>"
            "<li><b>Sprache:</b> Einstellungen → Sprache (gilt sofort).</li>"
            "</ul>",
            "<b>How to get started:</b>"
            "<ul>"
            "<li><b>Load your own repertoire:</b> sidebar “All openings” → "
            "“Load PGN …” — e.g. a Lichess study exported as PGN. Or try the "
            "<b>sample openings</b> on the start screen first.</li>"
            "<li><b>Practice:</b> play the correct moves on the board. The app "
            "schedules reviews automatically (“due today”).</li>"
            "<li><b>Stockfish is built in:</b> repertoire check, “was my move good?”, "
            "evaluation bar and sparring — nothing to install.</li>"
            "<li><b>Lichess explorer:</b> needs a free token — the “Set up Lichess access” (explorer) "
            "button sets it up in one click.</li>"
            "<li><b>Review your games:</b> load a PGN of your played games and see "
            "where you left your repertoire and where you blundered.</li>"
            "<li><b>Branched repertoires (trees):</b> when your opponent has several "
            "replies, build your own variations in the <b>Repertoire editor</b> "
            "(sidebar, ⌘E) — or load a variation-rich PGN (e.g. a Lichess "
            "study); the import keeps the branches. Practise via “Due today” (daily "
            "session, ⌘D) or select a variation/position in the “Repertoire tree” (⌘R) "
            "— the button below trains exactly that.</li>"
            "<li><b>Language:</b> “View → Language” menu (takes effect immediately).</li>"
            "</ul>",
        ))
        box.exec()

    def _show_about(self) -> None:
        QtWidgets.QMessageBox.about(
            self,
            t("Über Opening Trainer", "About Opening Trainer"),
            f"<b>Opening Trainer</b> {APP_VERSION}<br><br>"
            + t(
                "Dein persönlicher Schach-Eröffnungstrainer.<br>"
                "Üben, tägliche Wiederholung, Fehler-Drill, Auswertung, Stockfish-Analyse.",
                "Your personal chess opening trainer.<br>"
                "Practice, daily review, mistake drills, analysis, Stockfish review.",
            )
            + "<br><br>"
            + t(
                "Freie Software unter der GPLv3+ (siehe LICENSE / NOTICE.md).",
                "Free software under the GPLv3+ (see LICENSE / NOTICE.md).",
            )
            + "<br>"
            "Engine: Stockfish (GPLv3). python-chess (GPL-3.0+).<br>"
            "Qt/PySide6 (LGPLv3). Pieces: Cburnett (GPLv2+/BSD/GFDL).",
        )

    def _install_shortcuts(self) -> None:
        # Die gewohnten Sprung-Kürzel (früher am »Gehe zu«-Menü) bleiben erhalten,
        # auch ohne sichtbares Menü — die Seitenleiste übernimmt die Navigation.
        for keys, slot in [
            ("Ctrl+1", self._open_home),
            ("Ctrl+2", self._open_library),
            ("Ctrl+3", self._open_stats),
            ("Ctrl+4", self._open_progress),
            ("Ctrl+5", self._open_game_review),
            ("Ctrl+6", self._open_tuv),
            ("Ctrl+R", self._open_repertoire_tree),
            ("Ctrl+E", self._open_editor),
            ("Ctrl+D", self._start_due_session),
            ("Ctrl+T", self._open_tree_drill),
        ]:
            QtGui.QShortcut(QtGui.QKeySequence(keys), self).activated.connect(slot)

    def _restore_geometry(self) -> None:
        self._qsettings = QtCore.QSettings("OpeningTrainer", "OpeningTrainer")
        geo = self._qsettings.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        self._fit_to_screen()

    # Bretter wachsen mit dem Fenster (Grundgröße = Entwurfsgröße, Obergrenze je Seite).
    _BOARD_GROWTH = (("tree_drill_board", 70, 88), ("spar_board", 74, 88), ("viewer_board", 70, 88),
                     ("editor_board", 62, 72), ("explorer_board", 62, 72), ("reptree_board", 58, 68))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_boards()

    def _fit_boards(self) -> None:
        """Gewünschte Feldgröße der Bretter aus der Höhe des Inhaltsbereichs: auf einem
        großen Bildschirm größer, nie unter der Entwurfsgröße (kleiner wird ein Brett nur,
        wenn der Platz fehlt — das regelt das Layout)."""
        stack = getattr(self, "stack", None)
        if stack is None:
            return
        by_height = (stack.height() - 52 - 44 - 40) // 8     # Seitenränder, Koordinatenrand, Drehknopf
        for attr, base, cap in self._BOARD_GROWTH:
            board = getattr(self, attr, None)
            if board is not None:
                board.set_preferred_square(max(base, min(cap, by_height)))

    def _fit_to_screen(self) -> None:
        """Fenster nie größer als der sichtbare Bildschirm (auch nicht durch eine früher
        gespeicherte, zu große Fenstergröße) und vollständig sichtbar platzieren."""
        screen = self.screen() or QtWidgets.QApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        w = min(self.width(), avail.width())
        h = min(self.height(), avail.height())
        if (w, h) != (self.width(), self.height()):
            self.resize(w, h)
        x = min(max(self.x(), avail.left()), avail.right() - w + 1)
        y = min(max(self.y(), avail.top()), avail.bottom() - h + 1)
        if (x, y) != (self.x(), self.y()):
            self.move(x, y)

    def _stop_all_threads(self) -> None:
        """Beendet alle Hintergrund-Worker und ihre Stockfish-Engines sauber.

        Idempotent und gegen jeden Beende-Weg abgesichert: erst die Engines
        beenden (damit blockierende analyse()-Aufrufe zurückkehren), dann jeden
        QThread quit()+wait(); läuft ein Thread nach dem Timeout noch, wird er
        per terminate() zwangsbeendet — denn ein noch laufender Thread im
        Destruktor löst Qts qFatal/abort() aus (SIGABRT beim Programmende)."""
        self._lib_note_flush()              # offene Notiz sichern (Beenden, Sprachwechsel)
        if getattr(self, "_threads_stopped", False):
            return
        self._threads_stopped = True
        prev = getattr(self, "_explorer_reply", None)   # laufende Explorer-Anfrage abbrechen
        if prev is not None:
            try:
                prev.abort()
            except RuntimeError:
                pass
            self._explorer_reply = None

        center = getattr(self, "proposal_center", None)
        if center is not None:
            try:
                center.shutdown()           # Vergleichsrechnung der Vorschläge beenden
            except Exception:  # noqa: BLE001
                pass
        page = getattr(self, "theory_page", None)
        if page is not None:
            try:
                page.stop()
            except Exception:  # noqa: BLE001
                pass
        worker = getattr(self, "_tuv_worker", None)
        if worker is not None:
            try:
                worker.cancel()
            except Exception:  # noqa: BLE001
                pass
        eval_engine = getattr(self, "_eval_engine", None)
        if eval_engine not in (None, "unset"):
            try:
                eval_engine.quit()
            except Exception:  # noqa: BLE001
                pass
        try:
            self.eval_service.shutdown()     # Stockfish der Bewertungsbalken beenden
        except Exception:  # noqa: BLE001
            pass
        # Worker mit eigener Warteschleife erst über 'shutdown' aus dem Loop holen.
        for thread_attr, worker_attr in (
            ("_spar_thread", "_spar_worker"),
        ):
            th = getattr(self, thread_attr, None)
            wk = getattr(self, worker_attr, None)
            if th is not None and wk is not None:
                try:
                    QtCore.QMetaObject.invokeMethod(
                        wk, "shutdown", QtCore.Qt.BlockingQueuedConnection
                    )
                except Exception:  # noqa: BLE001
                    pass

        for attr in ("_tuv_thread", "_spar_thread", "_viewer_anal_thread"):
            th = getattr(self, attr, None)
            if th is None:
                continue
            try:
                th.quit()
                if not th.wait(3000):
                    th.terminate()      # Notbremse: verhindert SIGABRT im Destruktor
                    th.wait()
            except RuntimeError:
                pass                    # zugrunde liegendes C++-Objekt schon gelöscht
            setattr(self, attr, None)

    def closeEvent(self, event) -> None:
        for step in (self._editor_comment_commit, self._editor_retry_pending):
            try:
                step()                        # offener Kommentar; kurz gesperrte Dateien noch einmal
            except Exception:  # noqa: BLE001 — darf das geordnete Beenden nie verhindern
                pass
        self._lib_note_flush()
        self._stop_all_threads()
        try:
            self._qsettings.setValue("geometry", self.saveGeometry())
        except Exception:  # noqa: BLE001
            pass
        super().closeEvent(event)

    # --- Daten -----------------------------------------------------------

    def _effective_sources(self) -> list:
        """Liste der geladenen PGN-Quellen; fällt auf die alten Einzelfelder zurück.

        Beim Übergang vom alten Einzelquellen-Modell werden BEIDE Altfelder
        (Datei und Ordner) übernommen — sonst verdrängte eine einzelne zuletzt
        geladene Datei den ganzen Ordner und das Repertoire wirkte nach Neustart
        „verschwunden". Sobald der Nutzer einmal lädt/entfernt, ist pgn_sources
        gesetzt und dieser Fallback greift nicht mehr."""
        srcs = list(self.settings_store.settings.pgn_sources)
        if not srcs:
            s = self.settings_store.settings
            for legacy in (s.last_pgn_folder, s.last_pgn_path):
                if legacy and legacy not in srcs:
                    srcs.append(legacy)
        return srcs

    def _load_lines(self) -> list:
        """Lädt ALLE Quellen (Dateien und Ordner) und führt sie zusammen
        (dedupliziert nach Quelle + Name)."""
        lines: list = []
        seen: set = set()
        for src in self._effective_sources():
            p = Path(src)
            if not p.exists():
                continue
            try:
                part = load_pgn_folder(p) if p.is_dir() else load_pgn_file(p)
            except Exception:  # noqa: BLE001 — eine kaputte Quelle darf die anderen nicht blockieren
                continue
            for line in part:
                key = (line.source_name, line.name)
                if key not in seen:
                    seen.add(key)
                    lines.append(line)
        return lines

    def _catalog(self) -> list:
        """Die Eröffnungs-Liste (früher self.lines) — abgeleitet aus den Auto-Bäumen,
        also direkt aus der EINZIGEN Quelle. Ein Eintrag je Auto-Baum (Name/Quelle/
        Hauptpfad/Seite); Editor-eigene Bäume zeigt die Bibliothek separat."""
        return build_catalog(self.tree_store.all())

    def _sync_auto_trees(self) -> None:
        """Hält die automatisch erzeugten Repertoire-Bäume + Positions-Karten mit den
        geladenen Quellen + Seiten-Zuordnungen in Sync (speist die Tagessitzung).
        Idempotent, additiv — Editor-Bäume bleiben. Darf den Ablauf nie verhindern."""
        from opening_trainer import pgn_errors, sync_stamp
        if getattr(self, "_wb_retry", None):
            self._editor_retry_pending()          # gesperrte Dateien vor dem Neuaufbau nachschreiben
        stamp_path = self.trees_path.parent / "sync_stamp.json"

        def current() -> str:
            return sync_stamp.signature(self._effective_sources(), self.opening_sides.sides,
                                        (self.trees_path, self.schedule_path))
        try:
            intact = (self.position_schedule_path.exists() and not getattr(self.tree_store, "damaged", False)
                      and not getattr(self.position_schedule, "damaged", False))
            known = sync_stamp.load(stamp_path, current()) if intact else None
            if known is not None:                 # nichts geändert: Ergebnis wäre identisch
                self._pgn_issues = known
                self._write_pgn_log()
                return
            report = sync_auto_trees(self._effective_sources(), self.opening_sides,
                                     self.schedule_store, self.tree_store, self.position_schedule)
            # Der frische Stand ist der Dateistand; Rückgängig-Schritte gelöschter Kapitel verfallen.
            # (Beim ersten Aufruf im __init__ existieren die Attribute noch nicht.)
            if hasattr(self, "_wb_state"):
                self._wb_state = {}
            if hasattr(self, "_editor_history"):
                self._editor_history.keep_trees(set(self.tree_store.trees))
            self._pgn_issues = list(report.issues)
            self.tree_store.save(self.trees_path)
            self.position_schedule.save(self.position_schedule_path)
            # War eine Datei gerade nicht lesbar, beim nächsten Start wieder versuchen (sonst
            # blieben ihre Eröffnungen weg, obwohl Größe und Datum gleich sind).
            if not any(i.kind == pgn_errors.UNREADABLE_FILE for i in report.issues):
                sync_stamp.save(stamp_path, current(), self._pgn_issues)
        except Exception as exc:  # noqa: BLE001 — darf den Start nie verhindern, aber nicht still
            self._pgn_issues = [pgn_errors.PgnIssue(
                file="", chapter="", kind=pgn_errors.OTHER,
                detail=t("Abgleich der PGN-Quellen fehlgeschlagen: ", "Syncing the PGN sources failed: ")
                + f"{type(exc).__name__}: {exc}"[:160])]
        self._write_pgn_log()

    def _write_pgn_log(self) -> None:
        """Schreibt das aktuelle PGN-Fehlerprotokoll als Textdatei in den Datenordner."""
        from datetime import datetime
        from opening_trainer import pgn_errors
        from opening_trainer.atomic_io import atomic_write_text
        try:
            atomic_write_text(self.pgn_log_path, pgn_errors.protocol_text(
                self._pgn_issues, datetime.now().strftime("%Y-%m-%d %H:%M"),
                en=(i18n.language() != "de")))
        except OSError:
            pass

    def _pgn_issue_summary(self, issues=None) -> str:
        """Kurzer Satz für Hinweise: »N Kapitel nicht übernommen, M Varianten abgeschnitten«."""
        from opening_trainer import pgn_errors
        issues = self._pgn_issues if issues is None else issues
        skipped, cut = pgn_errors.summary_counts(issues)
        parts = []
        if skipped:
            parts.append(t(f"{skipped} Kapitel/Datei(en) nicht übernommen",
                           f"{skipped} chapter(s)/file(s) not imported"))
        if cut:
            parts.append(t(f"{cut} Variante(n) an einem fehlerhaften Zug abgeschnitten",
                           f"{cut} variation(s) cut off at a faulty move"))
        return ", ".join(parts)

    # ---- Engine-Einstellungen (Pfad, Identität, Analyseprofile) -------------
    _PROFILE_LABELS = {"schnell": ("Schonend", "Gentle"),
                       "theorie": ("Theorieanalyse", "Theory analysis"),
                       "tiefe": ("Tiefenanalyse", "Deep analysis"),
                       "referenz": ("Referenz", "Reference")}
    _PROFILE_FIELDS = (("depth", ("Suchtiefe (Halbzüge)", "Depth (plies)")),
                       ("multipv", ("MultiPV (Kandidatenzüge)", "MultiPV (candidate moves)")),
                       ("threads", ("Threads", "Threads")),
                       ("hash_mb", ("Hash-Speicher (MB)", "Hash (MB)")),
                       ("time_limit_s", ("Zeitlimit (s, 0 = keins)", "Time limit (s, 0 = none)")))

    def _engine_probe(self, path_text: str):
        """Fähigkeiten der Engine am Pfad (leer = mitgelieferte). (caps, Fehler)."""
        from opening_trainer.engine_config import probe_engine
        from qt_app.engine import bundled_stockfish, find_stockfish
        path = path_text.strip() or (str(bundled_stockfish() or find_stockfish() or ""))
        if not path:
            return None, t("Keine Stockfish-Datei gefunden.", "No Stockfish executable found.")
        if not Path(path).is_file():
            return None, t(f"Datei nicht gefunden: {path}", f"File not found: {path}")
        try:
            return probe_engine(path), None
        except Exception as exc:  # noqa: BLE001
            return None, t(f"Keine UCI-Engine (oder startet nicht): {exc}",
                           f"Not a UCI engine (or it does not start): {exc}")

    def _engine_fallback_note(self) -> str:
        """Eindeutiger Hinweis, wenn statt der eingestellten Engine eine ANDERE läuft."""
        from qt_app.engine import stockfish_resolution
        r = stockfish_resolution()
        if not r["fallback"]:
            return ""
        used = r["path"] or t("keine", "none")
        return t(f"\n⚠ Eingestellte Engine nicht nutzbar ({r['requested']}) — es läuft stattdessen: {used}",
                 f"\n⚠ Configured engine not usable ({r['requested']}) — using instead: {used}")

    def _engine_caps_text(self, caps) -> str:
        b = caps.bounds()
        return t(
            f"Engine: {caps.name}  ·  Version: {caps.version or '?'}  ·  Netz: {caps.network or '—'}\n"
            f"Pfad: {caps.path}\n"
            f"Unterstützt: MultiPV {b['multipv'][0]}–{b['multipv'][1]}, Threads {b['threads'][0]}–{b['threads'][1]}, "
            f"Hash {b['hash_mb'][0]}–{b['hash_mb'][1]} MB  ·  dieser Mac: {os.cpu_count()} Kerne",
            f"Engine: {caps.name}  ·  version: {caps.version or '?'}  ·  network: {caps.network or '—'}\n"
            f"Path: {caps.path}\n"
            f"Supported: MultiPV {b['multipv'][0]}–{b['multipv'][1]}, threads {b['threads'][0]}–{b['threads'][1]}, "
            f"hash {b['hash_mb'][0]}–{b['hash_mb'][1]} MB  ·  this Mac: {os.cpu_count()} cores")

    def _show_engine_settings(self) -> None:
        """Dialog: Stockfish-Pfad + Identität + drei bearbeitbare Analyseprofile.
        Grenzen der Eingabefelder kommen aus den UCI-Optionen der Engine."""
        from opening_trainer.engine_config import PROFILE_ORDER, minimum
        # an das gerade offene Fenster hängen (»Genauigkeit«) — sonst öffnet es sich dahinter und blockiert es
        dlg = QtWidgets.QDialog(QtWidgets.QApplication.activeModalWidget() or self)
        dlg.setWindowTitle(t("Engine-Einstellungen", "Engine settings"))
        lay = QtWidgets.QVBoxLayout(dlg)
        intro = QtWidgets.QLabel(t(
            "Gilt nur für die Theorieanalyse und ist ab Werk richtig eingestellt. Höhere Werte rechnen genauer, "
            "brauchen aber länger. Zu niedrige Werte lässt die App nicht zu. Mit Zeitlimit rechnet sie genau bis Tiefe 22.",
            "Applies only to the theory analysis and is set correctly out of the box. Higher values are more accurate "
            "but slower. Values that are too low are not accepted. With a time limit it calculates exactly to depth 22."))
        intro.setWordWrap(True)
        intro.setObjectName("hint")
        lay.addWidget(intro)
        row = QtWidgets.QHBoxLayout()
        self._eng_path = QtWidgets.QLineEdit(self.engine_settings.stockfish_path or "")
        self._eng_path.setPlaceholderText(t("mitgelieferte Engine", "bundled engine"))
        row.addWidget(QtWidgets.QLabel(t("Stockfish-Pfad:", "Stockfish path:")))
        row.addWidget(self._eng_path, 1)
        browse = QtWidgets.QPushButton(t("Durchsuchen …", "Browse …"))
        probe_btn = QtWidgets.QPushButton(t("Engine prüfen", "Check engine"))
        row.addWidget(browse)
        row.addWidget(probe_btn)
        lay.addLayout(row)
        self._eng_info = QtWidgets.QLabel("")
        self._eng_info.setWordWrap(True)
        self._eng_info.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        lay.addWidget(self._eng_info)

        grid = QtWidgets.QGridLayout()
        for c, key in enumerate(PROFILE_ORDER, 1):
            de, en = self._PROFILE_LABELS[key]
            hdr = QtWidgets.QLabel(t(de, en))
            hdr.setObjectName("rowname")
            grid.addWidget(hdr, 0, c)
        self._eng_fields: dict = {}
        for r, (field, (de, en)) in enumerate(self._PROFILE_FIELDS, 1):
            grid.addWidget(QtWidgets.QLabel(t(de, en)), r, 0)
            for c, key in enumerate(PROFILE_ORDER, 1):
                w = QtWidgets.QDoubleSpinBox() if field == "time_limit_s" else QtWidgets.QSpinBox()
                if field == "time_limit_s":
                    w.setDecimals(1)
                    w.setSingleStep(1.0)
                w.setRange(0, 33554432)        # weit, bis die Engine ihre Grenzen nennt; sonst kappt Qt bei 99
                grid.addWidget(w, r, c)
                self._eng_fields[(key, field)] = w
        clear_row = len(self._PROFILE_FIELDS) + 1
        grid.addWidget(QtWidgets.QLabel(t("Hash vor jeder Stellung leeren", "Clear hash before each position")),
                       clear_row, 0)
        for c, key in enumerate(PROFILE_ORDER, 1):
            cb = QtWidgets.QCheckBox()
            grid.addWidget(cb, clear_row, c)
            self._eng_fields[(key, "clear_hash")] = cb
        lay.addLayout(grid)
        self._eng_warn = QtWidgets.QLabel("")
        self._eng_warn.setWordWrap(True)
        lay.addWidget(self._eng_warn)

        btns = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
        reset = btns.addButton(t("Standardprofile", "Default profiles"), QtWidgets.QDialogButtonBox.ResetRole)
        lay.addWidget(btns)

        def fill(profiles) -> None:
            for key in PROFILE_ORDER:
                p = profiles[key]
                for field, _lbl in self._PROFILE_FIELDS:
                    v = getattr(p, field)
                    self._eng_fields[(key, field)].setValue(0 if v is None else v)
                self._eng_fields[(key, "clear_hash")].setChecked(bool(p.clear_hash))

        def apply_caps() -> None:
            self._eng_probed = self._eng_path.text().strip()
            caps, err = self._engine_probe(self._eng_probed)
            self._eng_caps = caps
            if caps is None:
                self._eng_info.setText("✗ " + err)
                return
            self._eng_info.setText("✓ " + self._engine_caps_text(caps) + self._engine_fallback_note())
            b = caps.bounds()
            for (key, field), w in self._eng_fields.items():
                if field == "clear_hash":
                    continue
                lo, hi = b[field]
                if field == "time_limit_s":
                    w.setRange(0.0, float(hi))        # 0 = kein Zeitlimit
                else:
                    w.setRange(min(max(int(lo), minimum(field) or 0), int(hi)), int(hi))

        def on_browse() -> None:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(dlg, t("Stockfish wählen", "Choose Stockfish"))
            if path:
                self._eng_path.setText(path)
                apply_caps()

        def on_save() -> None:
            if self._eng_path.text().strip() != self._eng_probed:
                apply_caps()                   # eingetippter Pfad: erst prüfen, dann speichern
            settings, hard, soft = self._engine_settings_from_dialog()
            if hard:
                self._eng_warn.setText("✗ " + hard)
                return
            settings.save(self.engine_settings_path)
            self.engine_settings = settings
            from qt_app.engine import set_custom_stockfish
            set_custom_stockfish(settings.stockfish_path)
            dlg.accept()
            self.theory_page.settings_changed()

        browse.clicked.connect(on_browse)
        probe_btn.clicked.connect(apply_caps)
        reset.clicked.connect(lambda: fill(__import__("opening_trainer.engine_config",
                                                      fromlist=["DEFAULT_PROFILES"]).DEFAULT_PROFILES))
        btns.accepted.connect(on_save)
        btns.rejected.connect(dlg.reject)
        apply_caps()
        fill(self.engine_settings.profiles)
        self._eng_dialog = dlg
        self._eng_save = on_save
        if dlg.parent() is self:
            dlg.open()
        else:                          # eigenes Fenster mittig davor; angehängt ragte es unten aus dem Bildschirm
            dlg.setWindowModality(QtCore.Qt.ApplicationModal)
            dlg.show()

    def _engine_settings_from_dialog(self):
        """Werte aus dem Dialog lesen und gegen die Engine prüfen.
        Rückgabe: (EngineSettings, harter Fehlertext oder "", Hinweistext)."""
        from dataclasses import replace
        from opening_trainer.engine_config import (EngineSettings, PROFILE_ORDER,
                                                   validate_profile)
        caps = getattr(self, "_eng_caps", None)
        path = self._eng_path.text().strip() or None
        if caps is None:
            return self.engine_settings, t("Engine nicht nutzbar — Pfad prüfen.",
                                           "Engine not usable — check the path."), ""
        settings = EngineSettings(stockfish_path=path, profiles=dict(self.engine_settings.profiles))
        hard, soft = [], []
        for key in PROFILE_ORDER:
            vals = {}
            for field, _l in self._PROFILE_FIELDS:
                v = self._eng_fields[(key, field)].value()
                vals[field] = (float(v) if v > 0 else None) if field == "time_limit_s" else int(v)
            vals["clear_hash"] = self._eng_fields[(key, "clear_hash")].isChecked()
            prof = replace(settings.profile(key), **vals)
            for prob in validate_profile(prof, caps):
                de, en = self._PROFILE_LABELS[key]
                msg = f"{t(de, en)}: {prob.field} = {prob.value} ({prob.low}–{prob.high})"
                (hard if prob.hard else soft).append(msg)
            settings.profiles[key] = prof
        self._eng_warn.setText(("⚠ " + t("Mehr als die Hardware hergibt: ", "More than the hardware offers: ")
                                + "; ".join(soft)) if soft else "")
        return settings, "; ".join(hard), "; ".join(soft)

    def _strict_pgn(self) -> bool:
        """Strenger PGN-Validierungsmodus (Standard: an). Nur gelesen — geschrieben
        wird erst, wenn Achim den Schalter umlegt."""
        return self._eval_settings.value("strict_pgn_validation", True, type=bool)

    def _set_strict_pgn(self, on: bool) -> None:
        self._eval_settings.setValue("strict_pgn_validation", bool(on))

    def _pgn_source_files(self) -> list:
        from opening_trainer.tree_sync import pgn_files_of_source
        names: list = []
        for src in self._effective_sources():
            for f in pgn_files_of_source(src):
                if f.name not in names:
                    names.append(f.name)
        return names

    def _theory_release(self):
        """Freigabe zur Theorieanalyse für die aktuell geladenen Quellen:
        (erlaubt?, Status je Datei). Grundlage für den späteren Theorie-Modus."""
        from opening_trainer import pgn_errors
        files = self._pgn_source_files()
        strict = self._strict_pgn()
        status = pgn_errors.theory_release(self._pgn_issues, files, strict)
        return pgn_errors.theory_analysis_allowed(self._pgn_issues, files, strict), status

    def _theory_release_text(self) -> str:
        allowed, status = self._theory_release()
        mode = t("strenger Modus", "strict mode") if self._strict_pgn() else t("toleranter Modus", "lenient mode")
        if allowed:
            return t(f"Freigabe zur Theorieanalyse ({mode}): ✓ erteilt — alle Dateien vollständig eingelesen.",
                     f"Theory-analysis release ({mode}): ✓ granted — all files read completely.")
        if not status:
            return t(f"Freigabe zur Theorieanalyse ({mode}): ✗ gesperrt — keine PGN-Datei geladen.",
                     f"Theory-analysis release ({mode}): ✗ blocked — no PGN file loaded.")
        blocked = [s.file or t("(Abgleich)", "(sync)") for s in status if not s.released]
        return t(f"Freigabe zur Theorieanalyse ({mode}): ✗ gesperrt — {len(blocked)} von {len(status)} "
                 f"Datei(en) mit Importfehlern: " + ", ".join(blocked),
                 f"Theory-analysis release ({mode}): ✗ blocked — {len(blocked)} of {len(status)} "
                 f"file(s) with import errors: " + ", ".join(blocked))

    def _show_pgn_protocol(self) -> None:
        """Zeigt das PGN-Fehlerprotokoll (eine Zeile je Problem) in einem Fenster."""
        from opening_trainer import pgn_errors
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle(t("PGN-Fehlerprotokoll", "PGN error log"))
        dlg.resize(760, 420)
        lay = QtWidgets.QVBoxLayout(dlg)
        head = QtWidgets.QLabel(
            (t("Probleme beim Einlesen deiner PGN-Dateien: ", "Problems reading your PGN files: ")
             + self._pgn_issue_summary() + ".") if self._pgn_issues else
            t("Keine Probleme — alle geladenen PGN-Dateien wurden vollständig übernommen.",
              "No problems — all loaded PGN files were imported completely."))
        head.setWordWrap(True)
        lay.addWidget(head)
        release = QtWidgets.QLabel(self._theory_release_text())
        release.setWordWrap(True)
        lay.addWidget(release)
        self._pgn_release_text = release.text()          # für Tests erreichbar
        box = QtWidgets.QPlainTextEdit()
        box.setReadOnly(True)
        en = i18n.language() != "de"
        box.setPlainText("\n\n".join(pgn_errors.format_issue(i, en) for i in self._pgn_issues))
        box.setVisible(bool(self._pgn_issues))
        lay.addWidget(box, 1)
        where = QtWidgets.QLabel(t(f"Gespeichert als: {self.pgn_log_path}", f"Saved as: {self.pgn_log_path}"))
        where.setObjectName("hint")
        where.setWordWrap(True)
        where.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        lay.addWidget(where)
        btns = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok)
        btns.accepted.connect(dlg.accept)
        lay.addWidget(btns)
        self._pgn_protocol_dialog = dlg          # für Tests erreichbar
        self._pgn_protocol_text = box.toPlainText()
        dlg.open()

    def _add_pgn_source(self, path: str) -> int:
        """Fügt eine PGN-Quelle (Datei ODER Ordner) HINZU (ersetzt nicht). Gibt die
        Zahl der neu hinzugekommenen Eröffnungen zurück."""
        before = len(self._catalog())
        srcs = self._effective_sources()
        p = Path(path)
        path = str(p)

        def _within(child: Path, folder: Path) -> bool:
            try:
                child.resolve().relative_to(folder.resolve())
                return True
            except (ValueError, OSError):
                return False

        # Redundante Quellen vermeiden (sonst dieselbe PGN doppelt -> Dubletten):
        # eine Datei, die schon in einem geladenen Ordner liegt, NICHT separat
        # aufnehmen; ein neuer Ordner ERSETZT darin liegende Einzeldatei-Quellen.
        if p.is_file() and any(Path(s).is_dir() and _within(p, Path(s)) for s in srcs):
            path = None
        elif p.is_dir():
            srcs = [s for s in srcs if not (Path(s).is_file() and _within(Path(s), p))]
        if path is not None and path not in srcs:
            srcs.append(path)
        self.settings_store.update(pgn_sources=tuple(srcs))
        self.settings_store.save(self.settings_path)
        self._migrate_sides_from_groups(self._load_lines())
        self._sync_auto_trees()
        self._refresh_all_views()
        return max(0, len(self._catalog()) - before)

    def _custom_trees(self) -> list:
        """Bäume, die NICHT aus einer geladenen PGN-Quelle stammen (selbst gebaut,
        importiert oder Reste alter Importe). Genau hier sammeln sich verwaiste
        Bäume, die Zähler/Repertoire-Baum aufblähen."""
        return [tr for tr in self.tree_store.all() if tr.headers.get("_auto") != "1"]

    def _manage_trees(self) -> None:
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle(t("Eigene Repertoire-Bäume", "Custom repertoire trees"))
        lay = QtWidgets.QVBoxLayout(dlg)
        info = self._plain_label(t(
            "Bäume, die NICHT aus einer geladenen PGN-Datei stammen (selbst gebaut, "
            "importiert oder Reste alter Importe). Hier kannst du aufräumen — z. B. "
            "verwaiste Bäume entfernen, die die Zähler aufblähen. Bäume aus geladenen "
            "Dateien verwaltest du über »Einstellungen → Geladene Dateien«.",
            "Trees NOT from a loaded PGN file (built yourself, imported, or leftovers of "
            "old imports). Clean up here — e.g. remove orphaned trees that inflate the "
            "counters. Trees from loaded files are managed under »Settings → Loaded files«."))
        info.setWordWrap(True)
        lay.addWidget(info)
        listw = QtWidgets.QListWidget()
        listw.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        lay.addWidget(listw)
        count_lbl = QtWidgets.QLabel("")

        def refresh() -> None:
            listw.clear()
            for tr in sorted(self._custom_trees(), key=lambda x: self._tree_family(x).casefold()):
                side = {"white": t("Weiß", "White"), "black": t("Schwarz", "Black")}.get(tr.side, "—")
                plies = max(0, len(tr.nodes) - 1)
                item = QtWidgets.QListWidgetItem(
                    f"{self._tree_family(tr)}    ({side}, {plies} {t('Halbzüge', 'plies')})")
                item.setData(QtCore.Qt.UserRole, tr.id)
                item.setToolTip(tr.name or "")
                listw.addItem(item)
            count_lbl.setText(t(f"{listw.count()} eigene Bäume", f"{listw.count()} custom trees"))

        def delete_selected() -> None:
            ids = [it.data(QtCore.Qt.UserRole) for it in listw.selectedItems()]
            if not ids:
                return
            if QtWidgets.QMessageBox.warning(
                dlg, t("Bäume löschen?", "Delete trees?"),
                t(f"{len(ids)} Baum/Bäume dauerhaft löschen? Geladene PGN-Dateien bleiben unberührt.",
                  f"Delete {len(ids)} tree(s) permanently? Loaded PGN files stay untouched."),
                QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.Cancel,
                QtWidgets.QMessageBox.StandardButton.Cancel,
            ) == QtWidgets.QMessageBox.StandardButton.Yes:
                for tid in ids:
                    self.tree_store.remove(tid)
                self.tree_store.save(self.trees_path)
                self._refresh_all_views()
                refresh()

        refresh()
        lay.addWidget(count_lbl)
        btns = QtWidgets.QHBoxLayout()
        sel = QtWidgets.QPushButton(t("Alle auswählen", "Select all"))
        sel.clicked.connect(listw.selectAll)
        rm = QtWidgets.QPushButton(t("Ausgewählte löschen", "Delete selected"))
        rm.clicked.connect(delete_selected)
        close = QtWidgets.QPushButton(t("Schließen", "Close"))
        close.clicked.connect(dlg.accept)
        btns.addWidget(sel)
        btns.addWidget(rm)
        btns.addStretch(1)
        btns.addWidget(close)
        lay.addLayout(btns)
        dlg.resize(540, 440)
        dlg.exec()

    def _reset_repertoire(self) -> None:
        own = sum(1 for tr in self.tree_store.all() if "_auto" not in tr.headers)
        warn_de = (f"\n\nAchtung: {n_(own, 'selbst gebautes oder bearbeitetes Kapitel', 'selbst gebaute oder bearbeitete Kapitel', '', '')} "
                   + ("gibt es nur in der App — es wird mit gelöscht." if own == 1 else
                      "gibt es nur in der App — sie werden mit gelöscht.") if own else "")
        warn_en = (f"\n\nNote: {n_(own, '', '', 'chapter you built or edited exists', 'chapters you built or edited exist')} "
                   + ("only in the app — it is deleted too." if own == 1 else
                      "only in the app — they are deleted too.") if own else "")
        box = QtWidgets.QMessageBox(
            QtWidgets.QMessageBox.Icon.Warning, t("Repertoire leeren?", "Clear repertoire?"),
            t("Alles aus der App entfernen — geladene PGN-Quellen UND alle Repertoire-Bäume? "
              "Deine PGN-Dateien auf der Platte bleiben unberührt; nur der Inhalt der App wird geleert. "
              "Eine Sicherung der Bäume bleibt im Datenordner liegen." + warn_de,
              "Remove everything from the app — loaded PGN sources AND all repertoire trees? "
              "Your PGN files on disk stay untouched; only the app's content is cleared. "
              "A backup of the trees is kept in the data folder." + warn_en),
            QtWidgets.QMessageBox.StandardButton.NoButton, self)
        clear_btn = box.addButton(t("Alles leeren", "Clear everything"),
                                  QtWidgets.QMessageBox.ButtonRole.DestructiveRole)
        cancel_btn = box.addButton(t("Abbrechen", "Cancel"), QtWidgets.QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel_btn)            # Enter leert NICHT
        box.exec()
        if box.clickedButton() is not clear_btn:
            return
        if self.trees_path.exists():                # Sicherung: auch selbst gebaute Bäume rettbar
            import shutil
            from datetime import datetime
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            try:
                shutil.copyfile(self.trees_path,
                                self.trees_path.with_name(f"{self.trees_path.name}.vor-leeren-{stamp}"))
            except OSError:
                pass
        self.settings_store.update(pgn_sources=(), last_pgn_path="", last_pgn_folder="", last_pgn_kind="")
        self.settings_store.save(self.settings_path)
        # ALLE Bäume leeren (auch Nicht-Auto): sonst überleben alte/verwaiste Bäume
        # das Leeren und verfälschen weiter Zähler/Repertoire-Baum.
        self.tree_store = RepertoireTreeStore()
        self.tree_store.save(self.trees_path)
        self._prune_orphan_sides()           # verwaiste Seiten-Zuordnungen mit leeren -> alle weg
        self._sync_auto_trees()              # baut aus den (nun leeren) Quellen = nichts
        self._refresh_all_views()

    def _source_opening_count(self, src: str) -> int:
        p = Path(src)
        if not p.exists():
            return 0
        try:
            return len(load_pgn_folder(p) if p.is_dir() else load_pgn_file(p))
        except Exception:  # noqa: BLE001
            return 0

    def _prune_orphan_sides(self) -> None:
        """Seiten-Zuordnungen verwerfen, deren Quelldatei nicht mehr geladen ist —
        sonst erbt eine später gleichnamig nachgeladene Datei die alte Seite."""
        from opening_trainer.tree_sync import pgn_files_of_source
        loaded = {f.name for s in self._effective_sources() for f in pgn_files_of_source(s)}
        sides = self.opening_sides.sides
        keep = {k: v for k, v in sides.items() if k.split("\t", 1)[0] in loaded}
        if len(keep) != len(sides):
            self.opening_sides.sides = keep
            self.opening_sides.save(self.sides_path)

    def _prune_sides_of_removed(self, src: str, remaining: list) -> None:
        """Nur die Seiten-Zuordnungen der TATSÄCHLICH entfernten Quelle verwerfen.
        Eine gerade nicht erreichbare andere Quelle (iCloud, umbenannter Ordner)
        darf ihre Zuordnungen dabei nicht verlieren."""
        from opening_trainer.tree_sync import pgn_files_of_source
        p = Path(src)
        removed = {f.name for f in pgn_files_of_source(src)}
        if not removed and p.suffix.lower() == ".pgn":
            removed = {p.name}               # Datei fehlt schon: wenigstens ihr Name
        still = {f.name for s in remaining for f in pgn_files_of_source(s)}
        drop = removed - still
        if not drop:
            return
        sides = self.opening_sides.sides
        keep = {k: v for k, v in sides.items() if k.split("\t", 1)[0] not in drop}
        if len(keep) != len(sides):
            self.opening_sides.sides = keep
            self.opening_sides.save(self.sides_path)

    def _remove_pgn_source(self, src: str) -> None:
        srcs = [s for s in self._effective_sources() if s != src]
        self.settings_store.update(pgn_sources=tuple(srcs))
        self.settings_store.save(self.settings_path)
        self._prune_sides_of_removed(src, srcs)
        self._sync_auto_trees()
        self._refresh_all_views()

    def _manage_sources(self) -> None:
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle(t("Geladene Repertoires", "Loaded repertoires"))
        lay = QtWidgets.QVBoxLayout(dlg)
        info = self._plain_label(t(
            "Geladene PGN-Quellen. »Entfernen« lädt die Eröffnungen aus der App aus — "
            "die PGN-Datei auf der Platte bleibt unberührt.",
            "Loaded PGN sources. »Remove« un-loads its openings from the app — "
            "the PGN file on disk stays untouched."))
        info.setWordWrap(True)
        lay.addWidget(info)
        listw = QtWidgets.QListWidget()
        lay.addWidget(listw)

        def refresh() -> None:
            listw.clear()
            for src in self._effective_sources():
                p = Path(src)
                kind = t("Ordner", "folder") if p.is_dir() else t("Datei", "file")
                n = self._source_opening_count(src)
                item = QtWidgets.QListWidgetItem(
                    f"{p.name}    ({n} {t('Eröffnungen', 'openings')}, {kind})")
                item.setData(QtCore.Qt.UserRole, src)
                item.setToolTip(src)
                listw.addItem(item)
            if listw.count():
                listw.setCurrentRow(0)

        refresh()

        def do_remove() -> None:
            item = listw.currentItem()
            if item is None:
                return
            src = item.data(QtCore.Qt.UserRole)
            if QtWidgets.QMessageBox.warning(
                dlg, t("Repertoire entfernen?", "Remove repertoire?"),
                t(f"»{Path(src).name}« aus der App entfernen?\n\nDie Eröffnungen werden "
                  "ausgeladen. Deine PGN-Datei auf der Platte bleibt erhalten.",
                  f"Remove »{Path(src).name}« from the app?\n\nIts openings get unloaded. "
                  "Your PGN file on disk is kept."),
                QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.Cancel,
                QtWidgets.QMessageBox.StandardButton.Cancel,
            ) == QtWidgets.QMessageBox.StandardButton.Yes:
                self._remove_pgn_source(src)
                refresh()

        btns = QtWidgets.QHBoxLayout()
        remove = QtWidgets.QPushButton(t("Ausgewählte entfernen", "Remove selected"))
        remove.clicked.connect(do_remove)
        close = QtWidgets.QPushButton(t("Schließen", "Close"))
        close.clicked.connect(dlg.accept)
        btns.addWidget(remove)
        btns.addStretch(1)
        btns.addWidget(close)
        lay.addLayout(btns)
        dlg.resize(520, 360)
        dlg.exec()

    def _build_ui(self) -> None:
        self.stack = QtWidgets.QStackedWidget()
        # Feste Navigations-Seitenleiste LINKS, Inhalt rechts. Die Leiste ist auf
        # jeder Seite sichtbar und ersetzt das frühere »Gehe zu«-Menü.
        central = QtWidgets.QWidget()
        root = QtWidgets.QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        # Seitenleiste in einem rahmenlosen Rollbereich: auf kleinen Bildschirmen
        # (MacBook 1280×800) erzwingt sie keine Mindesthöhe, sondern rollt notfalls.
        side_scroll = QtWidgets.QScrollArea()
        side_scroll.setObjectName("sidebarscroll")
        side_scroll.setWidget(self._build_sidebar())
        side_scroll.setWidgetResizable(True)
        side_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        side_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        side_scroll.setFixedWidth(232)
        root.addWidget(side_scroll)
        # Orientierungs-Label bleibt (unsichtbar) erhalten, damit Fenstertitel-Code
        # weiterläuft — die eigentliche Überschrift steht jetzt je Seite im Inhalt.
        self.page_head = QtWidgets.QLabel("")
        self.page_head.setObjectName("pagehead")
        self.page_head.setVisible(False)
        root.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        self.stack.addWidget(self._build_train_page())     # 0
        self.stack.addWidget(self._build_library_page())   # 1
        self.stack.addWidget(self._build_stats_page())     # 2
        self.stack.addWidget(self._build_tuv_page())       # 3
        self.stack.addWidget(self._build_sparring_page())  # 4
        self.stack.addWidget(self._build_progress_page())  # 5
        self.stack.addWidget(self._build_explorer_page())  # 6
        self.stack.addWidget(self._build_game_review_page())  # 7
        self.stack.addWidget(self._build_game_viewer_page())  # 8
        self.stack.addWidget(self._build_editor_page())       # 9
        self.stack.addWidget(self._build_tree_drill_page())   # 10
        self.stack.addWidget(self._build_due_overview_page())  # 11
        self.stack.addWidget(self._build_home_page())          # 12  (Start-Hub)
        self.stack.addWidget(self._build_repertoire_tree_page())  # 13  (Repertoire-Baum)
        from qt_app.proposals_ui import ProposalCenter, ProposalsPage
        if getattr(self, "proposal_center", None) is None:     # bleibt beim Sprachwechsel (Rechnung läuft weiter)
            self.proposal_center = ProposalCenter(self, data_dir)   # Vorschläge als Anhang (vor der Theorieseite)
        from qt_app.theory_page import TheoryPage
        self.theory_page = TheoryPage(self)
        self.stack.addWidget(self.theory_page)                    # 14  (Theorieanalyse)
        self.stack.addWidget(self._build_settings_page())         # 15  (Einstellungen)
        from qt_app.sub_pages import NewVersionPage, ProfilesPage, SourcesPage
        self.sources_page = SourcesPage(self)
        self.profiles_page = ProfilesPage(self)
        self.new_version_page = NewVersionPage(self)
        self.stack.addWidget(self.sources_page)                   # 16  (Geladene Dateien)
        self.stack.addWidget(self.profiles_page)                  # 17  (Analyseprofile)
        self.stack.addWidget(self.new_version_page)               # 18  (Neue Fassung)
        from qt_app.flow_pages import SummaryPage
        self.summary_page = SummaryPage(self)
        self.stack.addWidget(self.summary_page)                   # 19  (Runde beendet)
        self.proposals_page = ProposalsPage(self)
        self.stack.addWidget(self.proposals_page)                 # 20  (Offene Vorschläge)
        try:                         # einmalig: alte »Übernehmen«-Bestätigungen -> offene Vorschläge
            self.proposal_center.migrate_legacy(self.theory_page)
        except Exception:  # noqa: BLE001 — darf den Start nie verhindern
            pass
        # liegengebliebene Vergleichsrechnungen erst nach dem Start fortsetzen (Start nicht bremsen)
        QtCore.QTimer.singleShot(20000, self.proposal_center.resume)
        ui_style.apply_app_rules(UI_THEMES[self._ui_theme])
        ui_style.mark_menu_buttons(self)
        self.setStyleSheet(build_style(UI_THEMES[self._ui_theme]))
        self.resize(1040, 720)
        # Seitenwechsel mitschreiben (für »Zurück« zur vorigen Seite).
        self._nav_current = self.stack.currentIndex()
        self.page_head.setText(self._page_name(self._nav_current))   # Kopfzeile von Anfang an
        self._update_nav_active(self._nav_current)
        self.stack.currentChanged.connect(self._on_page_changed)

    def _on_page_changed(self, new: int) -> None:
        self._editor_comment_commit()
        if self._nav_suppress:
            self._nav_suppress = False
        elif self._nav_current not in (None, 0) and self._nav_current != new:   # 0 = leerer Platzhalter
            self._nav_history.append(self._nav_current)
            del self._nav_history[:-50]          # nicht unbegrenzt wachsen lassen
        self._nav_current = new
        self.setWindowTitle(self._page_title(new))   # Orientierung: Fenstertitel …
        if hasattr(self, "page_head"):               # … und sichtbare Kopfzeile
            self.page_head.setText(self._page_name(new))
        self._update_nav_active(new)             # aktive Seite in der Leiste markieren
        if new != 10 and self._blitz:            # Drill-Seite verlassen -> Blitz beenden
            self._blitz_stop(left_page=True)
        # Jede daten-abgeleitete Seite bei ANKUNFT frisch aufbauen — so heilt sie sich
        # selbst, egal welche Änderung woanders (Editor, Dialog, Laden) sie veraltet hat.
        # (Früher nur Home/Fällig; Bibliothek/Statistik/Repertoire-Baum blieben stehen.)
        if new == 14:
            self.theory_page.refresh_selection()
        if new == 1:
            self._refresh_library()
        elif new == 2:
            self._refresh_stats()
        elif new == 3:
            # Repertoire-Prüfung: veraltete Ergebnisse (Repertoire seit dem Lauf
            # geändert) nicht als aktuelle Korrektheits-Aussage stehen lassen.
            if (self._tuv_thread is None and self._tuv_shown_sig is not None
                    and self._tuv_shown_sig != self._repertoire_signature()):
                self.tuv_list.clear()
                self._tuv_shown_sig = None
                self.tuv_status.setText(t(
                    "Repertoire hat sich geändert — bitte erneut prüfen.",
                    "Repertoire changed — please run the check again."))
        elif new == 11:
            self._refresh_due_overview()
        elif new == 12:
            self._refresh_home()
        elif new == 13:
            self._reptree_refresh_families()     # Auswahl bleibt erhalten (siehe Methode)
            self._refresh_repertoire_tree()
        elif new == 9 and not self._editor_opening:
            self._editor_revalidate()            # Kapitel kann nach einem Neuaufbau veraltet sein
        elif new in (15, 16, 17, 18):
            self._refresh_subpage(new)

    def _refresh_subpage(self, idx: int) -> None:
        """Einstellungen und ihre Unterseiten frisch füllen (nach Seitenwechsel, Zurück, Sprachwechsel)."""
        if idx == 15:
            self._refresh_settings_page()
        elif idx == 16:
            self.sources_page.refresh()
        elif idx == 17:
            self.profiles_page.refresh()
        elif idx == 18:
            self.new_version_page.refresh()

    # --- Seitenleiste (feste Navigation) ---------------------------------

    @staticmethod
    def _amp(label: str) -> str:
        """»&« in Knopf-Beschriftungen verdoppeln, sonst macht Qt daraus ein
        Tastatur-Kürzel (»Trefferquote & Fehler« → »Trefferquote _Fehler«)."""
        return label.replace("&", "&&")

    def _build_sidebar(self) -> QtWidgets.QWidget:
        side = QtWidgets.QWidget()
        side.setObjectName("sidebar")
        side.setFixedWidth(232)
        v = QtWidgets.QVBoxLayout(side)
        v.setContentsMargins(14, 18, 14, 14)
        v.setSpacing(2)
        v.addWidget(QtWidgets.QLabel("Opening Trainer", objectName="brand"))
        self._nav_buttons: dict[int, QtWidgets.QPushButton] = {}

        self._nav_icon_keys: dict = {}
        _shortcut_tips: dict[int, tuple[str, str]] = {
            12: ("Kürzel ⌘1", "Shortcut ⌘1"),
            11: ("⌘D startet die Runde sofort", "⌘D starts the round right away"),
            10: ("Kürzel ⌘T", "Shortcut ⌘T"),
            13: ("Kürzel ⌘R", "Shortcut ⌘R"),
            1:  ("Kürzel ⌘2", "Shortcut ⌘2"),
            9:  ("Kürzel ⌘E", "Shortcut ⌘E"),
            5:  ("Kürzel ⌘4", "Shortcut ⌘4"),
            2:  ("Kürzel ⌘3", "Shortcut ⌘3"),
            7:  ("Kürzel ⌘5", "Shortcut ⌘5"),
            3:  ("Kürzel ⌘6", "Shortcut ⌘6"),
        }

        def item(label: str, opener, target, icon: str = "") -> None:
            b = QtWidgets.QPushButton(self._amp(label))
            b.setObjectName("nav")
            if target == 11:                      # »Heute fällig«: Zahl rechts (wie im Entwurf)
                bl = QtWidgets.QHBoxLayout(b)
                bl.setContentsMargins(0, 0, 12, 0)
                bl.addStretch(1)
                self._nav_badge = QtWidgets.QLabel("")
                self._nav_badge.setObjectName("navbadge")
                self._nav_badge.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
                bl.addWidget(self._nav_badge)
            if icon:
                b.setProperty("navicon", icon)
                b.setIconSize(QtCore.QSize(18, 18))
                self._nav_icon_keys[b] = icon
            b.setCursor(QtCore.Qt.PointingHandCursor)
            _tip = _shortcut_tips.get(target)
            if _tip:
                b.setToolTip(t(*_tip))
            b.clicked.connect(lambda _=False, o=opener: o())
            if target is not None:               # None = Aktion ohne eigene Seite
                self._nav_buttons[target] = b
            v.addWidget(b)

        item(t("Start", "Home"), self._open_home, 12, "home")
        groups = [
            (t("Üben", "Practice"), [
                (t("Heute fällig", "Due today"), self._open_due_overview, 11, "due"),
                (t("Blitz", "Blitz"), self._start_blitz_session, NAV_BLITZ, "blitz"),
                (t("Frei durchspielen", "Free-play"), self._open_tree_drill, 10, "free"),
            ]),
            (t("Repertoire", "Repertoire"), [
                (t("Repertoire-Baum", "Repertoire tree"), self._open_repertoire_tree, 13, "tree"),
                (t("Alle Eröffnungen", "All openings"), self._open_library, 1, "all"),
                (t("Repertoire-Editor", "Repertoire editor"), self._open_editor, 9, "editor"),
            ]),
            (t("Auswerten", "Review"), [
                (t("Fortschritt", "Progress"), self._open_progress, 5, "progress"),
                (t("Trefferquote & Fehler", "Accuracy & mistakes"), self._open_stats, 2, "stats"),
                (t("Partien auswerten", "Review games"), self._open_game_review, 7, "games"),
                (t("Repertoire-Prüfung", "Repertoire check"), self._open_tuv, 3, "check"),
            ]),
            (t("Erkunden", "Explore"), [
                (t("Eröffnungs-Explorer", "Opening explorer"), self._open_explorer, 6, "explorer"),
                (t("Gegen Stockfish", "Play Stockfish"), self._open_sparring, 4, "engine"),
                (t("Theorieanalyse", "Theory analysis"), self._open_theory, 14, "theory"),
            ]),
        ]
        for header, items in groups:
            v.addWidget(QtWidgets.QLabel(header, objectName="navgroup"))
            for label, opener, target, icon in items:
                item(label, opener, target, icon)
        self._apply_nav_icons()
        v.addStretch(1)
        # Entwurf: unten »Einstellungen« (dort auch die Sprache).
        item(t("Einstellungen", "Settings"), self._open_settings, 15, "settings")
        self._lang_buttons = {}
        return side

    def _open_settings(self) -> None:
        self._refresh_settings_page()
        self.stack.setCurrentIndex(15)

    def _open_sources_page(self) -> None:
        self.sources_page.refresh()
        self.stack.setCurrentIndex(16)

    def _open_profiles_page(self) -> None:
        self.profiles_page.refresh()
        self.stack.setCurrentIndex(17)

    def _open_proposals_page(self, select_id: str | None = None) -> None:
        self.stack.setCurrentIndex(20)
        self.proposals_page.refresh(select_id)

    def _open_new_version_page(self) -> None:
        self.new_version_page.refresh()
        self.stack.setCurrentIndex(18)

    def _build_settings_page(self) -> QtWidgets.QWidget:
        """Einstellungen wie im Entwurf: Darstellung, Repertoire, Stockfish, Lichess, Hilfe."""
        from qt_app.board_view import BOARD_THEMES
        page = QtWidgets.QScrollArea()
        page.setWidgetResizable(True)
        page.setFrameShape(QtWidgets.QFrame.NoFrame)
        inner = QtWidgets.QWidget()
        page.setWidget(inner)
        col = QtWidgets.QVBoxLayout(inner)
        col.setContentsMargins(44, 36, 44, 36)
        col.setSpacing(0)
        col.addWidget(self._lbl("name", t("Einstellungen", "Settings")))
        wrap = QtWidgets.QVBoxLayout()
        wrap.setContentsMargins(0, 0, 0, 0)

        def section(title: str) -> None:
            col.addSpacing(26)
            col.addWidget(self._lbl("sectitle", title))
            col.addSpacing(8)
            line = QtWidgets.QFrame()
            line.setObjectName("hline")
            line.setFixedHeight(1)
            col.addWidget(line)

        def row(title: str, sub: str, *widgets) -> QtWidgets.QLabel:
            w = QtWidgets.QWidget()
            h = QtWidgets.QHBoxLayout(w)
            h.setContentsMargins(0, 12, 0, 12)
            left = QtWidgets.QVBoxLayout()
            left.setSpacing(2)
            left.addWidget(self._lbl("rowname", title))
            subl = self._lbl("hint", sub)
            subl.setWordWrap(True)
            left.addWidget(subl)
            h.addLayout(left, 1)
            for x in widgets:
                h.addWidget(x, 0, QtCore.Qt.AlignVCenter)
            col.addWidget(w)
            line = QtWidgets.QFrame()
            line.setObjectName("hline")
            line.setFixedHeight(1)
            col.addWidget(line)
            return subl

        def seg(labels, current, on_change):
            box = QtWidgets.QWidget()
            box.setObjectName("segwrap")
            box.setAttribute(QtCore.Qt.WA_StyledBackground, True)
            hl = QtWidgets.QHBoxLayout(box)
            hl.setContentsMargins(4, 4, 4, 4)
            hl.setSpacing(4)
            grp = QtWidgets.QButtonGroup(box)
            btns = {}
            for code, text in labels:
                b = QtWidgets.QPushButton(text)
                b.setObjectName("seg2")
                b.setCheckable(True)
                b.setMinimumWidth(110)
                b.setChecked(code == current)
                b.setCursor(QtCore.Qt.PointingHandCursor)
                b.clicked.connect(lambda _=False, c=code: on_change(c))
                grp.addButton(b)
                hl.addWidget(b)
                btns[code] = b
            return box, btns

        def btn(text, slot):
            b = QtWidgets.QPushButton(text)
            b.setObjectName("more")
            b.clicked.connect(lambda _=False: slot())
            return b

        section(t("Darstellung", "Appearance"))
        w, self._set_theme_btns = seg([("light", t("Hell", "Light")), ("dark", t("Dunkel", "Dark"))],
                                      self._ui_theme, self._set_ui_theme)
        row(t("Erscheinungsbild", "Look"), t("Gilt für das ganze Programm.", "Applies to the whole program."), w)
        # Brettfarbe: kleine Muster
        sw = QtWidgets.QWidget()
        sh = QtWidgets.QHBoxLayout(sw)
        sh.setContentsMargins(0, 0, 0, 0)
        sh.setSpacing(8)
        self._board_swatches = {}
        names = {"modern": t("Grau", "Grey"), "green": t("Grün", "Green"), "brown": t("Holz", "Wood"),
                 "blue": t("Blau", "Blue")}
        for code, name in names.items():
            b = QtWidgets.QToolButton()
            b.setObjectName("swatch")
            b.setCheckable(True)
            b.setText(name)
            b.setToolButtonStyle(QtCore.Qt.ToolButtonTextUnderIcon)
            lt, dk = BOARD_THEMES[code]
            pm = QtGui.QPixmap(80, 60)
            pm.fill(QtCore.Qt.transparent)
            pp = QtGui.QPainter(pm)
            for i in range(4):
                for j in range(3):
                    pp.fillRect(i * 20, j * 20, 20, 20, QtGui.QColor(dk if (i + j) % 2 else lt))
            pp.end()
            b.setIcon(QtGui.QIcon(pm))
            b.setIconSize(QtCore.QSize(80, 60))
            b.setChecked(self._board_theme == code)
            b.clicked.connect(lambda _=False, c=code: self._pick_board_theme(c))
            sh.addWidget(b)
            self._board_swatches[code] = b
        row(t("Brettfarbe", "Board colour"), t("Die Figuren bleiben gleich.", "The pieces stay the same."), sw)
        self.settings_eval_check = QtWidgets.QCheckBox()
        self.settings_eval_check.setChecked(self._show_eval_bar)
        self.settings_eval_check.toggled.connect(lambda on: self.eval_bar_act.setChecked(bool(on)))
        row(t("Bewertungsbalken", "Evaluation bar"),
            t("Zeigt neben dem Brett, wer besser steht.", "Shows beside the board who is better."),
            self.settings_eval_check)
        w, self._lang_buttons = seg([("de", "Deutsch"), ("en", "English")], i18n.language(), self._set_language)
        row(t("Sprache", "Language"),
            t("Schachnotation und Eröffnungsnamen bleiben englisch.", "Chess notation and opening names stay English."), w)

        section(t("Repertoire", "Repertoire"))
        self.settings_files_sub = row(t("Geladene Dateien", "Loaded files"), "", btn(t("Verwalten", "Manage"), self._open_sources_page))
        self.settings_strict_check = QtWidgets.QCheckBox()
        self.settings_strict_check.setChecked(self._strict_pgn())
        self.settings_strict_check.toggled.connect(lambda on: self.strict_pgn_act.setChecked(bool(on)))
        row(t("Strenge PGN-Prüfung", "Strict PGN check"),
            t("Die Theorieanalyse startet nur, wenn alle Dateien fehlerfrei eingelesen sind.",
              "The theory analysis only starts when all files were read without errors."), self.settings_strict_check)
        row(t("Fehlerprotokoll", "Error log"), t("Zeigt, was beim Einlesen auffiel.", "Shows what was noticed while reading."),
            btn(t("Ansehen", "View"), self._show_pgn_protocol))

        section(t("Stockfish und Theorieanalyse", "Stockfish and theory analysis"))
        row(t("Stockfish", "Stockfish"), t("Das mitgelieferte Programm wird verwendet.", "The bundled program is used."),
            btn(t("Anderes wählen", "Choose another"), self._show_engine_settings),
            btn(t("Prüfen", "Check"), self._show_engine_settings))
        row(t("Analyseprofile", "Analysis profiles"), t("Schnell, Theorieanalyse, Tiefe und Referenz", "Quick, theory analysis, depth and reference"),
            btn(t("Bearbeiten", "Edit"), self._open_profiles_page))
        row(t("Prüfschwellen", "Thresholds"), t("Ab wann ein Zug als Befund gilt", "When a move counts as a finding"),
            btn(t("Bearbeiten", "Edit"), lambda: self.theory_page.edit_thresholds()))
        row(t("Meisterdatenbank", "Master database"),
            t("Moderne Praxis ab 2015, aktuelle Praxis: letzte 5 Jahre", "Modern practice from 2015, current practice: last 5 years"),
            btn(t("Bearbeiten", "Edit"), lambda: self.theory_page.edit_db_settings()))

        section("Lichess")
        row(t("Zugang", "Access"),
            t("Der Explorer und die Meisterpraxis brauchen einen kostenlosen Zugangsschlüssel (Token) von Lichess.",
              "The explorer and master practice need a free access token from Lichess."),
            btn(t("Einrichten", "Set up"), self._edit_lichess_token))

        section(t("Hilfe", "Help"))
        row(t("Erste Schritte", "Getting started"), t("Kurze Einführung in das Programm", "A short introduction"),
            btn(t("Öffnen", "Open"), self._show_getting_started))
        row(f"Opening Trainer {APP_VERSION}", t("Quellcode und Handbuch liegen auf GitHub.", "Source code and manual are on GitHub."),
            btn(t("Projektseite öffnen", "Open project page"),
                lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl(REPO_URL))))
        col.addStretch(1)
        return page

    @staticmethod
    def _lbl(name: str, text: str) -> QtWidgets.QLabel:
        lab = QtWidgets.QLabel(text)
        lab.setObjectName(name)
        return lab

    def _pick_board_theme(self, code: str) -> None:
        self._set_board_theme(code)
        for c, b in self._board_swatches.items():
            b.setChecked(c == code)
        if hasattr(self, "_board_actions") and code in self._board_actions:
            self._board_actions[code].setChecked(True)

    def _refresh_settings_page(self) -> None:
        """Schalter auf den wirklichen Stand bringen (Menü und Einstellungen sind zwei Wege zur selben Sache)."""
        try:
            for code, b in self._set_theme_btns.items():
                b.setChecked(code == self._ui_theme)
            for code, b in self._board_swatches.items():
                b.setChecked(code == self._board_theme)
            self.settings_strict_check.blockSignals(True)
            self.settings_strict_check.setChecked(self._strict_pgn())
            self.settings_strict_check.blockSignals(False)
            for code, b in self._lang_buttons.items():
                b.setChecked(code == i18n.language())
        except Exception:  # noqa: BLE001
            pass
        try:
            files = {l.source_name for l in self._catalog()}
            n = len(self._catalog())
            self.settings_files_sub.setText(t(f"{len(files)} PGN-Dateien mit {n} Kapiteln",
                                              f"{len(files)} PGN files with {n} chapters"))
        except Exception:  # noqa: BLE001
            pass
        self.settings_eval_check.blockSignals(True)
        self.settings_eval_check.setChecked(self._show_eval_bar)
        self.settings_eval_check.blockSignals(False)

    def _apply_nav_icons(self) -> None:
        """Symbole der Seitenleiste in der Textfarbe des aktuellen Themes setzen."""
        theme = UI_THEMES[getattr(self, "_ui_theme", "light")]
        d = nav_icon_dir(theme)
        for b, key in getattr(self, "_nav_icon_keys", {}).items():
            b.setIcon(QtGui.QIcon(f"{d}/{key}.svg"))

    def _nav_active_for(self, page: int) -> int:
        """Welcher Navigations-Eintrag wird für diese Seite hervorgehoben?
        Seiten ohne eigenen Eintrag spiegeln auf den passenden zurück."""
        if page == 10:                       # Drill-Seite: je nach laufender Übung
            if getattr(self, "_blitz", False) or getattr(self, "_blitz_ended", False):
                return NAV_BLITZ
            if getattr(self, "_due_session", False):
                kind = getattr(self, "_due_kind", "due")
                return {"due": 11, "weak": 12}.get(kind, NAV_NONE)   # gezielt: kein Eintrag
            return 10                        # Frei durchspielen
        return {8: 7, 0: 12, 16: 15, 17: 15, 18: 14, 19: 11, 20: 14}.get(page, page)

    def _update_nav_active(self, page: int) -> None:
        if page == 10 and hasattr(self, "drill_top"):
            blitz = bool(getattr(self, "_blitz", False) or getattr(self, "_blitz_ended", False))
            due = bool(getattr(self, "_due_session", False))
            self.drill_top.setVisible(due and not blitz)           # Kopfzeile nur bei »Heute fällig«/Schwächen
            self.drill_free_head.setVisible(not due and not blitz)  # Titel nur beim freien Durchspielen
        target = self._nav_active_for(page)
        for idx, btn in getattr(self, "_nav_buttons", {}).items():
            name = "navon" if idx == target else "nav"
            if btn.objectName() != name:
                btn.setObjectName(name)
                btn.style().unpolish(btn)
                btn.style().polish(btn)

    def _set_show_eval_bar(self, on: bool) -> None:
        """Ansicht → Bewertungsbalken: gilt für alle Bretter auf einmal."""
        self._show_eval_bar = bool(on)
        self._eval_settings.setValue("show_eval_bar", self._show_eval_bar)
        self.eval_service.set_enabled(self._show_eval_bar)

    def _style_drill_bar(self) -> None:
        th = UI_THEMES[self._ui_theme]
        self.drill_progress_bar.setProperty("fill", th["accent"])
        self.drill_progress_bar.setProperty("track", th["border"])
        self.drill_progress_bar.update()

    def _set_ui_theme(self, code: str) -> None:
        """Oberfläche hell/dunkel live umschalten (gemerkt wie die Brettfarbe)."""
        if code not in UI_THEMES:
            return
        self._ui_theme = code
        self._eval_settings.setValue("ui_theme", code)
        self._style_drill_bar()
        self._apply_nav_icons()
        self.setStyleSheet(build_style(UI_THEMES[code]))
        ui_style.apply_app_rules(UI_THEMES[code])
        pal = UI_THEMES[code]
        set_ui_palette(pal["muted"], pal["border"], pal["neutral"])
        if getattr(self, "due_short", None) is not None:   # ECO-Codes tragen die Farbe im Text
            self._render_home_rows()
        # Die vom Nutzer gewählte Brettfarbe BLEIBT (Hell/Dunkel wechselt nur die
        # Oberfläche, nicht das Brett). Alle selbst gemalten Widgets neu zeichnen —
        # Bretter UND die Balken (Bewertung/Mastery/WDL), die der Palette folgen.
        for bv in self.findChildren(BoardView):
            bv.update()
        for cls in (EvalBar, MasteryBar, WdlBar):
            for w in self.findChildren(cls):
                w.update()
        for c, act in getattr(self, "_theme_actions", {}).items():
            act.setChecked(c == code)
        if getattr(self, "reptree_tree", None) is not None:
            self.reptree_tree.set_colors(self._reptree_colors())
        if getattr(self, "editor_moves", None) is not None:
            self.editor_moves.set_colors(self._reptree_colors())

    def _page_name(self, index: int) -> str:
        """Klartext-Name der Seite (für Kopfzeile + Fenstertitel)."""
        names = {
            0: t("Üben", "Train"),
            1: t("Alle Eröffnungen", "All openings"),
            2: t("Trefferquote & Fehler", "Accuracy & mistakes"),
            3: t("Repertoire-Prüfung", "Repertoire check"),
            4: t("Gegen Stockfish", "Play Stockfish"),
            5: t("Fortschritt", "Progress"),
            6: t("Eröffnungs-Explorer", "Opening explorer"),
            7: t("Partien auswerten", "Review games"),
            8: t("Partie-Betrachter", "Game viewer"),
            9: t("Repertoire-Editor", "Repertoire editor"),
            10: t("Üben", "Train"),
            11: t("Heute fällig", "Due today"),
            12: t("Start", "Home"),
            13: t("Repertoire-Baum", "Repertoire tree"),
            14: t("Theorieanalyse", "Theory analysis"),
            15: t("Einstellungen", "Settings"),
            16: t("Geladene Dateien", "Loaded files"),
            17: t("Analyseprofile", "Analysis profiles"),
            18: t("Neue Fassung", "New version"),
            19: t("Runde beendet", "Round finished"),
            20: t("Offene Vorschläge", "Open proposals"),
        }
        return names.get(index, "")

    def _page_title(self, index: int) -> str:
        """Fenstertitel je Seite, damit oben immer steht, wo man ist."""
        name = self._page_name(index)
        return f"Opening Trainer — {name}" if name else "Opening Trainer"

    def _home_index(self) -> int:
        """»Zuhause« ist der Start-Hub (Verteiler-Seite). Gilt für App-Start UND
        den »Zurück«-Fallback ohne Historie."""
        return 12

    def _go_to(self, target: int) -> None:
        """Zu einer Seite springen, ohne die Historie zu erweitern (für Zurück/Heim)."""
        if target == self.stack.currentIndex():
            if target == 11:
                self._refresh_due_overview()
            elif target == 12:
                self._refresh_home()
            return
        self._nav_suppress = True
        self.stack.setCurrentIndex(target)

    def _go_home(self) -> None:
        self._go_to(self._home_index())

    def _go_back(self) -> None:
        """Zur zuletzt besuchten Seite zurück; ohne Historie nach »Zuhause«."""
        target = self._nav_history.pop() if self._nav_history else self._home_index()
        self._go_to(target)

    def _build_train_page(self) -> QtWidgets.QWidget:
        # Lineares Training entfernt; Seite 0 ist leerer Platzhalter (Indizes
        # unverändert). Training läuft komplett über das Positionsmodell.
        return QtWidgets.QWidget()

    def _build_library_page(self) -> QtWidgets.QWidget:
        """»Alle Eröffnungen« wie im Entwurf: links die Liste (nach Gruppen), rechts Brett, Name,
        »Im Repertoire-Baum öffnen«, »Gehört zu« und Notiz der gewählten Eröffnung."""
        from qt_app.board_view import BoardView
        page = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(page)
        outer.setContentsMargins(44, 36, 44, 24)
        outer.setSpacing(14)

        header = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel(t("Alle Eröffnungen", "All openings"))
        title.setObjectName("name")
        self.lib_title = title
        self.lib_sub = QtWidgets.QLabel("")            # bleibt als Zähler-Zeile erhalten, wird nicht angezeigt
        self.lib_sub.setVisible(False)
        self.stats_btn = QtWidgets.QPushButton(self._amp(t("Trefferquote & Fehler", "Accuracy & mistakes")))
        self.stats_btn.clicked.connect(self._open_stats)
        self.stats_btn.setVisible(False)               # steht jetzt in der Seitenleiste
        self.load_btn = QtWidgets.QPushButton(t("PGN laden", "Load PGN"))
        self.load_btn.setObjectName("more")
        self.load_btn.clicked.connect(self._load_pgn_dialog)
        self.load_folder_btn = QtWidgets.QPushButton(t("Ordner laden", "Load folder"))
        self.load_folder_btn.setObjectName("more")
        self.load_folder_btn.clicked.connect(self._load_folder_dialog)
        self.loaded_files_btn = QtWidgets.QPushButton(t("Geladene Dateien", "Loaded files"))
        self.loaded_files_btn.setObjectName("more")
        self.loaded_files_btn.clicked.connect(lambda: self._open_loaded_files())
        # Meldung zur letzten Zuordnung: in der Kopfzeile zwischen Titel und Knöpfen (kein Höhensprung)
        self.lib_hint = QtWidgets.QLabel("")
        self.lib_hint.setObjectName("rowsub")
        self.lib_hint.setWordWrap(True)
        self.lib_hint.setTextFormat(QtCore.Qt.PlainText)
        self.lib_hint.setAlignment(QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft)
        self._lib_note_key = None
        header.addWidget(title, 1)
        header.addWidget(self.lib_hint, 2, QtCore.Qt.AlignVCenter)
        for b_ in (self.load_btn, self.load_folder_btn, self.loaded_files_btn):
            header.addWidget(b_, 0, QtCore.Qt.AlignTop)
        outer.addLayout(header)

        filter_row = QtWidgets.QHBoxLayout()
        filter_row.setSpacing(18)
        seg = QtWidgets.QWidget()
        seg.setObjectName("segwrap")
        seg.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        sl = QtWidgets.QHBoxLayout(seg)
        sl.setContentsMargins(4, 4, 4, 4)
        sl.setSpacing(4)
        self.side_group = QtWidgets.QButtonGroup(self)
        self._side_buttons = {}
        for key, label in [(None, t("Alle", "All")), ("white", t("Weiß", "White")),
                           ("black", t("Schwarz", "Black")), ("none", t("Ohne Zuordnung", "Unassigned"))]:
            btn = QtWidgets.QPushButton(label)
            btn.setObjectName("seg2")
            btn.setCheckable(True)
            btn.setCursor(QtCore.Qt.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, k=key: self._set_side_filter(k))
            self.side_group.addButton(btn)
            self._side_buttons[key] = btn
            sl.addWidget(btn)
        self._side_buttons[None].setChecked(True)
        filter_row.addWidget(seg, 0)
        self.search_field = QtWidgets.QLineEdit()
        self.search_field.setObjectName("search")
        self.search_field.setPlaceholderText(t("Name, ECO-Code oder Züge suchen", "Search name, ECO code or moves"))
        self.search_field.setClearButtonEnabled(True)
        self.search_field.textChanged.connect(self._on_search)
        filter_row.addWidget(self.search_field, 1)
        outer.addLayout(filter_row)

        self.library_empty = self._empty_state(
            "Noch keine Eröffnungen geladen.\n\nOben rechts »PGN laden« (oder »Ordner laden«) — "
            "oder hol dir die Beispiel-Eröffnungen über »Start« (⌘1).",
            "No openings loaded yet.\n\nUse »Load PGN« (or »Load folder«) at the top right — "
            "or grab the sample openings from »Home« (⌘1).",
        )
        self.library_empty.setVisible(False)
        outer.addWidget(self.library_empty, 1)

        body = QtWidgets.QHBoxLayout()
        body.setSpacing(36)
        self.library_list = QtWidgets.QListWidget()
        self.library_list.setObjectName("plainlist")
        self.library_list.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.library_list.itemActivated.connect(lambda _it=None: self._open_selected_in_tree())  # Doppelklick / Enter
        self.library_list.itemSelectionChanged.connect(self._on_library_selection)
        body.addWidget(self.library_list, 1)

        # rechte Spalte: Vorschau der gewählten Eröffnung
        self.lib_side = QtWidgets.QWidget()
        self.lib_side.setFixedWidth(400)
        sv = QtWidgets.QVBoxLayout(self.lib_side)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(8)
        self.lib_board = BoardView(square_size=34, margin=0)
        self.lib_board.set_rounded(True)
        self.lib_board.set_preferred_square(34)
        self.lib_board.setFixedSize(8 * 34, 8 * 34)
        self.lib_panel = BoardPanel(self.lib_board, self.eval_service)
        # Brett + Balken dürfen nie abgeschnitten werden: volle Höhe ist die Mindesthöhe.
        self.lib_panel.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Fixed)
        self.lib_panel.setMinimumHeight(self.lib_panel.sizeHint().height())
        sv.addWidget(self.lib_panel, 0, QtCore.Qt.AlignHCenter)
        self.lib_name = QtWidgets.QLabel("")
        self.lib_name.setObjectName("sectitle")
        self.lib_name.setWordWrap(True)
        self.lib_meta = QtWidgets.QLabel("")
        self.lib_meta.setObjectName("hint")
        self.lib_meta.setWordWrap(True)
        sv.addWidget(self.lib_name)
        sv.addWidget(self.lib_meta)
        self.reptree_open_btn = QtWidgets.QPushButton(t("Im Repertoire-Baum öffnen", "Open in repertoire tree"))
        self.reptree_open_btn.setObjectName("primary")
        self.reptree_open_btn.setToolTip(t(
            "Bringt diese Eröffnung in den Repertoire-Baum — dort übst du sie gezielt.",
            "Takes this opening into the repertoire tree — the one place to train it."))
        self.reptree_open_btn.clicked.connect(lambda: self._open_selected_in_tree())
        sv.addSpacing(6)
        sv.addWidget(self.reptree_open_btn)
        belongs = QtWidgets.QLabel(t("Gehört zu", "Belongs to"))
        belongs.setObjectName("rowname")
        sv.addSpacing(6)
        sv.addWidget(belongs)
        from qt_app.ui_blocks import SegSwitch
        self.lib_belongs = SegSwitch([t("Weiß", "White"), t("Schwarz", "Black"), t("Keinem", "None")])
        self.lib_belongs.currentChanged.connect(
            lambda i: self._assign_selected(("white", "black", "none")[i]))
        sv.addWidget(self.lib_belongs)
        notel = QtWidgets.QLabel(t("Notiz", "Note"))
        notel.setObjectName("rowname")
        sv.addSpacing(6)
        sv.addWidget(notel)
        self.lib_note = QtWidgets.QPlainTextEdit()
        self.lib_note.setPlaceholderText(t("Eigener Merktext zu dieser Eröffnung", "Your own note on this opening"))
        self.lib_note.setMinimumHeight(44)
        self.lib_note.setMaximumHeight(76)
        self.lib_note.textChanged.connect(self._lib_note_changed)
        sv.addWidget(self.lib_note)
        sv.addStretch(1)
        body.addWidget(self.lib_side, 0)
        self._lib_body = QtWidgets.QWidget()
        self._lib_body.setLayout(body)
        outer.addWidget(self._lib_body, 1)
        self._lib_note_timer = QtCore.QTimer(self)
        self._lib_note_timer.setSingleShot(True)
        self._lib_note_timer.setInterval(600)
        self._lib_note_timer.timeout.connect(self._lib_note_save)
        self._lib_loading = False

        # Die alten Knöpfe bleiben als unsichtbare Bausteine bestehen (Zuordnung/Notiz laufen über die
        # rechte Spalte, Tastatur-/Testzugriff bleibt gleich).
        self.assign_white_btn = QtWidgets.QPushButton(t("→ Weiß-Repertoire", "→ White repertoire"))
        self.assign_white_btn.clicked.connect(lambda: self._assign_selected("white"))
        self.assign_black_btn = QtWidgets.QPushButton(t("→ Schwarz-Repertoire", "→ Black repertoire"))
        self.assign_black_btn.clicked.connect(lambda: self._assign_selected("black"))
        self.assign_none_btn = QtWidgets.QPushButton(t("Zuordnung lösen", "Unassign"))
        self.assign_none_btn.setToolTip(t(
            "Entfernt nur die Weiß/Schwarz-Zuordnung. Die Eröffnung bleibt geladen.",
            "Removes only the White/Black assignment. The opening stays loaded."))
        self.assign_none_btn.clicked.connect(lambda: self._assign_selected("none"))
        self.note_btn = QtWidgets.QPushButton(t("📝 Notiz", "📝 Note"))
        self.note_btn.clicked.connect(self._edit_note_selected)
        for btn in (self.assign_white_btn, self.assign_black_btn, self.assign_none_btn, self.note_btn,
                    self.reptree_open_btn):
            btn.setEnabled(False)
        return page

    def _open_loaded_files(self) -> None:
        """Seite »Geladene Dateien« (Entwurf); solange sie fehlt: die alte Quellenverwaltung."""
        opener = getattr(self, "_open_sources_page", None)
        if opener is not None:
            opener()

    def _lib_note_changed(self) -> None:
        if not self._lib_loading:
            self._lib_note_timer.start()

    def _lib_note_flush(self) -> None:
        """Läuft der Zeitgeber, anhalten und den Feldtext für die GEMERKTE Eröffnung speichern
        (nie für die aktuelle Auswahl). Fehlende Widgets (Beenden) dürfen nicht abstürzen."""
        try:
            timer = getattr(self, "_lib_note_timer", None)
            if timer is not None and timer.isActive():
                timer.stop()
                self._lib_note_save()
        except (RuntimeError, AttributeError, OSError):   # auch eine volle Platte stoppt das Beenden nicht
            pass

    def _lib_note_save(self) -> None:
        key = getattr(self, "_lib_note_key", None)
        if key is None:
            return
        self.line_notes.set_note(key[0], key[1], self.lib_note.toPlainText().strip())
        self.line_notes.save(self.notes_path)
        self._lib_update_note_mark(key)

    def _lib_update_note_mark(self, key) -> None:
        """📝 der betroffenen Zeile sofort neu setzen — nur diese Zeile; Auswahl, Cursor im Feld
        und Rollposition bleiben."""
        try:
            for i in range(self.library_list.count()):
                it = self.library_list.item(i)
                d = it.data(QtCore.Qt.UserRole)
                if d is None or self._is_tree_item(d) or (d.source_name, d.name) != tuple(key):
                    continue
                row = self._library_row(d, it.data(QtCore.Qt.UserRole + 1))
                self.library_list.setItemWidget(it, row)
                self._fit_row(it, row)
                return
        except RuntimeError:
            pass

    def _lib_show_selection(self, data) -> None:
        """Rechte Spalte: Brett, Name, Zeilen der gewählten Eröffnung."""
        import chess as _chess
        from opening_trainer.catalog import mainline_text
        self._lib_note_flush()                      # Notiz der bisherigen Eröffnung nie verlieren
        self._lib_note_key = None
        self.lib_side.setVisible(data is not None)
        if data is None:
            return
        self._lib_loading = True
        try:
            if self._is_tree_item(data):
                name, moves_uci, start = self._tname(data) or "", [], getattr(data, "start_fen", None)
                from opening_trainer.tree_session import tree_mainline_uci
                moves_uci = list(tree_mainline_uci(data))
                code, nm = "", name
                self.lib_note.setPlainText("")
                self.lib_note.setEnabled(False)
                self.lib_belongs.setEnabled(False)
                self.lib_board.set_flipped(getattr(data, "side", None) == "black")
            else:
                name = self._library_title(data)
                moves_uci = list(getattr(data, "moves_uci", None) or [])
                tree = getattr(data, "tree", None)
                start = getattr(tree, "start_fen", None) if tree is not None else None
                code, nm = "", name
                self.lib_note.setEnabled(True)
                self.lib_belongs.setEnabled(True)
                self.lib_note.setPlainText(self.line_notes.note_of(data.source_name, data.name) or "")
                self._lib_note_key = (data.source_name, data.name)   # dazu gehört das Notizfeld
                side = self._side_of_line(data)
                self.lib_belongs.setCurrentIndex({"white": 0, "black": 1}.get(side, 2))
                self.lib_board.set_flipped(side == "black")
            if len(name) > 6 and name[3:6] == " · ":
                code, nm = name.split(" · ", 1)
            board = _chess.Board(start) if start else _chess.Board()
            for u in moves_uci[:14]:
                try:
                    board.push_uci(u)
                except Exception:  # noqa: BLE001
                    break
            self.lib_board.set_board(board)
            self.lib_name.setText(nm)
            txt = mainline_text(moves_uci, max_plies=14, start_fen=start)
            self.lib_meta.setText(", ".join(x for x in (code, txt) if x))
        finally:
            self._lib_loading = False

    def _build_stats_page(self) -> QtWidgets.QWidget:
        """»Trefferquote und Fehler« wie im Entwurf: große Zahl, Tendenz, Fehlerliste links,
        rechts Brett mit Pfeilen (grün = Repertoirezug, orange = dein Zug)."""
        page = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(page)
        outer.setContentsMargins(44, 36, 44, 22)
        outer.setSpacing(10)
        outer.addWidget(self._lbl("name", t("Trefferquote und Fehler", "Accuracy and mistakes")))

        top = QtWidgets.QHBoxLayout()
        top.setSpacing(36)
        big = QtWidgets.QVBoxLayout()
        big.setSpacing(0)
        self.stats_big = self._lbl("bignum", "")
        self.stats_big_cap = self._lbl("bigcap", "")
        big.addWidget(self.stats_big)
        big.addWidget(self.stats_big_cap)
        top.addLayout(big)
        self.stats_overview = QtWidgets.QLabel("")        # Tendenz (Text), bleibt kompakt
        self.stats_overview.setObjectName("hint")
        self.stats_overview.setTextFormat(QtCore.Qt.RichText)
        self.stats_overview.setWordWrap(True)
        top.addWidget(self.stats_overview, 1, QtCore.Qt.AlignBottom)
        from qt_app.ui_blocks import TrendBars
        self.stats_trend = TrendBars()
        self.stats_trend.setVisible(False)
        top.insertWidget(1, self.stats_trend, 0, QtCore.Qt.AlignTop)
        self.stats_drill_all = QtWidgets.QPushButton(t("Schwächen üben", "Drill weak spots"))
        self.stats_drill_all.setObjectName("primary")
        self.stats_drill_all.clicked.connect(self._start_weak_session)
        top.addWidget(self.stats_drill_all, 0, QtCore.Qt.AlignTop)
        outer.addLayout(top)

        self.stats_sub = self._lbl("sectitle", "")
        outer.addSpacing(8)
        outer.addWidget(self.stats_sub)
        self.stats_empty = self._empty_state(
            "Noch keine Trainingsdaten. Übe ein paar Eröffnungen — hier siehst du dann deinen Stand.",
            "No training data yet. Practice a few openings — your stats will appear here.")
        outer.addWidget(self.stats_empty, 1)

        self.stats_body = QtWidgets.QWidget()
        body = QtWidgets.QHBoxLayout(self.stats_body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(36)
        self.stats_list = QtWidgets.QListWidget()
        self.stats_list.setObjectName("plainlist")
        self.stats_list.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.stats_list.itemSelectionChanged.connect(self._stats_show_selection)
        self.stats_list.itemActivated.connect(self._drill_one_from_item)       # Doppelklick / Enter übt gleich
        body.addWidget(self.stats_list, 1)
        side = QtWidgets.QWidget()
        side.setFixedWidth(400)
        sv = QtWidgets.QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(8)
        self.stats_board = BoardView(square_size=34, margin=0)
        self.stats_board.set_rounded(True)
        self.stats_board.set_preferred_square(34)
        self.stats_board.setFixedSize(8 * 34, 8 * 34)
        self.stats_panel = BoardPanel(self.stats_board, self.eval_service)
        sv.addWidget(self.stats_panel, 0, QtCore.Qt.AlignHCenter)
        self.stats_remember = self._lbl("sectitle", "")
        self.stats_remember.setWordWrap(True)
        self.stats_legend = self._lbl("hint", t("Grün ist dein Repertoirezug, orange der Zug, den du zuletzt gespielt hast.",
                                                "Green is your repertoire move, orange the move you played last."))
        self.stats_legend.setWordWrap(True)
        self.stats_moves = self._lbl("hint", "")
        self.stats_moves.setWordWrap(True)
        self.stats_one_btn = QtWidgets.QPushButton(t("Diese Stellung üben", "Drill this position"))
        self.stats_one_btn.setObjectName("primary")
        self.stats_one_btn.clicked.connect(lambda: self._drill_one_from_item(self.stats_list.currentItem()))
        for w in (self.stats_remember, self.stats_legend, self.stats_moves):
            sv.addWidget(w)
        sv.addSpacing(6)
        sv.addWidget(self.stats_one_btn)
        sv.addStretch(1)
        self.stats_side = side
        body.addWidget(side, 0)
        outer.addWidget(self.stats_body, 1)
        return page

    def _stats_show_selection(self) -> None:
        it = self.stats_list.currentItem()
        problem = it.data(QtCore.Qt.UserRole) if it is not None else None
        self.stats_side.setVisible(problem is not None)
        if not problem:
            return
        theme = UI_THEMES[self._ui_theme]
        board = chess.Board(problem["fen"])
        arrows = []
        try:
            exp = chess.Move.from_uci(problem["expected_uci"])
            arrows.append((exp.from_square, exp.to_square, QtGui.QColor(theme["ok"])))
            played = problem.get("played")
            if played and played != problem["expected_san"]:
                pm = board.parse_san(played)
                arrows.append((pm.from_square, pm.to_square, QtGui.QColor(theme["warn"])))
        except Exception:  # noqa: BLE001
            pass
        self.stats_board.set_board(board)
        self.stats_board.set_arrows(arrows)
        played = problem.get("played") or ""
        move_no = f"{board.fullmove_number}{'.' if board.turn == chess.WHITE else '...'}"
        exp_txt = f"{move_no}{problem['expected_san']}"
        pl_txt = f"{move_no}{played}" if played and played != problem["expected_san"] else ""
        self.stats_remember.setText(t(f"Merk dir {exp_txt}" + (f" statt {pl_txt}" if pl_txt else ""),
                                      f"Remember {exp_txt}" + (f" instead of {pl_txt}" if pl_txt else "")))
        tree = problem.get("tree")
        path = ""
        try:
            from opening_trainer.catalog import mainline_text
            node_path = []
            b2 = chess.Board(getattr(tree, "start_fen", None)) if getattr(tree, "start_fen", None) else chess.Board()
            target = problem["fen"].split(" ")[:4]
            node = tree.root if hasattr(tree, "root") else None
            path = self._chapter_moves_text(tree, max_plies=12) or ""
        except Exception:  # noqa: BLE001
            path = ""
        self.stats_moves.setText(path)

    # ---- Repertoire-Prüfung (Stockfish) ---------------------------------
    def _build_tuv_page(self) -> QtWidgets.QWidget:
        """»Repertoire-Prüfung« wie im Entwurf: Titel + »Neu prüfen«, Ergebnis-Überschrift, Tabelle."""
        page = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(page)
        outer.setContentsMargins(44, 36, 44, 22)
        outer.setSpacing(8)

        head = QtWidgets.QHBoxLayout()
        left = QtWidgets.QVBoxLayout()
        left.setSpacing(6)
        left.addWidget(self._lbl("name", t("Repertoire-Prüfung", "Repertoire check")))
        sub = self._lbl("hint", t(
            "Stockfish geht jede zugeordnete Linie durch und meldet schwache Züge deiner Seite, "
            "damit du dir keine Patzer einprägst.",
            "Stockfish goes through every assigned line and flags weak moves on your side, "
            "so you don't memorize blunders."))
        sub.setWordWrap(True)
        left.addWidget(sub)
        head.addLayout(left, 1)
        self.tuv_start_btn = QtWidgets.QPushButton(t("Prüfung starten", "Start check"))
        self.tuv_start_btn.setObjectName("primary")
        self.tuv_start_btn.clicked.connect(self._start_tuv)
        head.addWidget(self.tuv_start_btn, 0, QtCore.Qt.AlignTop)
        self.tuv_cancel_btn = QtWidgets.QPushButton(t("Abbrechen", "Cancel"))
        self.tuv_cancel_btn.setObjectName("more")
        self.tuv_cancel_btn.clicked.connect(self._cancel_tuv)
        self.tuv_cancel_btn.setVisible(False)
        head.addWidget(self.tuv_cancel_btn, 0, QtCore.Qt.AlignTop)
        outer.addLayout(head)
        outer.addSpacing(14)

        self.tuv_status = self._plain_label(t("Noch nicht geprüft.", "Not checked yet."))
        self.tuv_status.setObjectName("rowname")
        self.tuv_status.setWordWrap(True)
        self.tuv_status.setToolTip(t(
            "Bewertungen aus Sicht von Weiß: + bedeutet Vorteil Weiß, − Vorteil Schwarz "
            "(in Bauerneinheiten, z. B. −1.3 = ein Bauer und etwas Schwarz-Vorteil).",
            "Evaluations from White's view: + means White is better, − Black is better "
            "(in pawns, e.g. −1.3 ≈ a pawn-and-a-bit for Black)."))
        outer.addWidget(self.tuv_status)
        note = self._lbl("hint", t("Die Bewertung gilt nach deinem Zug, aus Sicht von Weiß und in Bauern. "
                                   "Gründlicher untersucht sie die Theorieanalyse.",
                                   "The evaluation applies after your move, from White's view and in pawns. "
                                   "The theory analysis examines it more thoroughly."))
        note.setWordWrap(True)
        self.tuv_note = note
        outer.addWidget(note)

        th = QtWidgets.QWidget()
        hl = QtWidgets.QHBoxLayout(th)
        hl.setContentsMargins(8, 10, 4, 2)
        hl.addWidget(self._lbl("hint", t("Variante", "Variation")), 1)
        for text, w in zip((t("Dein Zug", "Your move"), t("Bewertung", "Evaluation"), t("Besser", "Better"), ""),
                           self._TUV_COLS):
            lab = self._lbl("hint", text)
            lab.setFixedWidth(w)
            hl.addWidget(lab)
        self.tuv_head = th
        th.setVisible(False)
        outer.addWidget(th)
        self.tuv_list = QtWidgets.QListWidget()
        self.tuv_list.setObjectName("plainlist")
        self.tuv_list.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.tuv_list.itemClicked.connect(self._train_from_tuv)
        outer.addWidget(self.tuv_list, 1)

        self._tuv_thread = None
        self._tuv_worker = None
        self._tuv_run_sig = None      # Repertoire-Signatur beim Start des laufenden Checks
        self._tuv_shown_sig = None    # ... zu der die aktuell angezeigten Ergebnisse gehören
        return page

    _TUV_COLS = (150, 130, 130, 70)

    def _repertoire_signature(self):
        """Billiger Fingerabdruck des Repertoires (Baum-ID + Seite + Knotenzahl).
        Ändert er sich, gehören alte Prüf-Ergebnisse nicht mehr zum jetzigen Stand."""
        return tuple(sorted((t.id, t.side, len(t.nodes)) for t in self.tree_store.all()))

    def _open_theory(self) -> None:
        self.stack.setCurrentIndex(14)

    def _open_tuv(self) -> None:
        self.stack.setCurrentIndex(3)

    def _tuv_jobs(self) -> list:
        # Eine Variante (Wurzel-zu-Blatt-Pfad) pro Job -> die Prüfung deckt auch
        # Nebenvarianten ab, nicht nur lineare Hauptlinien.
        from opening_trainer.tree_session import tree_check_paths
        jobs = []
        for color, side_name in ((chess.WHITE, "white"), (chess.BLACK, "black")):
            for name, moves, tree in tree_check_paths(self.tree_store.by_side(side_name), color):
                jobs.append((_TuvPath(name, moves, tree), color))
        return jobs

    def _start_tuv(self) -> None:
        if self._tuv_thread is not None:
            return
        jobs = self._tuv_jobs()
        if not jobs:
            self.tuv_status.setText(t(
                "Keine zugeordneten Eröffnungen. Ordne erst Eröffnungen einem Repertoire zu.",
                "No assigned openings. First assign some openings to a repertoire.",
            ))
            return
        self.tuv_list.clear()
        self._tuv_run_sig = self._repertoire_signature()   # an diesen Stand gebunden
        self.tuv_start_btn.setEnabled(False)
        self.tuv_cancel_btn.setVisible(True)
        self._tuv_engine_note = self._engine_fallback_note()
        self.tuv_status.setText(plural_(len(jobs), "Starte Prüfung von 1 Variante …", f"Starte Prüfung von {len(jobs)} Varianten …",
                                       "Checking 1 variation …", f"Checking {len(jobs)} variations …")
                                + self._tuv_engine_note)

        self._tuv_thread = QtCore.QThread(self)
        self._tuv_worker = _TuvWorker(jobs, self.analysis_cache_path)
        self._tuv_worker.moveToThread(self._tuv_thread)
        self._tuv_thread.started.connect(self._tuv_worker.run)
        self._tuv_worker.progress.connect(self._on_tuv_progress)
        self._tuv_worker.finished.connect(self._on_tuv_finished)
        self._tuv_worker.failed.connect(self._on_tuv_failed)
        self._tuv_thread.start()

    def _cancel_tuv(self) -> None:
        if self._tuv_worker is not None:
            self._tuv_worker.cancel()
            self.tuv_status.setText(t("Wird abgebrochen …", "Cancelling …"))

    def _on_tuv_progress(self, done: int, total: int, name: str) -> None:
        self.tuv_status.setText(t(f"Prüfe {done}/{total}:  {name}", f"Checking {done}/{total}:  {name}"))

    def _teardown_tuv_thread(self) -> None:
        if self._tuv_thread is not None:
            self._tuv_thread.quit()
            self._tuv_thread.wait()
            self._tuv_thread = None
        self._tuv_worker = None
        self.tuv_start_btn.setEnabled(True)
        self.tuv_cancel_btn.setVisible(False)

    def _on_tuv_failed(self, msg: str) -> None:
        worker = self._tuv_worker
        checked = getattr(worker, "checked", 0)
        total = getattr(worker, "total", 0)
        self._teardown_tuv_thread()
        self._tuv_shown_sig = None                 # ein Fehlschlag ist KEIN Prüfergebnis
        self.tuv_list.clear()
        if msg == "nostockfish":
            self.tuv_status.setText(t(
                "✗ Prüfung fehlgeschlagen: Stockfish nicht gefunden. Installiere es einmalig im "
                "Terminal mit »brew install stockfish« — danach läuft die Prüfung.",
                "✗ Check failed: Stockfish not found. Install it once in the Terminal with "
                "»brew install stockfish« — then the check will run.",
            ))
        else:
            self.tuv_status.setText(t(
                f"✗ Prüfung fehlgeschlagen nach {checked} von {total} Varianten "
                f"({total - checked} ungeprüft): {msg}. Das ist KEIN Ergebnis über dein "
                "Repertoire — bitte erneut starten.",
                f"✗ Check failed after {checked} of {total} variations "
                f"({total - checked} unchecked): {msg}. This is NOT a verdict on your "
                "repertoire — please start again.") + getattr(self, "_tuv_engine_note", ""))

    def _on_tuv_finished(self, results: list, checked: int | None = None,
                         total: int | None = None, reused: int = 0) -> None:
        self._tuv_last = (results, checked, total, reused)   # Wiederanzeige nach Sprachwechsel
        self._teardown_tuv_thread()
        self.tuv_list.clear()
        self.tuv_head.setVisible(False)
        self.tuv_start_btn.setText(t("Neu prüfen", "Check again"))
        if self._repertoire_signature() != self._tuv_run_sig:
            # Repertoire wurde während der Prüfung geändert -> Ergebnis gehört zum
            # ALTEN Stand, nicht anzeigen (sonst falsche Korrektheits-Aussagen).
            self._tuv_shown_sig = None
            self.tuv_status.setText(t(
                "Repertoire hat sich geändert — bitte erneut prüfen.",
                "Repertoire changed — please run the check again."))
            return
        self._tuv_shown_sig = self._tuv_run_sig
        total_issues = sum(len(r["issues"]) for r in results)
        incomplete = checked is not None and total is not None and checked < total
        reused_txt = (t(f"  ·  {reused} schon geprüfte Stellungen wiederverwendet",
                        f"  ·  reused {reused} already checked positions") if reused else "")
        if incomplete:
            # Abgebrochen: NIE »sauber« melden — ungeprüfte Varianten sind ungeprüft.
            found = (plural_(len(results), " Bisher 1 Variante mit Auffälligkeiten.",
                        f" Bisher {len(results)} Varianten mit Auffälligkeiten.",
                        " So far 1 variation with findings.",
                        f" So far {len(results)} variations with findings.") if results
                     else t(" Bisher keine Auffälligkeit.", " Nothing suspicious so far."))
            self.tuv_status.setText(t(
                f"⏹ Abgebrochen — {checked} von {total} Varianten geprüft, "
                f"{total - checked} noch ungeprüft. Das Ergebnis ist unvollständig und sagt "
                f"nichts über die ungeprüften Varianten.{found} Ein neuer Start geht schnell über "
                "die schon geprüften Stellungen hinweg.",
                f"⏹ Cancelled — {checked} of {total} variations checked, "
                f"{total - checked} still unchecked. The result is incomplete and says nothing "
                f"about the unchecked variations.{found} Starting again skips quickly over "
                "positions already checked.") + reused_txt + getattr(self, "_tuv_engine_note", ""))
        elif not results:
            done = (t(f"✓ Vollständig geprüft ({total} von {total} Varianten) — ",
                      f"✓ Fully checked ({total} of {total} variations) — ") if total else "")
            self.tuv_status.setText(done + t(
                "keine Auffälligkeiten. Dein Repertoire ist sauber. ✓",
                "nothing suspicious. Your repertoire is clean. ✓",
            ) + reused_txt + getattr(self, "_tuv_engine_note", ""))
            return
        else:
            patzer = sum(1 for r in results for i in r["issues"] if i.severity == "patzer")
            done = (t(f"✓ Vollständig geprüft ({total} von {total} Varianten) — ",
                      f"✓ Fully checked ({total} of {total} variations) — ") if total else "")
            self.tuv_status.setText(done + t(
                f"{len(results)} {'Variante' if len(results) == 1 else 'Varianten'} mit Auffälligkeiten "
                f"({total_issues} insgesamt, "
                f"davon {patzer} Patzer). Klick eine Variante zum Üben.",
                f"{len(results)} {'variation' if len(results) == 1 else 'variations'} with findings "
                f"({total_issues} total, "
                f"{patzer} blunders). Click a variation to train it.",
            ) + reused_txt + getattr(self, "_tuv_engine_note", ""))
        for r in results:
            line = r["line"]
            item = QtWidgets.QListWidgetItem()
            item.setData(QtCore.Qt.UserRole, line)
            row = self._tuv_row(line, r["issues"])
            item.setSizeHint(row.sizeHint())
            self.tuv_list.addItem(item)
            self.tuv_list.setItemWidget(item, row)
            self._fit_row(item, row)
        self.tuv_head.setVisible(bool(results))

    def _tuv_row(self, line, issues: list) -> QtWidgets.QWidget:
        import html as _html
        theme = UI_THEMES[self._ui_theme]
        widget = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(widget)
        outer.setContentsMargins(8, 10, 16, 10)
        outer.setSpacing(6)
        full = self._tname(line.tree or line.name) or ""
        code, nm = "", full
        if len(full) > 6 and full[3:6] == " · ":
            code, nm = full.split(" · ", 1)
        first = True
        for it in issues:
            mark, best, ev = self._issue_parts(it)
            if i18n.language() == "de":
                ev = ev.replace(".", ",").replace("-", "−")      # deutsches Zahlenbild: Komma, echtes Minus
            lay = QtWidgets.QHBoxLayout()
            lay.setSpacing(0)
            box = QtWidgets.QVBoxLayout()
            box.setSpacing(2)
            if first:
                name = NameCodeLabel(nm, code, theme['muted'])
                name.setObjectName("duename")
                name.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
                box.addWidget(name)
                moves = self._chapter_moves_text(line.tree or line.name)
                if moves:                       # unterscheidet gleiche ECO-Titel
                    mv = self._plain_label(moves)
                    mv.setObjectName("rowsub")
                    mv.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
                    box.addWidget(mv)
            lay.addLayout(box, 1)
            cols = self._TUV_COLS
            mv_no = f"{it.move_number}.{'' if it.ply % 2 == 0 else '..'}"
            c1 = QtWidgets.QLabel(f"<b style='color:{theme['warn']}'>{mv_no}{_html.escape(it.san)}</b><br>"
                                  f"<span style='color:{theme['muted']}'>{_html.escape(mark.split(' ', 1)[-1].lower())}</span>")
            c1.setTextFormat(QtCore.Qt.RichText)
            c1.setFixedWidth(cols[0])
            c2 = QtWidgets.QLabel(ev)
            c2.setFixedWidth(cols[1])
            c3 = QtWidgets.QLabel(f"<b style='color:{theme['ok']}'>{_html.escape(str(best))}</b>")
            c3.setTextFormat(QtCore.Qt.RichText)
            c3.setFixedWidth(cols[2])
            c4 = QtWidgets.QLabel(t("Üben", "Train"))
            c4.setObjectName("linklabel")
            c4.setFixedWidth(cols[3])
            c4.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            for c in (c1, c2, c3, c4):
                lay.addWidget(c, 0, QtCore.Qt.AlignVCenter)
            outer.addLayout(lay)
            first = False
        return widget

    @staticmethod
    def _fmt_eval(cp: int, mate) -> str:
        """Bewertung lesbar: Matt als »Matt in N« statt als Ersatzzahl ±100."""
        if mate:
            return (t(f"Matt in {mate}", f"mate in {mate}") if mate > 0
                    else t(f"du wirst in {-mate} matt", f"you get mated in {-mate}"))
        if cp is None:
            return "—"
        return f"{cp / 100:+.1f}"

    def _issue_parts(self, it) -> tuple:
        """(Marke, bester Zug mit Matt-Hinweis, Bewertung danach) für einen Prüf-Fund."""
        mate_after = getattr(it, "eval_after_mate", None)
        best_mate = getattr(it, "best_mate", None)
        if getattr(it, "missed_mate", False):
            mark = t("⛔ Matt verpasst", "⛔ Missed mate")
            best = f"{it.best_san} ({self._fmt_eval(0, best_mate)})"
        else:
            mark = (t("⛔ Patzer", "⛔ Blunder") if it.severity == "patzer"
                    else t("⚠ Ungenau", "⚠ Inaccuracy"))
            best = it.best_san
        # Die Prüfung rechnet aus Sicht des Ziehenden; angezeigt wird (wie überall,
        # siehe Tooltip) aus Sicht von Weiß -> bei Schwarz-Zügen Vorzeichen drehen.
        cp = it.eval_after_cp
        if cp is not None and getattr(it, "ply", 0) % 2 == 1:
            cp = -cp
        return mark, best, self._fmt_eval(cp, mate_after)

    def _train_from_tuv(self, item: QtWidgets.QListWidgetItem) -> None:
        path = item.data(QtCore.Qt.UserRole)
        tree = getattr(path, "tree", None)
        if tree is None or tree.id not in self.tree_store.trees:
            return
        self._start_tree_drill(tree)

    # ---- Sparring (gegen Stockfish weiterspielen) -----------------------
    _SPAR_LEVELS = ["anfaenger", "mittel", "stark"]

    def _spar_level_label(self, key: str) -> str:
        return {
            "anfaenger": t("Anfänger", "Beginner"),
            "mittel": t("Mittel", "Medium"),
            "stark": t("Stark", "Strong"),
        }[key]

    def _build_sparring_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(page)
        layout.setContentsMargins(44, 36, 44, 26)
        layout.setSpacing(36)

        self.spar_board = BoardView(square_size=74)
        self.spar_board.moveRequested.connect(self._sparring_user_move)
        self.spar_eval = EvalBar(height=self.spar_board.board_pixels())
        # Eigener Balken mit eigener Rechnung (Patzer-Hinweis braucht die Werte ohnehin).
        self.spar_panel = BoardPanel(self.spar_board, self.eval_service, eval_bar=self.spar_eval)
        layout.addWidget(self.spar_panel, 0, QtCore.Qt.AlignTop)

        side = QtWidgets.QVBoxLayout()
        side.setSpacing(12)
        title = QtWidgets.QLabel(t("Gegen Stockfish", "Against Stockfish"))
        title.setObjectName("name")
        title.setWordWrap(True)
        hint = QtWidgets.QLabel(t(
            "Spiel eine Stellung aus deiner Eröffnung zu Ende.",
            "Play out a position from your opening.",
        ))
        hint.setObjectName("hint")
        hint.setWordWrap(True)

        level_wrap = QtWidgets.QFrame(); level_wrap.setObjectName("segwrap")
        level_row = QtWidgets.QHBoxLayout(level_wrap)
        level_row.setContentsMargins(4, 4, 4, 4); level_row.setSpacing(2)
        self._spar_level_buttons = {}
        for key in self._SPAR_LEVELS:
            btn = QtWidgets.QPushButton(self._spar_level_label(key))
            btn.setObjectName("seg2")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _=False, k=key: self._set_spar_level(k))
            level_row.addWidget(btn)
            self._spar_level_buttons[key] = btn

        # Farbwahl (Entscheidung 2026-12-06): startet eine neue Partie mit dieser Farbe.
        color_wrap = QtWidgets.QFrame(); color_wrap.setObjectName("segwrap")
        color_row = QtWidgets.QHBoxLayout(color_wrap)
        color_row.setContentsMargins(4, 4, 4, 4); color_row.setSpacing(2)
        self._spar_color_buttons = {}
        for col, label in ((chess.WHITE, t("Weiß", "White")),
                           (chess.BLACK, t("Schwarz", "Black"))):
            btn = QtWidgets.QPushButton(label)
            btn.setObjectName("seg2")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _=False, c=col: self._spar_choose_color(c))
            color_row.addWidget(btn)
            self._spar_color_buttons[col] = btn

        self.spar_status = QtWidgets.QLabel("")
        self.spar_status.setObjectName("sectitle")
        self.spar_status.setWordWrap(True)
        self.spar_status.setMinimumHeight(48)

        self.spar_undo_btn = QtWidgets.QPushButton(t("Zug zurück", "Take back"))
        self.spar_undo_btn.clicked.connect(self._spar_undo)
        self.spar_undo_btn.setEnabled(False)
        self.spar_reset_btn = QtWidgets.QPushButton(t("Ab meiner Eröffnung", "From my opening"))
        self.spar_reset_btn.clicked.connect(self._spar_reset)
        self.spar_start_btn = QtWidgets.QPushButton(t("Ab Grundstellung", "From start position"))
        self.spar_start_btn.clicked.connect(self._spar_reset_start)
        back = QtWidgets.QPushButton(t("‹  Zurück", "‹  Back"))
        back.setVisible(False)                    # Entwurf: kein »Zurück«, die Seitenleiste führt
        back.setObjectName("more")
        back.clicked.connect(self._go_back)

        action_row = QtWidgets.QHBoxLayout()
        action_row.addWidget(self.spar_undo_btn)
        action_row.addWidget(self.spar_reset_btn)
        action_row.addWidget(self.spar_start_btn)
        action_row.addStretch(1)

        side.addWidget(title)
        side.addWidget(hint)
        side.addSpacing(6)
        side.addWidget(self._lbl("rowname", t("Stärke", "Strength")))
        side.addWidget(level_wrap)
        side.addWidget(self._lbl("rowname", t("Du spielst", "You play")))
        side.addWidget(color_wrap)
        side.addWidget(self._lbl("hint", t("Ein Farbwechsel beginnt eine neue Partie.", "Changing colour starts a new game.")))
        side.addWidget(self.spar_status)
        self.spar_opening_lbl = self._lbl("hint", "")
        self.spar_opening_lbl.setWordWrap(True)
        side.addWidget(self.spar_opening_lbl)
        side.addLayout(action_row)
        side.addSpacing(8)
        rule = QtWidgets.QFrame()
        rule.setObjectName("hline")
        rule.setFixedHeight(1)
        side.addWidget(rule)
        side.addWidget(self._lbl("sectitle", t("Zugfolge", "Move list")))
        self.spar_moves_lbl = self._lbl("rowname", "")
        self.spar_moves_lbl.setWordWrap(True)
        side.addWidget(self.spar_moves_lbl)
        side.addStretch(1)
        side.addWidget(back, 0, QtCore.Qt.AlignLeft)

        side_widget = SideColumn(340)
        side_widget.setLayout(side)
        layout.addWidget(side_widget, 1)
        return page

    def _open_sparring(self) -> None:
        """Seite öffnen. Eine laufende Partie bleibt erhalten (früher ging sie bei
        jedem Seitenwechsel verloren); neu begonnen wird nur über »Ab meiner Eröffnung«
        oder die Farbwahl."""
        if self._spar_board is not None:
            self._spar_resume()
            return
        self._spar_new_game(getattr(self, "_spar_color_pref", chess.WHITE))

    def _spar_choose_color(self, color) -> None:
        if (color != getattr(self, "_spar_color", color) and self._spar_board is not None
                and len(self._spar_board.move_stack) > getattr(self, "_spar_floor_plies", 0)
                and not self._spar_board.is_game_over()):
            ans = QtWidgets.QMessageBox.question(
                self, t("Neue Partie?", "New game?"),
                t("Ein Farbwechsel beginnt eine neue Partie. Die laufende Partie wird verworfen.",
                  "Changing colour starts a new game. The running game is discarded."))
            if ans != QtWidgets.QMessageBox.Yes:
                self._update_spar_color_buttons()
                return
        self._spar_color_pref = color
        self._spar_new_game(color)

    def _update_spar_color_buttons(self) -> None:
        for col, btn in getattr(self, "_spar_color_buttons", {}).items():
            btn.setChecked(col == self._spar_color)

    def _spar_resume(self) -> None:
        """Zur laufenden Partie zurück: Brett wie verlassen; war Stockfish am Zug
        (sein Zug wurde beim Verlassen verworfen), rechnet er jetzt neu."""
        self.spar_board.train_color = self._spar_color
        self.spar_board.set_flipped(self._spar_color == chess.BLACK)
        self.spar_eval.set_flipped(self._spar_color == chess.BLACK)
        st = self._spar_board.move_stack
        last = (st[-1].from_square, st[-1].to_square) if st else None
        self.spar_board.set_board(self._spar_board, last_move=last)
        self._update_spar_level_buttons()
        self._update_spar_color_buttons()
        self.stack.setCurrentIndex(4)
        self._spar_update_status()
        self._update_spar_buttons()
        if (not self._spar_board.is_game_over() and self._spar_board.turn != self._spar_color
                and not self._spar_thinking):
            self._spar_engine_move()

    def _spar_opening_moves(self, color) -> list:
        """Eine Stellung aus DEINEM Repertoire (Hauptlinie eines Baums deiner Farbe, ≤ 12 Halbzüge),
        zufällig gewählt; leer, wenn du für diese Farbe nichts geladen hast."""
        import random
        from opening_trainer.tree_session import tree_mainline_uci
        side = "white" if color == chess.WHITE else "black"
        trees = [tr for tr in self.tree_store.by_side(side) if tree_mainline_uci(tr)]
        if not trees:
            return []
        moves = tree_mainline_uci(random.choice(trees))[:12]
        return moves

    def _spar_new_game(self, color, from_opening: bool = True) -> None:
        self._spar_board = chess.Board()
        self._spar_opening = []
        if from_opening:
            for u in self._spar_opening_moves(color):
                try:
                    self._spar_board.push_uci(u)
                    self._spar_opening.append(u)
                except ValueError:
                    break
        self._spar_color = color
        self.spar_board.train_color = self._spar_color
        self.spar_board.set_flipped(self._spar_color == chess.BLACK)
        self.spar_eval.set_flipped(self._spar_color == chess.BLACK)
        self.spar_eval.clear()
        self.spar_board.set_board(self._spar_board, last_move=None)
        self._spar_thinking = False
        self._spar_prev_eval = None
        self._spar_judge = False
        engine_first = self._spar_board.turn != self._spar_color
        self._spar_floor_plies = len(self._spar_board.move_stack) + (1 if engine_first else 0)
        self._update_spar_level_buttons()
        self._update_spar_color_buttons()
        self.stack.setCurrentIndex(4)
        self._spar_update_status()
        self._update_spar_buttons()
        if engine_first:
            self._spar_engine_move()
        else:
            self._spar_evaluate()   # Leiste + Ausgangsbewertung füllen

    def _set_spar_level(self, level: str) -> None:
        self._spar_level = level
        self._eval_settings.setValue("spar_level", level)
        self._update_spar_level_buttons()

    def _update_spar_level_buttons(self) -> None:
        for key, btn in self._spar_level_buttons.items():
            btn.setChecked(key == self._spar_level)

    def _ensure_spar_worker(self) -> None:
        if self._spar_thread is not None:
            return
        self._spar_thread = QtCore.QThread(self)
        self._spar_worker = _SparringWorker()
        self._spar_worker.moveToThread(self._spar_thread)
        self._sparRequested.connect(self._spar_worker.play)
        self._sparEvalRequested.connect(self._spar_worker.evaluate)
        self._spar_worker.played.connect(self._on_spar_played)
        self._spar_worker.evaluated.connect(self._on_spar_evaluated)
        self._spar_worker.game_over.connect(self._on_spar_game_over)
        self._spar_worker.failed.connect(self._on_spar_failed)
        self._spar_thread.start()

    def _spar_evaluate(self) -> None:
        if self._spar_board is None:
            return
        self._ensure_spar_worker()
        self._sparEvalRequested.emit(self._spar_board.fen())

    def _update_spar_buttons(self) -> None:
        can_undo = (
            self._spar_board is not None
            and not self._spar_thinking
            and len(self._spar_board.move_stack) >= self._spar_floor_plies + 2
        )
        self.spar_undo_btn.setEnabled(can_undo)

    def _spar_engine_move(self) -> None:
        if self._spar_board is None or self._spar_board.is_game_over():
            self._spar_update_status()
            return
        self._ensure_spar_worker()
        self._spar_thinking = True
        self.spar_status.setText(t("Stockfish denkt …", "Stockfish is thinking …"))
        self._update_spar_buttons()
        skill, movetime = sparring_strength(self._spar_level)
        self._sparRequested.emit(self._spar_board.fen(), skill, movetime)

    def _sparring_user_move(self, from_square: int, to_square: int) -> None:
        if self._spar_board is None or self._spar_thinking:
            return
        if self._spar_board.turn != self._spar_color:
            return
        try:
            move = self._spar_board.find_move(from_square, to_square)
        except Exception:  # noqa: BLE001  (ungültiger Zug)
            self.spar_board.flash_wrong(to_square, from_square)
            return
        self._spar_board.push(move)
        self.spar_board.set_board(
            self._spar_board, last_move=(move.from_square, move.to_square)
        )
        if self._spar_board.is_game_over():
            self._spar_update_status()
            self._update_spar_buttons()
            return
        self._spar_judge = True   # nächste Antwort beurteilt diesen Zug
        self._spar_engine_move()

    def _on_spar_played(self, req_fen: str, uci: str, e1: int, e2_cp: int, e2_mate: int) -> None:
        if self.stack.currentIndex() != 4:
            self._spar_thinking = False   # Seite verlassen -> Engine-Zug NICHT im Hintergrund spielen
            return
        if self._spar_board is None or self._spar_board.fen() != req_fen:
            return  # veraltet (Stellung hat sich geändert)
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            return
        nudge = (
            self._spar_judge
            and self._spar_prev_eval is not None
            and is_blunder_move(self._spar_prev_eval, e1, self._spar_color == chess.WHITE)
        )
        self._spar_judge = False
        self._spar_board.push(move)
        self._spar_thinking = False
        self.spar_board.set_board(
            self._spar_board, last_move=(move.from_square, move.to_square)
        )
        self._spar_show_eval(e2_cp, e2_mate)
        self._spar_prev_eval = (e2_mate * 10000) if e2_mate else e2_cp
        if self._spar_board.is_game_over():
            self._spar_update_status()
        elif nudge:
            self.spar_status.setText(t(
                "⚠ Das schwächt deine Stellung — »Zug zurück« für einen neuen Versuch.",
                "⚠ That weakens your position — »Take back« for another try.",
            ))
        else:
            self._spar_update_status()
        self._update_spar_buttons()

    def _on_spar_evaluated(self, fen: str, cp: int, mate: int) -> None:
        if self._spar_board is not None and self._spar_board.fen() == fen:
            self._spar_show_eval(cp, mate)
            self._spar_prev_eval = (mate * 10000) if mate else cp

    def _spar_show_eval(self, cp: int, mate: int) -> None:
        """Anzeige wie an allen anderen Brettern: hat die Theorieanalyse die Stellung
        gründlich gerechnet, zeigt der Balken DIESEN Wert (sonst stünde dieselbe
        Stellung hier anders da). Der Patzer-Hinweis rechnet weiter mit dem eigenen."""
        hit = self.eval_service.lookup(self._spar_board) if self._spar_board is not None else None
        self.spar_eval.set_eval(*(hit or (cp, mate)))

    def _spar_undo(self) -> None:
        if self._spar_board is None or self._spar_thinking:
            return
        if len(self._spar_board.move_stack) < self._spar_floor_plies + 2:
            return
        self._spar_board.pop()   # Stockfishs Antwort
        self._spar_board.pop()   # Achims Zug
        last = None
        if self._spar_board.move_stack:
            m = self._spar_board.move_stack[-1]
            last = (m.from_square, m.to_square)
        self.spar_board.set_board(self._spar_board, last_move=last)
        self.spar_status.setText(t("Zurückgenommen — du bist wieder am Zug.", "Taken back — your move again."))
        self._spar_evaluate()
        self._update_spar_buttons()

    def _on_spar_game_over(self, req_fen: str) -> None:
        self._spar_thinking = False
        self._spar_update_status()
        self._update_spar_buttons()

    def _on_spar_failed(self, msg: str) -> None:
        self._spar_thinking = False
        self._update_spar_buttons()
        if msg == "nostockfish":
            self.spar_status.setText(t(
                "Stockfish nicht gefunden. Das mitgelieferte Stockfish fehlt — prüfe den Pfad unter Einstellungen → Stockfish.",
                "Stockfish not found. The bundled Stockfish is missing — check the path under Settings → Stockfish.",
            ))
        else:
            self.spar_status.setText(t(f"Fehler: {msg}", f"Error: {msg}"))

    def _spar_update_info(self) -> None:
        from opening_trainer.opening_id import identify_opening_name
        board = self._spar_board
        ucis = [m.uci() for m in board.move_stack]
        self.spar_opening_lbl.setText(identify_opening_name(ucis) or "")
        tmp = chess.Board()
        parts = []
        for m in board.move_stack:
            num = f"{tmp.fullmove_number}." if tmp.turn == chess.WHITE else ""
            parts.append(num + tmp.san(m))
            tmp.push(m)
        self.spar_moves_lbl.setText(" ".join(parts) if parts else t("noch kein Zug", "no moves yet"))

    def _spar_reset(self) -> None:
        self._spar_new_game(self._spar_color)

    def _spar_reset_start(self) -> None:
        self._spar_new_game(self._spar_color, from_opening=False)

    def _spar_update_status(self) -> None:
        board = self._spar_board
        if board is None:
            return
        self._spar_update_info()
        if board.is_game_over():
            outcome = board.outcome(claim_draw=True)
            if outcome is None or outcome.winner is None:
                reason = {
                    chess.Termination.STALEMATE: t("Patt", "stalemate"),
                    chess.Termination.INSUFFICIENT_MATERIAL: t("zu wenig Material", "insufficient material"),
                    chess.Termination.FIVEFOLD_REPETITION: t("Stellungswiederholung", "repetition"),
                    chess.Termination.THREEFOLD_REPETITION: t("Stellungswiederholung", "repetition"),
                    chess.Termination.FIFTY_MOVES: t("50-Züge-Regel", "fifty-move rule"),
                    chess.Termination.SEVENTYFIVE_MOVES: t("75-Züge-Regel", "seventy-five-move rule"),
                }.get(getattr(outcome, "termination", None), t("Remis", "draw"))
                self.spar_status.setText(t(
                    f"Remis ({reason}). »Ab meiner Eröffnung« für nochmal.",
                    f"Draw ({reason}). »From my opening« to try again.",
                ))
            elif outcome.winner == self._spar_color:
                self.spar_status.setText(t("Schachmatt — gewonnen! ✓  Stark gespielt.", "Checkmate — you won! ✓  Well played."))
            else:
                self.spar_status.setText(t(
                    "Schachmatt — verloren. »Ab meiner Eröffnung« für nochmal.",
                    "Checkmate — you lost. »From my opening« to try again.",
                ))
            return
        if board.turn == self._spar_color:
            check = t("  (Schach!)", "  (Check!)") if board.is_check() else ""
            self.spar_status.setText(t(f"Du bist am Zug.{check}", f"Your move.{check}"))
        else:
            self.spar_status.setText(t("Stockfish denkt …", "Stockfish is thinking …"))

    # ---- Fortschritt (Lernstand je Eröffnung) --------------------------
    def _build_progress_page(self) -> QtWidgets.QWidget:
        """»Fortschritt« wie im Entwurf: Balken, drei Kennzahlen, Filter, ruhige Tabelle."""
        page = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(page)
        outer.setContentsMargins(44, 36, 44, 22)
        outer.setSpacing(10)
        outer.addWidget(self._lbl("name", t("Fortschritt", "Progress")))
        self.progress_sub = self._lbl("hint", "")
        outer.addWidget(self.progress_sub)
        outer.addSpacing(6)
        self.progress_bar = MasteryBar(height=26)
        outer.addWidget(self.progress_bar)
        # drei Kennzahlen mit Erklärung
        self.progress_counts = QtWidgets.QLabel("")        # Hinweistext, wenn nichts zugeordnet ist
        self.progress_counts.setObjectName("hint")
        self.progress_counts.setWordWrap(True)
        outer.addWidget(self.progress_counts)
        self.progress_stats_row = QtWidgets.QWidget()
        sr = QtWidgets.QHBoxLayout(self.progress_stats_row)
        sr.setContentsMargins(0, 8, 0, 8)
        sr.setSpacing(30)
        self._progress_stat = {}
        for key, color, expl in (
                ("sitzt", "ok", t("Mindestens 85 % Trefferquote und drei Viertel der Stellungen geübt",
                                  "At least 85% accuracy and three quarters of the positions trained")),
                ("wackelt", "warn", t("Angefangen, aber noch nicht sicher", "Started, but not solid yet")),
                ("neu", "neutral", t("Weniger als ein Viertel der Stellungen geübt",
                                     "Less than a quarter of the positions trained"))):
            colw = QtWidgets.QVBoxLayout()
            colw.setSpacing(2)
            head = QtWidgets.QLabel("")
            head.setObjectName("bignum2")
            head.setTextFormat(QtCore.Qt.RichText)
            sub = QtWidgets.QLabel(expl)
            sub.setObjectName("hint")
            sub.setWordWrap(True)
            colw.addWidget(head)
            colw.addWidget(sub)
            sr.addLayout(colw, 1)
            self._progress_stat[key] = (head, color)
        outer.addWidget(self.progress_stats_row)
        outer.addSpacing(6)

        from qt_app.ui_blocks import SegSwitch
        order = [("wackelt", t("Wackelt", "Shaky")), ("sitzt", t("Sitzt", "Solid")),
                 ("neu", t("Neu", "New")), ("alle", t("Alle", "All"))]
        self._progress_keys = [k for k, _ in order]
        self.progress_filter = SegSwitch([lab for _, lab in order])
        self.progress_filter.setCurrentIndex(self._progress_keys.index(self._progress_filter))
        self.progress_filter.currentChanged.connect(lambda i: self._set_progress_filter(self._progress_keys[i]))
        fr = QtWidgets.QHBoxLayout()
        fr.addWidget(self.progress_filter)
        fr.addStretch(1)
        outer.addLayout(fr)
        self._progress_filter_buttons = {}
        # Tabellenkopf
        head = QtWidgets.QWidget()
        hl = QtWidgets.QHBoxLayout(head)
        hl.setContentsMargins(8, 8, 24, 2)
        h1 = self._lbl("hint", t("Eröffnung, unsicherste zuerst", "Opening, least certain first"))
        hl.addWidget(h1, 1)
        for text, w in ((t("Trefferquote", "Accuracy"), self._PRG_COL_ACC), (t("Geübt", "Trained"), self._PRG_COL_TRAINED),
                        ("", self._PRG_COL_BTN)):
            lab = self._lbl("hint", text)
            lab.setFixedWidth(w)
            hl.addWidget(lab)
        outer.addWidget(head)
        self.progress_list = QtWidgets.QListWidget()
        self.progress_list.setObjectName("plainlist")
        self.progress_list.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.progress_list.itemClicked.connect(self._train_from_progress)
        outer.addWidget(self.progress_list, 1)
        return page

    _PRG_COL_ACC = 190
    _PRG_COL_TRAINED = 250
    _PRG_COL_BTN = 60

    def _open_progress(self) -> None:
        self._refresh_progress()
        self.stack.setCurrentIndex(5)

    def _refresh_progress(self) -> None:
        # Positions-basiert: pro Eröffnung (Baum) der zugeordneten Seite die
        # aggregierte Statistik über ihre eigenen Stellungen.
        from opening_trainer.tree_session import tree_progress_rows
        self._progress_rows = []
        for color, side_name in ((chess.WHITE, "white"), (chess.BLACK, "black")):
            for r in tree_progress_rows(self.tree_store.by_side(side_name), color, self.stats_store):
                r = dict(r)
                r["coverage"] = (r["positions_trained"] / r["positions_total"]
                                 if r["positions_total"] else 0.0)
                r["bucket"] = mastery_bucket(r["attempts"], r["accuracy"], r["coverage"])
                self._progress_rows.append(r)
        assigned = self._progress_rows
        # Ohne zugeordnete Eröffnungen bleibt der Balken ein leerer grauer Streifen.
        self.progress_bar.setVisible(bool(assigned))
        self.progress_stats_row.setVisible(bool(assigned))
        if not assigned:
            self.progress_sub.setText("")
            self.progress_counts.setText(t(
                "Noch keine Eröffnung einem Repertoire zugeordnet — ordne sie unter "
                "»Alle Eröffnungen« Weiß oder Schwarz zu.",
                "No opening assigned to a repertoire yet — assign them to White or Black "
                "under »All openings«."))
            self._render_progress_list()
            return
        counts = summarize_mastery([(r["attempts"], r["accuracy"], r["coverage"]) for r in assigned])
        self.progress_bar.set_counts(counts["sitzt"], counts["wackelt"], counts["neu"])
        n_ok, n_shaky, n_all = counts["sitzt"], counts["wackelt"], len(assigned)
        self.progress_counts.setText("")
        self.progress_sub.setText(t(f"So steht es um deine {n_all} {'Eröffnung' if n_all == 1 else 'Eröffnungen'}.",
                                    f"This is where your {n_all} {'opening' if n_all == 1 else 'openings'} stand."))
        theme = UI_THEMES[self._ui_theme]
        texts = {"sitzt": (n_ok, t("sitzen", "solid") if n_ok != 1 else t("sitzt", "solid")),
                 "wackelt": (n_shaky, t("wackeln", "shaky") if n_shaky != 1 else t("wackelt", "shaky")),
                 "neu": (counts["neu"], t("sind neu", "are new") if counts["neu"] != 1 else t("ist neu", "is new"))}
        for key, (lab, color) in self._progress_stat.items():
            n, word = texts[key]
            col = {"ok": theme["ok"], "warn": theme["warn"], "neutral": theme["muted"]}[color]
            lab.setText(f"<span style='color:{col}'>●</span>&nbsp; {n} {word}")
        self._render_progress_list()

    def _set_progress_filter(self, key: str) -> None:
        self._progress_filter = key
        if self.progress_filter.currentIndex() != self._progress_keys.index(key):
            self.progress_filter.setCurrentIndex(self._progress_keys.index(key))
        self._render_progress_list()

    def _render_progress_list(self) -> None:
        self.progress_list.clear()
        rows = getattr(self, "_progress_rows", [])
        if not rows:
            self._add_progress_note(t(
                "Noch keine Eröffnung einem Repertoire zugeordnet.",
                "No opening assigned to a repertoire yet.",
            ))
            return
        f = self._progress_filter
        show_wackelt = f in ("alle", "wackelt")
        show_neu = f in ("alle", "neu")
        show_sitzt = f in ("alle", "sitzt")
        shown = 0
        if show_wackelt:
            for r in sorted((r for r in rows if r["bucket"] == "wackelt"), key=lambda r: r["accuracy"]):
                self._add_progress_row(r["tree"], r=r, sub_text=t(
                    f"🟡 wackelt · Trefferquote {round(r['accuracy'] * 100)} % · "
                    f"{r['positions_trained']}/{r['positions_total']} Stellungen geübt",
                    f"🟡 shaky · accuracy {round(r['accuracy'] * 100)}% · "
                    f"{r['positions_trained']}/{r['positions_total']} positions trained",
                ))
                shown += 1
        if show_neu:
            for r in (r for r in rows if r["bucket"] == "neu"):
                self._add_progress_row(r["tree"], r=r, sub_text=t(
                    f"⚪ neu · {r['positions_trained']}/{r['positions_total']} Stellungen geübt",
                    f"⚪ new · {r['positions_trained']}/{r['positions_total']} positions trained"))
                shown += 1
        if show_sitzt:
            for r in sorted((r for r in rows if r["bucket"] == "sitzt"), key=lambda r: -r["accuracy"]):
                self._add_progress_row(r["tree"], r=r, sub_text=t(
                    f"🟢 sitzt · Trefferquote {round(r['accuracy'] * 100)} % · "
                    f"{r['positions_trained']}/{r['positions_total']} Stellungen geübt",
                    f"🟢 solid · accuracy {round(r['accuracy'] * 100)}% · "
                    f"{r['positions_trained']}/{r['positions_total']} positions trained",
                ))
                shown += 1
        if shown == 0:
            self._add_progress_note(t("Keine Eröffnung in dieser Kategorie.", "No opening in this category."))

    def _add_progress_note(self, text: str) -> None:
        item = QtWidgets.QListWidgetItem()
        item.setFlags(QtCore.Qt.NoItemFlags)
        label = QtWidgets.QLabel(text)
        label.setObjectName("hint")
        label.setContentsMargins(14, 10, 14, 10)
        item.setSizeHint(label.sizeHint())
        self.progress_list.addItem(item)
        self.progress_list.setItemWidget(item, label)
        self._fit_row(item, label)

    def _add_progress_row(self, tree, sub_text: str, r: dict | None = None) -> None:
        import html as _html
        from qt_app.ui_blocks import ThinProgress
        item = QtWidgets.QListWidgetItem()
        item.setData(QtCore.Qt.UserRole, tree)
        widget = QtWidgets.QWidget()
        lay = QtWidgets.QHBoxLayout(widget)
        lay.setContentsMargins(8, 10, 16, 10)
        lay.setSpacing(0)
        full = self._tname(tree) or ""
        code, nm = "", full
        if len(full) > 6 and full[3:6] == " · ":
            code, nm = full.split(" · ", 1)
        muted = UI_THEMES[self._ui_theme]["muted"]
        name = NameCodeLabel(nm, code, muted)
        name.setObjectName("duename")
        name.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        box = QtWidgets.QVBoxLayout()
        box.setSpacing(2)
        box.addWidget(name)
        moves = self._chapter_moves_text(tree)
        if moves:                                   # unterscheidet Kapitel mit gleichem ECO-Titel
            mvl = self._plain_label(moves)
            mvl.setObjectName("rowsub")
            mvl.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
            box.addWidget(mvl)
        lay.addLayout(box, 1)
        theme = UI_THEMES[self._ui_theme]

        def bar_cell(frac: float, text: str, width: int, fill: str) -> None:
            cell = QtWidgets.QWidget()
            cell.setFixedWidth(width)
            h = QtWidgets.QHBoxLayout(cell)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(12)
            bar = ThinProgress()
            bar.setMinimumWidth(60)
            bar.setProperty("fill", fill)
            bar.setProperty("track", theme["border"])
            bar.set_fraction(frac)
            h.addWidget(bar, 1)
            lbl = QtWidgets.QLabel(text)
            lbl.setMinimumWidth(96)
            h.addWidget(lbl)
            lay.addWidget(cell, 0, QtCore.Qt.AlignVCenter)

        if r is not None:
            acc = r["accuracy"] if r["attempts"] else 0.0
            bar_cell(acc, f"{round(acc * 100)} %" if r["attempts"] else "–", self._PRG_COL_ACC, theme["warn"])
            bar_cell(r["coverage"], t(f"{r['positions_trained']} von {r['positions_total']}",
                                      f"{r['positions_trained']} of {r['positions_total']}"),
                     self._PRG_COL_TRAINED, theme["muted"])
        else:
            lay.addWidget(self._lbl("hint", sub_text))
        btn = QtWidgets.QLabel(t("Üben", "Train"))
        btn.setObjectName("linklabel")
        btn.setFixedWidth(self._PRG_COL_BTN)
        btn.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        lay.addWidget(btn)
        item.setSizeHint(widget.sizeHint())
        self.progress_list.addItem(item)
        self.progress_list.setItemWidget(item, widget)
        self._fit_row(item, widget)

    def _train_from_progress(self, item: QtWidgets.QListWidgetItem) -> None:
        tree = item.data(QtCore.Qt.UserRole)
        if tree is None or tree.id not in self.tree_store.trees:
            return
        self._start_tree_drill(tree)

    # ---- Lichess-Eröffnungsexplorer ------------------------------------
    _EXP_COLS = (56, 60, 130, 190)     # Zug | Anteil % | Anzahl+Balken (Rest) | Gewinn-Verteilung

    def _build_explorer_page(self) -> QtWidgets.QWidget:
        """»Eröffnungs-Explorer« wie im Entwurf: Brett links, rechts Titel, Zusammenfassung, Zugtabelle."""
        page = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(page)
        layout.setContentsMargins(44, 36, 44, 26)
        layout.setSpacing(36)

        left = QtWidgets.QVBoxLayout()
        self.explorer_board = BoardView(square_size=62)   # 62: Platz für Balken, Fenster passt aufs MacBook
        self.explorer_panel = BoardPanel(self.explorer_board, self.eval_service)
        left.addWidget(self.explorer_panel, 0, QtCore.Qt.AlignTop)
        nav = QtWidgets.QHBoxLayout()
        self.explorer_undo_btn = QtWidgets.QPushButton(t("Zug zurück", "Take back"))
        self.explorer_undo_btn.clicked.connect(self._explorer_undo)
        reset = QtWidgets.QPushButton(t("Grundstellung", "Start position"))
        reset.clicked.connect(self._explorer_reset)
        nav.addWidget(self.explorer_undo_btn)
        nav.addWidget(reset)
        nav.addStretch(1)
        left.addLayout(nav)
        left.addStretch(1)
        layout.addLayout(left, 0)

        side = QtWidgets.QVBoxLayout()
        side.setSpacing(8)
        side.addWidget(self._lbl("name", t("Eröffnungs-Explorer", "Opening explorer")))
        self.explorer_opening = self._plain_label("")
        self.explorer_opening.setObjectName("rowname")
        self.explorer_opening.setWordWrap(True)
        self.explorer_opening.setVisible(False)
        side.addWidget(self.explorer_opening)
        self.explorer_status = QtWidgets.QLabel("")
        self.explorer_status.setObjectName("hint")
        self.explorer_status.setWordWrap(True)
        side.addWidget(self.explorer_status)
        side.addSpacing(8)

        th = QtWidgets.QWidget()
        hl = QtWidgets.QHBoxLayout(th)
        hl.setContentsMargins(12, 4, 12, 2)
        hl.setSpacing(0)
        c = self._EXP_COLS
        for text, w in ((t("Zug", "Move"), c[0]), (t("So oft gespielt", "How often played"), None),
                        (t("Weiß, Remis, Schwarz", "White, draw, black"), c[3])):
            lab = self._lbl("hint", text)
            if w:
                lab.setFixedWidth(w)
                hl.addWidget(lab)
            else:
                hl.addWidget(lab, 1)
        self.explorer_head = th
        th.setVisible(False)
        side.addWidget(th)
        self.explorer_list = QtWidgets.QListWidget()
        self.explorer_list.setObjectName("plainlist")
        self.explorer_list.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.explorer_list.itemClicked.connect(self._explorer_play)
        side.addWidget(self.explorer_list, 1)

        foot = QtWidgets.QHBoxLayout()
        foot.addWidget(self._lbl("hint", t("Die Zahlen kommen von Lichess.", "The numbers come from Lichess.")))
        token_btn = QtWidgets.QPushButton(t("Zugang zu Lichess einrichten", "Set up Lichess access"))
        token_btn.setObjectName("linkbtn")
        token_btn.clicked.connect(self._edit_lichess_token)
        foot.addWidget(token_btn)
        foot.addStretch(1)
        side.addLayout(foot)
        layout.addLayout(side, 1)
        return page

    def _open_explorer(self) -> None:
        # Auch ohne laufendes Training nutzbar (Menü-Einstieg): dann ab Grundstellung.
        # Wieder geöffnet ohne Training: die zuletzt angesehene Stellung bleibt.
        if self.training is None and getattr(self, "_explorer_opened", False):
            self.stack.setCurrentIndex(6)
            self._explorer_update_nav()
            self._explorer_fetch(self._explorer_board.fen())
            return
        self._explorer_opened = True
        self._explorer_board = self.training.board.copy() if self.training is not None else chess.Board()
        self._explorer_seed_plies = len(self._explorer_board.move_stack)
        color = self._train_color_for(self.current_line) if self.current_line else chess.WHITE
        self.explorer_board.set_flipped(color == chess.BLACK)
        self.explorer_board.set_board(self._explorer_board, last_move=None)
        self.stack.setCurrentIndex(6)
        self._explorer_update_nav()
        self._explorer_fetch(self._explorer_board.fen())

    # Direktlink zur Lichess-Token-Erstellung: Beschreibung vorausgefüllt, KEINE
    # Berechtigungen (scopes leer) → der Token kann nichts im Namen des Nutzers
    # tun, dient nur zur Identifikation beim Explorer-Abruf.
    _LICHESS_TOKEN_URL = (
        "https://lichess.org/account/oauth/token/create?description=Opening+Trainer"
    )

    def _edit_lichess_token(self) -> None:
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle(t("Lichess-Token", "Lichess token"))
        lay = QtWidgets.QVBoxLayout(dlg)

        info = QtWidgets.QLabel(t(
            "Der Lichess-Explorer braucht einen kostenlosen API-Token "
            "(beginnt mit »lip_…«). Er wird nur lokal gespeichert.\n\n"
            "1. Unten auf »Token bei Lichess erstellen« klicken — die Seite öffnet "
            "sich im Browser, schon richtig vorausgefüllt (keine Berechtigungen "
            "nötig). Dort einfach auf »Create« klicken.\n"
            "2. Den angezeigten Token kopieren.\n"
            "3. Hier unten einfügen und auf OK klicken.",
            "The Lichess explorer needs a free API token (starts with “lip_…”). "
            "It is stored only locally.\n\n"
            "1. Click “Create token on Lichess” below — the page opens in your "
            "browser, already filled in correctly (no permissions needed). Just "
            "click “Create” there.\n"
            "2. Copy the token it shows you.\n"
            "3. Paste it below and click OK.",
        ))
        info.setWordWrap(True)
        lay.addWidget(info)

        create_btn = QtWidgets.QPushButton(
            t("🔗  Token bei Lichess erstellen", "🔗  Create token on Lichess")
        )
        create_btn.clicked.connect(
            lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl(self._LICHESS_TOKEN_URL))
        )
        lay.addWidget(create_btn)

        field = QtWidgets.QLineEdit(self._lichess_token)
        field.setPlaceholderText("lip_…")
        lay.addWidget(field)

        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok
            | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        lay.addWidget(buttons)
        field.setFocus()

        if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        self._lichess_token = field.text().strip()
        self._eval_settings.setValue("lichess_token", self._lichess_token)
        self._explorer_cache.clear()
        if self._explorer_board is not None:
            self._explorer_fetch(self._explorer_board.fen())

    def _explorer_nam_instance(self):
        if self._explorer_nam is None:
            self._explorer_nam = QtNetwork.QNetworkAccessManager(self)
            self._explorer_nam.finished.connect(self._on_explorer_reply)
        return self._explorer_nam

    def _explorer_fetch(self, fen: str) -> None:
        cached = self._explorer_cache.get(fen)
        if cached is not None:
            self._render_explorer(fen, cached)
            return
        if not QtNetwork.QSslSocket.supportsSsl():
            self.explorer_status.setText(t(
                "TLS/SSL ist in dieser App nicht verfügbar — der Explorer kann "
                "Lichess nicht sicher erreichen. (Verschlüsselungs-Backend fehlt.)",
                "TLS/SSL is not available in this app — the explorer can't reach "
                "Lichess securely. (Encryption backend missing.)",
            ))
            self.explorer_list.clear()
            return
        self.explorer_status.setText(t("Lädt von Lichess …", "Loading from Lichess …"))
        self.explorer_list.clear()
        url = QtCore.QUrl("https://explorer.lichess.org/lichess")
        q = QtCore.QUrlQuery()
        q.addQueryItem("fen", fen)
        q.addQueryItem("moves", "12")
        q.addQueryItem("topGames", "0")
        q.addQueryItem("recentGames", "0")
        url.setQuery(q)
        req = QtNetwork.QNetworkRequest(url)
        req.setRawHeader(b"User-Agent", b"OpeningTrainer/1.0 (personal use)")
        req.setAttribute(QtNetwork.QNetworkRequest.Attribute.Http2AllowedAttribute, False)
        if self._lichess_token:
            req.setRawHeader(b"Authorization", b"Bearer " + self._lichess_token.encode("ascii", "ignore"))
        prev = getattr(self, "_explorer_reply", None)
        if prev is not None:
            try:
                prev.abort()      # vorige Anfrage abbrechen -> keine Flut paralleler Anfragen (429)
            except RuntimeError:
                pass
        reply = self._explorer_nam_instance().get(req)
        reply.setProperty("fen", fen)
        self._explorer_reply = reply

    def _on_explorer_reply(self, reply) -> None:
        if getattr(self, "_explorer_reply", None) is reply:
            self._explorer_reply = None
        fen = reply.property("fen")
        err = reply.error()
        err_text = reply.errorString()
        http = reply.attribute(QtNetwork.QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        raw = bytes(reply.readAll().data())
        reply.deleteLater()
        current = self._explorer_board.fen() if self._explorer_board is not None else None
        if err != QtNetwork.QNetworkReply.NetworkError.NoError:
            if fen == current:
                if http == 401:
                    if self._lichess_token:
                        self.explorer_status.setText(t(
                            "Lichess hat den Token abgelehnt — stimmt er noch? "
                            "Über »Zugang zu Lichess einrichten« neu eintragen.",
                            "Lichess rejected the token — is it still valid? "
                            "Re-enter it via »Set up Lichess access«.",
                        ))
                    else:
                        self.explorer_status.setText(t(
                            "Lichess verlangt einen (kostenlosen) Token. "
                            "Klick »Zugang zu Lichess einrichten« und trag deinen lip_…-Token ein.",
                            "Lichess requires a (free) token. "
                            "Click »Set up Lichess access« and enter your lip_… token.",
                        ))
                elif http == 429:
                    self.explorer_status.setText(t(
                        "Zu viele Anfragen an Lichess — kurz warten und erneut versuchen.",
                        "Too many requests to Lichess — wait a moment and try again."))
                elif err == QtNetwork.QNetworkReply.NetworkError.OperationCanceledError:
                    pass                       # von uns abgebrochen (neue Anfrage läuft) -> keine Meldung
                else:
                    detail = f"{err_text}" + (f" (HTTP {http})" if http else f" [{getattr(err, 'value', err)}]")
                    self.explorer_status.setText(t(f"Lichess nicht erreichbar: {detail}", f"Lichess not reachable: {detail}"))
            return
        try:
            result = parse_explorer_response(json.loads(raw.decode("utf-8")))
        except Exception:  # noqa: BLE001
            if fen == current:
                self.explorer_status.setText(t("Antwort von Lichess unlesbar.", "Lichess response unreadable."))
            return
        self._explorer_cache[fen] = result
        if fen == current:
            self._render_explorer(fen, result)

    def _render_explorer(self, fen: str, result) -> None:
        self.explorer_list.clear()
        self.explorer_head.setVisible(False)
        self.explorer_opening.setText(result.opening_name or "")
        self.explorer_opening.setVisible(bool(result.opening_name))
        total = result.total
        if total <= 0:
            self.explorer_status.setText(t(
                "Keine Partien zu dieser Stellung in der Lichess-Datenbank.",
                "No games for this position in the Lichess database.",
            ))
            self._explorer_update_nav()
            return
        games = f"{total:,}".replace(",", ".")
        self.explorer_status.setText(t(
            f"{games} {'Partie' if total == 1 else 'Partien'}: Weiß gewinnt {percent(result.white, total)} %, "
            f"Schwarz {percent(result.black, total)} %, {percent(result.draws, total)} % enden remis.",
            f"{games} {'game' if total == 1 else 'games'}: White wins {percent(result.white, total)}%, "
            f"Black {percent(result.black, total)}%, {percent(result.draws, total)}% end in a draw.",
        ))
        for m in result.moves:
            item = QtWidgets.QListWidgetItem()
            item.setData(QtCore.Qt.UserRole, m.uci)
            row = self._explorer_row(m, total)
            item.setSizeHint(row.sizeHint())
            self.explorer_head.setVisible(True)
            self.explorer_list.addItem(item)
            self.explorer_list.setItemWidget(item, row)
            self._fit_row(item, row)
        self._explorer_update_nav()

    def _explorer_row(self, move, position_total: int) -> QtWidgets.QWidget:
        c = self._EXP_COLS
        theme = UI_THEMES[self._ui_theme]
        widget = QtWidgets.QWidget()
        box = QtWidgets.QHBoxLayout(widget)
        box.setContentsMargins(12, 8, 12, 8)
        box.setSpacing(0)
        san = QtWidgets.QLabel(move.san)
        san.setObjectName("duename")
        san.setFixedWidth(c[0])
        pct = percent(move.total, position_total)
        share = QtWidgets.QLabel(f"{pct if pct >= 1 else '<1'} %")
        share.setFixedWidth(c[1])
        share.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        mid = QtWidgets.QVBoxLayout()
        mid.setSpacing(3)
        mid.setContentsMargins(14, 0, 14, 0)
        bar = ThinProgress()
        bar.setProperty("fill", theme["accent"])
        bar.setProperty("track", theme["border"])
        bar.setMinimumWidth(20)
        bar.set_fraction(move.total / position_total if position_total else 0)
        cnt = self._plain_label(f"{move.total:,}".replace(",", "."))
        cnt.setObjectName("rowsub")
        mid.addWidget(bar)
        mid.addWidget(cnt)
        wdl = WdlBar(width=c[3] - 32, height=24)
        wdl.numbers = True
        wdl.set_wdl(move.white, move.draws, move.black)
        box.addWidget(san)
        box.addWidget(share)
        box.addLayout(mid, 1)
        box.addWidget(wdl)
        return widget

    def _explorer_play(self, item: QtWidgets.QListWidgetItem) -> None:
        uci = item.data(QtCore.Qt.UserRole)
        if not uci or self._explorer_board is None:
            return
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            return
        if move not in self._explorer_board.legal_moves:
            return
        self._explorer_board.push(move)
        self.explorer_board.set_board(
            self._explorer_board, last_move=(move.from_square, move.to_square)
        )
        self._explorer_update_nav()
        self._explorer_fetch(self._explorer_board.fen())

    def _explorer_reset(self) -> None:
        """Zurück auf die Grundstellung (Zug 1) — frei vom Trainings-Kontext, damit
        »Ab meiner Eröffnung« aus jeder Stellung verlässlich zum Anfang führt."""
        self._explorer_board = chess.Board()
        self._explorer_seed_plies = 0
        self.explorer_board.set_board(self._explorer_board, last_move=None)
        self._explorer_update_nav()
        self._explorer_fetch(self._explorer_board.fen())

    def _explorer_undo(self) -> None:
        if self._explorer_board is None or not self._explorer_board.move_stack:
            return
        self._explorer_board.pop()
        last = None
        if self._explorer_board.move_stack:
            m = self._explorer_board.move_stack[-1]
            last = (m.from_square, m.to_square)
        self.explorer_board.set_board(self._explorer_board, last_move=last)
        self._explorer_update_nav()
        self._explorer_fetch(self._explorer_board.fen())

    def _explorer_update_nav(self) -> None:
        can_undo = (
            self._explorer_board is not None
            and len(self._explorer_board.move_stack) > 0
        )
        self.explorer_undo_btn.setEnabled(can_undo)

    # ---- Echte Partien auswerten (Repertoire-Abgleich) -----------------
    def _build_game_review_page(self) -> QtWidgets.QWidget:
        """»Partien auswerten« wie im Entwurf: drei Zählkarten (zugleich Filter) und eine Tabelle."""
        page = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(page)
        outer.setContentsMargins(44, 36, 44, 22)
        outer.setSpacing(10)
        head = QtWidgets.QHBoxLayout()
        left = QtWidgets.QVBoxLayout()
        left.setSpacing(6)
        left.addWidget(self._lbl("name", t("Partien auswerten", "Review games")))
        self.games_status = QtWidgets.QLabel("")           # Untertitel / Hinweis
        self.games_status.setObjectName("hint")
        self.games_status.setWordWrap(True)
        left.addWidget(self.games_status)
        head.addLayout(left, 1)
        self.games_name_btn = QtWidgets.QPushButton("")
        self.games_name_btn.setObjectName("more")
        self.games_name_btn.clicked.connect(self._set_player_name)
        load_btn = QtWidgets.QPushButton(t("Partien laden", "Load games"))
        load_btn.setObjectName("primary")
        load_btn.clicked.connect(self._load_games_dialog)
        head.addWidget(self.games_name_btn, 0, QtCore.Qt.AlignTop)
        head.addWidget(load_btn, 0, QtCore.Qt.AlignTop)
        outer.addLayout(head)
        outer.addSpacing(8)

        self._games_filter = "deviated"
        cards = QtWidgets.QHBoxLayout()
        cards.setSpacing(16)
        self._games_cards = {}
        for key, cap in (("deviated", t("vom Repertoire abgewichen", "left the repertoire")),
                         ("out_of_book", t("Eröffnung fehlt im Repertoire", "opening missing from repertoire")),
                         ("followed", t("Repertoire gefolgt", "followed the repertoire"))):
            from qt_app.ui_blocks import ClickCard
            card = ClickCard()
            lay = QtWidgets.QVBoxLayout(card)
            lay.setContentsMargins(18, 12, 18, 12)
            lay.setSpacing(0)
            num = QtWidgets.QLabel("0")
            num.setObjectName("bignum3")
            num.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
            cp = QtWidgets.QLabel(cap)
            cp.setObjectName("hint")
            cp.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
            lay.addWidget(num)
            lay.addWidget(cp)
            card.setFixedHeight(92)
            card.clicked.connect(lambda _=False, k=key: self._set_games_filter(k))
            cards.addWidget(card, 1)
            self._games_cards[key] = (card, num)
        self.games_cards_row = QtWidgets.QWidget()
        self.games_cards_row.setLayout(cards)
        outer.addWidget(self.games_cards_row)

        th = QtWidgets.QWidget()
        hl = QtWidgets.QHBoxLayout(th)
        hl.setContentsMargins(8, 10, 4, 2)
        hl.addWidget(self._lbl("hint", t("Gegner", "Opponent")), 1)
        for text, w in zip((t("Ergebnis", "Result"), t("Abgewichen", "Deviated"), t("Gespielt", "Played"),
                            t("Im Repertoire", "In repertoire"), ""), self._GAME_COLS):
            lab = self._lbl("hint", text)
            lab.setFixedWidth(w)
            hl.addWidget(lab)
        self.games_head = th
        outer.addWidget(th)
        self.games_list = QtWidgets.QListWidget()
        self.games_list.setObjectName("plainlist")
        self.games_list.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.games_list.itemClicked.connect(self._train_from_game_review)
        outer.addWidget(self.games_list, 1)
        self._games_head_visible(False)
        return page

    _GAME_COLS = (110, 110, 100, 190, 80)

    def _games_head_visible(self, on: bool) -> None:
        self.games_cards_row.setVisible(on)
        self.games_head.setVisible(on)

    def _set_games_filter(self, key: str) -> None:
        self._games_filter = key
        if getattr(self, "_game_review_results", None) is not None:
            self._render_game_reviews(self._game_review_results)

    def _open_game_review(self) -> None:
        self._update_games_name_btn()
        if self.games_list.count() == 0 and self._player_name.strip():
            path = self._eval_settings.value("games_pgn_path", "", type=str)
            if path and Path(path).exists():
                self._load_games_from_path(path, interactive=False)
        # Ohne zugeordnetes Repertoire ist der Abgleich sinnlos (alles „ungedeckt") ->
        # actionable Hinweis statt irreführender Zähler. Zuletzt setzen, damit das
        # Auto-Laden ihn nicht überschreibt.
        if not (self.tree_store.by_side("white") or self.tree_store.by_side("black")):
            self.games_status.setText(t(
                "Tipp: Ordne zuerst Eröffnungen einem Repertoire zu (Weiß/Schwarz, unter "
                "»Alle Eröffnungen«) — sonst kann ich deine Partien nicht mit deinem "
                "Repertoire abgleichen.",
                "Tip: assign some openings to a repertoire (White/Black, under »All openings«) "
                "first — otherwise I can't compare your games against your repertoire."))
        self.stack.setCurrentIndex(7)

    def _update_games_name_btn(self) -> None:
        name = self._player_name.strip()
        self.games_name_btn.setText(
            t(f"Spielername: {name}", f"Player name: {name}") if name
            else t("Spielername eintragen …", "Enter player name …")
        )

    def _set_player_name(self) -> None:
        text, ok = QtWidgets.QInputDialog.getText(
            self,
            t("Spielername", "Player name"),
            t(
                "Dein Benutzername (Lichess/chess.com), damit die App pro Partie weiß,\n"
                "welche Farbe du gespielt hast:",
                "Your username (Lichess/chess.com), so the app knows which colour\n"
                "you played in each game:",
            ),
            QtWidgets.QLineEdit.EchoMode.Normal,
            self._player_name,
        )
        if not ok:
            return
        self._player_name = text.strip()
        self._eval_settings.setValue("player_name", self._player_name)
        self._update_games_name_btn()
        # Bereits geladene Partien mit dem neuen Namen NEU auswerten — Farbe, Gegner
        # und Abweichung hängen am Namen; sonst bliebe die Liste auf dem alten Stand.
        if self._games_loaded_path and Path(self._games_loaded_path).exists():
            self._load_games_from_path(self._games_loaded_path, interactive=False)

    def _load_games_dialog(self) -> None:
        if not self._player_name.strip():
            self.games_status.setText(t("Bitte zuerst deinen Spielernamen eintragen.", "Please enter your player name first."))
            return
        # Dialog im Ordner der zuletzt benutzten Datei öffnen (dort liegen die PGNs).
        saved = self._eval_settings.value("games_pgn_path", "", type=str)
        start_dir = str(Path(saved).parent) if saved else ""
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, t("PGN deiner Partien laden", "Load your games PGN"), start_dir,
            t("PGN-Dateien (*.pgn);;Alle Dateien (*)", "PGN files (*.pgn);;All files (*)")
        )
        if not path:
            return
        self._eval_settings.setValue("games_pgn_path", path)
        self._load_games_from_path(path)

    def _load_games_from_path(self, path: str, interactive: bool = True) -> None:
        if not self._player_name.strip() or not Path(path).exists():
            return
        # Varianten-bewusstes Buch aus den Repertoire-Bäumen: eine korrekt
        # gespielte Nebenvariante gilt nicht mehr als Abweichung.
        white_book = build_san_book(self.tree_store.by_side("white"), chess.WHITE)
        black_book = build_san_book(self.tree_store.by_side("black"), chess.BLACK)
        uname = self._player_name.strip().lower()
        results = []
        error_games = 0
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                while True:
                    game = chess.pgn.read_game(fh)
                    if game is None:
                        break
                    if game.errors:            # PGN mit kaputtem Zug -> unvollständig gelesen
                        error_games += 1
                    results.append(self._review_one_game(game, uname, white_book, black_book))
        except PermissionError:
            # macOS blockt geschützte Ordner (Downloads/Schreibtisch/Dokumente). Beim
            # automatischen Nachladen still bleiben; bei manueller Auswahl erklären.
            if interactive:
                self.games_status.setText(t(
                    "macOS hat den Zugriff auf diese Datei verweigert (geschützter Ordner "
                    "wie Downloads/Schreibtisch/Dokumente). Erlaube »Opening Trainer« den "
                    "Zugriff unter Systemeinstellungen → Datenschutz & Sicherheit → "
                    "»Festplattenvollzugriff« — oder verschiebe die PGN in einen anderen Ordner.",
                    "macOS denied access to this file (a protected folder such as Downloads/"
                    "Desktop/Documents). Allow »Opening Trainer« access under System Settings "
                    "→ Privacy & Security → »Full Disk Access« — or move the PGN to another folder."))
            return
        except Exception as exc:  # noqa: BLE001
            self.games_status.setText(t(f"Konnte die PGN nicht lesen: {exc}", f"Could not read the PGN: {exc}"))
            return
        self._games_loaded_path = path        # gemerkt für Neu-Auswertung bei Namensänderung
        self._render_game_reviews(results)
        if error_games:                       # nicht still übergehen: PGN war teils kaputt
            self.games_status.setText(self.games_status.text() + t(
                f"   ⚠ {error_games} Partie(n) mit PGN-Fehlern — evtl. unvollständig ausgewertet.",
                f"   ⚠ {error_games} game(s) had PGN errors — may be reviewed incompletely."))

    def _review_one_game(self, game, uname: str, white_book, black_book) -> dict:
        white = (game.headers.get("White", "") or "").strip()
        black = (game.headers.get("Black", "") or "").strip()
        result = game.headers.get("Result", "") or ""
        if white.lower() == uname:
            color, book, opp = chess.WHITE, white_book, (black or "?")
        elif black.lower() == uname:
            color, book, opp = chess.BLACK, black_book, (white or "?")
        else:
            return {"status": "unknown"}
        moves = [m.uci() for m in game.mainline_moves()]
        start_fen = game.headers.get("FEN") or None      # Chess960/Vorgabe/Studien-Stellung
        review = review_game(moves, book, color, start_fen=start_fen)
        return {
            "status": review.status, "review": review, "opp": opp, "result": result,
            "moves": moves, "color": color, "start_fen": start_fen,
        }

    def _render_game_reviews(self, results: list) -> None:
        self._game_review_results = results      # für die Wiederanzeige nach einem Sprachwechsel
        self.games_list.clear()
        recognized = [r for r in results if r["status"] != "unknown"]
        unknown = len(results) - len(recognized)
        dev = [r for r in recognized if r["status"] == "deviated"]
        oob = [r for r in recognized if r["status"] == "out_of_book"]
        fol = [r for r in recognized if r["status"] == "followed"]
        if not recognized:
            extra = (plural_(unknown, " (1 Partie ohne Namenstreffer)", f" ({unknown} Partien ohne Namenstreffer)",
                        " (1 game with no name match)", f" ({unknown} games with no name match)")
                     if unknown else "")
            self.games_status.setText(t(
                f"Keine Partie mit »{self._player_name}« gefunden{extra}. "
                "Stimmt der Spielername genau?",
                f"No game found for »{self._player_name}«{extra}. "
                "Is the player name exactly right?",
            ))
            self._games_head_visible(False)
            return
        parts = [
            plural_(len(recognized), f"1 Partie als {self._player_name}", f"{len(recognized)} Partien als {self._player_name}",
               f"1 game as {self._player_name}", f"{len(recognized)} games as {self._player_name}"),
            t(f"⚠ {len(dev)} abgewichen", f"⚠ {len(dev)} deviated"),
            plural_(len(oob), "○ 1 Eröffnung ungedeckt", f"○ {len(oob)} Eröffnungen ungedeckt",
               "○ 1 opening uncovered", f"○ {len(oob)} openings uncovered"),
            t(f"✓ {len(fol)} gefolgt", f"✓ {len(fol)} followed"),
        ]
        if unknown:
            parts.append(t(f"{unknown} übersprungen", f"{unknown} skipped"))
        self.games_status.setText(t(
            f"{len(recognized)} Partien von {self._player_name}, verglichen mit deinem Repertoire"
            + (f" · {unknown} übersprungen" if unknown else ""),
            f"{len(recognized)} games by {self._player_name}, compared with your repertoire"
            + (f" · {unknown} skipped" if unknown else "")))
        self._games_head_visible(True)
        for key, lst in (("deviated", dev), ("out_of_book", oob), ("followed", fol)):
            card, num = self._games_cards[key]
            num.setText(str(len(lst)))
            card.setChecked(key == self._games_filter)
        shown = {"deviated": dev, "out_of_book": oob, "followed": fol}[self._games_filter]
        for r in shown:
            self._add_game_row("", "", r)

    def _game_row_title(self, r: dict) -> str:
        cw = self._tcolor(r.get("color"))
        return t(f"Als {cw} gegen {r['opp']}   ({r['result']})", f"As {cw} against {r['opp']}   ({r['result']})")

    def _add_game_row(self, title: str, sub_text: str, result: dict) -> None:
        import html as _html
        theme = UI_THEMES[self._ui_theme]
        item = QtWidgets.QListWidgetItem()
        item.setData(QtCore.Qt.UserRole, result)
        widget = QtWidgets.QWidget()
        lay = QtWidgets.QHBoxLayout(widget)
        lay.setContentsMargins(8, 12, 16, 12)
        lay.setSpacing(0)
        col_name = self._tcolor(result.get("color"))
        opp = _html.escape(str(result.get("opp", "?")))
        name = QtWidgets.QLabel(t(f"<b>{opp}</b>, du mit {col_name}", f"<b>{opp}</b>, you as {col_name}"))
        name.setTextFormat(QtCore.Qt.RichText)
        name.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        lay.addWidget(name, 1)
        res = result.get("result", "")
        mine = {"1-0": chess.WHITE, "0-1": chess.BLACK}.get(res)
        if res == "1/2-1/2":
            rtxt, rcol = t("remis", "draw"), theme["muted"]
        elif mine is None:
            rtxt, rcol = res or "–", theme["muted"]
        elif mine == result.get("color"):
            rtxt, rcol = t("gewonnen", "won"), theme["ok"]
        else:
            rtxt, rcol = t("verloren", "lost"), theme["bad"]
        review = result.get("review")
        dev = getattr(review, "deviation", None) if review is not None else None

        def cell(text: str, color: str, width: int, bold: bool = False) -> None:
            lab = QtWidgets.QLabel(text)
            lab.setFixedWidth(width)
            lab.setStyleSheet(f"color: {color};" + (" font-weight: 700;" if bold else ""))
            lay.addWidget(lab)

        cell(rtxt, rcol, self._GAME_COLS[0], bold=True)
        if dev is not None:
            cell(t(f"Zug {dev.move_number}", f"Move {dev.move_number}"), theme["text"], self._GAME_COLS[1])
            cell(dev.played_san, theme["warn"], self._GAME_COLS[2], bold=True)
            exp = ", ".join(dev.expected_sans)
            exp = exp if len(dev.expected_sans) < 2 else ", ".join(dev.expected_sans[:-1]) + t(" oder ", " or ") + dev.expected_sans[-1]
            cell(exp, theme["ok"], self._GAME_COLS[3], bold=True)
        else:
            cell("–", theme["muted"], self._GAME_COLS[1])
            cell("", theme["muted"], self._GAME_COLS[2])
            booked = getattr(review, "booked_plies", 0) if review is not None else 0
            cell(t(f"{booked} eigene Züge", f"{booked} own moves") if booked else t("nicht im Repertoire", "not in repertoire"),
                 theme["muted"], self._GAME_COLS[3])
        link = QtWidgets.QLabel(t("Ansehen", "View"))
        link.setObjectName("linklabel")
        link.setFixedWidth(self._GAME_COLS[4])
        link.setAlignment(QtCore.Qt.AlignRight)
        lay.addWidget(link)
        item.setSizeHint(widget.sizeHint())
        self.games_list.addItem(item)
        self.games_list.setItemWidget(item, widget)
        self._fit_row(item, widget)

    def _train_from_game_review(self, item: QtWidgets.QListWidgetItem) -> None:
        result = item.data(QtCore.Qt.UserRole)
        if isinstance(result, dict) and result.get("moves"):
            self._open_game_viewer(result)

    # ---- Partie-Betrachter (gespielte Partie durchblättern) ------------
    def _build_game_viewer_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(page)
        layout.setContentsMargins(44, 36, 44, 26)
        layout.setSpacing(36)

        self.viewer_board = BoardView(square_size=70)
        self.viewer_panel = BoardPanel(self.viewer_board, self.eval_service)
        layout.addWidget(self.viewer_panel, 0, QtCore.Qt.AlignTop)

        side = QtWidgets.QVBoxLayout()
        side.setSpacing(10)
        self.viewer_title = self._plain_label("—")
        self.viewer_title.setObjectName("hint")
        self.viewer_title.setWordWrap(True)
        self.viewer_headline = self._plain_label("")
        self.viewer_headline.setObjectName("sectitle")
        self.viewer_headline.setWordWrap(True)
        self.viewer_status = QtWidgets.QLabel("")
        self.viewer_status.setObjectName("status")
        self.viewer_status.setWordWrap(True)
        self.viewer_status.setMinimumHeight(72)
        self.viewer_status.setToolTip(t(
            "Bewertungen aus Sicht von Weiß: + bedeutet Vorteil Weiß, − Vorteil Schwarz "
            "(in Bauerneinheiten).",
            "Evaluations from White's view: + means White is better, − Black is better "
            "(in pawns)."))

        step = QtWidgets.QHBoxLayout()
        self.viewer_prev_btn = QtWidgets.QPushButton(t("Zug zurück", "Move back"))
        self.viewer_prev_btn.clicked.connect(self._viewer_prev)
        self.viewer_next_btn = QtWidgets.QPushButton(t("Zug vor", "Move forward"))
        self.viewer_next_btn.clicked.connect(self._viewer_next)
        step.addWidget(self.viewer_prev_btn)
        step.addWidget(self.viewer_next_btn)
        step.addStretch(1)

        self.viewer_analyze_btn = QtWidgets.QPushButton(t("Mit Stockfish prüfen", "Check with Stockfish"))
        self.viewer_analyze_btn.clicked.connect(self._viewer_analyze)
        self.viewer_analyze_btn.setObjectName("more")
        self.viewer_blunder_btn = QtWidgets.QPushButton(t("⛔ nächster Patzer", "⛔ next blunder"))
        self.viewer_blunder_btn.setObjectName("more")
        self.viewer_blunder_btn.clicked.connect(self._viewer_next_blunder)
        self.viewer_blunder_btn.setVisible(False)

        self.viewer_train_btn = QtWidgets.QPushButton(t("Diese Stellung üben", "Drill this position"))
        self.viewer_train_btn.setObjectName("primary")
        self.viewer_train_btn.clicked.connect(self._viewer_train)

        back = QtWidgets.QPushButton(t("Zurück zu den Partien", "Back to games"))
        back.setObjectName("linkbtn")
        back.clicked.connect(self._viewer_back_to_games)

        side.addWidget(back, 0, QtCore.Qt.AlignLeft)
        side.addWidget(self.viewer_title)
        side.addWidget(self.viewer_headline)
        side.addWidget(self.viewer_status)
        side.addSpacing(6)
        side.addWidget(self.viewer_train_btn)
        side.addWidget(self.viewer_analyze_btn)
        side.addWidget(self.viewer_blunder_btn)
        side.addSpacing(10)
        side.addLayout(step)
        side.addSpacing(8)
        side.addWidget(self._lbl("rowname", t("Züge", "Moves")))
        self.viewer_moves_lbl = self._plain_label("")
        self.viewer_moves_lbl.setTextFormat(QtCore.Qt.RichText)
        self.viewer_moves_lbl.setWordWrap(True)
        side.addWidget(self.viewer_moves_lbl)
        side.addStretch(1)
        side_widget = SideColumn(360)
        side_widget.setLayout(side)
        layout.addWidget(side_widget, 1)
        return page

    def _viewer_back_to_games(self) -> None:
        self._teardown_viewer_analysis()     # laufende Analyse nicht verwaist weiterlaufen lassen
        self.stack.setCurrentIndex(7)

    def _open_game_viewer(self, payload: dict) -> None:
        self._teardown_viewer_analysis()     # eine noch laufende Analyse der VORIGEN Partie stoppen
        self._viewer_payload = payload           # für die Wiederanzeige nach einem Sprachwechsel
        self._viewer_analysed = False
        self._viewer_moves = payload.get("moves", [])
        self._viewer_color = payload.get("color", chess.WHITE)
        self._viewer_start_fen = payload.get("start_fen")   # Chess960/Vorgabe: richtige Wurzel
        review = payload.get("review")
        self._viewer_dev = review.deviation if (review and review.status == "deviated") else None
        # „Diese Stellung üben" nur, wenn die Abweichungs-Stellung im Repertoire
        # liegt -> dann lenkt der Knopf auf den Baum-Drill dieser Stellung.
        self._viewer_drill_fen = self._deviation_fen() if self._viewer_dev else None
        self.viewer_board.set_flipped(self._viewer_color == chess.BLACK)
        self.viewer_title.setText(self._viewer_title_text(payload))
        dv = self._viewer_dev
        self.viewer_headline.setText(
            t(f"Bei Zug {dv.move_number} hast du dein Repertoire verlassen",
              f"At move {dv.move_number} you left your repertoire") if dv is not None else "")
        self.viewer_headline.setVisible(dv is not None)
        self.viewer_train_btn.setVisible(
            self._viewer_drill_fen is not None and self._locate_in_trees(self._viewer_drill_fen) is not None)
        self._viewer_issues = {}
        self.viewer_blunder_btn.setVisible(False)
        self.viewer_analyze_btn.setEnabled(True)
        self.viewer_analyze_btn.setVisible(True)
        # Startpunkt: an der Abweichung (Stellung davor), sonst Anfang
        self._viewer_pos = self._viewer_dev.ply if self._viewer_dev else 0
        self.stack.setCurrentIndex(8)
        self._viewer_render()

    def _viewer_title_text(self, payload: dict) -> str:
        """»Gegen X, du mit Schwarz, gewonnen« wie im Entwurf."""
        res = payload.get("result", "") or ""
        mine = {"1-0": chess.WHITE, "0-1": chess.BLACK}.get(res)
        if res == "1/2-1/2":
            word = t("remis", "drawn")
        elif mine is None:
            word = res
        else:
            word = t("gewonnen", "won") if mine == self._viewer_color else t("verloren", "lost")
        color_word = self._tcolor(self._viewer_color)
        opp = payload.get("opp", "?")
        return t(f"Gegen {opp}, du mit {color_word}" + (f", {word}" if word else ""),
                 f"Against {opp}, you with {color_word}" + (f", {word}" if word else ""))

    def _viewer_present_again(self, analysis_was_running: bool = False) -> None:
        """Gleiche Partie, gleiche Stelle, gleiche Analyse-Markierungen wieder anzeigen
        (nach dem Neuaufbau der Oberfläche) — ohne Position oder Ergebnisse zurückzusetzen."""
        payload = self._viewer_payload
        self.viewer_board.set_flipped(self._viewer_color == chess.BLACK)
        self.viewer_title.setText(self._viewer_title_text(payload))
        dv = self._viewer_dev
        self.viewer_headline.setText(
            t(f"Bei Zug {dv.move_number} hast du dein Repertoire verlassen",
              f"At move {dv.move_number} you left your repertoire") if dv is not None else "")
        self.viewer_headline.setVisible(dv is not None)
        self.viewer_train_btn.setVisible(
            self._viewer_drill_fen is not None and self._locate_in_trees(self._viewer_drill_fen) is not None)
        has_issues = bool(getattr(self, "_viewer_issues", {}))
        self.viewer_blunder_btn.setVisible(has_issues)
        self.viewer_analyze_btn.setEnabled(True)
        self.viewer_analyze_btn.setVisible(not getattr(self, "_viewer_analysed", False))
        self._viewer_render()
        if analysis_was_running:
            self.viewer_status.setText(t("⏹ Analyse durch den Sprachwechsel abgebrochen — »Analysieren« startet sie neu.",
                                         "⏹ Analysis cancelled by the language change — »Analyse« starts it again."))

    def _viewer_render(self) -> None:
        board = chess.Board(self._viewer_start_fen) if self._viewer_start_fen else chess.Board()
        last = None
        for i in range(self._viewer_pos):
            try:
                mv = chess.Move.from_uci(self._viewer_moves[i])
            except (ValueError, IndexError):
                break
            if i == self._viewer_pos - 1:
                last = (mv.from_square, mv.to_square)
            board.push(mv)
        self.viewer_board.set_board(board, last_move=last)
        self._viewer_show_moves()
        n = len(self._viewer_moves)
        self.viewer_prev_btn.setEnabled(self._viewer_pos > 0)
        self.viewer_next_btn.setEnabled(self._viewer_pos < n)
        dev = self._viewer_dev
        issue = self._viewer_issues.get(self._viewer_pos - 1)
        if issue is not None:
            mark, best, ev = self._issue_parts(issue)
            # Bei Matt ist der Centibauern-Verlust eine Ersatzzahl (~100) — dann weglassen.
            # Matt im Spiel -> kein Centibauern-Verlust (loss_cp ist dann None).
            loss = "" if issue.loss_cp is None else f"−{issue.loss_cp / 100:.1f}, "
            self.viewer_status.setText(t(
                f"{mark} · Zug {issue.move_number}: du spieltest {issue.san} — "
                f"besser {best} ({loss}Stellung danach {ev}).",
                f"{mark} · move {issue.move_number}: you played {issue.san} — "
                f"better {best} ({loss}eval after {ev}).",
            ))
        elif dev is not None and self._viewer_pos == dev.ply:
            self.viewer_status.setText(t(
                f"⚠ Hier bist du abgewichen (Zug {dev.move_number}).\n"
                f"Dein Repertoire: {', '.join(dev.expected_sans)} — "
                f"gespielt hast du: {dev.played_san}.\n"
                "»Zug vor« zeigt deinen tatsächlichen Zug.",
                f"⚠ This is where you deviated (move {dev.move_number}).\n"
                f"Your repertoire: {', '.join(dev.expected_sans)} — "
                f"you played: {dev.played_san}.\n"
                "»Move forward« shows the move you actually played.",
            ))
        elif self._viewer_pos == 0:
            self.viewer_status.setText(t(
                "Startstellung. Mit »Zug vor« durch die Partie blättern.",
                "Starting position. Use »Move forward« to step through the game.",
            ))
        else:
            self.viewer_status.setText(t(f"Halbzug {self._viewer_pos} von {n}.", f"Half-move {self._viewer_pos} of {n}."))

    def _viewer_show_moves(self) -> None:
        """Zugliste der Partie wie im Buch; der gerade gezeigte Zug (und die Abweichung) sind markiert."""
        import html as _h
        theme = UI_THEMES[self._ui_theme]
        b = chess.Board(self._viewer_start_fen) if self._viewer_start_fen else chess.Board()
        dev = self._viewer_dev
        parts = []
        # Wie im Entwurf: nur bis kurz hinter die gezeigte Stelle (bzw. die Abweichung), dann »…«
        shown = max(self._viewer_pos, (dev.ply + 1) if dev is not None else 0) + 2
        for i, u in enumerate(self._viewer_moves):
            if i >= shown:
                parts.append("…")
                break
            try:
                mv = chess.Move.from_uci(u)
                num = (f"{b.fullmove_number}." if b.turn == chess.WHITE else
                       (f"{b.fullmove_number}…" if i == 0 else ""))
                san = b.san(mv)
                b.push(mv)
            except (ValueError, AssertionError):
                break
            txt = _h.escape(num + san)
            if dev is not None and i == dev.ply:
                txt = f"<b style='color:{theme['warn']}'>{txt}</b>"
            if i == self._viewer_pos - 1:
                txt = f"<span style='background:{theme['sel']}'>&nbsp;{txt}&nbsp;</span>"
            parts.append(txt)
        self.viewer_moves_lbl.setText("&nbsp; ".join(parts))

    def _viewer_prev(self) -> None:
        if self._viewer_pos > 0:
            self._viewer_pos -= 1
            self._viewer_render()

    def _viewer_next(self) -> None:
        if self._viewer_pos < len(self._viewer_moves):
            self._viewer_pos += 1
            self._viewer_render()

    def _deviation_fen(self) -> str | None:
        """FEN der Stellung, in der der Nutzer in dieser Partie abgewichen ist
        (die Stellung VOR seinem abweichenden Zug)."""
        dev = self._viewer_dev
        if dev is None:
            return None
        board = chess.Board(self._viewer_start_fen) if self._viewer_start_fen else chess.Board()
        for i in range(dev.ply):
            try:
                board.push(chess.Move.from_uci(self._viewer_moves[i]))
            except (ValueError, IndexError):
                return None
        return board.fen()

    def _viewer_train(self) -> None:
        if self._viewer_drill_fen is not None:
            self._drill_positions_for_fens(
                [self._viewer_drill_fen], t("STELLUNG ÜBEN", "DRILL POSITION"))

    def _viewer_analyze(self) -> None:
        if self._viewer_anal_thread is not None or not self._viewer_moves:
            return
        self.viewer_analyze_btn.setEnabled(False)
        self.viewer_status.setText(t(
            "Stockfish prüft deine Züge dieser Partie …",
            "Stockfish is checking your moves in this game …",
        ))
        self._viewer_anal_thread = QtCore.QThread(self)
        self._viewer_anal_owner = self._viewer_moves    # Ergebnisse gehören zu GENAU dieser Partie
        self._viewer_anal_worker = _GameAnalysisWorker(
            list(self._viewer_moves), self._viewer_color, self._viewer_start_fen,
            self.analysis_cache_path)
        self._viewer_anal_worker.moveToThread(self._viewer_anal_thread)
        self._viewer_anal_thread.started.connect(self._viewer_anal_worker.run)
        self._viewer_anal_worker.done.connect(self._on_viewer_analysis)
        self._viewer_anal_worker.failed.connect(self._on_viewer_analysis_failed)
        self._viewer_anal_thread.start()

    def _teardown_viewer_analysis(self) -> None:
        if self._viewer_anal_thread is not None:
            self._viewer_anal_thread.quit()
            self._viewer_anal_thread.wait(2000)
            self._viewer_anal_thread = None
        self._viewer_anal_worker = None

    def _on_viewer_analysis(self, issues: list) -> None:
        stale = self._viewer_moves is not self._viewer_anal_owner
        self._teardown_viewer_analysis()
        if stale:
            return                       # der Nutzer hat inzwischen zu einer anderen Partie gewechselt
        self._viewer_issues = {it.ply: it for it in issues}
        self._viewer_analysed = True
        self.viewer_analyze_btn.setVisible(False)
        patzer = sum(1 for it in issues if it.severity == "patzer")
        ungenau = len(issues) - patzer
        if not issues:
            self.viewer_status.setText(t(
                "Stockfish: keine Patzer in deinen Zügen — sauber gespielt! ✓",
                "Stockfish: no blunders in your moves — clean game! ✓",
            ))
            return
        self.viewer_blunder_btn.setVisible(True)
        self.viewer_status.setText(t(
            f"Stockfish: {patzer} Patzer, {ungenau} Ungenauigkeit(en) in deinen Zügen. "
            "Mit »⛔ nächster Patzer« hinspringen.",
            f"Stockfish: {patzer} blunder(s), {ungenau} inaccuracy(ies) in your moves. "
            "Use »⛔ next blunder« to jump there.",
        ))

    def _on_viewer_analysis_failed(self, msg: str) -> None:
        self._teardown_viewer_analysis()
        self.viewer_analyze_btn.setEnabled(True)
        if msg == "nostockfish":
            self.viewer_status.setText(t(
                "Stockfish nicht gefunden. Installiere es einmalig im Terminal mit "
                "»brew install stockfish« — danach läuft die Analyse.",
                "Stockfish not found. Install it once in the Terminal with "
                "»brew install stockfish« — then the analysis will run.",
            ))
        else:
            self.viewer_status.setText(t(f"Prüfung fehlgeschlagen: {msg}", f"Analysis failed: {msg}"))

    def _viewer_next_blunder(self) -> None:
        if not self._viewer_issues:
            return
        # nächste markierte Stelle nach der aktuellen Position (Stellung NACH dem Fund-Zug)
        targets = sorted(ply + 1 for ply in self._viewer_issues)
        nxt = next((p for p in targets if p > self._viewer_pos), targets[0])
        self._viewer_pos = nxt
        self._viewer_render()

    def _open_stats(self) -> None:
        self._show_refreshed(2, self._refresh_stats)

    def _stats_error_row(self, problem: dict) -> QtWidgets.QWidget:
        import html as _html
        theme = UI_THEMES[self._ui_theme]
        widget = QtWidgets.QWidget()
        lay = QtWidgets.QHBoxLayout(widget)
        lay.setContentsMargins(12, 10, 12, 10)
        full = self._tname(problem.get("tree") or problem["name"]) or ""
        code, nm = "", full
        if len(full) > 6 and full[3:6] == " · ":
            code, nm = full.split(" · ", 1)
        name = NameCodeLabel(nm, code, theme['muted'])
        name.setObjectName("duename")
        name.setWordWrap(True)
        played = problem.get("played")
        exp = _html.escape(problem["expected_san"])
        if not played or played == problem["expected_san"]:
            what = t("Lösung angesehen", "looked at the solution")
        else:
            what = t(f"du spieltest {_html.escape(played)}", f"you played {_html.escape(played)}")
        sub = QtWidgets.QLabel(t(f"Richtig ist <b style='color:{theme['ok']}'>{exp}</b>, {what}",
                                 f"Correct is <b style='color:{theme['ok']}'>{exp}</b>, {what}"))
        sub.setTextFormat(QtCore.Qt.RichText)
        sub.setObjectName("rowsub")
        box = QtWidgets.QVBoxLayout()
        box.setSpacing(2)
        box.addWidget(name)
        box.addWidget(sub)
        lay.addLayout(box, 1)
        cnt = QtWidgets.QLabel(t(f"{problem['count']}-mal verpasst", f"missed {problem['count']} times"))
        cnt.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        lay.addWidget(cnt)
        return widget

    def _drill_one_from_item(self, item: QtWidgets.QListWidgetItem) -> None:
        problem = item.data(QtCore.Qt.UserRole)
        if not problem:
            return
        self._drill_positions_for_fens([problem["fen"]], t("STELLUNG ÜBEN", "DRILL POSITION"))

    def _refresh_stats(self) -> None:
        # Gesamt-Trefferquote NUR über Stellungen, die es noch im Repertoire gibt —
        # sonst zählen Züge aus gelöschten Bäumen weiter mit (die anderen Ansichten
        # vergessen sie korrekt, also müssen die Kopfzahlen dazu passen).
        from opening_trainer.tree_session import build_user_position_index
        valid = set(build_user_position_index(self.tree_store.by_side("white"), chess.WHITE))
        valid |= set(build_user_position_index(self.tree_store.by_side("black"), chess.BLACK))
        events = [e for e in self.stats_store.events
                  if " ".join((e.fen_before or "").split(" ")[:4]) in valid]
        overview = overall_progress(events)
        problems = self._collect_error_problems()
        self.stats_list.clear()

        if overview.session_count == 0:
            self.stats_overview.setText("")
            self.stats_big.setText("")
            self.stats_big_cap.setText("")
            self.stats_sub.setText("")
            self.stats_empty.setVisible(True)
            self.stats_body.setVisible(False)
            self.stats_drill_all.setVisible(False)
            return
        self.stats_empty.setVisible(False)
        self.stats_body.setVisible(True)
        self.stats_big.setText(f"{round(overview.accuracy * 100)} %")
        self.stats_big_cap.setText(t(
            f"richtig, aus {n_(overview.attempts, 'geübtem Zug', 'geübten Zügen', 'move trained', 'moves trained')}",
            f"correct, from {n_(overview.attempts, 'move trained', 'moves trained', 'move trained', 'moves trained')}"))
        trend = ""
        if overview.session_count >= 2 and overview.first_accuracy is not None and overview.last_accuracy is not None:
            arrow = "↗" if overview.last_accuracy > overview.first_accuracy else (
                "↘" if overview.last_accuracy < overview.first_accuracy else "→")
            trend = t(f"Tendenz: {round(overview.first_accuracy * 100)} % {arrow} {round(overview.last_accuracy * 100)} % (früher und zuletzt)",
                      f"Trend: {round(overview.first_accuracy * 100)}% {arrow} {round(overview.last_accuracy * 100)}% (earlier and latest)")
        self.stats_overview.setText(trend)
        self.stats_overview.setVisible(False)          # die Säulen zeigen die Tendenz (Text bleibt für Hilfsmittel)
        _th = UI_THEMES[self._ui_theme]
        self.stats_trend.set_colors(_th["border"], _th["warn"])
        if trend:
            self.stats_trend.set_values(overview.first_accuracy, overview.last_accuracy)
        else:
            self.stats_trend.set_values(None, None)
            self.stats_overview.setVisible(False)
        if not problems:
            self.stats_sub.setText(t(
                "Keine offenen Fehler — stark! 💪  Alle bisher verpassten Züge sitzen wieder.",
                "No open mistakes — great! 💪  All previously missed moves are back.",
            ))
            self.stats_drill_all.setVisible(False)
            self.stats_body.setVisible(False)
            return
        self.stats_sub.setText(t(
            n_(len(problems), "Stellung sitzt noch nicht", "Stellungen sitzen noch nicht",
               "position isn't solid yet", "positions aren't solid yet"),
            n_(len(problems), "position isn't solid yet", "positions aren't solid yet",
               "position isn't solid yet", "positions aren't solid yet")))
        this_round = min(len(problems), WEAK_SESSION_LIMIT)
        self.stats_drill_all.setText(t(f"Die {this_round} hartnäckigsten üben", f"Drill the {this_round} most stubborn")
                                     if this_round > 1 else t("Die 1 hartnäckigste üben", "Drill the 1 most stubborn"))
        self.stats_drill_all.setVisible(True)
        for problem in problems:
            item = QtWidgets.QListWidgetItem()
            item.setData(QtCore.Qt.UserRole, problem)
            row = self._stats_error_row(problem)
            item.setSizeHint(row.sizeHint())
            self.stats_list.addItem(item)
            self.stats_list.setItemWidget(item, row)
            self._fit_row(item, row)
        if self.stats_list.count():
            self.stats_list.setCurrentRow(0)

    # --- Trainings-Loop --------------------------------------------------

    def _train_color_for(self, line):
        """Farbe, in der eine Eröffnung geübt wird: aus ihrer Repertoire-Seite.
        Ohne Zuordnung gilt die globale Voreinstellung."""
        side = self._side_of_line(line)
        if side == "white":
            return chess.WHITE
        if side == "black":
            return chess.BLACK
        return self.train_color

    def _collect_error_problems(self) -> list:
        """Alle offenen Fehlerstellungen (letzter Versuch falsch) über das
        Repertoire beider Seiten, häufigste zuerst — positions-basiert und
        varianten-bewusst (transpositions-dedupliziert)."""
        from opening_trainer.tree_session import open_error_positions
        problems = []
        for color, side_name in ((chess.WHITE, "white"), (chess.BLACK, "black")):
            problems += open_error_positions(
                self.tree_store.by_side(side_name), color, self.stats_store)
        problems.sort(key=lambda p: -p["count"])
        return problems

    def _library_row(self, line, sub: str | None = None) -> QtWidgets.QWidget:
        import html as _html
        widget = QtWidgets.QWidget()
        widget.setObjectName("libraryrow")
        box = QtWidgets.QVBoxLayout(widget)
        box.setContentsMargins(14, 9, 14, 9)
        box.setSpacing(2)
        has_note = self.line_notes.has_note(line.source_name, line.name)
        title = self._library_title(line)
        code, nm = "", title
        if len(title) > 6 and title[3:6] == " · ":
            code, nm = title.split(" · ", 1)
        muted = UI_THEMES[getattr(self, "_ui_theme", "light")]["muted"]
        name = NameCodeLabel(("📝  " if has_note else "") + nm, code, muted)
        name.setObjectName("duename")
        if has_note:
            name.setToolTip(self.line_notes.note_of(line.source_name, line.name))
        # Zugfolge statt Kapitelname: unterscheidet Einträge mit gleichem ECO-Namen.
        from opening_trainer.catalog import mainline_text
        tree = getattr(line, "tree", None)
        moves = sub if sub is not None else mainline_text(
            getattr(line, "moves_uci", None) or [],
            start_fen=getattr(tree, "start_fen", None) if tree is not None else None)
        box.addWidget(name)
        if moves:
            sub = self._plain_label(moves)
            sub.setObjectName("rowsub")
            box.addWidget(sub)
        return widget

    def _editor_tree_row(self, tree) -> QtWidgets.QWidget:
        """Zeile für einen Editor-eigenen Baum (kein PGN-Linien-Pendant)."""
        widget = QtWidgets.QWidget()
        widget.setObjectName("libraryrow")
        box = QtWidgets.QVBoxLayout(widget)
        box.setContentsMargins(14, 9, 14, 9)
        box.setSpacing(2)
        name = self._plain_label(self._tname(tree) or t("(ohne Namen)", "(unnamed)"))
        name.setObjectName("rowname")
        box.addWidget(name)
        if tree.side in ("white", "black"):
            side = t("Weiß", "White") if tree.side == "white" else t("Schwarz", "Black")
            moves = self._chapter_moves_text(tree)
            sub = self._plain_label(f"{side}  ·  {moves}" if moves else side)
            sub.setObjectName("rowsub")
            box.addWidget(sub)
        return widget

    def _editor_own_trees(self) -> list:
        """Editor-eigene Bäume (ohne ``_auto``-Marke), gefiltert nach Seiten-Tab
        und Suche — sie haben kein PGN-Linien-Pendant und fehlten der Bibliothek."""
        trees = [tr for tr in self.tree_store.all() if tr.headers.get("_auto") != "1"]
        if self._side_filter in ("white", "black"):
            trees = [tr for tr in trees if tr.side == self._side_filter]
        elif self._side_filter == "none":
            trees = [tr for tr in trees if tr.side not in ("white", "black")]
        if self.search_query:
            from opening_trainer.catalog import matches_moves
            from opening_trainer.tree_session import tree_mainline_uci
            trees = [tr for tr in trees
                     if all(tok in (self._tname(tr) + " " + tr.name).casefold() for tok in self.search_query.split())
                     or matches_moves(tree_mainline_uci(tr), self.search_query, tr.start_fen)]
        return sorted(trees, key=lambda tr: self._tname(tr).casefold())

    # Reihenfolge der Spalten nach erstem Zug — sprachunabhängig per Zug-UCI
    # (nicht per Etikett, das je nach Sprache 1.Sf3/1.Nf3 heißt). Unbekannte erste
    # Züge sortieren ans Ende, werden aber trotzdem unter „Weiß ▸ 1.x" gruppiert.
    _FIRST_ORDER_UCI = {
        "e2e4": 0, "d2d4": 1, "c2c4": 2, "g1f3": 3, "g2g3": 4,
        "b2b3": 5, "f2f4": 6, "b1c3": 7, "b2b4": 8, "f2f3": 9,
        "d2d3": 10, "e2e3": 11, "g1h3": 12, "b1a3": 13,
    }

    def _first_move_uci(self, line) -> str:
        """Erster Halbzug der Linie als UCI (z. B. »e2e4«) – sprachunabhängiger
        Schlüssel für Sortierung."""
        return line.moves_uci[0] if line.moves_uci else ""

    def _first_move_label(self, line) -> str:
        """Erster (Weiß-)Zug der Linie als Etikett, z. B. „1.e4", „1.Nf3" (immer englische Notation)."""
        if not line.moves_uci:
            return "—"
        board = chess.Board()
        try:
            san = board.san(chess.Move.from_uci(line.moves_uci[0]))
        except Exception:  # noqa: BLE001
            return "?"
        return f"1.{san}"                    # immer englische Notation (Entscheidung 2026-12-01)

    def _system_label(self, line) -> str | None:
        """Nur für Weiß ▸ 1.d4: das gewählte System (Damengambit / London /
        Katalanisch) – dort gruppieren wir nach System statt nach Familie."""
        if self._side_of_line(line) != "white" or not line.moves_uci or line.moves_uci[0] != "d2d4":
            return None
        nm = line.name.lower()
        if "london" in nm:
            return t("London-System", "London System")
        if "katalan" in nm or "catalan" in nm:
            return t("Katalanisch", "Catalan")
        return t("Damengambit", "Queen's Gambit")

    def _family_label(self, line) -> str:
        """Eröffnungs-Familie aus dem Namen (Sizilianisch, Caro-Kann …)."""
        nm = line.name.lower()
        for keyword, family in _FAMILY_KEYWORDS:
            if keyword in nm:
                return t(family, _FAMILY_EN.get(family, family))
        from opening_trainer.opening_id import identify_opening
        family = identify_opening(getattr(line, "moves_uci", None) or [])   # Kapitelname nichtssagend → Züge
        family = _FAMILY_FROM_MOVES.get(family, family)
        if family:
            return t(family, _FAMILY_EN.get(family, family))
        return t("Sonstige", "Other")

    def _subgroup_label(self, line) -> str:
        """Unter-Überschrift: bei Weiß ▸ 1.d4 das System, sonst die Familie."""
        return self._system_label(line) or self._family_label(line)

    def _group_label(self, line) -> str:
        """Haupt-Überschrift: Weiß ▸ 1.e4 / Schwarz ▸ gegen 1.e4."""
        move = self._first_move_label(line)
        side = self._side_of_line(line)
        if side == "white":
            return t(f"Weiß  ▸  {move}", f"White  ▸  {move}")
        if side == "black":
            return t(f"Schwarz  ▸  gegen {move}", f"Black  ▸  vs {move}")
        return t(f"Ohne Zuordnung  ▸  {move}", f"Unassigned  ▸  {move}")

    def _category_sort_key(self, line):
        side = self._side_of_line(line)
        side_rank = {"white": 0, "black": 1}.get(side, 2)
        move_rank = self._FIRST_ORDER_UCI.get(self._first_move_uci(line), 99)
        from opening_trainer.opening_id import eco_sort_key
        return (side_rank, move_rank, self._first_move_uci(line), eco_sort_key(self._library_title(line)),
                list(getattr(line, "moves_uci", []) or []), line.name)

    def _add_library_header(self, text: str, level: int = 1) -> None:
        item = QtWidgets.QListWidgetItem()
        item.setFlags(QtCore.Qt.NoItemFlags)  # Überschrift: nicht wählbar/klickbar
        label = QtWidgets.QLabel(text)
        label.setTextFormat(QtCore.Qt.RichText)
        label.setObjectName("cathead" if level == 1 else "subhead")
        height = 48 if level == 1 else 36
        label.setMinimumHeight(height - 2)
        item.setSizeHint(QtCore.QSize(200, height))
        self.library_list.addItem(item)
        self.library_list.setItemWidget(item, label)
        self._fit_row(item, label)

    def _library_item_key(self, data):
        if data is None:
            return None
        if self._is_tree_item(data):
            return ("T", data.id)
        return ("L", data.source_name, data.name)

    def _refresh_library(self, fallback_index: int | None = None) -> None:
        """Baut die Liste neu auf. Die gewählte Eröffnung und die Rollposition bleiben erhalten;
        ist sie nicht mehr da, wird (bei ``fallback_index``) die Nachbarzeile an derselben Stelle,
        sonst die erste gewählt."""
        self._lib_note_flush()
        items = self.library_list.selectedItems()
        keep = self._library_item_key(items[0].data(QtCore.Qt.UserRole)) if items else None
        bar = self.library_list.verticalScrollBar()
        scroll = bar.value()
        self.library_list.blockSignals(True)          # kein Zwischenzustand »nichts gewählt« (Flackern)
        try:
            self.library_list.clear()
            self._fill_library_rows()
        finally:
            self.library_list.blockSignals(False)
        rows = [self.library_list.item(i) for i in range(self.library_list.count())]
        rows = [it for it in rows if it.flags() & QtCore.Qt.ItemIsSelectable
                and it.data(QtCore.Qt.UserRole) is not None]
        chosen = next((it for it in rows if keep is not None
                       and self._library_item_key(it.data(QtCore.Qt.UserRole)) == keep), None)
        found = chosen is not None
        if chosen is None and rows:
            chosen = rows[min(fallback_index, len(rows) - 1)] if fallback_index is not None else rows[0]
        if chosen is None:
            self._on_library_selection()              # nichts wählbar: rechte Spalte/Knöpfe aus
            self.lib_side.setVisible(False)
            return
        self.library_list.setCurrentItem(chosen)
        self.library_list.doItemsLayout()
        if found:
            bar.setValue(scroll)
        self.library_list.scrollToItem(chosen, QtWidgets.QAbstractItemView.EnsureVisible)

    def _lib_empty_text(self) -> str:
        if self.search_query:
            return t("Keine Eröffnung gefunden — Suche anpassen.", "No opening found — adjust your search.")
        if self._side_filter == "none":
            return t("Keine Eröffnung ohne Zuordnung.", "No opening without an assignment.")
        if self._side_filter == "white":
            return t("Noch keine Eröffnung für Weiß.", "No opening for White yet.")
        if self._side_filter == "black":
            return t("Noch keine Eröffnung für Schwarz.", "No opening for Black yet.")
        return t("Noch keine Eröffnung vorhanden.", "No opening yet.")

    def _fill_library_rows(self) -> None:
        editor_trees = self._editor_own_trees()
        if not self.tree_store.all():
            self.library_empty.setVisible(True)
            self.library_list.setVisible(False)
            return
        self.library_empty.setVisible(False)
        self.library_list.setVisible(True)
        lines = sorted(self._filtered_lines(), key=self._category_sort_key)
        if not lines and not editor_trees:
            self._add_library_header(self._lib_empty_text(), level=1)
            return
        # Zeilen mit gleichem Titel: Zugfolge bis zur Abweichung (wie »Heute fällig«)
        from opening_trainer.catalog import line_labels
        from opening_trainer.comments import clean_chapter_name
        by_title: dict = {}
        for line in lines:
            by_title.setdefault(self._library_title(line), []).append(line)
        subs: dict = {}
        for same in by_title.values():
            if len(same) > 1:
                labels = line_labels([(list(l.moves_uci or []),
                                       getattr(getattr(l, "tree", None), "start_fen", None),
                                       clean_chapter_name(l.name) or l.name) for l in same])
                subs.update({id(l): lbl for l, lbl in zip(same, labels)})
        group_counts: dict[str, int] = {}
        for line in lines:
            g = self._group_label(line)
            group_counts[g] = group_counts.get(g, 0) + 1
        current_group = None
        for line in lines:
            group = self._group_label(line)
            if group != current_group:
                current_group = group
                head, _sep, rest = group.partition("  ▸  ")
                cnt = n_(group_counts[group], "Eröffnung", "Eröffnungen", "opening", "openings")
                muted = UI_THEMES[self._ui_theme]["muted"]
                self._add_library_header(
                    f"{head}, {rest} <span style='color:{muted}; font-weight:400; font-size:15px'>{cnt}</span>", level=1)
            item = QtWidgets.QListWidgetItem()
            item.setData(QtCore.Qt.UserRole, line)
            item.setData(QtCore.Qt.UserRole + 1, subs.get(id(line)))
            row = self._library_row(line, subs.get(id(line)))
            item.setSizeHint(row.sizeHint())
            self.library_list.addItem(item)
            self.library_list.setItemWidget(item, row)
            self._fit_row(item, row)

        # Editor-eigene Bäume (kein PGN-Linien-Pendant) als eigene Sektion.
        if editor_trees:
            self._add_library_header(
                t(f"Repertoire-Bäume (Editor)    ({len(editor_trees)})",
                  f"Repertoire trees (editor)    ({len(editor_trees)})"), level=1)
            for tree in editor_trees:
                item = QtWidgets.QListWidgetItem()
                item.setData(QtCore.Qt.UserRole, tree)
                row = self._editor_tree_row(tree)
                item.setSizeHint(row.sizeHint())
                self.library_list.addItem(item)
                self.library_list.setItemWidget(item, row)
                self._fit_row(item, row)

    def _select_first_library_row(self) -> None:
        for i in range(self.library_list.count()):
            it = self.library_list.item(i)
            if it.flags() & QtCore.Qt.ItemIsSelectable and it.data(QtCore.Qt.UserRole) is not None:
                self.library_list.setCurrentItem(it)
                return
        self.lib_side.setVisible(False)

    def _migrate_sides_from_groups(self, lines) -> None:
        """Übernimmt einmalig die vorhandene Gruppen-Zuordnung (Tkinter-Daten) in
        das Pro-Eröffnung-Modell, damit das bestehende Repertoire erhalten bleibt.
        ``lines`` sind die einmalig geparsten Legacy-Linien (kein Dauerzustand)."""
        if self.opening_sides.sides:
            return
        rep = self.repertoire_store.repertoire
        white = {(l.source_name, l.name) for l in rep.lines_for_side(SIDE_WHITE, lines)}
        black = {(l.source_name, l.name) for l in rep.lines_for_side(SIDE_BLACK, lines)}
        changed = False
        for line in lines:
            key = (line.source_name, line.name)
            if key in white:
                self.opening_sides.set_side(line.source_name, line.name, "white")
                changed = True
            elif key in black:
                self.opening_sides.set_side(line.source_name, line.name, "black")
                changed = True
        if changed:
            self.opening_sides.save(self.sides_path)

    def _assign_side_for_file(self, source_name: str, side: str) -> int:
        """Ordnet allen geladenen Eröffnungen DIESER Datei die Spielerfarbe zu –
        aber nur, wo noch KEINE Zuordnung besteht (bestehende bleiben unangetastet).
        Gibt die Zahl der neu zugeordneten Eröffnungen zurück."""
        if side not in ("white", "black"):
            return 0
        count = 0
        for line in self._catalog():
            if line.source_name != source_name:
                continue
            if self.opening_sides.side_of(line.source_name, line.name) is None:
                self.opening_sides.set_side(line.source_name, line.name, side)
                count += 1
        if count:
            self.opening_sides.save(self.sides_path)
            self._sync_auto_trees()
            self._refresh_all_views()
        return count

    def _auto_fill_sides_by_filename(self) -> int:
        """Füllt fehlende Seiten-Zuordnungen automatisch aus dem Dateinamen jeder
        Quelle (»Weiss …« → Weiß, »Schwarz …« → Schwarz). Bestehende Zuordnungen
        und mehrdeutige Namen bleiben unberührt. Gibt die Zahl der Treffer zurück."""
        count = 0
        for line in self._catalog():
            if self.opening_sides.side_of(line.source_name, line.name) is not None:
                continue
            guess = side_from_name(line.source_name)
            if guess in ("white", "black"):
                self.opening_sides.set_side(line.source_name, line.name, guess)
                count += 1
        if count:
            self.opening_sides.save(self.sides_path)
            self._sync_auto_trees()
            self._refresh_all_views()
        return count

    def _side_of_line(self, line) -> str | None:
        # Seite PRO Eröffnung aus der Zuordnung (nicht die Datei-Mehrheit des Baums) —
        # so zeigt die Bibliothek gemischte Dateien korrekt (z. B. die Beispiele:
        # Italienisch=Weiß, Caro/Damengambit=Schwarz).
        # Eintrag white/black gilt; ausdrücklich »none« = keine Farbe; KEIN Eintrag = Farbe des
        # Baums (wie im Training) — es wird nichts in opening_sides geschrieben.
        side = self.opening_sides.side_of(line.source_name, line.name)
        if side in ("white", "black"):
            return side
        if side == "none":
            return None
        tree = getattr(line, "tree", None)
        own = getattr(tree, "side", None) if tree is not None else getattr(line, "side", None)
        return own if own in ("white", "black") else None

    def _on_search(self, text: str) -> None:
        self._lib_hint_clear()
        self.search_query = text.strip().casefold()
        self._refresh_library()

    def _filtered_lines(self) -> list:
        catalog = self._catalog()
        if self._side_filter is None:
            lines = catalog
        elif self._side_filter in ("white", "black"):
            lines = [l for l in catalog if self._side_of_line(l) == self._side_filter]
        else:
            lines = [l for l in catalog if self._side_of_line(l) is None]
        if self.search_query:
            lines = [l for l in lines if self._matches_search(l)]
        return lines

    def _matches_search(self, line) -> bool:
        """Sucht in Name, Familie und Gruppen-Überschrift (z. B. „1.e4")."""
        parts = [
            line.name or "",
            self._display_name(line),   # auch der übersetzte Name (Englisch-Modus)
            self._library_title(line),  # ECO-Code + Eröffnungsname (»B13«, »Panov«)
            self._subgroup_label(line),
            self._group_label(line),
        ]
        haystack = "  ".join(parts).casefold()
        if all(token in haystack for token in self.search_query.split()):
            return True
        from opening_trainer.catalog import matches_moves      # Suche nach Zügen (»1.e4 c5 2.Nf3«)
        tree = getattr(line, "tree", None)
        return matches_moves(getattr(line, "moves_uci", None) or [], self.search_query,
                             getattr(tree, "start_fen", None) if tree is not None else None)

    def _group_text_for_line(self, line) -> str:
        names = [c.name for c in self.repertoire_store.repertoire.categories if c.contains(line)]
        return names[0] if names else ""

    def _set_side_filter(self, key) -> None:
        self._lib_hint_clear()
        self._side_filter = key
        self._side_buttons[key].setChecked(True)
        self._update_lib_sub()
        self._refresh_library()

    def _update_lib_sub(self) -> None:
        """Zähler-Zeile (unsichtbar, aber für Tests/Meldungen weiter gepflegt) passend zum Filter."""
        key = self._side_filter
        trainable = [l for l in self._filtered_lines() if l.moves_uci]
        if key in ("white", "black"):
            side = t("Weiß", "White") if key == "white" else t("Schwarz", "Black")
            _cnt = n_(len(trainable), "Eröffnung", "Eröffnungen", "opening", "openings")
            self.lib_sub.setText(t(f"{_cnt} in deinem {side}-Repertoire.", f"{_cnt} in your {side} repertoire."))
        elif key == "none":
            self.lib_sub.setText(t(
                "Noch keinem Repertoire zugeordnet. Wähle eine aus und ordne sie unten zu.",
                "Not assigned to a repertoire yet. Pick one and assign it below.",
            ))
        else:
            self.lib_sub.setText(t(
                "Wähle eine Eröffnung, dann unten zuordnen oder »Im Repertoire-Baum öffnen«. (Doppelklick öffnet direkt.)",
                "Pick an opening, then assign it below or »Open in repertoire tree«. (Double-click opens directly.)",
            ))

    def _open_library(self) -> None:
        self._show_refreshed(1, self._refresh_library)

    def _close_library(self) -> None:
        self._go_home()

    def _is_tree_item(self, data) -> bool:
        return data is not None and hasattr(data, "id") and data.id in self.tree_store.trees

    def _open_selected_in_tree(self) -> None:
        """Bringt die in der Bibliothek markierte Eröffnung in den Repertoire-Baum
        (der eine Übe-Ort). Seite + Familie werden dort vorgewählt; ist keine
        Seite zugeordnet, öffnet der Baum ganz normal."""
        items = self.library_list.selectedItems()
        if not items:
            return
        data = items[0].data(QtCore.Qt.UserRole)
        if self._is_tree_item(data):                       # Editor-eigener Baum
            from opening_trainer.tree_session import tree_mainline_uci
            self._reptree_show(data.side, self._tree_family(data), list(tree_mainline_uci(data)))
            return
        if data is None or not getattr(data, "moves_uci", None):
            return
        side = self._side_of_line(data)
        if side not in ("white", "black"):
            # Nicht in eine fremde Eröffnung springen: hier bleiben und sagen, was zu tun ist.
            self.lib_hint.setText(t(
                "Diese Eröffnung gehört noch zu keiner Farbe. Wähle rechts Weiß oder Schwarz.",
                "This opening does not belong to a colour yet. Pick White or Black on the right."))
            return
        from opening_trainer.opening_id import identify_opening
        self._reptree_show(side, identify_opening(data.moves_uci) or None, list(data.moves_uci))

    def _reptree_pick_group(self, path) -> None:
        """Wählt die Variante, deren Baum die ganze Zugfolge ``path`` enthält (bei mehreren die mit
        den wenigsten Linien), klappt sie auf und macht sie sichtbar. Ohne Treffer: bleibt die erste."""
        tv = self.reptree_tree
        best = None
        for gi, g in enumerate(tv.groups()):
            tree = g.get("tree")
            if tree is None:
                continue
            node_id, ok = tree.root_id, True
            for u in path:
                child = tree.child_with_move(node_id, u)
                if child is None:
                    ok = False
                    break
                node_id = child.id
            if ok and (best is None or g.get("lines", 0) < best[0]):
                best = (g.get("lines", 0), gi)
        if best is None:
            return
        gi = best[1]
        tv.set_expanded(gi, False)                 # activate_group schaltet um -> danach sicher offen
        tv.activate_group(gi)

    def _reptree_show(self, side_name, family=None, path=None) -> None:
        """Öffnet die Repertoire-Baum-Seite, vorselektiert auf Seite (und Familie) und,
        wenn ``path`` gegeben ist, auf die Variante, die diese Zugfolge enthält."""
        self._reptree_state = None        # ausdrücklicher Sprung: keine alte Ansicht wiederherstellen
        self._reptree_opened = True
        idx = 1 if side_name == "black" else 0
        self.reptree_side_combo.blockSignals(True)
        self.reptree_side_combo.setCurrentIndex(idx)
        self.reptree_side_combo.blockSignals(False)
        self._reptree_refresh_families()
        if family is not None:
            i = next((k for k in range(self.reptree_family_combo.count())
                      if self.reptree_family_combo.itemData(k) == family), 0)
            self.reptree_family_combo.blockSignals(True)
            self.reptree_family_combo.setCurrentIndex(i)
            self.reptree_family_combo.blockSignals(False)
        self._refresh_repertoire_tree()
        if path:
            # Die Auswahl überlebt den Neuaufbau in _on_page_changed: er stellt die gemerkte
            # Ansicht (aufgeklappt/gewählt) wieder her, weil Seite/Familie/Sprache gleich sind.
            self._reptree_pick_group(path)
        self.stack.setCurrentIndex(13)
        if path:                          # erst nach dem Neuaufbau und dem Layout ins Bild rollen
            QtCore.QTimer.singleShot(0, self.reptree_tree, self.reptree_tree.scroll_to_selected_group)

    def _selected_library_line(self):
        """Die ausgewählte LINIE (für Seiten-Zuordnung). Editor-Baum-Zeilen
        zählen nicht — die werden im Editor zugeordnet."""
        items = self.library_list.selectedItems()
        if not items:
            return None
        data = items[0].data(QtCore.Qt.UserRole)
        return None if self._is_tree_item(data) else data

    def _lib_hint_clear(self) -> None:
        hint = getattr(self, "lib_hint", None)
        if hint is not None:
            hint.setText("")

    def _on_library_selection(self) -> None:
        self._lib_hint_clear()                      # Hinweis gilt nur bis zur nächsten Nutzer-Auswahl
        items = self.library_list.selectedItems()
        data = items[0].data(QtCore.Qt.UserRole) if items else None
        is_tree = self._is_tree_item(data)
        is_line = data is not None and not is_tree
        for btn in (self.assign_white_btn, self.assign_black_btn, self.assign_none_btn, self.note_btn):
            btn.setEnabled(is_line)                 # Zuordnung + Notiz nur für Linien
        self.reptree_open_btn.setEnabled(is_line or is_tree)   # in den Baum: für beides
        self._lib_show_selection(data if (is_line or is_tree) else None)

    def _edit_note_selected(self) -> None:
        """Persönliche Notiz zur ausgewählten Eröffnung anlegen/ändern (📝 in der Liste)."""
        self._lib_note_flush()
        line = self._selected_library_line()
        if line is None:
            return
        current = self.line_notes.note_of(line.source_name, line.name)
        label = t(f"Notiz zu »{self._display_name(line)}«:",
                  f"Note on »{self._display_name(line)}«:")
        text, ok = QtWidgets.QInputDialog.getMultiLineText(
            self, t("Notiz", "Note"), label, current)
        if not ok:
            return
        self.line_notes.set_note(line.source_name, line.name, text.strip())
        self.line_notes.save(self.notes_path)
        self._refresh_library()

    def _side_followers(self, line, side: str) -> int:
        """Wie viele ANDERE Kapitel derselben Datei ihre Farbe mitwechseln, wenn ``line`` auf
        ``side`` gestellt wird: Kapitel ohne eigene Zuordnung folgen der Mehrheit ihrer Datei."""
        from opening_trainer.opening_sides import OpeningSides
        from opening_trainer.tree_sync import dominant_side
        probe = OpeningSides()
        probe.sides = dict(self.opening_sides.sides)
        probe.set_side(line.source_name, line.name, side)
        new = dominant_side(probe, line.source_name)
        new = new if new in ("white", "black") else None
        return sum(1 for e in self._catalog()
                   if e.source_name == line.source_name and e.name != line.name
                   and self.opening_sides.side_of(e.source_name, e.name) is None
                   and self._side_of_line(e) != new)

    def _assign_selected(self, side: str) -> None:
        self._lib_note_flush()
        line = self._selected_library_line()
        if line is None:
            return
        title = self._library_title(line)
        old = self._side_of_line(line)
        if side == (old or "none"):
            return                                 # schon so zugeordnet: nichts neu aufbauen
        also = self._side_followers(line, side)
        many = t(f" Mit geändert: {n_(also, 'Eröffnung', 'Eröffnungen', '', '')} aus derselben Datei "
                 "ohne eigene Zuordnung.",
                 f" Also changed: {n_(also, '', '', 'opening', 'openings')} from the same file "
                 "without an assignment of their own.") if also else ""
        if side == "none" and old in ("white", "black"):
            answer = QtWidgets.QMessageBox.question(
                self, t("Eröffnung nicht mehr üben?", "Stop practising this opening?"),
                t(f"{title} wird dann nicht mehr geübt. Dein Lernstand bleibt erhalten und ist wieder "
                  "da, sobald du Weiß oder Schwarz wählst.",
                  f"{title} will then no longer be practised. Your progress is kept and is back as soon "
                  "as you pick White or Black.") + many,
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
            if answer != QtWidgets.QMessageBox.Yes:
                self.lib_belongs.setCurrentIndex({"white": 0, "black": 1}.get(old, 2))   # Schalter zurück
                return
        QtWidgets.QApplication.setOverrideCursor(QtGui.QCursor(QtCore.Qt.WaitCursor))
        try:
            # Position der gewählten Zeile unter den wählbaren Zeilen (für die Nachbarzeile)
            pos = 0
            for i in range(self.library_list.count()):
                it = self.library_list.item(i)
                if it.isSelected():
                    break
                if it.data(QtCore.Qt.UserRole) is not None and it.flags() & QtCore.Qt.ItemIsSelectable:
                    pos += 1
            self.opening_sides.set_side(line.source_name, line.name, side)
            self.opening_sides.save(self.sides_path)
            self._sync_auto_trees()                # Auto-Baum-Seite an die Zuordnung angleichen
            self._update_lib_sub()
            self._refresh_library(fallback_index=pos)          # Bibliothek nur EINMAL aufbauen
            # Baum und »Heute fällig« bauen sich beim Öffnen selbst neu auf (_on_page_changed)
            page = self.stack.currentIndex()
            self._refresh_all_views(library=False, tree=page == 13, due=page == 11)
            self.lib_hint.setText(
                t(f"{title} gehört jetzt zu Weiß.", f"{title} now belongs to White.") if side == "white" else
                t(f"{title} gehört jetzt zu Schwarz.", f"{title} now belongs to Black.") if side == "black" else
                t(f"{title} gehört zu keiner Farbe und wird nicht geübt.",
                  f"{title} belongs to no colour and is not practised."))
            self.lib_hint.setText(self.lib_hint.text() + many)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()

    # Seiten der mitgelieferten Beispiele: Italienisch übt man als Weiß,
    # Caro-Kann und Damengambit-Abgelehnt als Schwarz.
    _SAMPLE_SIDES = {
        "Italienische Partie — Hauptvariante": "white",
        "Caro-Kann — Klassische Variante": "black",
        "Damengambit Abgelehnt — Klassisches System": "black",
    }

    def _load_sample_lines(self) -> None:
        path = sample_pgn_path()
        if not path.exists():
            QtWidgets.QMessageBox.warning(
                self, t("Beispiele fehlen", "Samples missing"),
                t("Die Beispiel-Datei wurde nicht gefunden.", "The sample file was not found."),
            )
            return
        try:
            lines = load_pgn_file(path)
        except Exception as exc:  # noqa: BLE001
            QtWidgets.QMessageBox.warning(self, t("Laden fehlgeschlagen", "Loading failed"), str(exc))
            return
        # Die Beispiel-Datei als saubere Einzeldatei-Quelle eintragen (NICHT über
        # last_pgn_folder=Eltern-Ordner — der enthält dieselbe Datei und würde sie
        # ein zweites Mal laden, also Dubletten erzeugen).
        self.settings_store.update(
            pgn_sources=(str(path),),
            last_pgn_path=str(path),
            last_pgn_kind="file",
        )
        self.settings_store.save(self.settings_path)
        for line in lines:
            side = self._SAMPLE_SIDES.get(line.name)
            if side and self.opening_sides.side_of(line.source_name, line.name) is None:
                self.opening_sides.set_side(line.source_name, line.name, side)
        self.opening_sides.save(self.sides_path)
        self._sync_auto_trees()
        self._refresh_all_views()

    def _pgn_issues_for(self, paths) -> list:
        """Protokoll-Einträge (aus dem letzten Abgleich), die diese Dateien betreffen."""
        names = {Path(p).name for p in paths}
        return [i for i in self._pgn_issues if i.file in names]

    def _load_pgn_dialog(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, t("PGN-Datei laden", "Load PGN file"), "",
            t("PGN-Dateien (*.pgn);;Alle Dateien (*)", "PGN files (*.pgn);;All files (*)")
        )
        if not path:
            return
        try:
            lines = load_pgn_file(Path(path))
        except Exception as exc:  # noqa: BLE001
            QtWidgets.QMessageBox.warning(self, t("Laden fehlgeschlagen", "Loading failed"), str(exc))
            return
        if not lines:
            QtWidgets.QMessageBox.information(
                self, t("Keine Eröffnungen", "No openings"),
                t("Die Datei enthält keine trainierbaren Eröffnungen.", "The file contains no trainable openings."),
            )
            return
        added = self._add_pgn_source(path)   # HINZUFÜGEN statt ersetzen
        self._ask_and_assign_side(Path(path).name)
        self._open_library()                 # Ergebnis sichtbar machen (Feedback am richtigen Ort)
        self.lib_sub.setText(t(
            n_(added, "Eröffnung", "Eröffnungen", "", "") + f" hinzugefügt — {len(self._catalog())} insgesamt. Klick eine an, um sie im Repertoire-Baum zu öffnen.",
            "Added " + n_(added, "", "", "opening", "openings") + f" — {len(self._catalog())} in total. Click one to open it in the repertoire tree."))
        errs = self._pgn_issues_for([path])
        if errs:
            self.lib_sub.setText(self.lib_sub.text() + "   ⚠ " + self._pgn_issue_summary(errs) + t(
                " — Details: Datei → PGN-Fehlerprotokoll.", " — details: File → PGN error log."))
        self._show_tree_report(source=path)  # Bericht + »Jetzt diese Datei üben«

    def _tree_report_lines(self) -> list:
        """Eine Zeile je Seite mit Repertoire: »N Linien → 1 Baum mit B
        Verzweigungen« bzw. »rein linear«. Rein (kein Dialog) -> testbar."""
        from opening_trainer.tree_session import merge_stats
        parts = []
        for side_name, color, label in (
            ("white", chess.WHITE, t("Weiß", "White")),
            ("black", chess.BLACK, t("Schwarz", "Black")),
        ):
            st = merge_stats(self.tree_store.by_side(side_name), color)
            if st["lines"] == 0:
                continue
            if st["branches"] > 0:
                parts.append(t(
                    f"{label}: " + n_(st['lines'], "Linie", "Linien", "line", "lines") + " → 1 Baum mit "
                    + n_(st['branches'], "Verzweigung", "Verzweigungen", "branch", "branches") + ".",
                    f"{label}: " + n_(st['lines'], "Linie", "Linien", "line", "lines") + " → 1 tree with "
                    + n_(st['branches'], "Verzweigung", "Verzweigungen", "branch", "branches") + "."))
            else:
                parts.append(t(
                    f"{label}: " + n_(st['lines'], "Linie", "Linien", "line", "lines") + " — rein linear, keine Verzweigungen.",
                    f"{label}: " + n_(st['lines'], "Linie", "Linien", "line", "lines") + " — purely linear, no branches."))
        return parts

    def _show_tree_report(self, source: str | None = None) -> None:
        """Kurzer Bericht nach dem Laden — mit Direkt-Knöpfen: die gerade geladene
        Datei sofort üben, oder im Repertoire-Baum ansehen."""
        parts = self._tree_report_lines()
        if not parts:
            return
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle(t("Baum-Struktur", "Tree structure"))
        box.setText("\n".join(parts))
        box.setInformativeText(t(
            "Gleiche Stellungen verschiedener Linien werden zu einem Baum zusammengeführt.",
            "Identical positions across lines are merged into one tree."))
        train_btn = None
        if source:
            train_btn = box.addButton(t("▶  Jetzt diese Datei üben", "▶  Train this file now"),
                                      QtWidgets.QMessageBox.ButtonRole.AcceptRole)
        view_btn = box.addButton(t("Im Repertoire-Baum ansehen", "View repertoire tree"),
                                 QtWidgets.QMessageBox.ButtonRole.AcceptRole)
        box.addButton(t("Schließen", "Close"), QtWidgets.QMessageBox.ButtonRole.RejectRole)
        # Nicht-modal (show statt exec): blockiert weder die App noch Tests.
        box.setModal(False)
        box.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._tree_report_box = box                      # Referenz halten (sonst GC)

        def on_click(b):
            if b is view_btn:
                self._open_repertoire_tree()
            elif train_btn is not None and b is train_btn:
                self._train_source(source)
        box.buttonClicked.connect(on_click)
        box.show()

    def _ask_and_assign_side(self, source_name: str) -> None:
        """Fragt beim Laden einer Datei einmal nach der Spielerfarbe (Vorschlag aus
        dem Dateinamen) und ordnet alle noch nicht zugeordneten Eröffnungen dieser
        Datei der gewählten Seite zu. Sind bereits alle zugeordnet, wird nicht gefragt."""
        file_lines = [l for l in self._catalog() if l.source_name == source_name]
        if file_lines and all(
            self.opening_sides.side_of(l.source_name, l.name) is not None for l in file_lines
        ):
            return
        items = [t("Weiß", "White"), t("Schwarz", "Black"), t("Überspringen", "Skip")]
        guess = side_from_name(source_name)
        default = {"white": 0, "black": 1}.get(guess, 0)
        choice, ok = QtWidgets.QInputDialog.getItem(
            self, t("Spielerfarbe", "Player color"),
            t(f"Welche Farbe spielst du in »{source_name}«?\n"
              "(So werden die Eröffnungen unter »Weiß ▸ 1.e4« bzw. »Schwarz ▸ gegen 1.e4« gruppiert.)",
              f"Which color do you play in »{source_name}«?\n"
              "(This groups the openings under »White ▸ 1.e4« or »Black ▸ vs 1.e4«.)"),
            items, default, False)
        if not ok:
            return
        side = {items[0]: "white", items[1]: "black", items[2]: "none"}[choice]
        self._assign_side_for_file(source_name, side)

    def _load_folder_dialog(self) -> None:
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, t("Ordner mit PGN-Dateien laden", "Load folder of PGN files"))
        if not folder:
            return
        try:
            lines = load_pgn_folder(Path(folder))
        except Exception as exc:  # noqa: BLE001
            QtWidgets.QMessageBox.warning(self, t("Laden fehlgeschlagen", "Loading failed"), str(exc))
            return
        if not lines:
            QtWidgets.QMessageBox.information(
                self, t("Keine Eröffnungen", "No openings"),
                t("Im Ordner wurden keine trainierbaren Eröffnungen (.pgn) gefunden.", "No trainable openings (.pgn) found in the folder."),
            )
            return
        added = self._add_pgn_source(folder)   # HINZUFÜGEN statt ersetzen
        assigned = self._auto_fill_sides_by_filename()   # je Datei aus dem Namen (Weiss…/Schwarz…)
        catalog = self._catalog()
        unassigned = sum(1 for l in catalog if self._side_of_line(l) is None)
        msg_de = n_(added, "Eröffnung", "Eröffnungen", "", "") + f" aus dem Ordner hinzugefügt — {len(catalog)} insgesamt."
        msg_en = "Added " + n_(added, "", "", "opening", "openings") + f" from the folder — {len(catalog)} in total."
        if assigned:
            msg_de += f" {assigned} automatisch zugeordnet."
            msg_en += f" {assigned} auto-assigned."
        if unassigned:
            msg_de += (f" {unassigned} ohne Farbe — wähle sie über den Filter »Ohne Zuordnung« "
                       "und ordne sie Weiß/Schwarz zu.")
            msg_en += (f" {unassigned} without a color — pick them via the »Unassigned« filter "
                       "and assign them to White/Black.")
        from opening_trainer.tree_sync import pgn_files_of_source
        errs = self._pgn_issues_for(pgn_files_of_source(folder))
        if errs:
            msg_de += " ⚠ " + self._pgn_issue_summary(errs) + " — Details: Datei → PGN-Fehlerprotokoll."
            msg_en += " ⚠ " + self._pgn_issue_summary(errs) + " — details: File → PGN error log."
        self._open_library()                  # Ergebnis sichtbar machen (Feedback am richtigen Ort)
        self.lib_sub.setText(t(msg_de, msg_en))
        self._show_tree_report(source=folder)  # Bericht + »Jetzt diesen Ordner üben«
