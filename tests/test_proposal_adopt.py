"""Vorschlag in EIN Kapitel aufnehmen / vermerken / zurücknehmen (Achim 2026-12-17):
nichts geht verloren, nur dieses Kapitel ändert sich, Sicherung vorher, Zählprobe."""
import chess
import pytest

from opening_trainer import proposal_adopt as pa
from opening_trainer import proposals as pr
from opening_trainer.pgn_tree_import import import_pgn_text
from opening_trainer.tree_sync import tree_move_paths
from opening_trainer.position_training import PositionTrainer

PATH = ["e2e4", "d7d6", "d2d4", "g8f6", "b1c3", "g7g6", "f1c4", "f8g7", "d1e2"]
A6A = '[Event "Pirc A6a"]\n\n1. e4 d6 2. d4 Nf6 3. Nc3 g6 4. Bc4 Bg7 5. Qe2 O-O { mein Plan } 6. e5 Nfd7 7. e6 fxe6 *'
A6B = '[Event "Pirc A6b"]\n\n1. e4 d6 2. d4 Nf6 3. Nc3 g6 4. Bc4 Bg7 5. Qe2 O-O 6. Nf3 Nc6 *'
OTHER = '[Event "Austrian"]\n\n1. e4 d6 2. d4 Nf6 3. Nc3 g6 4. f4 Bg7 *'
PGN = A6A + "\n\n" + A6B + "\n\n" + OTHER + "\n"
PROPOSAL_LINE = ["b8c6", "g1f3", "c8g4", "c1e3", "e8g8", "e1c1", "e7e5", "d4e5", "d6e5", "h2h3", "g4f3"]


def _item(with_analysis=True):
    it = pr.new_item("Schwarz - Pirc.pgn", PATH, "e8g8", "b8c6", color="black")
    if with_analysis:
        def nest(ucis):
            return [{"uci": ucis[0], "comment": "", "children": nest(ucis[1:]) if len(ucis) > 1 else []}]
        it["analysis"] = {"state": pr.AN_DONE, "root": {"new_cp": -11, "old_cp": -62, "depth": 24},
                          "masters": {"new_games": 138, "old_games": 23},
                          "strands": {"new": {"tree": nest(PROPOSAL_LINE), "main_cp": 0, "worst_cp": 0}}}
    return it


def _setup(tmp_path):
    f = tmp_path / "Schwarz - Pirc.pgn"
    f.write_text(PGN, encoding="utf-8")
    trees = import_pgn_text(PGN, "black", f.name)
    return f, trees


def test_line_to_add_ends_on_own_move_and_is_one_round():
    line = pa.line_to_add(_item(), max_plies=10)
    assert line == PROPOSAL_LINE[:9] and len(line) % 2 == 1
    assert pa.line_to_add(_item(with_analysis=False)) == ["b8c6"]


def test_adopt_adds_only_the_proposal_and_keeps_every_old_line(tmp_path):
    f, trees = _setup(tmp_path)
    tr = trees[0]
    before = tree_move_paths(tr)
    rec = pa.adopt(_item(), tr, f, tmp_path / "bak")
    text = f.read_text(encoding="utf-8")
    assert A6B in text and OTHER in text                              # andere Kapitel Zeichen für Zeichen gleich
    again = import_pgn_text(text, "black", f.name)
    after = tree_move_paths(again[0])
    assert before <= after and len(after - before) == 9               # Zählprobe
    assert "mein Plan" in text                                       # Kommentare bleiben
    assert open(rec["backup"], encoding="utf-8").read() == PGN       # Sicherung = alter Stand
    # Training: beide Züge gelten als richtig, gezeigt wird weiter dein 5…O-O
    node = pa.find_node(again[0], pr.board_after(PATH).epd(), "e8g8")
    kids = [again[0].nodes[c].move_uci for c in node.children_ids]
    assert kids == ["e8g8", "b8c6"]
    tt = PositionTrainer(again[0], chess.BLACK, start_node_id=node.id)
    assert tt.expected_moves() == {"e8g8", "b8c6"}
    assert tt.expected_solution().san == "O-O"
    assert rec["chapter"] == "Pirc A6a" and rec["added_uci"] == PROPOSAL_LINE[:9]


