"""Zugfolge-Untertitel für die Bibliothek »Alle Eröffnungen«."""
from opening_trainer.catalog import mainline_text


def test_book_style_numbering_and_cut():
    uci = ["e2e4", "d7d6", "d2d4", "g8f6", "b1c3", "g7g6"]
    assert mainline_text(uci) == "1.e4 d6 2.d4 Nf6 3.Nc3 g6"
    assert mainline_text(uci, max_plies=3) == "1.e4 d6 2.d4 …"


def test_empty_and_illegal_moves():
    assert mainline_text([]) == ""
    assert mainline_text(["e2e4", "e2e4"]) == "1.e4"       # bricht beim unpassenden Zug ab


def test_start_fen_with_black_to_move():
    fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
    assert mainline_text(["c7c5", "g1f3"], start_fen=fen) == "1…c5 2.Nf3"
