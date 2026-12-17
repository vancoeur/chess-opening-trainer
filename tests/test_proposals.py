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
    assert "−0,11" in node.comment and "138" in node.comment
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
