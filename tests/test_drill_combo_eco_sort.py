"""»Frei durchspielen«: die Kapitel-Auswahl ist aufsteigend nach ECO-Code sortiert
(Achim 2026-12-09); Kapitel ohne Code stehen am Ende."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

from opening_trainer.opening_id import eco_sort_key  # noqa: E402
from opening_trainer.repertoire_tree import RepertoireTree  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_eco_sort_key_orders_codes_then_names():
    titles = ["E05 · Catalan", "B13 · Caro-Kann Exchange", "Mein Kapitel", "A50 · Indian",
              "B10 · Caro-Kann Two Knights", "B10 · Caro-Kann Breyer", "D56 · QGD Lasker"]
    assert sorted(titles, key=eco_sort_key) == [
        "A50 · Indian", "B10 · Caro-Kann Breyer", "B10 · Caro-Kann Two Knights",
        "B13 · Caro-Kann Exchange", "D56 · QGD Lasker", "E05 · Catalan", "Mein Kapitel"]


def _tree(name, ucis, side):
    t = RepertoireTree.new(name, side)
    p = t.root_id
    for u in ucis:
        p = t.add_child(p, u).id
    return t


def test_drill_combo_is_sorted_by_eco(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    # absichtlich in falscher Reihenfolge anlegen
    win.tree_store.add(_tree("Katalanisch", ["d2d4", "g8f6", "c2c4", "e7e6", "g2g3"], "white"))
    win.tree_store.add(_tree("Caro Vorstoss", ["e2e4", "c7c6", "d2d4", "d7d5", "e4e5", "c8f5"], "black"))
    win.tree_store.add(_tree("Russisch", ["e2e4", "e7e5", "g1f3", "g8f6"], "black"))
    win._drill_refresh_combo()
    labels = [win.tree_drill_combo.itemText(i) for i in range(win.tree_drill_combo.count())]
    codes = [lab.split(" · ")[0] for lab in labels]
    assert codes == sorted(codes), labels
    assert codes == ["A50", "B12", "C42"], labels


# --- gleichnamige Kapitel unterscheidbar (Achim 2026-12-09) -----------------------

from opening_trainer.catalog import distinguishing_plies  # noqa: E402


def test_distinguishing_plies_extends_until_lines_differ():
    a = list("abcdefghijklmn")
    b = list("abcdefghijklXY")                  # trennt sich beim 13. Halbzug
    assert distinguishing_plies(a, [b]) == 13
    assert distinguishing_plies(a, [list("abX")]) == 10          # Mindestlänge bleibt
    assert distinguishing_plies(list("abc"), [list("abX")]) == 3  # kurze Linie: ganz
    assert distinguishing_plies(list("abc"), [list("abcd")]) is None   # Anfangsstück
    assert distinguishing_plies(list("abc"), [list("abc")]) is None    # gleiche Linie


NEI = ["c2c4", "g8f6", "b1c3", "e7e6", "e2e4", "c7c5", "e4e5", "f6g8", "g1f3", "b8c6"]


def test_same_title_chapters_get_distinct_labels(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    win = mw.MainWindow()
    # gleich bis zum 12. Halbzug, dann verschieden
    win.tree_store.add(_tree("Englisch A", NEI + ["d2d4", "c5d4"], "white"))
    win.tree_store.add(_tree("Englisch B", NEI + ["d2d4", "d7d5"], "white"))
    # gleiche Hauptlinie -> eigener Kapitelname kommt dazu
    win.tree_store.add(_tree("Kapitel Eins", NEI[:6], "white"))
    win.tree_store.add(_tree("Kapitel Zwei", NEI[:6], "white"))
    a, b = win._tname_unique("Englisch A"), win._tname_unique("Englisch B")
    assert a != b
    assert "6.d4 cxd4" in a and "6.d4 d5" in b
    one, two = win._tname_unique("Kapitel Eins"), win._tname_unique("Kapitel Zwei")
    assert one != two
    assert one.endswith("(Kapitel Eins)") and two.endswith("(Kapitel Zwei)")


def _uci(san_line):
    import chess
    b = chess.Board()
    out = []
    for m in san_line.split():
        mv = b.parse_san(m)
        out.append(mv.uci())
        b.push(mv)
    return out


def test_london_against_kings_indian_gets_its_eco_code():
    """Achim 2026-12-09: »London-System« stand ohne ECO-Code — A48 hat keinen
    Doppelpunkt und wurde von »A46 Indian Defense: Knights Variation« verdrängt."""
    from opening_trainer.opening_id import eco_title, opening_name_for_grouping
    moves = _uci("d4 Nf6 Nf3 g6 Bf4 Bg7 e3 d6 h3 O-O")
    assert eco_title(moves).startswith("A48 · London System")
    assert opening_name_for_grouping(moves) == (eco_title(moves).split(" · ", 1)[1], True)
    jobava = _uci("d4 Nf6 Nc3 d5 Bf4 a6 e3 c5 Nf3 Nc6")
    assert eco_title(jobava) == "D01 · Rapport-Jobava System"
    # andere Eröffnungen unverändert: Variantenname mit Doppelpunkt bleibt bevorzugt
    assert eco_title(_uci("e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6")).startswith("B90")