def test_adopt_as_main_move_promotes_and_undo_restores_exactly(tmp_path):
    f, trees = _setup(tmp_path)
    item = _item()
    item["adopted"] = pa.adopt(item, trees[0], f, tmp_path / "bak", mode=pa.MODE_MAIN)
    mid = import_pgn_text(f.read_text(encoding="utf-8"), "black", f.name)
    node = pa.find_node(mid[0], item["epd"], "e8g8")
    assert mid[0].nodes[node.children_ids[0]].move_uci == "b8c6"
    pa.undo(item, mid[0], f, tmp_path / "bak")
    back = import_pgn_text(f.read_text(encoding="utf-8"), "black", f.name)
    assert tree_move_paths(back[0]) == tree_move_paths(trees[0])
    node = pa.find_node(back[0], item["epd"], "e8g8")
    assert back[0].nodes[node.children_ids[0]].move_uci == "e8g8"


def test_undo_refuses_when_the_variation_was_extended_meanwhile(tmp_path):
    f, trees = _setup(tmp_path)
    item = _item(with_analysis=False)
    item["adopted"] = pa.adopt(item, trees[0], f, tmp_path / "bak")
    mid = import_pgn_text(f.read_text(encoding="utf-8"), "black", f.name)
    t0 = mid[0]
    node = pa.find_node(t0, item["epd"], "b8c6")
    nc6 = t0.child_with_move(node.id, "b8c6")
    t0.add_child(nc6.id, "g1f3")                                      # selbst weitergeführt
    from opening_trainer.pgn_writeback import write_chapter_back
    write_chapter_back(f, tree_move_paths(mid[0]) - {tuple(t0.path_to(nc6.id)) + ("g1f3",)}, t0, tmp_path / "bak")
    now = import_pgn_text(f.read_text(encoding="utf-8"), "black", f.name)
    with pytest.raises(pa.AdoptError, match="erweitert"):
        pa.undo(item, now[0], f, tmp_path / "bak")


def test_adopt_refuses_when_position_or_move_is_missing_or_already_there(tmp_path):
    f, trees = _setup(tmp_path)
    with pytest.raises(pa.AdoptError):
        pa.adopt(_item(), trees[2], f, tmp_path / "bak")               # Austrian: Stellung fehlt
    item = _item(with_analysis=False)
    pa.adopt(item, trees[0], f, tmp_path / "bak")
    again = import_pgn_text(f.read_text(encoding="utf-8"), "black", f.name)
    with pytest.raises(pa.AdoptError, match="schon"):
        pa.adopt(item, again[0], f, tmp_path / "bak")


def test_note_only_adds_a_comment(tmp_path):
    f, trees = _setup(tmp_path)
    before = tree_move_paths(trees[1])
    rec = pa.note(_item(), trees[1], f, tmp_path / "bak")
    text = f.read_text(encoding="utf-8")
    again = import_pgn_text(text, "black", f.name)
    assert tree_move_paths(again[1]) == before
    assert "Vorschlag 5…Nc6 statt 5…O-O" in text and "138" in text and A6A in text
    assert rec["chapter"] == "Pirc A6b"


