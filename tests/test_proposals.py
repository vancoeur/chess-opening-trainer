"""Vorschläge als Anhang (Achim 2026-12-17): nie die Eröffnung ändern, an der Stellung
verankert, kein Duplikat, Anhang-PGN nur zum Ansehen und nie als Quelle geladen."""
import io

import chess
import chess.pgn
import pytest

from opening_trainer import proposals as pr
from opening_trainer.pgn_tree_import import import_pgn_text
from opening_trainer.tree_sync import pgn_files_of_source

PATH = ["e2e4", "d7d6", "d2d4", "g8f6", "b1c3", "g7g6", "f1c4", "f8g7", "d1e2"]   # … 5.Qe2
PGN = ('[Event "Pirc A6a"]\n\n1. e4 d6 2. d4 Nf6 3. Nc3 g6 4. Bc4 Bg7 5. Qe2 O-O 6. e5 Nfd7 *\n\n'
       '[Event "Pirc A6b"]\n\n1. e4 d6 2. d4 Nf6 3. Nc3 g6 4. Bc4 Bg7 5. Qe2 O-O 6. Nf3 Nc6 *\n\n'
       '[Event "Pirc Austrian"]\n\n1. e4 d6 2. d4 Nf6 3. Nc3 g6 4. f4 Bg7 *\n')


def _item(**kw):
    return pr.new_item("Schwarz - Pirc.pgn", PATH, "e8g8", "b8c6", color="black",
                       chapters=["Pirc A6a", "Pirc A6b"], **kw)


def test_new_item_is_anchored_at_the_position_with_book_labels():
    it = _item()
    b = pr.board_after(PATH)
    assert it["epd"] == b.epd() and it["status"] == pr.OPEN
    assert it["old_label"] == "5…O-O" and it["new_label"] == "5…Nc6"
    assert pr.book_line(PATH) == "1.e4 d6 2.d4 Nf6 3.Nc3 g6 4.Bc4 Bg7 5.Qe2"


def test_illegal_or_equal_moves_are_refused():
    with pytest.raises(pr.ProposalError):
        pr.new_item("x.pgn", PATH, "e8g8", "e7e1", color="black")
    with pytest.raises(pr.ProposalError):
        pr.new_item("x.pgn", PATH, "b8c6", "b8c6", color="black")


def test_saving_twice_refreshes_instead_of_duplicating(tmp_path):
    st = pr.ProposalStore()
    a, new_a = st.add(_item())
    st.set_status(a["id"], pr.REJECTED, "erst mal nicht")
    b, new_b = st.add(_item(reason="nochmal"))
    assert new_a and not new_b and b is a and len(st.items) == 1
    assert a["status"] == pr.OPEN and a["reason"] == "nochmal" and len(a["history"]) == 2
    path = tmp_path / pr.FILE_NAME
    st.save(path)
    again = pr.ProposalStore.load(path)
    assert again.items == st.items


def test_damaged_store_is_kept_aside_and_not_lost(tmp_path):
    path = tmp_path / pr.FILE_NAME
    path.write_text("{kaputt", encoding="utf-8")
    st = pr.ProposalStore.load(path)
    assert st.items == []
    assert any(p.name != pr.FILE_NAME for p in tmp_path.iterdir())          # Kopie der kaputten Datei


def test_locate_finds_all_chapters_and_marks_orphans():
    trees = import_pgn_text(PGN, "black")
    it = _item()
    loc = pr.locate(it, trees)
    assert loc == {"chapters": ["Pirc A6a", "Pirc A6b"], "orphan": False}
    gone = pr.locate(it, [t for t in trees if t.name == "Pirc Austrian"])
    assert gone["orphan"] and gone["chapters"] == []


def test_attachment_pgn_is_readable_and_never_a_source(tmp_path):
    st = pr.ProposalStore()
    it, _ = st.add(_item())
    st.set_analysis(it["id"], {
        "state": pr.AN_DONE, "root": {"new_cp": -11, "old_cp": -62, "depth": 24},
        "masters": {"new_games": 138, "old_games": 23}, "horizon_moves": 10,
        "strands": {"new": {"main_cp": 0, "worst_cp": 0,
                            "tree": [{"uci": "b8c6", "comment": "", "children": [
                                {"uci": "g1f3", "comment": "Meister", "children": []}]}]},
                    "old": {"main_cp": -27, "worst_cp": -38,
                            "tree": [{"uci": "e8g8", "comment": "", "children": []}]}}})
    data = tmp_path / "daten"
    files = pr.write_attachments(st, data)
    assert [f.name for f in files] == ["Schwarz - Pirc - Vorschlaege.pgn"]
    g = chess.pgn.read_game(io.StringIO(files[0].read_text(encoding="utf-8")))
    assert g.headers["Status"] == pr.OPEN and not g.errors
    node = g
    for u in PATH:
        node = next(v for v in node.variations if v.move.uci() == u)
    assert [v.move.uci() for v in node.variations] == ["b8c6", "e8g8"]
    assert "+0,11" in node.comment and "138" in node.comment          # Vorschlag für Schwarz: + = Weiß besser
    assert "+ = Weiß besser" in node.comment
    # selbst wenn der Datenordner als Quelle eingetragen wäre: der Unterordner wird nicht geladen
    assert pgn_files_of_source(data) == []


