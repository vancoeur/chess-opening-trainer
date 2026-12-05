"""Bibliothek: ein Kapitel landet in DERSELBEN Familien-Gruppe, egal ob sein Name
die Familie nennt (»Grünfeld«, »Gruenfeld«) oder sie erst aus den Zügen erkannt wird."""
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qt_app import i18n  # noqa: E402
from qt_app.main_window import MainWindow, _FAMILY_FROM_MOVES, _FAMILY_KEYWORDS  # noqa: E402

GRUENFELD = ["d2d4", "g8f6", "c2c4", "g7g6", "b1c3", "d7d5"]


def fam(name, moves):
    return MainWindow._family_label(None, SimpleNamespace(name=name, moves_uci=moves))


def test_gruenfeld_spellings_one_group():
    i18n.set_language("de")
    names = ["D85 · Grünfeld-Verteidigung: Tauschangriff", "Gruenfeld - Abtausch (4.cxd5)",
             "Kapitel 7", "Grunfeld main line"]
    assert {fam(n, GRUENFELD) for n in names} == {"Grünfeld"}


def test_move_family_names_map_onto_keyword_groups():
    targets = {f for _, f in _FAMILY_KEYWORDS}
    assert set(_FAMILY_FROM_MOVES.values()) <= targets
