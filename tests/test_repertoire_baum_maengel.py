"""Repertoire-Baum-Seite: freigegebene Korrekturen A-J (je Punkt mindestens ein Test, der
ohne die Korrektur fehlschlüge). Offscreen gegen die echte ``MainWindow``; Datenordner per
monkeypatch umgebogen, keine echten App-Daten."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

from opening_trainer.repertoire_tree import RepertoireTree  # noqa: E402
from opening_trainer.tree_session import repertoire_gaps, variation_outline  # noqa: E402

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _win(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(mw, "data_dir", lambda: data)
    return mw.MainWindow()


def _tree(name, side, ucis):
    t = RepertoireTree.new(name, side)
    p = t.root_id
    for u in ucis:
        p = t.add_child(p, u).id
    return t


def _black_page(win):
    win._open_repertoire_tree()
    win.reptree_side_combo.setCurrentIndex(1)
    win._reptree_refresh_families()
    win._refresh_repertoire_tree()


def _pick_family(win, fam):
    combo = win.reptree_family_combo
    combo.setCurrentIndex(combo.findData(fam))


def _gaps_in_groups(win):
    return sum(g["gaps"] for g in win.reptree_tree.groups())


# ---------------- A: falsche Lücken ----------------

def test_a_answered_elsewhere_is_no_gap_pure():
    leaf = _tree("A", "black", ["e2e4", "c7c6", "d2d4"])                  # Schwarz am Zug, Blatt
    other = _tree("B", "black", ["d2d4", "c7c6", "e2e4", "d7d5"])         # beantwortet dieselbe Stellung
    from opening_trainer.tree_session import build_user_position_index
    answered = set(build_user_position_index([other], chess.BLACK))
    assert len(repertoire_gaps([leaf], chess.BLACK)) == 1                 # ohne answered wie bisher
    assert repertoire_gaps([leaf], chess.BLACK, answered=answered) == []
    plain = variation_outline([leaf], chess.BLACK)
    assert sum(g["gaps"] for g in plain) == 1
    withans = variation_outline([leaf], chess.BLACK, answered=answered)
    assert sum(g["gaps"] for g in withans) == 0


def test_a_checkmate_and_stalemate_are_no_gaps():
    # Narrenmatt: Weiß (Nutzer) ist matt und am Zug -> kein fehlender Zug
    mate = _tree("Matt", "white", ["f2f3", "e7e5", "g2g4", "d8h4"])
    assert repertoire_gaps([mate], chess.WHITE) == []
    assert sum(g["gaps"] for g in variation_outline([mate], chess.WHITE)) == 0
    # Loyds Patt in 10 Zügen: Schwarz (Nutzer) ist patt
    stale = _tree("Patt", "black", ["e2e3", "a7a5", "d1h5", "a8a6", "h5a5", "h7h5", "h2h4", "a6h6",
                                    "a5c7", "f7f6", "c7d7", "e8f7", "d7b7", "d8d3", "b7b8", "d3h7",
                                    "b8c8", "f7g6", "c8e6"])
    assert repertoire_gaps([stale], chess.BLACK) == []
    assert sum(g["gaps"] for g in variation_outline([stale], chess.BLACK)) == 0


def test_a_gap_disappears_when_answer_added_in_other_family(tmp_path, monkeypatch):
    """Zwischenspeicher-Falle: bei gewählter Familie hängt das Ergebnis von den übrigen Bäumen ab."""
    win = _win(tmp_path, monkeypatch)
    caro = _tree("Caro", "black", ["e2e4", "c7c6", "d2d4"])
    anders = _tree("Damenbauer", "black", ["d2d4", "d7d5", "c2c4", "e7e6"])
    win.tree_store.add(caro)
    win.tree_store.add(anders)
    _black_page(win)
    fam = win._tree_family(caro)
    assert fam != win._tree_family(anders)
    _pick_family(win, fam)
    assert _gaps_in_groups(win) == 1
    # die Antwort kommt in einem Kapitel einer ANDEREN Familie hinzu (andere Zugfolge, gleiche Stellung)
    n = anders.add_child(anders.child_with_move(anders.root_id, "d2d4").id, "c7c6")
    n = anders.add_child(n.id, "e2e4")
    anders.add_child(n.id, "d7d5")
    win._refresh_repertoire_tree()
    assert _gaps_in_groups(win) == 0


# ---------------- B: Kopfzahl ----------------

def test_b_header_count_equals_sum_of_group_gaps(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    # zwei Kapitel enden in DERSELBEN Stellung (Zugumstellung): in der Liste 2 Lücken
    win.tree_store.add(_tree("A", "black", ["e2e4", "c7c6", "d2d4"]))
    win.tree_store.add(_tree("B", "black", ["d2d4", "c7c6", "e2e4"]))
    _black_page(win)
    total = _gaps_in_groups(win)
    assert total == 2
    assert f"⚠ {total} " in win.reptree_hint.text()


# ---------------- C: Sprung ins richtige Kapitel ----------------

def test_c_gap_jumps_to_chapter_with_clicked_move_order(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    a = _tree("A", "black", ["e2e4", "c7c6", "d2d4"])
    b = _tree("B", "black", ["d2d4", "c7c6", "e2e4"])
    win.tree_store.add(a)
    win.tree_store.add(b)
    _black_page(win)
    hit = None
    for group, node in win.reptree_tree.move_entries():
        if node["is_gap"] and node["move_uci"] == "e2e4":        # Lücke von Kapitel B (d4 c6 e4)
            hit = (group, node)
    assert hit is not None
    win._reptree_move_selected(*hit)
    assert win.reptree_gap_btn.isEnabled()
    win._reptree_fill_gap()
    assert win.editor_tree is b
    gap = win._reptree_gap
    assert gap["tree"] is b
    assert b.path_to(gap["node_id"]) == ["d2d4", "c7c6", "e2e4"]
    assert not b.nodes[gap["node_id"]].children_ids


# ---------------- D: Sortierung ----------------

def test_d_variations_sorted_by_eco_code(tmp_path, monkeypatch):
    from opening_trainer.opening_id import eco_sort_key
    win = _win(tmp_path, monkeypatch)
    win.tree_store.add(_tree("Sic", "black", ["e2e4", "c7c5", "g1f3", "d7d6"]))
    win.tree_store.add(_tree("Caro", "black", ["e2e4", "c7c6", "d2d4", "d7d5"]))
    win.tree_store.add(_tree("Skandi", "black", ["e2e4", "d7d5", "e4d5", "d8d5"]))
    _black_page(win)
    names = [g["name"] for g in win.reptree_tree.groups()]
    assert len(names) == 3
    keys = [eco_sort_key(n) for n in names]
    assert keys == sorted(keys)
    assert names[0].startswith("B01")                  # eingefügt wurde zuerst das Sizilianische
    # variation_outline selbst bleibt in Einfügereihenfolge (der Editor hängt daran)
    raw = [g["name"] for g in variation_outline(win.tree_store.by_side("black"), chess.BLACK)]
    assert raw[0] != names[0]


# ---------------- E: »Ganzes Repertoire üben« erreichbar ----------------

def test_e_train_all_button(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    caro = _tree("Caro", "black", ["e2e4", "c7c6", "d2d4", "d7d5"])
    win.tree_store.add(caro)
    win.tree_store.add(_tree("Skandi", "black", ["e2e4", "d7d5", "e4d5", "d8d5"]))
    _black_page(win)
    assert win.reptree_all_btn.objectName() == "more"
    assert win.reptree_all_btn.isEnabled()
    assert win._reptree_target[0] == "variation"        # erste Variante bleibt vorgewählt
    called = []
    monkeypatch.setattr(win, "_reptree_train", lambda: called.append(1))
    win.reptree_all_btn.click()
    assert called == [1]
    fam = win._tree_family(caro)
    _pick_family(win, fam)
    assert win._reptree_family_label(fam, "black") in win.reptree_all_btn.text()
    assert win.reptree_all_btn.text() != win.reptree_train_btn.text()
    # ohne Gruppen inaktiv
    for tr in list(win.tree_store.by_side("black")):
        win.tree_store.remove(tr.id)
    win._reptree_refresh_families()
    win._refresh_repertoire_tree()
    assert not win.reptree_all_btn.isEnabled()


# ---------------- F: Auswahl bleibt ----------------

def test_f_selection_kept_after_leaving_and_returning(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win.tree_store.add(_tree("Sic", "black", ["e2e4", "c7c5", "g1f3", "d7d6"]))
    win.tree_store.add(_tree("Caro", "black", ["e2e4", "c7c6", "d2d4", "d7d5"]))
    win.tree_store.add(_tree("Skandi", "black", ["e2e4", "d7d5", "e4d5", "d8d5"]))
    win.tree_store.add(_tree("Weiss", "white", ["e2e4", "e7e5", "g1f3"]))
    win._open_repertoire_tree()
    win.reptree_side_combo.setCurrentIndex(1)           # Schwarz gewählt
    win._reptree_refresh_families()
    win._refresh_repertoire_tree()
    groups = win.reptree_tree.groups()
    node = groups[1]["nodes"][0]
    if node["children"]:
        node = node["children"][0]
    win.reptree_tree.activate_move(1, node["node_id"])
    before = win.reptree_tree.view_state()["selected"]
    kind = win._reptree_target[0]
    assert before is not None and before[0] == groups[1]["name"]
    win.stack.setCurrentIndex(10)
    win.stack.setCurrentIndex(13)
    assert win.reptree_side_combo.currentData() == "black"
    assert win.reptree_tree.view_state()["selected"] == before
    assert win.reptree_tree.is_expanded(1)
    assert win._reptree_target[0] == kind
    # auch ein erneutes »Öffnen« setzt Farbe und Auswahl nicht zurück
    win._open_repertoire_tree()
    assert win.reptree_side_combo.currentData() == "black"
    assert win.reptree_tree.view_state()["selected"] == before


def test_f_changed_family_starts_at_first_variation(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    caro = _tree("Caro", "black", ["e2e4", "c7c6", "d2d4", "d7d5"])
    win.tree_store.add(caro)
    win.tree_store.add(_tree("Skandi", "black", ["e2e4", "d7d5", "e4d5", "d8d5"]))
    _black_page(win)
    win.reptree_tree.activate_move(1, win.reptree_tree.groups()[1]["nodes"][0]["node_id"])
    _pick_family(win, win._tree_family(caro))
    assert win.reptree_tree.view_state()["selected"][1] is None       # Kopf der ersten Variante
    assert win.reptree_tree.is_expanded(0)


# ---------------- G: sehr große Runden ----------------

def _fake_question(monkeypatch, answer, seen):
    def fake(parent, title, text, *a, **k):
        seen.append(text)
        return answer
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", staticmethod(fake))


def test_g_big_round_asks_and_no_does_nothing(tmp_path, monkeypatch):
    import qt_app.main_window as mw
    win = _win(tmp_path, monkeypatch)
    win.tree_store.add(_tree("Caro", "black", ["e2e4", "c7c6", "d2d4", "d7d5", "e4e5", "c8f5"]))
    _black_page(win)
    group = win.reptree_tree.groups()[0]
    ran, seen = [], []
    monkeypatch.setattr(win, "_run_position_session", lambda items, label, **kw: ran.append(len(items)))
    _fake_question(monkeypatch, QtWidgets.QMessageBox.No, seen)
    # unter der Grenze: kein Dialog
    win._reptree_train_group(group)
    assert seen == [] and ran == [3]
    ran.clear()
    monkeypatch.setattr(mw, "BIG_ROUND", 2)
    win._reptree_train_group(group)                      # Verweis »Üben« in der Liste
    assert len(seen) == 1 and ("3 Stellungen" in seen[0] or "3 positions" in seen[0])
    assert ran == []
    win._reptree_primary_action()                        # Hauptknopf (Variante)
    assert len(seen) == 2 and ran == []
    _fake_question(monkeypatch, QtWidgets.QMessageBox.Yes, seen)
    win._reptree_primary_action()
    assert ran == [3]


def test_g_number_format_per_language(tmp_path, monkeypatch):
    from qt_app import i18n
    win = _win(tmp_path, monkeypatch)
    seen = []
    _fake_question(monkeypatch, QtWidgets.QMessageBox.No, seen)
    old = i18n.language()
    try:
        i18n.set_language("de")
        assert win._confirm_big_round(11401) is False
        i18n.set_language("en")
        assert win._confirm_big_round(11401) is False
    finally:
        i18n.set_language(old)
    assert "11.401" in seen[0] and "11,401" in seen[1]


# ---------------- H: »1 Stellung« ----------------

def test_h_position_shows_one_position_not_lines(tmp_path, monkeypatch):
    win = _win(tmp_path, monkeypatch)
    win.tree_store.add(_tree("Caro", "black", ["e2e4", "c7c6", "d2d4", "d7d5"]))
    _black_page(win)
    group, node = next((g, n) for g, n in win.reptree_tree.move_entries() if n["is_user_move"])
    win._reptree_move_selected(group, node)
    text = win.reptree_sub.text()
    assert "1 Stellung" in text or "1 position" in text
    assert "Linie" not in text and "line" not in text.lower()


# ---------------- I: englische Familiennamen ----------------

_EXPECTED_EN = {
    "Bird-Eröffnung": "Bird Opening", "Réti-Eröffnung": "Réti Opening",
    "Englische Eröffnung": "English Opening", "Benoni": "Benoni", "Benko-Gambit": "Benko Gambit",
    "Holländisch": "Dutch", "Indische Verteidigung": "Indian Defence", "Skandinavisch": "Scandinavian",
    "Aljechin-Verteidigung": "Alekhine Defence", "Moderne Verteidigung": "Modern Defence",
    "Pirc-Verteidigung": "Pirc Defence", "Caro-Kann": "Caro-Kann", "Sizilianisch": "Sicilian",
    "Französisch": "French", "Wiener Partie": "Vienna Game", "Königsgambit": "King's Gambit",
    "Philidor-Verteidigung": "Philidor Defence",
    "Russische Verteidigung (Petrow)": "Russian Defence (Petrov)",
    "Schottische Partie": "Scotch Game", "Vier-Springer": "Four Knights", "Italienisch": "Italian",
    "Ruy López": "Ruy López", "Slawische Verteidigung": "Slav Defence",
    "Damengambit Angenommen": "Queen's Gambit Accepted",
    "Damengambit Abgelehnt": "Queen's Gambit Declined", "Semi-Slawisch": "Semi-Slav",
    "Grünfeld-Verteidigung": "Grünfeld Defence", "Damengambit": "Queen's Gambit",
    "Katalanisch": "Catalan", "Damenindisch": "Queen's Indian", "Nimzo-Indisch": "Nimzo-Indian",
    "Königsindisch": "King's Indian", "London-System": "London System", "Torre-Angriff": "Torre Attack",
    "Bogo-Indisch": "Bogo-Indian", "Damenbauernspiel": "Queen's Pawn Game",
    "Offene Spiele": "Open Games", "Königsfianchetto": "King's Fianchetto",
    "Larsen-Eröffnung": "Larsen Opening",
}


def _all_families():
    from opening_trainer import opening_id as oid
    fams = {"London-System", "Torre-Angriff", "Bogo-Indisch", "Damenbauernspiel"}
    fams |= {name for _seq, name in oid._OPENINGS}
    for letter in "ABCDE":
        for n in range(100):
            f = oid._eco_to_family(f"{letter}{n:02d}")
            if f:
                fams.add(f)
    return fams


def test_i_all_families_have_clean_english():
    from opening_trainer.opening_names_en import to_english
    fams = _all_families()
    assert fams <= set(_EXPECTED_EN), f"neue Familie ohne erwartetes Englisch: {fams - set(_EXPECTED_EN)}"
    for fam in fams:
        assert to_english(fam) == _EXPECTED_EN[fam], fam


def test_i_family_label_english_but_data_german(tmp_path, monkeypatch):
    from qt_app import i18n
    win = _win(tmp_path, monkeypatch)
    old = i18n.language()
    try:
        i18n.set_language("en")
        assert win._reptree_family_label("Sizilianisch", "black") == "Sicilian"
        assert win._reptree_family_label("Sizilianisch", "white") == "vs Sicilian"
        i18n.set_language("de")
        assert win._reptree_family_label("Sizilianisch", "black") == "Sizilianisch"
        assert win._reptree_family_label("Sizilianisch", "white") == "gegen Sizilianisch"
    finally:
        i18n.set_language(old)


def test_i_combo_item_data_stays_german(tmp_path, monkeypatch):
    from qt_app import i18n
    win = _win(tmp_path, monkeypatch)
    win.tree_store.add(_tree("Sic", "black", ["e2e4", "c7c5", "g1f3", "d7d6"]))
    old = i18n.language()
    try:
        i18n.set_language("en")
        win._open_repertoire_tree()
        win.reptree_side_combo.setCurrentIndex(1)
        win._reptree_refresh_families()
        c = win.reptree_family_combo
        assert c.findData("Sizilianisch") >= 0
        assert "Sicilian" in c.itemText(c.findData("Sizilianisch"))
    finally:
        i18n.set_language(old)


# ---------------- J: Bogo-Indisch / Damenbauernspiel ----------------

def test_j_bogo_and_queens_pawn_families():
    from opening_trainer.opening_id import identify_opening, _FAMILY_ECO_KEYWORDS
    assert identify_opening(["d2d4", "g8f6", "c2c4", "e7e6", "g1f3", "f8b4"]) == "Bogo-Indisch"
    assert identify_opening(["d2d4", "g8f6", "c2c4", "e7e6", "g1f3", "b7b6"]) == "Damenindisch"
    assert identify_opening(["d2d4", "d7d5", "g1f3", "g8f6", "e2e3"]) == "Damenbauernspiel"
    assert identify_opening(["d2d4", "d7d5", "c2c4"]) == "Damengambit"
    assert _FAMILY_ECO_KEYWORDS["Bogo-Indisch"] == _FAMILY_ECO_KEYWORDS["Damenindisch"]
    assert _FAMILY_ECO_KEYWORDS["Damenbauernspiel"] == _FAMILY_ECO_KEYWORDS["Damengambit"]


def test_j_defense_list_and_library_groups_unchanged():
    import qt_app.main_window as mw
    assert "Bogo-Indisch" in mw.MainWindow._DEFENSES
    assert mw._FAMILY_FROM_MOVES["Bogo-Indisch"] == "Damenindisch"       # Bibliotheks-Gruppe wie bisher
    assert mw._FAMILY_FROM_MOVES["Damenbauernspiel"] == "Damengambit"
