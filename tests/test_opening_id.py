"""Eröffnungs-Erkennung aus der Zugfolge (für Bäume mit generischen Namen)."""
import chess

from opening_trainer.opening_id import identify_opening, identify_opening_name


def _u(sans):
    b = chess.Board()
    out = []
    for s in sans:
        m = b.parse_san(s)
        out.append(m.uci())
        b.push(m)
    return out


def test_recognizes_common_openings():
    assert identify_opening(["e2e4", "c7c6", "d2d4", "d7d5"]) == "Caro-Kann"
    assert identify_opening(["e2e4", "c7c5"]) == "Sizilianisch"
    assert identify_opening(["e2e4", "e7e6"]) == "Französisch"
    assert identify_opening(["c2c4", "e7e5"]) == "Englische Eröffnung"


def test_longest_prefix_wins():
    # 1.e4 e5 allein -> Offene Spiele; mit 3.Lb5 -> Ruy López (spezifischer)
    assert identify_opening(["e2e4", "e7e5"]) == "Offene Spiele"
    assert identify_opening(["e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "a7a6"]) == "Ruy López"
    assert identify_opening(["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"]) == "Italienisch"


def test_d4_indian_systems():
    assert identify_opening(["d2d4", "g8f6", "c2c4", "g7g6", "b1c3", "d7d5"]) == "Grünfeld-Verteidigung"
    assert identify_opening(["d2d4", "g8f6", "c2c4", "g7g6", "b1c3", "f8g7"]) == "Königsindisch"
    assert identify_opening(["d2d4", "g8f6", "c2c4", "e7e6", "b1c3", "f8b4"]) == "Nimzo-Indisch"
    # nur 1.d4 Sf6 -> grob „Indische Verteidigung"
    assert identify_opening(["d2d4", "g8f6"]) == "Indische Verteidigung"


def test_sicilian_variants_collapse_to_one_family():
    # Najdorf, Alapin, Drache … fangen alle mit 1.e4 c5 an -> EIN »Sizilianisch«
    assert identify_opening(["e2e4", "c7c5", "g1f3", "d7d6", "d2d4"]) == "Sizilianisch"
    assert identify_opening(["e2e4", "c7c5", "c2c3"]) == "Sizilianisch"           # Alapin
    assert identify_opening(["e2e4", "c7c5", "g1f3", "g8f6"]) == "Sizilianisch"


def test_d4_systems_by_setup():
    # London = Lf4-Aufbau, Torre = Lg5-Aufbau (zugordnungs-unabhängig, ohne frühes c4)
    assert identify_opening(["d2d4", "d7d5", "g1f3", "g8f6", "c1f4"]) == "London-System"
    assert identify_opening(["d2d4", "g8f6", "g1f3", "g7g6", "c1f4"]) == "London-System"
    assert identify_opening(["d2d4", "g8f6", "g1f3", "e7e6", "c1g5"]) == "Torre-Angriff"


def test_setup_rule_does_not_hijack_c4_openings():
    # QGD/Grünfeld (mit c4) dürfen NICHT als London/Torre gelten
    assert identify_opening(["d2d4", "d7d5", "c2c4", "e7e6"]) == "Damengambit Abgelehnt"
    assert identify_opening(["d2d4", "g8f6", "c2c4", "g7g6", "b1c3", "d7d5"]) == "Grünfeld-Verteidigung"


def test_eco_database_covers_openings_the_mini_table_lacks():
    # Diese erkennt NUR die ECO-Datenbank (nicht die kuratierte Mini-Tabelle):
    assert identify_opening(["e2e4", "e7e5", "b1c3"]) == "Wiener Partie"
    assert identify_opening(["e2e4", "e7e5", "g1f3", "b8c6", "d2d4", "e5d4", "f3d4"]) == "Schottische Partie"
    assert identify_opening(["d2d4", "d7d5", "c2c4", "c7c6"]) == "Slawische Verteidigung"


def test_unknown_returns_none():
    assert identify_opening([]) is None
    assert identify_opening(["a2a3", "a7a6"]) is None


# --- voller ECO-Eröffnungsname (Schritt 1) -------------------------------

def test_eco_name_gives_specific_variation():
    # spezifischer Varianten-Name (Doppelpunkt), nicht nur die Familie
    assert identify_opening_name(_u(["e4", "c6", "d4", "d5", "e5"])).startswith(
        "Caro-Kann Defense: Advance")
    assert identify_opening_name(
        _u(["e4", "c6", "d4", "d5", "exd5", "cxd5", "c4", "Nf6", "Nc3"])
    ) == "Caro-Kann Defense: Panov Attack"
    assert "Najdorf" in identify_opening_name(
        _u(["e4", "c5", "Nf3", "d6", "d4", "cxd4", "Nxd4", "Nf6", "Nc3", "a6"]))


def test_eco_name_prefers_named_over_bare_family():
    # Eine reine Familie (ohne Doppelpunkt) wird nur als Rückfall genommen.
    name = identify_opening_name(_u(["e4", "c6"]))
    assert name == "Caro-Kann Defense"          # nackte Familie, kein »:«-Name vorhanden


def test_eco_name_empty_returns_none():
    assert identify_opening_name([]) is None


# --- Eindeutigkeit: ECO-Name muss zur erkannten Familie passen -----------

def test_grouping_name_reliable_for_normal_openings():
    from opening_trainer.opening_id import opening_name_for_grouping
    name, ok = opening_name_for_grouping(_u(["e4", "c6", "d4", "d5", "e5", "Bf5"]))
    assert ok is True and "Caro-Kann Defense" in name


def test_grouping_name_unreliable_for_transposed_setup():
    # London-Aufbau über 1.d4 c5 -> ECO »Old Benoni« passt NICHT zu »London-System«.
    from opening_trainer.opening_id import opening_name_for_grouping
    name, ok = opening_name_for_grouping(_u(["d4", "c5", "Bf4", "Nf6", "e3", "d5", "c3", "Nc6"]))
    assert ok is False                      # nicht eindeutig -> Anzeige fällt auf PGN-Namen zurück
    # während der echte London-Aufbau gegen …d5 sehr wohl als London erkannt wird:
    name2, ok2 = opening_name_for_grouping(_u(["d4", "d5", "Nf3", "Nf6", "Bf4", "e6"]))
    assert ok2 is True and "London" in name2


# --- Listen-Titel »ECO · Name« (Bibliothek »Alle Eröffnungen«) ---------------------
from opening_trainer.opening_id import eco_title, identify_opening_eco


def test_eco_title_has_code_and_variation_name():
    assert eco_title(_u("e4 c6 d4 d5 exd5 cxd5 Bd3 Nc6 c3 Nf6 Bf4 g6".split())) == \
        "B13 · Caro-Kann Defense: Exchange Variation, Rubinstein Variation"
    assert eco_title(_u("d4 Nf6 c4 e6 Nc3 Bb4 a3 Bxc3+ bxc3".split())) == \
        "E24 · Nimzo-Indian Defense: Sämisch Variation"


def test_eco_title_finds_transposed_move_order():
    # 2.Nf3 d5 3.Nc3 statt 2.Nc3 d5 3.Nf3 — gleiche Stellung = Zweispringer-Angriff
    title = eco_title(_u("e4 c6 Nf3 d5 Nc3".split()))
    assert title == "B10 · Caro-Kann Defense: Two Knights Attack"


def test_eco_title_falls_back_to_family_on_foreign_transposition():
    # London-Aufbau, den ECO nach Zugfolge als fremdes System führen würde
    assert eco_title(_u("d4 c5 Bf4 cxd4".split())) == "London-System"


def test_eco_title_empty_and_bare_family():
    assert eco_title([]) is None
    assert identify_opening_eco([]) is None
    assert eco_title(_u("e4 e5".split())) == "C20 · King's Pawn Game"


def test_eco_title_trusts_position_over_move_order_family():
    # 1.c4 Nf6 2.d4 g6 3.Nc3 Bg7 4.e4 d6 — Zugfolge sagt »Englisch«, Stellung ist Königsindisch
    assert "King's Indian" in eco_title(_u("c4 Nf6 d4 g6 Nc3 Bg7 e4 d6".split()))