def test_mate_shows_who_mates_and_index_lookup_matches_locate():
    assert pr._fmt(10000) == "+Matt" and pr._fmt(-10000) == "−Matt"
    trees = import_pgn_text(PGN, "black")
    idx = pr.position_index(trees)
    it = _item()
    assert pr.locate_in(it, idx) == pr.locate(it, trees)


def test_unknown_format_is_kept_aside(tmp_path):
    path = tmp_path / pr.FILE_NAME
    path.write_text('{"format": 99, "items": [1]}', encoding="utf-8")
    assert pr.ProposalStore.load(path).items == []
    assert len(list(tmp_path.iterdir())) == 2


def test_adopted_proposal_stays_adopted_when_saved_again():
    st = pr.ProposalStore()
    a, _ = st.add(_item())
    a["analysis"] = {"state": pr.AN_DONE, "root": {"new_cp": 1}}
    st.set_status(a["id"], pr.ADOPTED)
    b, new = st.add(_item())
    assert b is a and not new and a["status"] == pr.ADOPTED and a["analysis"]["state"] == pr.AN_DONE


# ---------- Anzeige wie in der Schachliteratur (Achim 2026-12-18) ----------
LION = ["e2e4", "d7d6", "d2d4", "g8f6", "f2f3", "g7g6", "c1e3", "f8g7", "d1d2", "e8g8", "b1c3"]


def _nest(ucis):
    out = []
    for u in reversed(ucis):
        out = [{"uci": u, "comment": "", "children": out}]
    return out


def _lion():
    x = pr.new_item("Pirc.pgn", LION, "c7c6", "c7c5", color="black")
    x["analysis"] = {
        "state": pr.AN_DONE, "root": {"new_cp": -47, "old_cp": -100, "depth": 24},
        "masters": {"new_games": 3, "old_games": 93, "total": 301, "enough": True},
        "strands": {"new": {"tree": _nest(["c7c5", "d4c5", "d6c5", "e3c5", "d8d2", "e1d2", "f8d8", "d2c1", "b8c6"])},
                    "old": {"tree": _nest(["c7c6", "e1c1", "b7b5", "e3h6"])}},
        "replies": {"rows": [{"uci": "e1c1", "new_cp": 15, "old_cp": -96, "new_answer": "c5d4"},
                             {"uci": "h2h4", "new_cp": 41, "old_cp": -69, "new_answer": "c5d4"},
                             {"uci": "e3h6", "new_cp": 214, "old_cp": -98, "new_answer": "c5d4"}],
                    "best_new": {"uci": "d4c5", "cp": -49}, "best_old": {"uci": "e3h6", "cp": -98}}}
    return x


def test_plus_always_means_white_is_better():
    black, white = _lion(), pr.new_item("x.pgn", ["e2e4", "d7d5"], "e4d5", "e4e5", color="white")
    assert pr.cp_text(black, 214) == "−2,14" and pr.cp_text(black, -47) == "+0,47"
    assert pr.cp_text(white, 214) == "+2,14"
    assert pr.better_side(pr.white_cp(black, 214)) == "black" and pr.better_side(pr.white_cp(black, -49)) == "white"
    assert pr.better_side(pr.white_cp(black, 15)) == "even" and pr.better_side(None) == "even"


def test_mistakes_pawn_sacrifice_and_few_master_games():
    x = _lion()
    assert pr.opponent_mistakes(x) == ["h2h4", "e3h6"]          # 7.O-O-O ist nur ungenau
    assert pr.material_balance(x, "new") == -1 and pr.material_balance(x, "old") == 0
    assert pr.master_games(x) == (3, 93, 20)
    x["analysis"]["strands"]["new"]["tree"] = _nest(["c7c5", "d4c5"])       # letzter Zug schlägt gerade
    assert pr.material_balance(x, "new") == 0
    # Abtausch gegen Ende (Läufer schlägt Turm, Turm schlägt zurück) verdeckt den fehlenden Bauern nicht
    x["analysis"]["strands"]["new"]["tree"] = _nest(["c7c5", "d4c5", "d6c5", "e3c5", "d8d2", "e1d2", "f8d8",
                                                     "d2c1", "b8c6", "g1e2", "c6b4", "c5b4"])
    assert pr.material_balance(x, "new") == -1


def test_material_after_a_capture_and_with_the_pawn_regained():
    x = pr.new_item("x.pgn", ["e2e4", "d7d5", "e4d5"], "g8f6", "d8d5", color="black")
    x["analysis"] = {"strands": {"new": {"tree": _nest(["d8d5", "b1c3", "d5a5"])}}}
    assert pr.material_balance(x, "new") == 0 and pr.material_cost(x) == 0      # Schlagen zurück ist kein Gewinn
    y = pr.new_item("y.pgn", ["d2d4", "d7d5"], "g1f3", "c2c4", color="white")
    y["analysis"] = {"strands": {"new": {"tree": _nest(["c2c4", "d5c4", "e2e3", "e7e6", "f1c4"])}}}
    assert pr.material_balance(y, "new") == 0 and pr.material_cost(y) == 0      # Bauer am Ende zurück
    assert pr.material_cost(_lion()) == 1