def test_undo_refuses_when_own_comments_were_added_later(tmp_path):
    """Redteam K1: eigene Kommentare an der aufgenommenen Variante nie still löschen."""
    f, trees = _setup(tmp_path)
    item = _item()
    item["adopted"] = pa.adopt(item, trees[0], f, tmp_path / "bak")
    text = f.read_text(encoding="utf-8")
    i = text.index("6. Nf3", text.index("5... Nc6"))
    text = text[:i] + "6. Nf3 { Meine Idee: Bg4 }" + text[i + len("6. Nf3"):]
    f.write_text(text, encoding="utf-8")
    now = import_pgn_text(text, "black", f.name)
    with pytest.raises(pa.AdoptError, match="Kommentare"):
        pa.undo(item, now[0], f, tmp_path / "bak")
    assert "Meine Idee" in f.read_text(encoding="utf-8")
    # ohne eigene Ergänzung klappt das Zurücknehmen (Kommentar des Programms zählt nicht)
    f2, trees2 = _setup(tmp_path / "b") if (tmp_path / "b").mkdir() is None else None
    item2 = _item()
    item2["adopted"] = pa.adopt(item2, trees2[0], f2, tmp_path / "bak2")
    again = import_pgn_text(f2.read_text(encoding="utf-8"), "black", f2.name)
    pa.undo(item2, again[0], f2, tmp_path / "bak2")
    assert tree_move_paths(import_pgn_text(f2.read_text(encoding="utf-8"), "black", f2.name)[0]) == \
        tree_move_paths(trees2[0])


def test_chosen_occurrence_wins_over_a_transposition(tmp_path):
    """Redteam W1: gleiche Stellung zweimal im Kapitel — aufgenommen wird an der gewählten Stelle."""
    text = ('[Event "Pirc"]\n\n1. e4 d6 2. d4 Nf6 ( 2... g6 3. Nc3 Bg7 4. Bc4 Nf6 5. Qe2 O-O ) '
            '3. Nc3 g6 4. Bc4 Bg7 5. Qe2 O-O *\n')
    f = tmp_path / "Schwarz - Pirc.pgn"
    f.write_text(text, encoding="utf-8")
    tr = import_pgn_text(text, "black", f.name)[0]
    item = _item(with_analysis=False)
    side_path = ["e2e4", "d7d6", "d2d4", "g7g6", "b1c3", "f8g7", "f1c4", "g8f6", "d1e2"]
    item["path_uci"] = side_path
    rec = pa.adopt(item, tr, f, tmp_path / "bak")
    assert rec["parent_path"] == side_path


def test_line_stops_before_a_position_with_an_existing_own_move():
    """Redteam W2: nie zwei eigene Züge in derselben Stellung."""
    item = _item()
    b = pr.board_after(PATH)
    for u in PROPOSAL_LINE[:4]:
        b.push(chess.Move.from_uci(u))
    known = {b.epd(): {"f8g7"}}                  # dort spielst du schon etwas anderes
    line = pa.line_to_add(item, 10, known)
    assert line == PROPOSAL_LINE[:3] and len(line) % 2 == 1


@pytest.mark.parametrize("mode", [pa.MODE_SIDE, pa.MODE_MAIN])
def test_undo_restores_an_untouched_file_byte_for_byte(tmp_path, mode):
    f, trees = _setup(tmp_path)
    f.write_text(f.read_text(encoding="utf-8").replace(" 3. ", "\n3. "), encoding="utf-8")    # eigene Umbrüche
    before = f.read_bytes()
    trees = import_pgn_text(f.read_text(encoding="utf-8"), "black", f.name)
    item = _item()
    item["adopted"] = pa.adopt(item, trees[0], f, tmp_path / "bak", mode=mode)
    assert f.read_bytes() != before
    now = import_pgn_text(f.read_text(encoding="utf-8"), "black", f.name)
    pa.undo(item, now[0], f, tmp_path / "bak")
    assert f.read_bytes() == before


def test_undo_keeps_later_edits_in_other_chapters(tmp_path):
    f, trees = _setup(tmp_path)
    item = _item()
    item["adopted"] = pa.adopt(item, trees[0], f, tmp_path / "bak")
    later = f.read_text(encoding="utf-8") + '\n[Event "Neu von mir"]\n\n1. e4 e5 *\n'
    f.write_text(later, encoding="utf-8")
    now = import_pgn_text(later, "black", f.name)
    pa.undo(item, now[0], f, tmp_path / "bak")
    assert "Neu von mir" in f.read_text(encoding="utf-8")
