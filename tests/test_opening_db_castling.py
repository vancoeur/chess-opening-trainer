"""Rochade in den Meisterdaten (Befund 2026-12-17): die Datenbank schreibt »e8h8«,
das Programm »e8g8« — beides muss als derselbe Zug erkannt werden."""
import chess

from opening_trainer import opening_db as odb


def _raw(uci, san):
    return {"white": 5, "draws": 3, "black": 2,
            "moves": [{"uci": uci, "san": san, "white": 5, "draws": 3, "black": 2}]}


def test_parse_response_turns_king_takes_rook_into_program_castling():
    for raw_uci, san, want in (("e8h8", "O-O", "e8g8"), ("e8a8", "O-O-O", "e8c8"),
                               ("e1h1", "O-O", "e1g1"), ("e1a1", "O-O-O", "e1c1")):
        r = odb.parse_response(_raw(raw_uci, san), odb.SOURCE_MASTERS, "historisch", {"fen": "x"}, "t")
        assert r.moves[0].uci == want
        assert r.move(want) is not None


def test_ordinary_king_move_to_corner_square_is_not_touched():
    # Kh8 von e8 aus ist kein Zug; aber »e1h1« mit SAN ohne O-O (z. B. Turm/Dame) bleibt unverändert
    r = odb.parse_response(_raw("e1h1", "Rh1"), odb.SOURCE_MASTERS, "historisch", {"fen": "x"}, "t")
    assert r.moves[0].uci == "e1h1"


def test_old_cache_entries_are_normalised_when_read():
    board = chess.Board()
    for s in "e4 d6 d4 Nf6 Nc3 g6 Bc4 Bg7 Qe2".split():
        board.push_san(s)
    params = {"fen": board.fen(), "moves": 30, "topGames": 5}
    entry = {"status": "ok", "source": odb.SOURCE_MASTERS, "profile_key": "historisch", "params": params,
             "fetched_at": "t", "white": 10, "draws": 10, "black": 3,
             "moves": [{"uci": "e8h8", "san": "O-O", "white": 10, "draws": 10, "black": 3,
                        "average_rating": 2400}],
             "top_games": [], "opening": None, "error": None, "from_cache": False}
    cache = odb.DbCache()
    cache.entries[odb.cache_key(odb.SOURCE_MASTERS, params)] = entry
    r = cache.get(odb.SOURCE_MASTERS, params)
    oo = board.parse_san("O-O").uci()
    assert r.move(oo) is not None and r.move(oo).total == 23
    assert chess.Move.from_uci(r.moves[0].uci) in board.legal_moves
